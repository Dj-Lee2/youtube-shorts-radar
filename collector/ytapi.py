"""YouTube Data API v3로 영상 상세 묶음 조회(키 필요).

데이터센터 주소(VPS)에서는 InnerTube player가 봇 확인으로 막혀 영상 1개의 정확한 조회수·게시 시각·길이를
못 받는다. 공식 API는 주소를 가리지 않고, videos.list 한 번(1단위)에 50개를 준다.
쇼츠 찾기(검색·해시태그·피드·채널 탭)는 지금처럼 키 없이 yt.YT로 한다.

  키: env RADAR_YT_API_KEY (저장소 밖 deploy/local.env)
"""
from __future__ import annotations

import http.client
import json
import os
import re
import socket
import ssl
import urllib.parse

API_HOST = "www.googleapis.com"
API_PATH = "/youtube/v3"
BATCH = 50

# videoCategories(KR) id → InnerTube player가 주던 영어 이름(DB·화면이 이 이름을 씀)
CATS = {
    "1": "Film & Animation", "2": "Autos & Vehicles", "10": "Music", "15": "Pets & Animals", "17": "Sports",
    "18": "Short Movies", "19": "Travel & Events", "20": "Gaming", "21": "Videoblogging", "22": "People & Blogs",
    "23": "Comedy", "24": "Entertainment", "25": "News & Politics", "26": "Howto & Style", "27": "Education",
    "28": "Science & Technology", "29": "Nonprofits & Activism", "30": "Movies", "43": "Shows", "44": "Trailers",
}
QUOTA_REASONS = {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded"}
_DUR = re.compile(r"^P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")


class APIError(Exception):
    pass


class QuotaExceeded(APIError):
    """하루 할당량(기본 10,000단위) 초과 또는 순간 한도. 수집기는 이걸 받으면 상세 조회를 한동안 쉰다."""


def iso_duration(s: str | None) -> int:
    """'PT1M5S' → 65. 모르는 꼴·빈 값은 0(예정 생방송 'P0D' 등)."""
    m = _DUR.match(s or "")
    if not m:
        return 0
    d, h, mi, se = (int(x) if x else 0 for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


def parse_license(it: dict, *, status_requested: bool = False) -> dict:
    """Only an official status response can assert the licence; absent is unknown."""
    status = it.get("status")
    value = status.get("license") if isinstance(status, dict) else None
    return {"license": value if value in ("creativeCommon", "youtube") else None,
            "license_source": "youtube-api" if status_requested or isinstance(status, dict) else None}


def parse_video(it: dict, *, status_requested: bool = False) -> dict:
    """videos.list 항목 하나 → yt.YT.player()와 같은 모양(수집기가 그대로 씀)."""
    sn = it.get("snippet") or {}
    cd = it.get("contentDetails") or {}
    stt = it.get("statistics") or {}
    num = lambda k: int(stt[k]) if str(stt.get(k, "")).isdigit() else None  # noqa: E731
    return {
        "id": it.get("id"),
        **parse_license(it, status_requested=status_requested),
        "gone": False,
        "title": sn.get("title") or "",
        "channel_id": sn.get("channelId"),
        "author": sn.get("channelTitle") or "",
        "views": num("viewCount"),
        "likes": num("likeCount"),
        "comments": num("commentCount"),
        "length": iso_duration(cd.get("duration")),
        "published": sn.get("publishedAt"),
        "category": CATS.get(str(sn.get("categoryId") or "")),
        "keywords": sn.get("tags") or [],
        "desc": (sn.get("description") or "")[:1500],
        "shorts_eligible": None,
        "live": sn.get("liveBroadcastContent") in ("live", "upcoming"),
        "status": "OK",
    }


class _IPv4HTTPS(http.client.HTTPSConnection):
    """IPv4로만 나가는 연결. API 키의 IP 제한은 보통 IPv4 주소로 거는데, VPS는 IPv6가 먼저 잡혀
    「API_KEY_IP_ADDRESS_BLOCKED」로 막힌다(2026-11-10 실측)."""

    def connect(self):
        addr = socket.getaddrinfo(self.host, self.port, socket.AF_INET, socket.SOCK_STREAM)[0][4]
        sock = socket.create_connection(addr, self.timeout)
        self.sock = self._context.wrap_socket(sock, server_hostname=self.host)


def _error_of(status: int, body: bytes, path: str) -> APIError:
    try:
        err = json.loads(body or b"{}").get("error") or {}
    except ValueError:
        err = {}
    reason = ((err.get("errors") or [{}])[0].get("reason")) or ""
    detail = next((d.get("reason") for d in err.get("details") or [] if d.get("reason")), "")
    msg = f"{path} HTTP {status} {reason} {detail} {(err.get('message') or '')[:160]}".strip()
    if status in (403, 429) and reason in QUOTA_REASONS:
        return QuotaExceeded(msg)
    return APIError(msg)


class YTAPI:
    def __init__(self, key: str, timeout: float = 20, budget=None):
        if not key:
            raise ValueError("API 키 없음")
        self.key = key
        self.timeout = timeout
        self.budget = budget
        self.calls = 0  # 할당량 단위(videos.list 1회 = 1단위)

    def _get(self, path: str, params: dict) -> dict:
        # Lazy import avoids official.py -> ytapi.py import cycle. All collectors
        # reserve in the SAME seeded ledger before transport, including failures.
        from official import Budget, QuotaStop
        if self.budget is None:
            ledger = os.environ.get("RADAR_OFFICIAL_QUOTA_DB", "data/official-quota.db")
            self.budget = Budget(ledger, ceiling=int(os.environ.get("RADAR_API_DAILY", "8000")))
        try:
            self.budget.reserve(path)
        except QuotaStop as exc:
            raise QuotaExceeded(str(exc)) from None
        target = f"{API_PATH}/{path}?" + urllib.parse.urlencode({**params, "key": self.key})
        self.calls += 1
        conn = _IPv4HTTPS(API_HOST, 443, timeout=self.timeout, context=ssl.create_default_context())
        try:
            conn.request("GET", target, headers={"Accept": "application/json", "User-Agent": "shortradar/1"})
            r = conn.getresponse()
            body = r.read()
        except (http.client.HTTPException, OSError) as e:
            raise APIError(f"{path} 연결 실패: {type(e).__name__}") from None  # 주소(키 포함)가 메시지에 섞이지 않게
        finally:
            conn.close()
        if r.status != 200:
            error = _error_of(r.status, body, path)
            if isinstance(error, QuotaExceeded):
                self.budget.block()
            raise error
        return json.loads(body)

    def videos(self, ids: list[str]) -> dict[str, dict]:
        """영상 id 목록 → {id: 상세}. 응답에 없는 id(삭제·비공개)는 {'gone': True}."""
        out: dict[str, dict] = {}
        ids = list(dict.fromkeys(ids))
        for i in range(0, len(ids), BATCH):
            part = ids[i:i + BATCH]
            d = self._get("videos", {"part": "snippet,contentDetails,statistics,status", "id": ",".join(part), "maxResults": BATCH})
            for it in d.get("items") or []:
                out[it["id"]] = parse_video(it, status_requested=True)
            for vid in part:
                out.setdefault(vid, {"id": vid, "gone": True, "status": "MISSING", "license": None, "license_source": "youtube-api"})
        return out

    def licenses(self, ids: list[str]) -> dict[str, dict]:
        """Status-only official lookup, sharing the same pre-request quota ledger."""
        out = {}
        ids = list(dict.fromkeys(ids))
        for i in range(0, len(ids), BATCH):
            part = ids[i:i + BATCH]
            data = self._get("videos", {"part": "status", "id": ",".join(part), "maxResults": BATCH})
            for item in data.get("items") or []:
                if item.get("id") in part:
                    out[item["id"]] = {"id": item["id"], "gone": False,
                                       **parse_license(item, status_requested=True)}
            for vid in part:
                out.setdefault(vid, {"id": vid, "gone": True, "license": None, "license_source": "youtube-api"})
        return out
