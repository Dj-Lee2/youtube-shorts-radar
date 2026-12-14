"""키워드 추적(수집기 쪽): 화면에서 고른 키워드(focus.db)를 더 자주·더 깊게 검색한다.

화면 서버(server/focus.py)가 serve.db 옆 focus.db에 키워드를 넣고 뺀다. 수집기는 한 바퀴를 시작할 때 그 목록을
씨앗(seeds, kind='fsearch'·'fhashtag')으로 맞추고, 끝날 때 키워드별 검색 결과를 focus.db에 적어 화면이 보여 주게 한다.

보통 씨앗은 검색어마다 하루~사흘에 한 번 도는데, 추적 키워드는 「오늘 올라온 것」을 2시간마다 찾는다. 요청 수는
그대로다: 찾기 차례(discover_step)에서 추적 씨앗을 먼저 돌릴 뿐이고, 남는 차례에 돌던 쇼츠 피드 연쇄가 그만큼 줄어든다.
focus.db가 없거나 잠겨 있어도 수집은 평소대로 돈다.
"""
from __future__ import annotations

import os
import re
import sqlite3
from pathlib import Path

import db  # noqa: E402

HOUR = 3600
ITEMS_MAX = 30  # server/focus.py와 같게: 이보다 많은 키워드는 무시한다(검색 몫 상한)
# (변형 이름, search_params 인자, 재실행 간격 초, 페이지)
FOCUS_VARIANTS = [
    ("f_day", dict(upload=2), 2 * HOUR, 2),   # 오늘 올라온 쇼츠
    ("f_wk", dict(upload=3), 8 * HOUR, 3),    # 이번 주
    ("f_any", dict(), 24 * HOUR, 4),          # 기간 없이 관련도순(예전 인기 쇼츠·채널까지)
]
FOCUS_HASHTAG_EVERY = 6 * HOUR
FOCUS_HASHTAG_PAGES = 3
FOCUS_KINDS = ("fsearch", "fhashtag")
_TAG_OK = re.compile(r"^[\w]{2,30}$")

SCHEMA = """CREATE TABLE IF NOT EXISTS focus(
  term TEXT PRIMARY KEY,
  added_at INTEGER NOT NULL,
  last_run INTEGER,
  runs INTEGER NOT NULL DEFAULT 0,
  found INTEGER NOT NULL DEFAULT 0,
  fresh INTEGER NOT NULL DEFAULT 0
)"""


def focus_path() -> Path:
    """화면 서버와 같은 파일: RADAR_FOCUS_DB, 없으면 서빙 DB(RADAR_SERVE_OUT) 옆, 그것도 없으면 수집 폴더."""
    p = os.environ.get("RADAR_FOCUS_DB", "").strip()
    if p:
        return Path(p)
    out = os.environ.get("RADAR_SERVE_OUT", "").strip()
    return (Path(out).parent if out else db.DATA) / "focus.db"


def _connect(path: Path) -> sqlite3.Connection:
    c = sqlite3.connect(path, timeout=5)
    c.execute("PRAGMA busy_timeout=5000")
    return c


def terms(path: Path | None = None) -> list[str] | None:
    """추적 키워드 목록(먼저 넣은 순). 파일이 없으면 [], 읽지 못하면 None(이번 바퀴는 씨앗을 건드리지 않는다)."""
    path = path or focus_path()
    if not path.exists():
        return []
    try:
        c = _connect(path)
        try:
            return [r[0] for r in c.execute("SELECT term FROM focus ORDER BY added_at, term LIMIT ?", (ITEMS_MAX,))]
        finally:
            c.close()
    except sqlite3.Error:
        return None


def hashtag_of(term: str) -> str | None:
    """해시태그 쪽 주소로 쓸 꼴(빈칸 없이). 태그로 못 쓰는 글자가 있으면 None."""
    tag = term.replace(" ", "")
    return tag if _TAG_OK.fullmatch(tag) else None


def sync(con, path: Path | None = None) -> dict:
    """focus.db의 키워드와 씨앗을 맞춘다: 새 키워드는 씨앗을 만들고(바로 차례가 옴), 뺀 키워드의 씨앗은 지운다."""
    want = terms(path)
    if want is None:
        return {"focus": None}
    have = {r[0] for r in con.execute("SELECT DISTINCT value FROM seeds WHERE kind='fsearch'")}
    have |= {r[0] for r in con.execute("SELECT DISTINCT value FROM seeds WHERE kind='fhashtag'")}
    added = 0
    for term in want:
        for name, _kw, every, _pages in FOCUS_VARIANTS:
            added += con.execute("INSERT OR IGNORE INTO seeds(kind,value,variant,every) VALUES('fsearch',?,?,?)",
                                 (term, name, every)).rowcount
            con.execute("UPDATE seeds SET every=? WHERE kind='fsearch' AND value=? AND variant=?", (every, term, name))
        if hashtag_of(term):
            added += con.execute("INSERT OR IGNORE INTO seeds(kind,value,variant,every) VALUES('fhashtag',?,'',?)",
                                 (term, FOCUS_HASHTAG_EVERY)).rowcount
    gone = sorted(have - set(want))
    for term in gone:
        con.execute("DELETE FROM seeds WHERE kind IN ('fsearch','fhashtag') AND value=?", (term,))
    names = [v[0] for v in FOCUS_VARIANTS]
    con.execute(f"DELETE FROM seeds WHERE kind='fsearch' AND variant NOT IN ({','.join('?' * len(names))})", names)
    con.commit()
    if added or gone:
        db.log(con, "focus_sync", len(want), f"added={added} gone={len(gone)}")
        con.commit()
    return {"focus": len(want), "added": added, "gone": len(gone)}


def report(con, path: Path | None = None) -> bool:
    """키워드별 검색 결과(마지막 시각·횟수·본 쇼츠·처음 본 쇼츠)를 focus.db에 적는다. 화면의 「수집 상태」."""
    path = path or focus_path()
    if not path.exists():
        return False
    rows = con.execute(
        """SELECT value, MAX(last_run), COALESCE(SUM(runs),0), COALESCE(SUM(found),0), COALESCE(SUM(fresh),0)
           FROM seeds WHERE kind IN ('fsearch','fhashtag') GROUP BY value""").fetchall()
    if not rows:
        return False
    try:
        c = _connect(path)
        try:
            c.executemany("UPDATE focus SET last_run=?, runs=?, found=?, fresh=? WHERE term=?",
                          [(r[1], r[2], r[3], r[4], r[0]) for r in rows])
            c.commit()
        finally:
            c.close()
    except sqlite3.Error:
        return False
    return True
