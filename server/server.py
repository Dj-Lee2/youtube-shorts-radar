#!/usr/bin/env python3
"""떡상레이더 서버: serve.db 읽기 전용 JSON API + 정적 파일 + 참고함 서버 저장(notes.db, 토큰).

  RADAR_DB=./data/serve.db RADAR_PORT=8791 python3 server/server.py
  참고함 서버 저장: RADAR_WRITE_TOKEN(16자 이상, 별도 비공개 환경 설정), RADAR_NOTES_DB(기본 serve.db 옆 notes.db)
"""
from __future__ import annotations

import json
import mimetypes
import os
import re
import sqlite3
import sys
import threading
import time
import traceback
import unicodedata
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import notes as notes_mod
import focus as focus_mod
import similar as similar_mod
import material_map as material_map_mod
import license_info
import overseas as overseas_mod
import social as social_mod
import social_media
import policy as policy_mod

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DB = Path(os.environ.get("RADAR_DB", ROOT.parent / "data" / "serve.db"))
PRIVATE = os.environ.get("RADAR_MODE", "official") == "private"
POLICY = policy_mod.PolicyStore(os.environ.get("RADAR_OFFICIAL_SERVE_DB") or DB.parent / "official-serve.db")
PORT = int(os.environ.get("RADAR_PORT", "8791"))
HOST = os.environ.get("RADAR_HOST", "127.0.0.1")
NOTES = notes_mod.Notes(os.environ.get("RADAR_NOTES_DB") or DB.parent / "notes.db", os.environ.get("RADAR_WRITE_TOKEN", ""))
OVERSEAS = overseas_mod.Overseas(os.environ.get("RADAR_OVERSEAS_DB") or DB.parent / "overseas.db")
SOCIAL = social_mod.Social(os.environ.get("RADAR_SOCIAL_DB") or DB.parent / "social.db")
SOCIAL_THUMBS = SOCIAL.path.parent / "social-thumbs"
# 키워드 추적(사용자가 고른 키워드, 수집기가 읽는다). serve.db 옆에 두어 매시 발행과 따로 남는다
FOCUS = focus_mod.Focus(os.environ.get("RADAR_FOCUS_DB") or DB.parent / "focus.db")

DAY = 86400
VID_RE = re.compile(r"^[\w-]{11}$")
CH_RE = re.compile(r"^UC[\w-]{22}$")

SUBS_BANDS = {
    "0": (0, 1_000), "1": (1_000, 10_000), "2": (10_000, 100_000),
    "3": (100_000, 1_000_000), "4": (1_000_000, 10**12),
}
SORTS = {
    "mult": "v.mult DESC", "views": "v.views DESC", "g24": "v.g24 DESC", "vph": "v.vph DESC",
    "recent": "v.pub DESC", "found": "v.first_seen DESC", "g7": "v.g7 DESC", "rel": "v.rel DESC",
}
V_COLS = "v.id, v.ch, v.title, v.pub, v.dur, v.cat, v.views, v.subs, v.mult, v.g24, v.g7, v.vph, v.tags, v.first_seen, v.upd, v.extra, v.topic"
TOPIC_RE = re.compile(r"^[a-z]{2,12}$")
MIN_VIEWS = 10_000  # 브리핑 떡상 TOP·작은 채널 대박·숫자 카드의 조회수 하한(화면의 떡상·작은 채널 기본값과 같게)
QM_MAX = 20_000  # 검색 결과가 이보다 많으면 검색용 표 대신 예전 방식(아주 흔한 글자 검색)
XCH_MAX = 100  # 숨긴 채널(xch=) 최대 개수. 화면(이 브라우저 저장)도 같은 수까지만 담는다


_HAS_REL = {}


def has_rel(c):
    """serve.db에 평소 대비(v.rel) 컬럼이 있는지. 옛 DB에서도 죽지 않도록 확인해 둔다(DB 파일이 바뀌면 다시 확인)."""
    try:
        key = DB.stat().st_mtime_ns
    except OSError:
        key = 0
    if key not in _HAS_REL:
        _HAS_REL.clear()
        _HAS_REL[key] = any(r[1] == "rel" for r in c.execute("PRAGMA table_info(v)"))
    return _HAS_REL[key]


_HAS_VS = {}


def has_vs(c):
    """serve.db에 검색용 표(vs)가 있는지. 옛 DB면 예전처럼 v의 제목·해시태그·채널을 직접 훑는다."""
    gen = db_gen()
    if gen not in _HAS_VS:
        _HAS_VS.clear()
        _HAS_VS[gen] = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vs'").fetchone() is not None
    return _HAS_VS[gen]


def vcols(c):
    return V_COLS + license_info.columns(c) + (", v.rel" if has_rel(c) else ", NULL AS rel")


def order_of(c, key, default="mult"):
    if key == "rel" and not has_rel(c):
        key = "mult"
    return SORTS.get(key, SORTS[default])


def channel_rank(c, ch, views):
    """그 채널 수집 쇼츠 사이에서 이 조회수의 순위(1부터)와 쇼츠 수. 조회수를 모르면 (None, 쇼츠 수)."""
    n, above = c.execute("SELECT COUNT(*), SUM(views > ?) FROM v WHERE ch=?", (views if views is not None else -1, ch)).fetchone()
    if views is None:
        return None, n
    return (above or 0) + 1, n


def extras_queue_info(c, vid):
    """대본이 아직 없는 쇼츠의 수집 대기 상태(serve.db xq, why='sub'면 댓글은 있고 대본만 재시도). 옛 serve.db(xq 없음)면 None."""
    try:
        r = c.execute("SELECT pos, why, retry FROM xq WHERE vid=?", (vid,)).fetchone()
    except sqlite3.OperationalError:
        return None
    if not r:
        return None
    meta = {k: json.loads(x) for k, x in c.execute("SELECT k, v FROM meta WHERE k IN ('x_per_run','x_every_h','x_queue')")}
    return {"pos": r["pos"], "why": r["why"], "retry": r["retry"], "per_run": meta.get("x_per_run", 30),
            "every_h": meta.get("x_every_h", 2), "queue": meta.get("x_queue")}


_WB = {}
_LATIN_RE = re.compile(r"[A-Za-z0-9]*[A-Za-z][A-Za-z0-9]*")


def _wb(txt, word):
    """영문 검색어는 낱말 경계에서만 걸리게(「mma」가 「teammate」에, 「ai」가 「daily」에 걸리지 않게). 숫자·한글이 붙은 것은 통과(mma2026)."""
    rx = _WB.get(word)
    if rx is None:
        if len(_WB) > 500:
            _WB.clear()
        rx = _WB[word] = re.compile(r"(?<![a-z])" + re.escape(word.lower()) + r"(?![a-z])")
    return 1 if txt and rx.search(txt.lower()) else 0


def like_cond(col, word):
    """(조건, 인자) 한 낱말이 그 칸에 들었는지. 영문 낱말은 LIKE로 좁힌 뒤 낱말 경계를 확인한다."""
    if _LATIN_RE.fullmatch(word):
        return f"({col} LIKE ? AND wb({col}, ?))", [f"%{word}%", word]
    return f"{col} LIKE ?", [f"%{word}%"]


def match_into(c, tmp, words, limit):
    """검색어(낱말 모두)에 걸리는 쇼츠 id를 임시 표 temp.<tmp>에 담는다 → 담은 수(limit+1개에서 멈춤).
    검색용 표 vs(제목·해시태그·채널 이름·핸들)를 쓰고, 옛 serve.db면 제목·해시태그만 본다."""
    c.execute(f"CREATE TEMP TABLE IF NOT EXISTS {tmp}(vid TEXT PRIMARY KEY) WITHOUT ROWID")
    c.execute(f"DELETE FROM temp.{tmp}")
    conds, args = [], []
    if has_vs(c):
        for w in words:
            cond, a = like_cond("txt", w)
            conds.append(cond)
            args += a
        sql = f"SELECT vid FROM vs WHERE {' AND '.join(conds)}"
    else:
        for w in words:
            (c1, a1), (c2, a2) = like_cond("title", w), like_cond("tags", w)
            conds.append(f"({c1} OR {c2})")
            args += a1 + a2
        sql = f"SELECT id FROM v WHERE {' AND '.join(conds)}"
    return c.execute(f"INSERT OR IGNORE INTO temp.{tmp} {sql} LIMIT ?", args + [limit + 1]).rowcount


def conn():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=10)
    c.row_factory = sqlite3.Row
    c.create_function("wb", 2, _wb, deterministic=True)
    return c


# ------------------------------------------------------------ 집계 응답 캐시
# serve.db는 매시 통째로 바뀐다(export → os.replace). 같은 파일이면 집계 결과도 같으므로 파일 mtime을 열쇠로 응답을 들고 있고,
# 새 파일이 오면 비운 뒤 기본 화면(브리핑·해시태그·키워드·채널·수집 현황)을 미리 계산해 둔다. 첫 방문자가 수십 초 기다리지 않게.
CACHED_ROUTES = {"briefing", "tags", "keywords", "channels", "status", "discover", "material-map", "material-evidence",
                 "focus/picks", "timing"}
CACHE_MAX = 300
WARM = [("briefing", {}), ("tags", {"period": ["7"], "mult": ["3"]}), ("keywords", {"period": ["7"], "mult": ["3"]}),
        ("channels", {"period": ["30"], "mult": ["3"], "sort": ["hits"]}), ("status", {}),
        ("discover", {"kind": ["word"], "period": ["7"]}), ("focus/picks", {}), ("focus", {})]
_CACHE: dict = {}
_CACHE_LOCK = threading.Lock()
_CACHE_GEN = [None]


def db_gen():
    """serve.db 판 번호: 파일이 바뀌면(os.replace → 새 inode) 달라진다. mtime만 보면 같은 시각에 만든 다른 파일을 놓친다."""
    try:
        st = DB.stat()
    except OSError:
        return None
    return str(DB), st.st_ino, st.st_size, st.st_mtime_ns


def cache_key(route, qs):
    return route, tuple(sorted((k, tuple(v)) for k, v in qs.items()))


def cache_get(key, gen):
    with _CACHE_LOCK:
        if _CACHE_GEN[0] != gen:
            return None
        return _CACHE.get(key)


def cache_put(key, gen, obj):
    with _CACHE_LOCK:
        if _CACHE_GEN[0] != gen:
            _CACHE.clear()
            _CACHE_GEN[0] = gen
        if len(_CACHE) >= CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = obj


def warm_loop(interval=30):
    last = None
    while True:
        gen = db_gen()
        if gen is not None and gen != last:
            t0 = time.time()
            for route, qs in WARM:
                try:
                    w = _Warm()
                    w.api(route, qs, gen=gen)
                except Exception:  # noqa: BLE001
                    traceback.print_exc(limit=3, file=sys.stderr)
            print(f"[radar] warm {len(WARM)} views in {time.time() - t0:.1f}s", flush=True)
            last = gen
        time.sleep(interval)


def saved_snaps(vids):
    """참고함에 남길 제목·채널·대본 첫 줄(서빙 DB) → {vid: {...}}. 서빙 DB가 없거나 쇼츠가 빠졌으면 그 vid는 없음."""
    vids = [x for x in vids if VID_RE.match(x)]
    if not vids or not DB.exists():
        return {}
    out = {}
    try:
        c = conn()
        try:
            for i in range(0, len(vids), 400):
                part = vids[i:i + 400]
                for r in c.execute(
                    f"""SELECT v.id, v.title, v.ch, ch.title AS ch_title, e.transcript FROM v
                        LEFT JOIN ch ON ch.id = v.ch LEFT JOIN extra e ON e.vid = v.id
                        WHERE v.id IN ({','.join('?' * len(part))})""", part):
                    out[r["id"]] = {"title": r["title"] or "", "ch": r["ch"] or "", "ch_title": r["ch_title"] or "",
                                    "line": notes_mod.hook_line(r["transcript"])}
        finally:
            c.close()
    except sqlite3.Error:
        return {}
    return out


def row(r):
    return {k: r[k] for k in r.keys()}


def num(qs, key, default=None, lo=None, hi=None, cast=float):
    try:
        v = cast(qs.get(key, [default])[0])
    except (TypeError, ValueError):
        return default
    if v is None:
        return default
    if lo is not None:
        v = max(lo, v)
    if hi is not None:
        v = min(hi, v)
    return v


def s(qs, key, default=""):
    return (qs.get(key, [default])[0] or default).strip()


def xch_of(qs):
    """숨긴 채널(xch=UC…,UC…): 화면이 이 브라우저에 둔 목록을 붙여 보내면 쇼츠 목록·브리핑 줄·대본 모음·채널 순위에서 뺀다"""
    return [x for x in s(qs, "xch").split(",") if CH_RE.match(x)][:XCH_MAX]


def not_in(col, ids):
    """(조건, 인자): ids가 비면 늘 참"""
    return (f"{col} NOT IN ({','.join('?' * len(ids))})", list(ids)) if ids else ("1=1", [])


def video_filters(qs, now, c=None):
    """c를 주면 검색어(q)를 검색용 표 vs에서 한 번만 찾아 임시 표(temp.qm)에 담고, 목록·개수 질의가 그 표를 같이 쓴다."""
    where, args = ["1=1"], []
    lic_cond, lic_args = license_info.condition(c, s(qs, "license"), now)
    where.append(lic_cond)
    args += lic_args
    xch = xch_of(qs)
    if xch:
        cond, a = not_in("v.ch", xch)
        where.append(cond)
        args += a
    days = num(qs, "period", 0, 0, 3650)
    if days:
        where.append("v.pub >= ?")
        args.append(now - int(days * DAY))
    band = s(qs, "subs")
    if band in SUBS_BANDS:
        lo, hi = SUBS_BANDS[band]
        where.append("v.subs >= ? AND v.subs < ?")
        args += [lo, hi]
    mult = num(qs, "mult", 0, 0)
    if mult:
        where.append("v.mult >= ?")
        args.append(mult)
    views = num(qs, "views", 0, 0, cast=int)
    if views:
        where.append("v.views >= ?")
        args.append(views)
    topic = s(qs, "topic")
    if topic and TOPIC_RE.match(topic):
        where.append("v.topic = ?")
        args.append(topic)
    ids = [x for x in s(qs, "ids").split(",") if VID_RE.match(x)][:200]
    if s(qs, "ids"):
        where.append(f"v.id IN ({','.join('?' * len(ids)) or 'NULL'})")
        args += ids
    chs = [x for x in s(qs, "chs").split(",") if CH_RE.match(x)][:100]
    if s(qs, "chs"):
        where.append(f"v.ch IN ({','.join('?' * len(chs)) or 'NULL'})")
        args += chs
    cat = s(qs, "cat")
    if cat:
        where.append("v.cat = ?")
        args.append(cat)
    ch = s(qs, "ch")
    if ch and CH_RE.match(ch):
        where.append("v.ch = ?")
        args.append(ch)
    tag = s(qs, "tag").lstrip("#").lower()
    if tag:
        where.append("v.id IN (SELECT vid FROM vtag WHERE tag = ?)")
        args.append(tag)
    q = unicodedata.normalize("NFC", s(qs, "q"))  # 서빙 DB 제목은 NFC로 맞춰 둠
    if q:
        words = q.split()[:5]
        narrow = False
        if c is not None and has_vs(c):
            # 걸리는 쇼츠가 적으면(대부분의 검색) 임시 표가 빠르고, 아주 흔한 글자(「@」「ㅋ」)는 정렬 순서대로 훑다 60개를 채우는
            # 예전 방식이 빠르다 → QM_MAX개까지만 담아 보고 넘치면 예전 방식으로
            narrow = match_into(c, "qm", words, QM_MAX) <= QM_MAX
        if narrow:
            where.append("v.id IN (SELECT vid FROM temp.qm)")
        else:
            for word in words:
                (c1, a1), (c2, a2), (c3, a3), (c4, a4) = (like_cond(col, word) for col in ("v.title", "v.tags", "title", "handle"))
                where.append(f"({c1} OR {c2} OR v.ch IN (SELECT id FROM ch WHERE {c3} OR {c4}))")
                args += a1 + a2 + a3 + a4
    dur = s(qs, "dur")
    if dur == "s":
        where.append("v.dur <= 30")
    elif dur == "m":
        where.append("v.dur > 30 AND v.dur <= 60")
    elif dur == "l":
        where.append("v.dur > 60")
    tab = s(qs, "tab", "hot")
    if tab == "hot":
        where.append("v.mult >= ?")
        args.append(num(qs, "hot_min", 3, 1))
    elif tab == "rising":
        where.append("v.g24 >= 3000 AND v.g24 >= v.views * 0.1")
    elif tab == "fresh":
        where.append("v.pub >= ?")
        args.append(now - 3 * DAY)
    elif tab == "small":
        where.append("v.subs < 10000 AND v.mult >= 10")
    elif tab == "cooled":
        where.append("v.g24 IS NOT NULL AND v.g24 < v.views * 0.01 AND v.mult >= 3")
    return " AND ".join(where), args


class H(BaseHTTPRequestHandler):
    server_version = "radar/1"

    def log_message(self, fmt, *a):
        pass

    def send_json(self, obj, status=200, cache=30):
        body = json.dumps(license_info.fresh_response(obj), ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", f"private, max-age={cache}" if cache else "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        try:
            if u.path.rstrip("/") == "/api/policy":
                return self.send_json({"version": policy_mod.VERSION, "mode": "private" if PRIVATE else "official", "disabled_features": [] if PRIVATE else policy_mod.DISABLED}, cache=0)
            if u.path.startswith("/api/") and not self.consent():
                return
            if u.path.rstrip("/") == "/api/saved":
                return self.saved("GET", "")
            if u.path.startswith("/api/"):
                route = u.path[5:]
                if PRIVATE:
                    if not DB.exists():
                        return self.send_json({"error": "데이터 준비 중"}, 503)
                    return self.api(route, qs)
                if route in ("social", "social/status") or route.startswith("social/video/"):
                    return self._api(route, qs, int(time.time()))
                result, status = POLICY.query(route, qs, NOTES.enabled)
                return self.send_json(result, status, cache=0)
            return self.static(u.path)
        except BrokenPipeError:
            return
        except Exception:  # noqa: BLE001
            # 원문(예: database is locked)은 서버 로그(journal)에만, 화면에는 일반 문구
            print(f"[radar] 500 GET {self.path[:200]}", file=sys.stderr)
            traceback.print_exc(limit=4, file=sys.stderr)
            return self.send_json({"error": "서버 오류가 났습니다. 잠시 뒤 다시 시도해 주세요.", "code": "server"}, 500, cache=0)

    def do_POST(self):
        self.write_route("POST")

    def do_DELETE(self):
        self.write_route("DELETE")

    def write_route(self, method):
        path = urlparse(self.path).path.rstrip("/")
        try:
            if not self.consent():
                return
            if path == "/api/saved" or path.startswith("/api/saved/"):
                return self.saved(method, path[len("/api/saved"):].lstrip("/"))
            if PRIVATE and (path == "/api/focus" or path.startswith("/api/focus/")):
                return self.focus_write(method, unquote(path[len("/api/focus"):].lstrip("/")))
            return self.send_json({"error": "없는 경로"}, 404, cache=0)
        except BrokenPipeError:
            return
        except Exception:  # noqa: BLE001
            return self.send_json({"error": "저장하지 못했습니다. 잠시 뒤 다시 시도해 주세요.", "code": "server"}, 500, cache=0)

    def consent(self):
        if PRIVATE:
            return True  # Private deployment uses the all-route HTTPS authentication gate.
        if self.headers.get("X-Radar-Consent") == policy_mod.VERSION:
            return True
        self.send_json({"error": "이용약관·개인정보 안내 확인과 동의가 필요합니다.", "code": "consent_required"}, 403, cache=0)
        return False

    # ------------------------------------------------------------ 참고함(notes.db)
    def client_ip(self):
        # Caddy가 붙인 X-Forwarded-For의 마지막 값 = Caddy가 본 접속 주소(서버는 127.0.0.1에만 열림)
        return (self.headers.get("X-Forwarded-For") or "").split(",")[-1].strip() or self.client_address[0]

    def read_body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > notes_mod.BODY_MAX:
            return None, 413
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except (ValueError, UnicodeDecodeError):
            return None, 400
        return (body, 200) if isinstance(body, dict) else (None, 400)

    def saved(self, method, sub):
        """GET /api/saved · POST /api/saved {vid, note?, t?} · POST /api/saved/import {items} · DELETE /api/saved/<vid>.
        모두 X-Radar-Notes-Token 필요(기존 Authorization: Bearer도 호환). 토큰은 응답·로그에 남기지 않는다."""
        auth = NOTES.check(self.headers.get("X-Radar-Notes-Token") or self.headers.get("Authorization"), self.client_ip())
        if auth == "off":
            return self.send_json({"error": "서버 저장이 꺼져 있습니다", "code": "off"}, 503, cache=0)
        if auth == "limit":
            return self.send_json({"error": "토큰을 여러 번 틀려 잠시 막았습니다. 10분 뒤 다시 시도해 주세요.", "code": "limit"}, 429, cache=0)
        if auth != "ok":
            return self.send_json({"error": "토큰이 맞지 않습니다", "code": "token"}, 401, cache=0)

        if method == "GET" and not sub:
            items = NOTES.list()
            if PRIVATE:
                snaps = saved_snaps([item["vid"] for item in items])
                items = [{**item, **snaps.get(item["vid"], {})} for item in items]
            return self.send_json({"items": items, "n": len(items), "max": notes_mod.ITEMS_MAX}, cache=0)

        if method == "DELETE" and sub == "all":
            body, status = self.read_body()
            if body is None or body.get("confirm") != "delete_all_shared_notes":
                return self.send_json({"error": "공유 참고함 전체 삭제 확인이 필요합니다."}, 400, cache=0)
            gone, n = NOTES.delete_all()
            return self.send_json({"ok": True, "deleted": gone, "n": n}, cache=0)

        if method == "DELETE" and VID_RE.match(sub):
            gone, n = NOTES.delete(sub)
            return self.send_json({"ok": True, "deleted": gone, "n": n}, cache=0)

        if method == "POST" and sub in ("", "import"):
            body, status = self.read_body()
            if body is None:
                return self.send_json({"error": "요청이 너무 크거나 형식이 맞지 않습니다", "code": "body"}, status, cache=0)
            if sub == "import":
                items = body.get("items")
                if not isinstance(items, list):
                    return self.send_json({"error": "items 목록이 필요합니다", "code": "body"}, 400, cache=0)
                if any(isinstance(x, dict) and len(str(x.get("note") or "")) > notes_mod.NOTE_MAX for x in items):
                    return self.send_json({"error": "2000자를 넘는 메모가 있어 가져오지 않았습니다. 원본은 그대로 유지됩니다.", "code": "note_too_long"}, 400, cache=0)
                added, n, skipped = NOTES.import_items(items)
                return self.send_json({"ok": True, "added": added, "n": n, "skipped": skipped}, cache=0)
            vid = str(body.get("vid") or "")
            if not VID_RE.match(vid):
                return self.send_json({"error": "잘못된 영상 ID", "code": "vid"}, 400, cache=0)
            note = body.get("note")
            if isinstance(note, str) and len(note) > notes_mod.NOTE_MAX:
                return self.send_json({"error": "메모는 2000자 이하로 입력해 주세요.", "code": "note_too_long"}, 400, cache=0)
            if note is not None and not isinstance(note, str):
                return self.send_json({"error": "메모는 글자여야 합니다", "code": "body"}, 400, cache=0)
            item, n = NOTES.put(vid, note=note, t=body.get("t"), snap=None)
            if item is None:
                return self.send_json({"error": f"참고함은 {notes_mod.ITEMS_MAX:,}개까지 담을 수 있습니다", "code": "full"}, 409, cache=0)
            if PRIVATE:
                item = {**item, **saved_snaps([vid]).get(vid, {})}
            return self.send_json({"ok": True, "item": item, "n": n}, cache=0)

        return self.send_json({"error": "없는 경로"}, 404, cache=0)

    # ------------------------------------------------------------ 키워드 추적(focus.db)
    def same_origin(self):
        """쓰기 요청이 이 사이트 화면에서 온 것인지. 사이트 전체가 HTTPS Basic 인증 뒤라, 다른 사이트가 로그인된 브라우저를
        빌려 보내는 요청(CSRF)만 막으면 된다: 화면이 붙이는 머리글(X-Radar-Focus) + 브라우저가 붙이는 출처 표시."""
        if self.headers.get("X-Radar-Focus") != "1":
            return False
        site = self.headers.get("Sec-Fetch-Site")
        if site and site not in ("same-origin", "none"):
            return False
        origin, host = self.headers.get("Origin"), self.headers.get("X-Forwarded-Host") or self.headers.get("Host")
        return not origin or not host or urlparse(origin).netloc == host

    def focus_write(self, method, sub):
        """POST /api/focus {term} · DELETE /api/focus/<term>. 비공개 모드 전용(사이트 인증 뒤)."""
        if not self.same_origin():
            return self.send_json({"error": "이 화면에서 보낸 요청만 받습니다.", "code": "origin"}, 403, cache=0)
        if method == "POST" and not sub:
            n = -1
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                pass
            if n < 0 or n > focus_mod.BODY_MAX:
                return self.send_json({"error": "요청이 너무 큽니다", "code": "body"}, 413, cache=0)
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except (ValueError, UnicodeDecodeError):
                body = None
            term = focus_mod.clean_term(body.get("term")) if isinstance(body, dict) else None
            if not term:
                return self.send_json({"error": f"키워드는 한글·영문·숫자 2~{focus_mod.TERM_MAX}자로 적어 주세요.", "code": "term"}, 400, cache=0)
            state, n = FOCUS.add(term)
            if state == "full":
                return self.send_json({"error": f"키워드는 {focus_mod.ITEMS_MAX}개까지 추적할 수 있습니다. 덜 보는 키워드를 빼고 다시 넣어 주세요.", "code": "full"}, 409, cache=0)
            return self.send_json({"ok": True, "term": term, "added": state == "added", "n": n, "max": focus_mod.ITEMS_MAX}, cache=0)
        if method == "DELETE" and sub:
            term = focus_mod.clean_term(sub)
            if not term:
                return self.send_json({"error": "잘못된 키워드", "code": "term"}, 400, cache=0)
            gone, n = FOCUS.remove(term)
            return self.send_json({"ok": True, "term": term, "deleted": gone, "n": n}, cache=0)
        return self.send_json({"error": "없는 경로"}, 404, cache=0)

    # ------------------------------------------------------------ static
    def static(self, path):
        if path.startswith("/social-thumbs/"):
            name = path[len("/social-thumbs/"):]
            if not re.fullmatch(r"[a-f0-9]{64}\.jpg", name) or not (SOCIAL_THUMBS / name).is_file():
                self.send_response(404)
                self.end_headers()
                return
            data = (SOCIAL_THUMBS / name).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "public, max-age=3600")
            self.end_headers()
            self.wfile.write(data)
            return
        if "." not in path.rsplit("/", 1)[-1]:
            path = "/index.html"
        if PRIVATE and path == "/index.html":
            path = "/private-index.html"
        p = (STATIC / path.lstrip("/")).resolve()
        if not p.is_relative_to(STATIC.resolve()) or not p.is_file():
            self.send_response(404)
            self.end_headers()
            return
        data = p.read_bytes()
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    # ------------------------------------------------------------ api
    def api(self, route, qs, gen=None):
        now = int(time.time())
        if route in CACHED_ROUTES:
            gen = gen if gen is not None else db_gen()
            key = cache_key(route, qs)
            if route in ("material-map", "material-evidence"):
                key = (key, now // 300)  # bounded rolling windows age even without publication
            hit = cache_get(key, gen)
            if hit is not None:
                obj, cache_s = hit
                if isinstance(obj, dict) and "now" in obj and route not in ("discover", "material-map", "material-evidence"):
                    obj = {**obj, "now": now}  # 「몇 분 전」 계산은 지금 시각 기준
                return self.send_json(obj, cache=cache_s)
            send = self.send_json

            def store(obj, status=200, cache=30):
                if status == 200:
                    if route in ("material-map", "material-evidence") and isinstance(obj, dict):
                        # Opaque source-file identity, no filesystem path or credentials.
                        obj = {**obj, "revision": ":".join(str(x) for x in gen[1:]) if gen else ""}
                    cache_put(key, gen, (obj, cache))
                return send(obj, status, cache)
            self.send_json = store
            try:
                return self._api(route, qs, now)
            finally:
                del self.send_json
        return self._api(route, qs, now)

    def _api(self, route, qs, now):
        if route == "social":
            result = SOCIAL.browse(qs)
            result["items"] = [social_media.with_thumbnail(x, SOCIAL_THUMBS) for x in result.get("items", [])]
            return self.send_json(result, cache=60)
        if route == "social/status":
            return self.send_json(SOCIAL.status(), cache=60)
        if route.startswith("social/video/"):
            vid = route[len("social/video/"):]
            if not social_mod.ID_RE.fullmatch(vid):
                return self.send_json({"error": "잘못된 영상 ID"}, 400, cache=0)
            item = social_media.with_thumbnail(SOCIAL.detail(vid), SOCIAL_THUMBS)
            return self.send_json(item if item else {"error": "아직 수집되지 않은 영상입니다"}, 200 if item else 404)
        if route == "overseas":
            return self.send_json(OVERSEAS.browse(qs), cache=60)
        if route == "overseas/status":
            return self.send_json(OVERSEAS.status(), cache=60)
        if route.startswith("overseas/video/"):
            vid = route[len("overseas/video/"):]
            if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid):
                return self.send_json({"error": "잘못된 영상 ID"}, 400, cache=0)
            item = OVERSEAS.detail(vid)
            return self.send_json(item if item else {"error": "수집되지 않은 해외 영상입니다"}, 200 if item else 404)
        with conn() as c:
            vc = vcols(c)
            if route == "focus":
                gen = db_gen()
                items = FOCUS.list()
                if not s(qs, "brief"):  # brief=1: 목록만(메뉴 숫자·단추 상태용), 집계는 키워드 추적 화면에서
                    for it in items:
                        it.update(focus_mod.stats(c, now, it["term"], gen, vc, match_into))
                return self.send_json({"items": items, "n": len(items), "max": focus_mod.ITEMS_MAX, "now": now}, cache=0)
            if route == "focus/picks":
                return self.send_json(focus_mod.picks(c, now), cache=60)
            if route == "timing":
                return self.send_json(timing(c, now, qs), cache=60)
            if route == "similar":
                seed = s(qs, "seed")
                is_social = bool(social_mod.ID_RE.fullmatch(seed))
                if not is_social and not re.fullmatch(r"[A-Za-z0-9_-]{11}", seed):
                    return self.send_json({"error": "수집된 영상의 ID 또는 원본 주소를 입력해 주세요"}, 400, cache=0)
                source = None
                if is_social or not c.execute("SELECT 1 FROM v WHERE id=?", (seed,)).fetchone():
                    source = social_media.with_thumbnail(SOCIAL.detail(seed), SOCIAL_THUMBS) if is_social else OVERSEAS.detail(seed)
                    if not source:
                        return self.send_json({"error": "아직 수집되지 않은 영상입니다. 목록에서 기준 영상을 골라 주세요."}, 404, cache=0)
                    source = {**source, "foreign": True}
                return self.send_json(similar_mod.search(c, now, qs, source=source), cache=60)
            if route == "meta":
                meta = {r["k"]: json.loads(r["v"]) for r in c.execute("SELECT k, v FROM meta")}
                meta["now"] = now
                meta["notes"] = NOTES.enabled  # 참고함 서버 저장 가능 여부(토큰 값은 내보내지 않음)
                return self.send_json(meta, cache=60)

            if route == "videos":
                where, args = video_filters(qs, now, c)
                sort = s(qs, "sort") or {"hot": "rel", "rising": "g24", "cooled": "mult", "small": "mult", "fresh": "mult"}.get(s(qs, "tab", "hot"), "views")
                order = order_of(c, sort)
                limit = num(qs, "limit", 60, 1, 120, int)
                offset = num(qs, "offset", 0, 0, 100000, int)
                rows = c.execute(
                    f"""SELECT {vc}, ch.title AS ch_title, ch.handle AS ch_handle, ch.avatar AS ch_avatar
                        FROM v LEFT JOIN ch ON ch.id=v.ch WHERE {where}
                        ORDER BY {order} NULLS LAST, v.views DESC LIMIT ? OFFSET ?""",
                    args + [limit, offset],
                ).fetchall()
                total = None
                if offset == 0:
                    total = c.execute(f"SELECT COUNT(*) FROM v WHERE {where}", args).fetchone()[0]
                items = [row(r) for r in rows]
                if s(qs, "ids") and items:  # 참고함(이 브라우저 저장)이 대본 첫 줄을 함께 보이게
                    lines = {k: notes_mod.hook_line(t) for k, t in c.execute(
                        f"SELECT vid, transcript FROM extra WHERE vid IN ({','.join('?' * len(items))})", [x["id"] for x in items])}
                    for x in items:
                        x["line"] = lines.get(x["id"], "")
                return self.send_json({"items": items, "total": total, "offset": offset})

            if route.startswith("video/"):
                vid = route[6:]
                if not VID_RE.match(vid):
                    return self.send_json({"error": "잘못된 영상 ID"}, 400)
                r = c.execute(f"SELECT {vc} FROM v WHERE v.id=?", (vid,)).fetchone()
                if not r:
                    return self.send_json({"error": "없는 영상"}, 404)
                v = row(r)
                chr_ = c.execute("SELECT * FROM ch WHERE id=?", (v["ch"],)).fetchone()
                v["channel"] = row(chr_) if chr_ else None
                v["snaps"] = [[a, b] for a, b in c.execute("SELECT ts, views FROM snap WHERE vid=? ORDER BY ts", (vid,))]
                ex = c.execute("SELECT transcript, comments, likes, ccount, fetched FROM extra WHERE vid=?", (vid,)).fetchone()
                if ex:
                    v["extra"] = {"transcript": ex["transcript"], "comments": json.loads(ex["comments"] or "[]"),
                                  "likes": ex["likes"], "ccount": ex["ccount"], "fetched": ex["fetched"]}
                    v["line"] = notes_mod.hook_line(ex["transcript"])  # 참고함에 함께 남는 대본 첫 줄
                # 대본 없는 쇼츠의 수집 대기, 댓글은 있고 대본만 못 받은 쇼츠(why='sub')의 재시도 안내
                if not (ex and ex["transcript"]):
                    v["xq"] = extras_queue_info(c, vid)
                v["more"] = [row(x) for x in c.execute(
                    f"SELECT {vc} FROM v WHERE v.ch=? AND v.id<>? ORDER BY v.views DESC NULLS LAST LIMIT 9", (v["ch"], vid))]
                v["ch_rank"], v["ch_n"] = channel_rank(c, v["ch"], v["views"])
                return self.send_json(v)

            if route.startswith("channel/"):
                cid = route[8:]
                if not CH_RE.match(cid):
                    return self.send_json({"error": "잘못된 채널 ID"}, 400)
                chr_ = c.execute("SELECT * FROM ch WHERE id=?", (cid,)).fetchone()
                if not chr_:
                    return self.send_json({"error": "없는 채널"}, 404)
                out = row(chr_)
                sort = order_of(c, s(qs, "sort", "mult"))
                out["videos"] = [row(x) for x in c.execute(f"SELECT {vc} FROM v WHERE v.ch=? ORDER BY {sort} NULLS LAST LIMIT 200", (cid,))]
                out["subs_hist"] = [[a, b] for a, b in c.execute("SELECT ts, subs FROM chsnap WHERE ch=? ORDER BY ts", (cid,))]
                return self.send_json(out)

            if route == "channels":
                days = num(qs, "period", 30, 0, 3650)
                minm = num(qs, "mult", 3, 1)
                band = s(qs, "subs")
                where, args = ["v.mult >= ?"], [minm]
                if days:
                    where.append("v.pub >= ?")
                    args.append(now - int(days * DAY))
                if band in SUBS_BANDS:
                    lo, hi = SUBS_BANDS[band]
                    where.append("ch.subs >= ? AND ch.subs < ?")
                    args += [lo, hi]
                cond, a = not_in("ch.id", xch_of(qs))
                where.append(cond)
                args += a
                sort = {"hits": "hits DESC, best DESC", "best": "best DESC", "views": "sum_views DESC", "subs": "ch.subs DESC"}.get(s(qs, "sort", "hits"), "hits DESC")
                rows = c.execute(
                    f"""SELECT ch.id, ch.title, ch.handle, ch.avatar, ch.subs, ch.n AS total, ch.subs_g7,
                               COUNT(*) AS hits, MAX(v.mult) AS best, SUM(v.views) AS sum_views,
                               (SELECT id FROM v v2 WHERE v2.ch = ch.id ORDER BY v2.mult DESC NULLS LAST LIMIT 1) AS top_vid
                        FROM v JOIN ch ON ch.id = v.ch WHERE {' AND '.join(where)}
                        GROUP BY ch.id ORDER BY {sort} LIMIT 150""",
                    args,
                ).fetchall()
                return self.send_json({"items": [row(r) for r in rows]})

            if route == "tags":
                days = num(qs, "period", 7, 0, 3650)
                minm = num(qs, "mult", 3, 0)
                where, args = ["v.mult >= ?"], [minm]
                if days:
                    where.append("v.pub >= ?")
                    args.append(now - int(days * DAY))
                rows = c.execute(
                    f"""SELECT t.tag, COUNT(*) AS n, ROUND(AVG(v.mult), 1) AS avg_mult, SUM(v.views) AS views,
                               MAX(v.mult) AS best, COUNT(DISTINCT v.ch) AS chs
                        FROM v CROSS JOIN vtag t ON t.vid = v.id WHERE {' AND '.join(where)}
                        GROUP BY t.tag HAVING n >= 2 ORDER BY n DESC, views DESC LIMIT 120""",
                    args,
                ).fetchall()
                return self.send_json({"items": [row(r) for r in rows]})

            if route == "keywords":
                return self.send_json({"items": keywords(c, now, num(qs, "period", 7, 0, 3650), num(qs, "mult", 3, 0), 120)})

            if route == "material-map":
                return self.send_json(material_map_mod.graph(c, now, qs), cache=60)

            if route == "material-evidence":
                return self.send_json(material_map_mod.evidence(c, now, qs, vc), cache=60)

            if route == "discover":
                return self.send_json(discover(c, now, qs), cache=60)

            if route == "briefing":
                return self.send_json(briefing(c, now, xch_of(qs)), cache=60)

            if route == "scripts":
                sort = order_of(c, s(qs, "sort", "mult"))
                topic = s(qs, "topic")
                where, args = ["e.transcript IS NOT NULL", "e.transcript <> ''"], []
                if topic and TOPIC_RE.match(topic):
                    where.append("v.topic = ?")
                    args.append(topic)
                cond, a = not_in("v.ch", xch_of(qs))
                where.append(cond)
                args += a
                rows = c.execute(
                    f"""SELECT {vc}, ch.title AS ch_title, ch.avatar AS ch_avatar,
                               e.transcript AS tx, length(e.transcript) AS tx_len, e.likes, e.ccount
                        FROM extra e JOIN v ON v.id = e.vid LEFT JOIN ch ON ch.id = v.ch
                        WHERE {' AND '.join(where)} ORDER BY {sort} NULLS LAST LIMIT 200""",
                    args,
                ).fetchall()
                n_all = c.execute("SELECT COUNT(*) FROM extra").fetchone()[0]
                return self.send_json({"items": [row(r) for r in rows], "n_all": n_all})

            if route == "chs":
                ids = [x for x in s(qs, "ids").split(",") if CH_RE.match(x)][:100]
                if not ids:
                    return self.send_json({"items": []})
                rows = c.execute(f"SELECT * FROM ch WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall()
                return self.send_json({"items": [row(r) for r in rows]})

            if route == "status":
                meta = {r["k"]: json.loads(r["v"]) for r in c.execute("SELECT k, v FROM meta")}
                by_day = c.execute(
                    "SELECT date(pub, 'unixepoch', '+9 hours') AS d, COUNT(*) AS n, SUM(mult >= 3) AS hits FROM v WHERE pub >= ? GROUP BY d ORDER BY d",
                    (now - 30 * DAY,),
                ).fetchall()
                bands = []
                for k, (lo, hi) in SUBS_BANDS.items():
                    n = c.execute("SELECT COUNT(*) FROM v WHERE subs >= ? AND subs < ?", (lo, hi)).fetchone()[0]
                    bands.append([k, n])
                return self.send_json({"meta": meta, "by_day": [row(r) for r in by_day], "bands": bands, "now": now})

        return self.send_json({"error": "없는 경로"}, 404)


def discover(c, now, qs):
    """최근 게시량과 직전 같은 길이의 게시량 비교. views는 해당 영상들의 현재 누적 조회수이며 조회수 성장률이 아니다.

    시간 범위로 먼저 좁힌 뒤 영상-낱말 쌍을 한 번만 집계한다. 이전 DB의 낱말 표가 없으면 unavailable로 알린다.
    series는 두 rolling 구간 안의 게시물을 한국 날짜별로 센 값이다(첫날·마지막날은 일부 시간만 포함).
    캐시 now는 계산 시각으로 유지하여 표본 경계와 숫자가 어긋나지 않게 한다.
    """
    kind = "tag" if s(qs, "kind") == "tag" else "word"
    days = num(qs, "period", 7, cast=int)
    if days not in (1, 2, 7):
        days = 7
    topic = s(qs, "topic")
    if not TOPIC_RE.fullmatch(topic):
        topic = ""
    current_start, previous_start = now - days * DAY, now - 2 * days * DAY
    out = {"kind": kind, "period": days, "topic": topic, "now": now,
           "current_start": current_start, "previous_start": previous_start,
           "current_videos": 0, "previous_videos": 0, "items": []}
    table, col = ("vtag", "tag") if kind == "tag" else ("vword", "word")
    exists = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    cond, args = not_in("v.ch", xch_of(qs))
    where = "v.pub >= ? AND v.pub <= ? AND " + cond
    args = [previous_start, now] + args
    if topic:
        where += " AND v.topic = ?"
        args.append(topic)

    # TEMP tables are connection-local, never mutate the read-only serving database.
    names = ("discover_cohort", "discover_pairs", "discover_stats", "discover_selected")
    try:
        for name in names:
            c.execute(f"DROP TABLE IF EXISTS temp.{name}")
        c.execute(f"""CREATE TEMP TABLE discover_cohort AS
            SELECT v.id, v.ch, v.pub, v.views, v.mult, v.pub >= ? AS current
            FROM v WHERE {where}""", [current_start] + args)
        counts = c.execute("SELECT COALESCE(SUM(current),0), COALESCE(SUM(NOT current),0) FROM discover_cohort").fetchone()
        out["current_videos"], out["previous_videos"] = counts[0], counts[1]
        if not exists:
            out["unavailable"] = True
            return out
        if not out["current_videos"]:
            return out
        # Unique term/video prevents duplicated source associations multiplying counts or views.
        c.execute("""CREATE TEMP TABLE discover_pairs(
            term TEXT, vid TEXT, ch TEXT, pub INTEGER, views INTEGER, mult REAL, current INTEGER,
            PRIMARY KEY(term, vid)) WITHOUT ROWID""")
        c.execute(f"""INSERT OR IGNORE INTO discover_pairs
            SELECT t.{col}, v.id, v.ch, v.pub, v.views, v.mult, v.current
            FROM discover_cohort v CROSS JOIN {table} t ON t.vid=v.id
            WHERE t.{col} IS NOT NULL AND t.{col} != '' ORDER BY t.{col}, v.id""")
        c.execute("""CREATE TEMP TABLE discover_stats AS
            SELECT term, SUM(current) AS n, SUM(NOT current) AS previous_n,
                   COALESCE(SUM(CASE WHEN current THEN views END),0) AS views,
                   COUNT(DISTINCT CASE WHEN current THEN ch END) AS chs,
                   SUM(CASE WHEN current AND mult >= 3 THEN 1 ELSE 0 END) AS hits,
                   MAX(CASE WHEN current THEN mult END) AS best
            FROM discover_pairs GROUP BY term HAVING n >= 2 AND chs >= 2""")
        # Mix reach, measured growth, and newly observed terms; then fill remaining slots by volume.
        # This prevents an all-time-popular vocabulary from hiding the emerging cohort.
        pools = [
            "ORDER BY views DESC, n DESC, term LIMIT 20",
            "WHERE previous_n > 0 ORDER BY (n-previous_n)*1.0/previous_n DESC, n DESC, term LIMIT 20",
            "WHERE previous_n = 0 ORDER BY n DESC, views DESC, term LIMIT 20",
            "ORDER BY n DESC, views DESC, term LIMIT 60",
        ]
        selected = {}
        for pool in pools:
            for r in c.execute("SELECT * FROM discover_stats " + pool):
                if len(selected) >= 60:
                    break
                selected.setdefault(r["term"], row(r))
        if not selected:
            return out
        c.execute("CREATE TEMP TABLE discover_selected(term TEXT PRIMARY KEY) WITHOUT ROWID")
        c.executemany("INSERT INTO discover_selected VALUES(?)", [(term,) for term in selected])
        kst = timezone(timedelta(hours=9))
        first_day = datetime.fromtimestamp(previous_start, kst).date()
        last_day = datetime.fromtimestamp(now, kst).date()
        calendar = [(first_day + timedelta(days=i)).isoformat() for i in range((last_day-first_day).days+1)]
        series = {term: dict.fromkeys(calendar, 0) for term in selected}
        for r in c.execute("""SELECT p.term, date(p.pub,'unixepoch','+9 hours') AS day, COUNT(*) AS n
            FROM discover_selected s CROSS JOIN discover_pairs p ON p.term=s.term
            GROUP BY p.term, day"""):
            series[r["term"]][r["day"]] = r["n"]
        tops = {r["term"]: r["vid"] for r in c.execute("""SELECT term, vid FROM (
            SELECT p.term, p.vid, ROW_NUMBER() OVER (
                PARTITION BY p.term ORDER BY p.views DESC NULLS LAST, p.pub DESC, p.vid) AS rank
            FROM discover_selected s CROSS JOIN discover_pairs p ON p.term=s.term WHERE p.current
            ) WHERE rank=1""")}
        for term, item in selected.items():
            item["change_pct"] = round((item["n"]-item["previous_n"])*100/item["previous_n"], 1) if item["previous_n"] else None
            item["series"] = [{"day": day, "n": n} for day, n in series[term].items()]
            item["top_vid"] = tops.get(term)
        out["items"] = sorted(selected.values(), key=lambda x: (-x["n"], -x["views"], x["term"]))
        return out
    finally:
        for name in reversed(names):
            c.execute(f"DROP TABLE IF EXISTS temp.{name}")


TIMING_DURS = [(15, "15초 이하"), (30, "16~30초"), (45, "31~45초"), (60, "46~60초"), (90, "61~90초"), (10**6, "90초 초과")]


def timing(c, now, qs):
    """떡상 쇼츠(구독자 대비 ×3+, 조회수 1만+)가 올라온 요일·시각(KST)과 길이 분포. 수집 표본을 세어 보인 값이며
    「이때 올리면 잘 된다」는 인과가 아니다. 게시 2일이 안 된 쇼츠는 아직 크는 중이라 뺀다."""
    days = num(qs, "period", 30, cast=int)
    if days not in (14, 30, 90):
        days = 30
    topic = s(qs, "topic")
    if not TOPIC_RE.fullmatch(topic):
        topic = ""
    where, args = "v.pub >= ? AND v.pub <= ?", [now - days * DAY, now - 2 * DAY]
    if topic:
        where += " AND v.topic = ?"
        args.append(topic)
    hit = f"(v.mult >= 3 AND v.views >= {MIN_VIEWS})"
    grid = [[{"n": 0, "hits": 0} for _ in range(24)] for _ in range(7)]
    total = hits = 0
    for d, h, n, k in c.execute(
            f"""SELECT CAST(strftime('%w', v.pub + 32400, 'unixepoch') AS INTEGER), CAST(strftime('%H', v.pub + 32400, 'unixepoch') AS INTEGER),
                       COUNT(*), COALESCE(SUM({hit}), 0) FROM v WHERE {where} GROUP BY 1, 2""", args):
        grid[d][h] = {"n": n, "hits": k}
        total += n
        hits += k
    case = " ".join(f"WHEN v.dur <= {hi} THEN {i}" for i, (hi, _) in enumerate(TIMING_DURS))
    durs = [{"label": label, "n": 0, "hits": 0, "med_views": None} for _, label in TIMING_DURS]
    for i, n, k in c.execute(f"SELECT CASE {case} END, COUNT(*), COALESCE(SUM({hit}), 0) FROM v WHERE {where} AND v.dur > 0 GROUP BY 1", args):
        if i is not None:
            durs[i].update(n=n, hits=k)
    return {"period": days, "topic": topic, "now": now, "total": total, "hits": hits, "min_views": MIN_VIEWS, "grid": grid, "durs": durs}


def keywords(c, now, days, minm, limit):
    where, args = ["1=1"], []
    if days:
        where.append("v.pub >= ?")
        args.append(now - int(days * DAY))
    rows = c.execute(
        f"""SELECT w.word, SUM(v.mult >= ?) AS n, COUNT(*) AS n_all, COUNT(DISTINCT v.ch) AS chs,
                   ROUND(AVG(CASE WHEN v.mult >= ? THEN v.mult END), 1) AS avg_mult,
                   SUM(CASE WHEN v.mult >= ? THEN v.views ELSE 0 END) AS views, MAX(v.mult) AS best
            FROM v CROSS JOIN vword w ON w.vid = v.id WHERE {' AND '.join(where)}
            GROUP BY w.word HAVING n >= 2 AND chs >= 2 ORDER BY n DESC, views DESC LIMIT ?""",
        [minm, minm, minm] + args + [limit],
    ).fetchall()
    return [row(r) for r in rows]


_BRIEF_COMMON = {}


def brief_common(c, now):
    """브리핑 중 숨긴 채널과 상관없는 집계(숫자 카드·해시태그·키워드·소재). 같은 serve.db면 한 번만 계산한다."""
    gen = db_gen()
    hit = _BRIEF_COMMON.get(gen)
    if hit is not None:
        return hit
    week, month = now - 7 * DAY, now - 30 * DAY
    tags_days = 7
    tags = [row(r) for r in c.execute(
        """SELECT t.tag, COUNT(*) AS n, MAX(v.mult) AS best FROM v CROSS JOIN vtag t ON t.vid = v.id
           WHERE v.pub >= ? AND v.mult >= 3 GROUP BY t.tag HAVING COUNT(DISTINCT v.ch) >= 2 ORDER BY n DESC LIMIT 16""", (week,))]
    if len(tags) < 8:
        tags_days = 30
        tags = [row(r) for r in c.execute(
            """SELECT t.tag, COUNT(*) AS n, MAX(v.mult) AS best FROM v CROSS JOIN vtag t ON t.vid = v.id
               WHERE v.pub >= ? AND v.mult >= 3 GROUP BY t.tag HAVING COUNT(DISTINCT v.ch) >= 2 ORDER BY n DESC LIMIT 16""", (month,))]
    words = keywords(c, now, 7, 3, 16)
    words_days = 7
    if len(words) < 8:
        words, words_days = keywords(c, now, 30, 3, 16), 30

    topics = [row(r) for r in c.execute(
        """SELECT v.topic, COUNT(*) AS n, SUM(v.mult >= 3) AS hits, ROUND(AVG(v.mult), 1) AS avg_mult,
                  (SELECT id FROM v v2 WHERE v2.topic = v.topic AND v2.pub >= ? ORDER BY v2.mult DESC NULLS LAST LIMIT 1) AS top_vid
           FROM v WHERE v.pub >= ? AND v.topic IS NOT NULL GROUP BY v.topic ORDER BY hits DESC""", (month, month))]
    one = lambda q, a=(): c.execute(q, a).fetchone()[0]
    stats = {
        "videos": one("SELECT COUNT(*) FROM v"),
        "new_24h": one("SELECT COUNT(*) FROM v WHERE first_seen >= ?", (now - DAY,)),
        "hits_7d": one("SELECT COUNT(*) FROM v WHERE pub >= ? AND mult >= 3 AND views >= ?", (week, MIN_VIEWS)),
        "mega_7d": one("SELECT COUNT(*) FROM v WHERE pub >= ? AND mult >= 10 AND views >= ?", (week, MIN_VIEWS)),
        "small_30d": one("SELECT COUNT(*) FROM v WHERE pub >= ? AND subs < 10000 AND mult >= 10 AND views >= ?", (month, MIN_VIEWS)),
        "pub_24h": one("SELECT COUNT(*) FROM v WHERE pub >= ?", (now - DAY,)),
    }
    out = {"stats": stats, "tags": tags, "tags_days": tags_days, "words": words, "words_days": words_days, "topics": topics}
    _BRIEF_COMMON.clear()
    _BRIEF_COMMON[gen] = out
    return out


def briefing(c, now, xch=()):
    """xch: 숨긴 채널. 쇼츠 줄 3개·떡상 채널에서 빼고, 숫자 카드(수집 규모)·소재·해시태그·키워드 집계는 그대로 둔다"""
    week, month = now - 7 * DAY, now - 30 * DAY
    vc = vcols(c)
    sel = f"SELECT {vc}, ch.title AS ch_title, ch.avatar AS ch_avatar FROM v LEFT JOIN ch ON ch.id = v.ch"
    xcond, xargs = not_in("v.ch", xch)

    def vids(where, args, order, order_args=(), limit=12):
        return [row(r) for r in c.execute(f"{sel} WHERE ({where}) AND {xcond} ORDER BY {order} LIMIT ?",
                                          list(args) + xargs + list(order_args) + [limit])]

    # 떡상 TOP: 구독자 대비 ×3 이상 중 평소 대비순(옛 DB면 구독자 대비순)
    top_sort = "rel" if has_rel(c) else "mult"
    top_order = "v.rel DESC NULLS LAST, v.mult DESC" if top_sort == "rel" else "v.mult DESC"
    hot_where = f"v.pub >= ? AND v.mult >= 3 AND v.views >= {MIN_VIEWS}"
    top = vids(hot_where, [week], top_order)
    top_days = 7
    if len(top) < 6:
        top, top_days = vids(hot_where, [month], top_order), 30
    fast = vids("v.g24 IS NOT NULL AND v.g24 > 0", [], "v.g24 DESC")
    fast_mode = "g24"
    if len(fast) < 6:
        fast_mode = "speed"
        fast = vids("v.pub >= ? AND v.views > 0", [now - 3 * DAY], "v.views * 3600.0 / MAX(? - v.pub, 3600) DESC", [now])
    for v in fast:
        if v["vph"] is None and v["views"] and v["pub"]:
            v["vph"] = round(v["views"] * 3600 / max(now - v["pub"], 3600))
    small = vids(f"v.subs < 10000 AND v.mult >= 10 AND v.views >= {MIN_VIEWS} AND v.pub >= ?", [month], "v.mult DESC")

    channels = [row(r) for r in c.execute(
        f"""SELECT ch.id, ch.title, ch.handle, ch.avatar, ch.subs, COUNT(*) AS hits, MAX(v.mult) AS best
           FROM v JOIN ch ON ch.id = v.ch WHERE v.pub >= ? AND v.mult >= 3 AND {xcond}
           GROUP BY ch.id ORDER BY hits DESC, best DESC LIMIT 6""", [month] + xargs)]
    common = brief_common(c, now)
    built = c.execute("SELECT v FROM meta WHERE k = 'built_at'").fetchone()
    return {**common, "built_at": json.loads(built[0]) if built else None, "now": now, "min_views": MIN_VIEWS,
            "top": top, "top_days": top_days, "top_sort": top_sort, "fast": fast, "fast_mode": fast_mode, "small": small,
            "channels": channels}


class _Warm(H):
    """H.api를 소켓 없이 돌려 응답을 캐시에만 넣는 대역(send_json만 바꿔 끼움)."""
    def __init__(self):
        self.sent = None

    def send_json(self, obj, status=200, cache=30):
        self.sent = (obj, status)


def main():
    NOTES.connect().close()  # migrate copied metadata before any traffic
    srv = ThreadingHTTPServer((HOST, PORT), H)
    srv.daemon_threads = True
    if PRIVATE:
        threading.Thread(target=warm_loop, name="warm", daemon=True).start()
    print(f"radar server on {HOST}:{PORT} db={DB}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
