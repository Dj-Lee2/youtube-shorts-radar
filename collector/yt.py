"""YouTube 공개 InnerTube 엔드포인트 클라이언트 (키 없음).

쓰는 엔드포인트
- player: 영상 1건의 정확한 조회수·게시일·길이·카테고리·태그
- browse: 채널 쇼츠 탭(구독자수 + 쇼츠 48개씩, 최신순/인기순), 이어보기 토큰
- search: 쇼츠 필터 검색
- reel/reel_watch_sequence: 쇼츠 피드(다음 쇼츠 연쇄)

모든 요청은 한 연결을 재사용하고, 최소 간격(pace)을 지킨다.
봇 확인·429가 오면 RateLimited를 던져 상위에서 쉬게 한다.
"""
from __future__ import annotations

import base64
import http.client
import json
import random
import re
import time
from urllib.parse import unquote

from parse import parse_count

HOST = "www.youtube.com"
CLIENT = {"clientName": "WEB", "clientVersion": "2.20261105.01.00", "hl": "ko", "gl": "KR", "timeZone": "Asia/Seoul"}
UA = "Mozilla/5.0 (X11; Linux aarch64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0 Safari/537.36"

SHORTS_TAB = "EgZzaG9ydHPyBgUKA5oBAA=="
# 음절 + 맥에서 올린 풀어쓴 자모(NFD) + ㅋㅋ 같은 낱자. 빈칸 대용으로 쓰는 채움 문자(U+115F·1160·3164)는 뺀다
HANGUL = re.compile(r"[가-힣\u1100-\u115e\u1161-\u11ff\u3131-\u3163\u3165-\u318e]")
HASHTAG = re.compile(r"[#＃][^\s#＃]+")
FOREIGN = re.compile(
    r"[Ѐ-ӿ؀-ۿऀ-෿฀-໿က-႟ក-៿぀-ヿ"
    r"ĂăĐđƠơƯưẠ-ỹ]"
)


class RateLimited(Exception):
    pass


class YTError(Exception):
    pass


def _pb_varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def search_params(upload: int | None = None, sort: int | None = None, kind: int = 9, duration: int | None = None) -> str:
    """검색 필터 파라미터.

    upload: 1=1시간 2=오늘 3=이번주 4=이번달 5=올해
    sort: 2=업로드일 3=조회수 (None=관련도)
    kind: 9=Shorts 1=동영상
    duration: 1=4분 미만
    """
    filt = b""
    if upload:
        filt += b"\x08" + _pb_varint(upload)
    filt += b"\x10" + _pb_varint(kind)
    if duration:
        filt += b"\x18" + _pb_varint(duration)
    msg = b""
    if sort:
        msg += b"\x08" + _pb_varint(sort)
    msg += b"\x12" + _pb_varint(len(filt)) + filt
    return base64.b64encode(msg).decode()


def seq_params(video_id: str) -> str:
    return base64.b64encode(b"\x0a\x0b" + video_id.encode()).decode()


def walk(o, key, out=None):
    if out is None:
        out = []
    if isinstance(o, dict):
        for k, v in o.items():
            if k == key:
                out.append(v)
            walk(v, key, out)
    elif isinstance(o, list):
        for v in o:
            walk(v, key, out)
    return out


def is_korean(*texts) -> bool:
    """해시태그를 뺀 본문에 한글이 있으면 참. `#한국여행#서울여행` 같은 태그 도배는 한국어로 치지 않는다."""
    return any(t and HANGUL.search(HASHTAG.sub(" ", t)) for t in texts)


def is_foreign(*texts) -> bool:
    """한글 아닌 문자권(인도계·태국·아랍·키릴·가나·베트남 성조) 글자가 2자 이상. 이모티콘 속 한 글자는 무시."""
    return any(t and len(FOREIGN.findall(t)) >= 2 for t in texts)


def korean_title(t) -> bool:
    return is_korean(t) and not is_foreign(t)


def _share(pred, texts) -> float:
    texts = [t for t in texts if t]
    return sum(1 for t in texts if pred(t)) / len(texts) if texts else 0.0


def channel_korean(title, desc, originals, lockups) -> int | None:
    """채널 한국 판정(1·0·None=근거 없음).

    originals = player가 준 원래 제목(번역되지 않음).
    lockups = 채널 탭 목록 제목. hl=ko로 받으면 유튜브가 외국 영상 제목을 한국어로 자동 번역해 주므로
    한국 근거로는 약하고, 다른 문자권이 보이는 것만 확실한 반대 근거로 쓴다.
    """
    originals, lockups = [t for t in originals if t], [t for t in lockups if t]
    if is_korean(title):
        return 1
    if originals and _share(korean_title, originals) >= 0.5:
        return 1  # 외국인이 운영해도 한국어 제목으로 한국 시청자를 노리면 한국 쇼츠
    if is_foreign(title, desc) or _share(is_foreign, originals + lockups) >= 0.2:
        return 0
    if is_korean(desc):
        return 1
    if originals:
        return 1 if _share(korean_title, originals) >= 0.3 else 0
    if lockups:
        return 1 if _share(is_korean, lockups) >= 0.3 else 0
    return None


def video_korean(title, author, desc, ch_korean) -> int:
    """쇼츠 한국 판정. 채널 판정이 있으면 따르고, 없으면 제목·채널명·설명 본문으로."""
    if ch_korean in (0, 1):
        return ch_korean
    if korean_title(title) or is_korean(author):
        return 1
    if is_foreign(title, author):
        return 0
    return 1 if is_korean((desc or "")[:300]) else 0


class YT:
    def __init__(self, pace: float = 0.8, jitter: float = 0.4, timeout: float = 20):
        self.pace = pace
        self.jitter = jitter
        self.timeout = timeout
        self._conn: http.client.HTTPSConnection | None = None
        self._last = 0.0
        self.requests = 0

    # ---- 저수준 ----
    def _wait(self):
        gap = self.pace + random.uniform(0, self.jitter)
        dt = time.monotonic() - self._last
        if dt < gap:
            time.sleep(gap - dt)
        self._last = time.monotonic()

    def _post(self, endpoint: str, body: dict) -> dict:
        payload = json.dumps({"context": {"client": CLIENT}, **body}).encode()
        headers = {
            "Content-Type": "application/json",
            "User-Agent": UA,
            "Accept-Language": "ko-KR,ko;q=0.9",
            "Origin": "https://www.youtube.com",
            "X-Youtube-Client-Name": "1",
            "X-Youtube-Client-Version": CLIENT["clientVersion"],
        }
        last_err = None
        for attempt in range(3):
            self._wait()
            try:
                if self._conn is None:
                    self._conn = http.client.HTTPSConnection(HOST, timeout=self.timeout)
                self._conn.request("POST", f"/youtubei/v1/{endpoint}?prettyPrint=false", payload, headers)
                r = self._conn.getresponse()
                data = r.read()
                self.requests += 1
            except (http.client.HTTPException, OSError) as e:
                last_err = e
                try:
                    if self._conn:
                        self._conn.close()
                finally:
                    self._conn = None
                time.sleep(2 + attempt * 3)
                continue
            if r.status == 429:
                raise RateLimited(f"{endpoint} HTTP 429")
            if r.status in (500, 502, 503, 504):
                last_err = YTError(f"{endpoint} HTTP {r.status}")
                time.sleep(3 + attempt * 5)
                continue
            if r.status != 200:
                raise YTError(f"{endpoint} HTTP {r.status}")
            return json.loads(data)
        raise YTError(f"{endpoint} 실패: {last_err}")

    # ---- 영상 1건 ----
    def player(self, video_id: str) -> dict | None:
        d = self._post("player", {"videoId": video_id, "contentCheckOk": True, "racyCheckOk": True})
        ps = d.get("playabilityStatus") or {}
        vd = d.get("videoDetails")
        reason = (ps.get("reason") or "") + " " + json.dumps(ps.get("errorScreen") or {}, ensure_ascii=False)[:400]
        if not vd:
            if "bot" in reason.lower() or "로봇" in reason or "봇이 아님" in reason:
                raise RateLimited("봇 확인 요구: " + reason.strip()[:120])
            return {"id": video_id, "gone": True, "status": ps.get("status")}
        mf = (d.get("microformat") or {}).get("playerMicroformatRenderer") or {}
        views = vd.get("viewCount")
        return {
            "id": video_id,
            "gone": False,
            "title": vd.get("title") or "",
            "channel_id": vd.get("channelId"),
            "author": vd.get("author") or "",
            "views": int(views) if views and str(views).isdigit() else None,
            "length": int(vd.get("lengthSeconds") or 0),
            "published": mf.get("publishDate") or mf.get("uploadDate"),
            "category": mf.get("category"),
            "keywords": vd.get("keywords") or [],
            "desc": (vd.get("shortDescription") or "")[:1500],
            "shorts_eligible": bool(mf.get("isShortsEligible")),
            "live": bool(vd.get("isLiveContent")),
            "status": ps.get("status"),
        }

    # ---- 쇼츠 묶음 파싱 ----
    @staticmethod
    def lockups(d) -> list[dict]:
        out = []
        for x in walk(d, "shortsLockupViewModel"):
            ep = ((x.get("onTap") or {}).get("innertubeCommand") or {}).get("reelWatchEndpoint") or {}
            vid = ep.get("videoId")
            if not vid:
                m = re.search(r"shorts-shelf-item-([\w-]{11})", x.get("entityId") or "")
                vid = m.group(1) if m else None
            if not vid:
                continue
            om = x.get("overlayMetadata") or {}
            title = ((om.get("primaryText") or {}).get("content")) or ""
            vtxt = ((om.get("secondaryText") or {}).get("content")) or ""
            if not title:
                acc = x.get("accessibilityText") or ""
                title = acc.split(", 조회수")[0]
            out.append({"id": vid, "title": title, "views": parse_count(vtxt), "channel_id": None})
        # 일반 동영상 카드(조회수순 검색 결과): /shorts/ 주소는 확정, 3분 이하 /watch는 나중에 확인
        for v in walk(d, "videoRenderer"):
            url = (((v.get("navigationEndpoint") or {}).get("commandMetadata") or {}).get("webCommandMetadata") or {}).get("url") or ""
            if not v.get("videoId"):
                continue
            sure = url.startswith("/shorts/")
            if not sure:
                lt = ((v.get("lengthText") or {}).get("simpleText")) or ""
                parts = [int(x) for x in lt.split(":") if x.isdigit()]
                secs = parts[-1] + (parts[-2] * 60 if len(parts) > 1 else 0) + (parts[-3] * 3600 if len(parts) > 2 else 0) if parts else 0
                if not (0 < secs <= 180):
                    continue
            runs = ((v.get("title") or {}).get("runs") or [{}])
            owner = (((v.get("ownerText") or {}).get("runs") or [{}])[0].get("navigationEndpoint") or {}).get("browseEndpoint") or {}
            out.append({
                "id": v["videoId"],
                "title": "".join(r.get("text", "") for r in runs),
                "views": parse_count((v.get("viewCountText") or {}).get("simpleText")),
                "channel_id": owner.get("browseId"),
                "maybe": not sure,
            })
        return out

    def is_short(self, video_id: str) -> bool | None:
        """/shorts/ 주소가 200이면 쇼츠, 다른 곳으로 넘기면 일반 영상."""
        self._wait()
        try:
            c = http.client.HTTPSConnection(HOST, timeout=self.timeout)
            c.request("HEAD", f"/shorts/{video_id}", headers={"User-Agent": UA, "Accept-Language": "ko-KR"})
            r = c.getresponse()
            r.read()
            c.close()
            self.requests += 1
        except (http.client.HTTPException, OSError):
            return None
        if r.status == 429:
            raise RateLimited("shorts HEAD 429")
        if r.status == 200:
            return True
        if r.status in (301, 302, 303, 307, 308):
            return False
        return None

    @staticmethod
    def continuation(d) -> str | None:
        for c in walk(d, "continuationItemRenderer"):
            toks = walk(c, "continuationCommand")
            if toks and toks[0].get("token"):
                return toks[0]["token"]
        return None

    # ---- 채널 ----
    def channel_shorts(self, channel_id: str, popular: bool = False, pages: int = 1) -> dict:
        d = self._post("browse", {"browseId": channel_id, "params": SHORTS_TAB})
        text = json.dumps(d, ensure_ascii=False)
        meta = (walk(d, "channelMetadataRenderer") or [{}])[0]
        if not meta and '"alerts"' in text and "존재하지" in text:
            return {"gone": True}
        subs = None
        m = re.search(r"구독자\s*([\d.,]+\s*[천만억]?)\s*명", text)
        if m:
            subs = parse_count(m.group(1))
        handle = None
        vanity = meta.get("vanityChannelUrl") or ""
        if "/@" in vanity:
            handle = "@" + unquote(vanity.split("/@", 1)[1])
        avatar = None
        th = ((meta.get("avatar") or {}).get("thumbnails") or [])
        if th:
            avatar = th[-1].get("url")
        nvid = None
        m = re.search(r"동영상\s*([\d.,]+\s*[천만억]?)\s*개", text)
        if m:
            nvid = parse_count(m.group(1))
        info = {
            "gone": False,
            "id": meta.get("externalId") or channel_id,
            "title": meta.get("title") or "",
            "handle": handle,
            "avatar": avatar,
            "subs": subs,
            "videos": nvid,
            "desc": (meta.get("description") or "")[:600],
        }
        latest = self.lockups(d)
        cont = self.continuation(d)
        for _ in range(max(0, pages - 1)):
            if not cont:
                break
            p = self._post("browse", {"continuation": cont})
            latest += self.lockups(p)
            cont = self.continuation(p)
        pop: list[dict] = []
        if popular and latest:
            tok = None
            for c in walk(d, "chipViewModel"):
                if "인기" in (c.get("text") or ""):
                    cc = walk(c, "continuationCommand")
                    tok = cc[0]["token"] if cc else None
            if tok:
                p = self._post("browse", {"continuation": tok})
                pop = self.lockups(p)
        info["latest"] = latest
        info["popular"] = pop
        return info

    # ---- 검색 ----
    def search_shorts(self, query: str, params: str, pages: int = 1) -> list[dict]:
        d = self._post("search", {"query": query, "params": params})
        items = self.lockups(d)
        cont = self.continuation(d)
        for _ in range(max(0, pages - 1)):
            if not cont:
                break
            p = self._post("search", {"continuation": cont})
            items += self.lockups(p)
            cont = self.continuation(p)
        return items

    # ---- 쇼츠 피드 ----
    def reel_sequence(self, seed_id: str, steps: int = 3) -> list[str]:
        ids: list[str] = []
        params = seq_params(seed_id)
        for _ in range(steps):
            d = self._post("reel/reel_watch_sequence", {"sequenceParams": params})
            for e in d.get("entries") or []:
                vid = ((e.get("command") or {}).get("reelWatchEndpoint") or {}).get("videoId")
                if vid:
                    ids.append(vid)
            tok = (((d.get("continuationEndpoint") or {}).get("continuationCommand")) or {}).get("token")
            if not tok:
                break
            params = tok
        return ids

    # ---- 해시태그 ----
    def hashtag_shorts(self, tag: str, pages: int = 2) -> list[dict]:
        r = self._post("navigation/resolve_url", {"url": f"https://www.youtube.com/hashtag/{tag}/shorts"})
        be = ((r.get("endpoint") or {}).get("browseEndpoint")) or {}
        if not be.get("browseId"):
            return []
        d = self._post("browse", {"browseId": be["browseId"], "params": be.get("params", "")})
        items = self.lockups(d)
        cont = self.continuation(d)
        for _ in range(max(0, pages - 1)):
            if not cont:
                break
            p = self._post("browse", {"continuation": cont})
            items += self.lockups(p)
            cont = self.continuation(p)
        return items
