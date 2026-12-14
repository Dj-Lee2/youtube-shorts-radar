"""키워드 추적: 사용자가 고른 키워드를 focus.db에 두고, 수집기(collector/focus.py)가 그 키워드를 더 자주·더 깊게 검색한다.

focus.db는 serve.db 옆에 두는 작은 파일이다. 화면 서버는 키워드를 넣고 빼고, 수집기는 검색 결과
(마지막 검색 시각·횟수·찾은 수)를 같은 줄에 적는다. serve.db처럼 매시 통째로 바뀌지 않으므로 사용자의 선택이 남는다.

추천 키워드(picks)는 serve.db에서 「최근 3일 게시량이 그 앞 14일 평소보다 몇 배인가」로 뽑는다. 수집된 한국 쇼츠 표본
기준이며 전체 유튜브 순위가 아니다.
"""
from __future__ import annotations

import math
import re
import sqlite3
import threading
import time
import unicodedata
from contextlib import contextmanager
from pathlib import Path

DAY = 86400
TERM_MAX = 30       # 키워드 글자 수
ITEMS_MAX = 30      # 추적할 수 있는 키워드 수(수집기 검색 몫을 지키려는 상한)
BODY_MAX = 4096
MATCH_MAX = 50_000  # 한 키워드에 걸리는 쇼츠가 이보다 많으면 집계는 이만큼에서 자른다
TERM_RE = re.compile(r"^[\w .&'+-]{2,30}$")

SCHEMA = """CREATE TABLE IF NOT EXISTS focus(
  term TEXT PRIMARY KEY,
  added_at INTEGER NOT NULL,
  last_run INTEGER,                    -- 수집기가 이 키워드를 마지막으로 검색한 시각
  runs INTEGER NOT NULL DEFAULT 0,     -- 검색 횟수
  found INTEGER NOT NULL DEFAULT 0,    -- 검색에서 본 쇼츠 수(겹침 포함)
  fresh INTEGER NOT NULL DEFAULT 0     -- 그중 처음 본 쇼츠 수
)"""

PICK_DAYS, BASE_DAYS = 3, 14
PICK_MIN_N, PICK_MIN_CHS = 8, 4
PICK_LIMIT = 24
# 늘 붙는 낱말·태그(쇼츠 일반). 유행이 아니라 습관이라 추천에서 뺀다
PICK_STOP = frozenset("""shorts short 쇼츠 숏츠 숏폼 fyp foryou viral trending funny youtube youtubeshorts shortsfeed shortsvideo
    추천 구독 좋아요 일상 브이로그 vlog 영상 유튜브 korea korean 한국 fypシ""".split())


def clean_term(raw) -> str | None:
    """화면에서 온 키워드 다듬기: NFC, 앞 # 떼기, 빈칸 하나로, 영문 소문자. 모양이 안 맞으면 None."""
    if not isinstance(raw, str):
        return None
    t = " ".join(unicodedata.normalize("NFC", raw).replace("#", " ").split()).lower()
    if not TERM_RE.fullmatch(t) or "_" in t or not any(ch.isalnum() for ch in t):
        return None
    return t


class Focus:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.ready = False

    def connect(self):
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA busy_timeout=10000")
        if not self.ready:
            c.execute("PRAGMA journal_mode=WAL")  # 수집기가 결과를 적는 동안에도 화면이 읽게
            c.execute(SCHEMA)
            c.commit()
            self.ready = True
        return c

    @contextmanager
    def db(self):
        c = self.connect()
        try:
            with c:
                yield c
        finally:
            c.close()

    def list(self):
        if not self.path.exists():
            return []
        with self.db() as c:
            return [dict(r) for r in c.execute("SELECT * FROM focus ORDER BY added_at DESC, term")]

    def add(self, term, now=None):
        """→ (상태, 항목 수). 상태: 'added' | 'exists' | 'full'."""
        with self.lock, self.db() as c:
            n = c.execute("SELECT COUNT(*) FROM focus").fetchone()[0]
            if c.execute("SELECT 1 FROM focus WHERE term=?", (term,)).fetchone():
                return "exists", n
            if n >= ITEMS_MAX:
                return "full", n
            c.execute("INSERT INTO focus(term, added_at) VALUES(?,?)", (term, int(now or time.time())))
            return "added", n + 1

    def remove(self, term):
        with self.lock, self.db() as c:
            gone = c.execute("DELETE FROM focus WHERE term=?", (term,)).rowcount
            return bool(gone), c.execute("SELECT COUNT(*) FROM focus").fetchone()[0]


# ------------------------------------------------------------ 키워드별 수집 결과(serve.db)
_STATS: dict = {}
_STATS_LOCK = threading.Lock()


def stats(c, now, term, gen, vcols, match_into):
    """그 키워드가 제목·해시태그·채널 이름에 든 쇼츠 집계. 「쇼츠 보기」(/all?q=)와 같은 방식(match_into)으로 찾는다.
    같은 serve.db(gen)면 다시 세지 않는다."""
    key = (gen, term)
    with _STATS_LOCK:
        if _STATS and next(iter(_STATS))[0] != gen:
            _STATS.clear()
        hit = _STATS.get(key)
    if hit is not None:
        return hit
    words = term.split()[:5]
    out = {"n": 0, "n7": 0, "pub_24h": 0, "new_24h": 0, "hits7": 0, "views7": 0, "capped": False, "series": [], "top": []}
    out["capped"] = match_into(c, "fm", words, MATCH_MAX) > MATCH_MAX
    week = now - 7 * DAY
    r = c.execute(
        """SELECT COUNT(*), COALESCE(SUM(v.pub >= ?),0), COALESCE(SUM(v.pub >= ?),0), COALESCE(SUM(v.first_seen >= ?),0),
                  COALESCE(SUM(v.pub >= ? AND v.mult >= 3 AND v.views >= 10000),0),
                  COALESCE(SUM(CASE WHEN v.pub >= ? THEN v.views END),0)
           FROM temp.fm m CROSS JOIN v ON v.id = m.vid""", (week, now - DAY, now - DAY, week, week)).fetchone()
    out.update(n=r[0], n7=r[1], pub_24h=r[2], new_24h=r[3], hits7=r[4], views7=r[5])
    days = {row[0]: row[1] for row in c.execute(
        """SELECT date(v.pub, 'unixepoch', '+9 hours') AS d, COUNT(*) FROM temp.fm m CROSS JOIN v ON v.id = m.vid
           WHERE v.pub >= ? GROUP BY d""", (now - 14 * DAY,))}
    t0 = now - 13 * DAY
    for i in range(14):
        d = time.strftime("%Y-%m-%d", time.gmtime(t0 + i * DAY + 9 * 3600))
        out["series"].append({"day": d, "n": days.get(d, 0)})
    out["top"] = [{k: row[k] for k in row.keys()} for row in c.execute(
        f"""SELECT {vcols}, ch.title AS ch_title, ch.avatar AS ch_avatar FROM temp.fm m CROSS JOIN v ON v.id = m.vid
            LEFT JOIN ch ON ch.id = v.ch WHERE v.pub >= ? ORDER BY v.views DESC NULLS LAST LIMIT 8""", (now - 14 * DAY,))]
    c.execute("DELETE FROM temp.fm")
    with _STATS_LOCK:
        if len(_STATS) > 4 * ITEMS_MAX:
            _STATS.clear()
        _STATS[key] = out
    return out


# ------------------------------------------------------------ 추천 키워드(serve.db)
def _candidates(c, now, table, col):
    cur, base = now - PICK_DAYS * DAY, now - (PICK_DAYS + BASE_DAYS) * DAY
    return c.execute(
        f"""SELECT t.{col} AS term, SUM(v.pub >= ?) AS n, SUM(v.pub < ?) AS prev,
                   COUNT(DISTINCT CASE WHEN v.pub >= ? THEN v.ch END) AS chs,
                   SUM(CASE WHEN v.pub >= ? AND v.mult >= 3 AND v.views >= 10000 THEN 1 ELSE 0 END) AS hits,
                   SUM(CASE WHEN v.pub >= ? THEN v.views ELSE 0 END) AS views,
                   SUM(CASE WHEN v.pub >= ? THEN COALESCE(v.g24, 0) ELSE 0 END) AS g24
            FROM v CROSS JOIN {table} t ON t.vid = v.id
            WHERE v.pub >= ? AND v.pub <= ?
            GROUP BY t.{col} HAVING n >= ? AND chs >= ?""",
        [cur] * 6 + [base, now, PICK_MIN_N, PICK_MIN_CHS]).fetchall()


def _variant(a, b):
    """한쪽이 다른 쪽의 앞·뒤에 붙은 꼴인지(「세무사」~「세무사시험」). 가운데에 우연히 든 것(「리트」~「래브라도리트리버」)은 아니다."""
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    return long_.startswith(short) or long_.endswith(short)


def picks(c, now):
    """추천 키워드: 최근 3일 게시량이 그 앞 14일 평소의 몇 배인지(lift) × 여러 채널에 퍼졌는지 × 떡상이 나왔는지.
    수집 폭이 달라져 전체 게시량이 함께 늘면(수집기를 늘린 주 등) 그만큼은 유행으로 치지 않게 전체 비율로 나눈다."""
    out = {"now": now, "days": PICK_DAYS, "base_days": BASE_DAYS, "items": []}
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    cur, base = now - PICK_DAYS * DAY, now - (PICK_DAYS + BASE_DAYS) * DAY
    n_cur, n_base = c.execute("SELECT COALESCE(SUM(pub >= ?),0), COALESCE(SUM(pub < ?),0) FROM v WHERE pub >= ? AND pub <= ?",
                              (cur, cur, base, now)).fetchone()
    out["current_videos"], out["previous_videos"] = n_cur, n_base
    if not n_cur or not n_base:
        return out
    drift = (n_cur / PICK_DAYS) / (n_base / BASE_DAYS)
    seen = {}
    for table, col, kind in (("vword", "word", "word"), ("vtag", "tag", "tag")):
        if table not in tables:
            continue
        for r in _candidates(c, now, table, col):
            term = (r["term"] or "").strip().lower()
            if len(term) < 2 or term in PICK_STOP or term.isdigit():
                continue
            lift = (r["n"] / PICK_DAYS) / ((r["prev"] + 2) / BASE_DAYS) / drift  # +2: 직전에 거의 없던 낱말이 무한대가 되지 않게
            if lift < 2:
                continue
            score = math.log2(lift) * math.log1p(r["chs"]) + 1.5 * math.log1p(r["hits"])
            item = {"term": term, "kind": kind, "n": r["n"], "prev": r["prev"], "chs": r["chs"], "hits": r["hits"],
                    "views": r["views"], "g24": r["g24"], "lift": round(lift, 1), "score": round(score, 2)}
            old = seen.get(term)
            if old is None or item["score"] > old["score"]:
                if old is not None:
                    item["kind"] = "both"
                seen[term] = item
            else:
                old["kind"] = "both"
    # 같은 화제의 변형(「세무사」「세무사수석」「세무사시험」)은 점수 높은 것 아래에 묶는다
    groups = []
    for item in sorted(seen.values(), key=lambda x: (-x["score"], x["term"])):
        key = item["term"].replace(" ", "")
        parent = next((g for g in groups if _variant(g["_k"], key)), None)
        if parent is not None:
            if len(parent["related"]) < 4:
                parent["related"].append(item["term"])
            continue
        if len(groups) >= PICK_LIMIT:
            continue
        groups.append({**item, "related": [], "_k": key})
    for g in groups:
        del g["_k"]
        table, col = ("vtag", "tag") if g["kind"] == "tag" else ("vword", "word")
        top = c.execute(
            f"""SELECT v.id, v.title FROM {table} t CROSS JOIN v ON v.id = t.vid
                WHERE t.{col} = ? AND v.pub >= ? ORDER BY v.views DESC NULLS LAST LIMIT 1""", (g["term"], cur)).fetchone()
        g["top_vid"], g["top_title"] = (top["id"], top["title"]) if top else (None, None)
    out["items"] = groups
    return out
