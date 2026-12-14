"""수집 DB (파이 로컬, data/radar.db)."""
from __future__ import annotations

import json
import os
import sqlite3
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("RADAR_DATA", ROOT / "data"))
DB_PATH = DATA / "radar.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS channels(
  id TEXT PRIMARY KEY,
  title TEXT, handle TEXT, avatar TEXT, descr TEXT,
  subs INTEGER, videos INTEGER,
  korean INTEGER,
  first_seen INTEGER, crawled_at INTEGER, popular_at INTEGER, last_pub INTEGER,
  gone INTEGER DEFAULT 0,
  fails INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS videos(
  id TEXT PRIMARY KEY,
  channel_id TEXT, title TEXT,
  published INTEGER,
  length INTEGER, category TEXT, keywords TEXT, descr TEXT,
  views INTEGER, views_at INTEGER,
  korean INTEGER, short INTEGER,
  first_seen INTEGER, hydrated_at INTEGER, exact_at INTEGER,
  source TEXT, gone INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_v_hyd ON videos(hydrated_at);
CREATE INDEX IF NOT EXISTS idx_v_ch ON videos(channel_id);
CREATE INDEX IF NOT EXISTS idx_v_pub ON videos(published);
CREATE INDEX IF NOT EXISTS idx_v_exact ON videos(exact_at);
CREATE INDEX IF NOT EXISTS idx_c_crawl ON channels(crawled_at);
CREATE TABLE IF NOT EXISTS video_licenses(
  video_id TEXT PRIMARY KEY,
  license TEXT CHECK(license IS NULL OR license IN ('creativeCommon','youtube')),
  checked_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_license_checked ON video_licenses(license, checked_at);
CREATE TABLE IF NOT EXISTS snaps(
  video_id TEXT, ts INTEGER, views INTEGER, exact INTEGER,
  PRIMARY KEY(video_id, ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS ch_snaps(
  channel_id TEXT, ts INTEGER, subs INTEGER,
  PRIMARY KEY(channel_id, ts)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS extras(
  video_id TEXT PRIMARY KEY, fetched_at INTEGER,
  transcript TEXT, comments TEXT, likes INTEGER, comment_count INTEGER, err TEXT,
  sub_err TEXT, sub_at INTEGER
);
CREATE TABLE IF NOT EXISTS seeds(
  kind TEXT, value TEXT, variant TEXT, every INTEGER,
  last_run INTEGER, runs INTEGER DEFAULT 0, found INTEGER DEFAULT 0, fresh INTEGER DEFAULT 0,
  PRIMARY KEY(kind, value, variant)
);
CREATE TABLE IF NOT EXISTS state(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS runlog(ts INTEGER, action TEXT, n INTEGER, detail TEXT);
"""


def connect(path: Path | None = None) -> sqlite3.Connection:
    p = Path(path or DB_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p, timeout=60)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("PRAGMA busy_timeout=60000")
    con.executescript(SCHEMA)
    migrate(con)
    return con


def migrate(con):
    """옛 DB에 새 컬럼 붙이기. extras.sub_err·sub_at: 댓글은 모았는데 자막만 못 가져온 쇼츠(요청 제한 등)와 그 시도 시각."""
    cols = {r[1] for r in con.execute("PRAGMA table_info(extras)")}
    for name, typ in (("sub_err", "TEXT"), ("sub_at", "INTEGER")):
        if name not in cols:
            try:
                con.execute(f"ALTER TABLE extras ADD COLUMN {name} {typ}")
            except sqlite3.OperationalError as e:  # 다른 프로세스가 동시에 붙였으면 통과
                if "duplicate column" not in str(e):
                    raise
    con.commit()


def now() -> int:
    return int(time.time())


def get_state(con, key, default=None):
    r = con.execute("SELECT value FROM state WHERE key=?", (key,)).fetchone()
    return json.loads(r[0]) if r else default


def set_state(con, key, value):
    con.execute("INSERT INTO state(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value, ensure_ascii=False)))


def log(con, action, n=0, detail=""):
    con.execute("INSERT INTO runlog(ts,action,n,detail) VALUES(?,?,?,?)", (now(), action, n, detail[:500]))


def add_snap(con, vid, views, exact, ts=None):
    if views is None:
        return
    ts = ts or now()
    if not exact:
        # 반올림 값은 직전 기록과 같으면 다시 적지 않는다
        r = con.execute("SELECT views FROM snaps WHERE video_id=? AND exact=0 ORDER BY ts DESC LIMIT 1", (vid,)).fetchone()
        if r and r[0] == views:
            return
    con.execute("INSERT OR REPLACE INTO snaps(video_id,ts,views,exact) VALUES(?,?,?,?)", (vid, ts, views, 1 if exact else 0))


def upsert_stub(con, vid, title=None, views=None, source="", channel_id=None, korean=None) -> bool:
    """발굴된 영상 등록. 새로 들어왔으면 True."""
    t = now()
    cur = con.execute(
        "INSERT OR IGNORE INTO videos(id,channel_id,title,views,views_at,korean,first_seen,source) VALUES(?,?,?,?,?,?,?,?)",
        (vid, channel_id, title, views, t if views is not None else None, korean, t, source),
    )
    new = cur.rowcount == 1
    if not new:
        # 정확값이 있으면 6시간 지나고 더 큰 반올림 값일 때만 덮는다
        if views is not None:
            con.execute(
                "UPDATE videos SET views=?, views_at=? WHERE id=? AND (exact_at IS NULL OR (exact_at < ? AND ? > COALESCE(views,0)))",
                (views, t, vid, t - 6 * 3600, views),
            )
        if channel_id:
            con.execute("UPDATE videos SET channel_id=COALESCE(channel_id, ?) WHERE id=?", (channel_id, vid))
        if title:
            con.execute("UPDATE videos SET title=COALESCE(NULLIF(title,''), ?) WHERE id=?", (title, vid))
    if views is not None:
        add_snap(con, vid, views, exact=False, ts=t)
    return new


def upsert_channel_stub(con, cid, title=None, korean=None) -> bool:
    cur = con.execute("INSERT OR IGNORE INTO channels(id,title,korean,first_seen) VALUES(?,?,?,?)", (cid, title, korean, now()))
    return cur.rowcount == 1


def save_license(con, vid, detail, ts):
    """Never guess from titles/descriptions/player payloads or renew stale evidence."""
    if not detail or detail.get("license_source") != "youtube-api":
        return False
    value = detail.get("license")
    if detail.get("gone") or value not in ("creativeCommon", "youtube"):
        value = None
    con.execute("""INSERT INTO video_licenses(video_id,license,checked_at) VALUES(?,?,?)
                   ON CONFLICT(video_id) DO UPDATE SET license=excluded.license, checked_at=excluded.checked_at
                   WHERE excluded.checked_at >= video_licenses.checked_at""", (vid, value, ts))
    return True
