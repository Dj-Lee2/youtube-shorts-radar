"""Bounded YouTube Data API v3 cache. No scraping or unofficial fallback.

API key: RADAR_YT_API_KEY (environment only). Before the first network run,
seed-quota with all same-project usage already incurred on the Pacific day.
Search returns short-video candidates, not verified Shorts. No OAuth data.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import ssl
import tempfile
import time
from zoneinfo import ZoneInfo

from ytapi import _IPv4HTTPS, iso_duration

SOURCE = "youtube_data_api_v3"
TTL = 29 * 86400
MAX_UNITS = 8000
MAX_SEARCHES = 48
MAX_VIDEOS = 5000
MARKETS = ("KR", "US", "JP", "BR", "IN")
QUERIES = ("쇼츠", "shorts", "ショート", "shorts", "shorts")
ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
SCHEMA = """
CREATE TABLE IF NOT EXISTS videos(
 id TEXT PRIMARY KEY, channel_id TEXT, title TEXT, description TEXT,
 tags TEXT, category_id TEXT, thumb_url TEXT, published_at INTEGER,
 duration INTEGER, views INTEGER, likes INTEGER, comment_count INTEGER,
 fetched_at INTEGER, markets TEXT, source TEXT, made_for_kids INTEGER);
CREATE TABLE IF NOT EXISTS channels(
 id TEXT PRIMARY KEY, title TEXT, description TEXT, thumb_url TEXT,
 subscriber_count INTEGER, hidden_subscriber_count INTEGER,
 fetched_at INTEGER, source TEXT);
CREATE TABLE IF NOT EXISTS snapshots(video_id TEXT, ts INTEGER, views INTEGER,
 PRIMARY KEY(video_id,ts));
CREATE TABLE IF NOT EXISTS tombstones(id TEXT PRIMARY KEY, checked_at INTEGER, reason TEXT);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE INDEX IF NOT EXISTS videos_fetched ON videos(fetched_at);
CREATE INDEX IF NOT EXISTS snapshots_ts ON snapshots(ts);
"""


class CollectionError(Exception):
    pass


class QuotaStop(CollectionError):
    pass


def connect(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA secure_delete=ON")
    c.executescript(SCHEMA)
    c.commit()
    return c


def putmeta(c, key, value):
    c.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, json.dumps(value)))


def getmeta(c, key, default=None):
    row = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def pacific_day(now=None):
    return datetime.fromtimestamp(time.time() if now is None else now, ZoneInfo("America/Los_Angeles")).date().isoformat()


class Budget:
    """Persistent atomic reservations: failures consume their reservation too."""
    def __init__(self, path, now=None, ceiling=MAX_UNITS):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.now = now
        self.ceiling = min(MAX_UNITS, max(0, int(ceiling)))
        with self.db() as c:
            c.executescript("CREATE TABLE IF NOT EXISTS days(day TEXT PRIMARY KEY,used INTEGER,searches INTEGER,blocked INTEGER); CREATE TABLE IF NOT EXISTS setup(id INTEGER PRIMARY KEY CHECK(id=1),initialized INTEGER);")

    @contextmanager
    def db(self):
        c = sqlite3.connect(self.path, timeout=30)
        try:
            with c:
                yield c
        finally:
            c.close()

    def seed(self, used, searches=0):
        if used < 0 or searches < 0:
            raise ValueError("usage must be nonnegative")
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            day = pacific_day(self.now)
            old = c.execute("SELECT used,searches FROM days WHERE day=?", (day,)).fetchone() or (0, 0)
            # Administrative reseeding can raise but never reset spent quota.
            c.execute("INSERT INTO days VALUES(?,?,?,0) ON CONFLICT(day) DO UPDATE SET used=excluded.used,searches=excluded.searches", (day, max(old[0], used, searches * 100), max(old[1], searches)))
            c.execute("INSERT OR REPLACE INTO setup VALUES(1,1)")

    def reserve(self, endpoint):
        if endpoint not in ("search", "videos", "channels"):
            raise CollectionError("unsupported API endpoint")
        cost = 100 if endpoint == "search" else 1
        with self.db() as c:
            c.execute("BEGIN IMMEDIATE")
            if not c.execute("SELECT 1 FROM setup WHERE id=1").fetchone():
                raise QuotaStop("quota ledger unseeded; seed today's existing project usage first")
            day = pacific_day(self.now)
            c.execute("INSERT OR IGNORE INTO days VALUES(?,0,0,0)", (day,))
            used, searches, blocked = c.execute("SELECT used,searches,blocked FROM days WHERE day=?", (day,)).fetchone()
            if blocked or used + cost > self.ceiling or (endpoint == "search" and searches >= MAX_SEARCHES):
                raise QuotaStop("daily internal quota limit reached")
            c.execute("UPDATE days SET used=?,searches=? WHERE day=?", (used + cost, searches + (endpoint == "search"), day))

    def block(self):
        with self.db() as c:
            c.execute("UPDATE days SET blocked=1 WHERE day=?", (pacific_day(self.now),))

    def status(self):
        with self.db() as c:
            row = c.execute("SELECT used,searches,blocked FROM days WHERE day=?", (pacific_day(self.now),)).fetchone()
            initialized = bool(c.execute("SELECT 1 FROM setup WHERE id=1").fetchone())
        return dict(day=pacific_day(self.now), used=row[0] if row else 0, searches=row[1] if row else 0, blocked=bool(row and row[2]), initialized=initialized, ceiling=self.ceiling)


class API:
    def __init__(self, key, budget, transport=None):
        if not key:
            raise CollectionError("RADAR_YT_API_KEY missing; collection stopped (no fallback)")
        self.key, self.budget, self.transport = key, budget, transport

    def get(self, endpoint, params):
        self.budget.reserve(endpoint)
        if self.transport:
            return self.transport(endpoint, params)
        from urllib.parse import urlencode
        conn = _IPv4HTTPS("www.googleapis.com", 443, timeout=25, context=ssl.create_default_context())
        try:
            conn.request("GET", "/youtube/v3/" + endpoint + "?" + urlencode(params), headers={"Accept": "application/json", "X-Goog-Api-Key": self.key, "User-Agent": "shortradar-official/1"})
            response = conn.getresponse()
            body = response.read(8 * 1024 * 1024)
            if response.status != 200:
                # Never log remote text or URL; either can contain credentials.
                if response.status in (403, 429):
                    self.budget.block()
                raise CollectionError(f"official API {endpoint} HTTP {response.status}; no retry")
            parsed = json.loads(body)
            if not isinstance(parsed, dict) or not isinstance(parsed.get("items"), list):
                raise CollectionError("invalid official API response")
            return parsed
        except CollectionError:
            raise
        except Exception as exc:
            raise CollectionError(f"official API {endpoint} failed ({type(exc).__name__}); no retry") from None
        finally:
            conn.close()


def number(value):
    return int(value) if str(value).isdigit() else None


def thumbnail(snippet):
    thumbs = snippet.get("thumbnails") or {}
    for size in ("maxres", "standard", "high", "medium", "default"):
        url = (thumbs.get(size) or {}).get("url")
        if isinstance(url, str) and url.startswith("https://"):
            return url
    return ""


def epoch(value):
    try:
        return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
    except (ValueError, TypeError, AttributeError):
        return 0


def remove_video(c, vid, now, reason):
    c.execute("DELETE FROM videos WHERE id=?", (vid,))
    c.execute("DELETE FROM snapshots WHERE video_id=?", (vid,))
    c.execute("INSERT OR REPLACE INTO tombstones VALUES(?,?,?)", (vid, now, reason))


def purge(c, now=None):
    now = int(time.time()) if now is None else int(now)
    cutoff = now - TTL
    stale = c.execute("SELECT id FROM videos WHERE fetched_at<=? OR fetched_at>? OR fetched_at IS NULL OR source!=? OR source IS NULL", (cutoff, now, SOURCE)).fetchall()
    for row in stale:
        remove_video(c, row[0], now, "expired")
    c.execute("DELETE FROM snapshots WHERE ts<=? OR ts>? OR video_id NOT IN(SELECT id FROM videos)", (cutoff, now))
    c.execute("DELETE FROM channels WHERE fetched_at<=? OR fetched_at>? OR fetched_at IS NULL OR source!=? OR source IS NULL OR id NOT IN(SELECT channel_id FROM videos)", (cutoff, now, SOURCE))
    c.execute("DELETE FROM tombstones WHERE checked_at<=?", (cutoff,))
    # Bound storage and reduce expiry pressure; keep freshest metadata.
    excess = c.execute("SELECT id FROM videos ORDER BY fetched_at DESC,id LIMIT -1 OFFSET ?", (MAX_VIDEOS,)).fetchall()
    for row in excess:
        remove_video(c, row[0], now, "cache_limit")
    putmeta(c, "source", SOURCE)
    putmeta(c, "policy_version", "2026-11-15")
    putmeta(c, "purged_at", now)
    c.commit()
    return len(stale) + len(excess)


def refresh(c, api, ids, now, market=None):
    """Successful full payload replaces all stored metadata; absent means delete."""
    ids = list(dict.fromkeys(ids))
    kept = 0
    for start in range(0, len(ids), 50):
        batch = ids[start:start + 50]
        payload = api.get("videos", {"part": "snippet,contentDetails,statistics,status", "id": ",".join(batch), "maxResults": 50})
        items = {it["id"]: it for it in payload.get("items", []) if it.get("id") in batch}
        eligible = []
        for vid in batch:
            it = items.get(vid)
            if not it:
                remove_video(c, vid, now, "unavailable")
                continue
            sn, cd, status = it.get("snippet", {}), it.get("contentDetails", {}), it.get("status", {})
            duration = iso_duration(cd.get("duration"))
            if status.get("privacyStatus") != "public" or status.get("uploadStatus") != "processed" or not 1 <= duration <= 180 or sn.get("liveBroadcastContent") in ("live", "upcoming") or not sn.get("channelId"):
                remove_video(c, vid, now, "ineligible")
                continue
            eligible.append(it)
        # Deletions persist even if the subsequent channel call fails.
        c.commit()
        channel_ids = list(dict.fromkeys(it["snippet"]["channelId"] for it in eligible))
        channels = {}
        if channel_ids:
            payload = api.get("channels", {"part": "snippet,statistics", "id": ",".join(channel_ids), "maxResults": 50})
            channels = {it["id"]: it for it in payload.get("items", []) if it.get("id") in channel_ids}
        for cid in channel_ids:
            item = channels.get(cid)
            if not item:
                for row in c.execute("SELECT id FROM videos WHERE channel_id=?", (cid,)).fetchall():
                    remove_video(c, row[0], now, "channel_unavailable")
                c.execute("DELETE FROM channels WHERE id=?", (cid,))
                continue
            sn, st = item.get("snippet", {}), item.get("statistics", {})
            hidden = st.get("hiddenSubscriberCount") is True
            c.execute("INSERT OR REPLACE INTO channels VALUES(?,?,?,?,?,?,?,?)", (cid, sn.get("title", ""), sn.get("description", ""), thumbnail(sn), None if hidden else number(st.get("subscriberCount")), int(hidden), now, SOURCE))
        for it in eligible:
            sn, cd, st, status = it["snippet"], it["contentDetails"], it.get("statistics", {}), it["status"]
            vid, cid = it["id"], sn["channelId"]
            if cid not in channels:
                remove_video(c, vid, now, "channel_unavailable")
                continue
            old = c.execute("SELECT markets FROM videos WHERE id=?", (vid,)).fetchone()
            markets = set(json.loads(old[0]) if old else [])
            if market in MARKETS:
                markets.add(market)
            made = status.get("madeForKids")
            values = (vid, cid, sn.get("title", ""), sn.get("description", ""), json.dumps(sn.get("tags") or [], ensure_ascii=False), str(sn.get("categoryId", "")), thumbnail(sn), epoch(sn.get("publishedAt")), iso_duration(cd.get("duration")), number(st.get("viewCount")), number(st.get("likeCount")), number(st.get("commentCount")), now, json.dumps(sorted(markets)), SOURCE, int(made) if isinstance(made, bool) else None)
            c.execute("INSERT OR REPLACE INTO videos VALUES(" + ",".join("?" for _ in values) + ")", values)
            c.execute("DELETE FROM tombstones WHERE id=?", (vid,))
            if values[9] is not None:
                c.execute("INSERT OR REPLACE INTO snapshots VALUES(?,?,?)", (vid, now, values[9]))
            kept += 1
        putmeta(c, "last_full_refresh", now)
        c.commit()
    return kept


def collect(c, api, now=None, searches=1, refresh_limit=100):
    now = int(time.time()) if now is None else int(now)
    purge(c, now)
    report = {"refreshed": 0, "discovered": 0, "searches": 0}
    try:
        # Oldest metadata first; never let discovery starve full-field refresh.
        due = [row[0] for row in c.execute("SELECT id FROM videos WHERE fetched_at<=? ORDER BY fetched_at,id LIMIT ?", (now - 86400, max(0, min(500, refresh_limit))))]
        report["refreshed"] = refresh(c, api, due, now)
        for _ in range(max(0, min(MAX_SEARCHES, searches))):
            cursor = getmeta(c, "discovery_cursor", 0)
            index = cursor % len(MARKETS)
            market = MARKETS[index]
            result = api.get("search", {"part": "id", "type": "video", "videoDuration": "short", "regionCode": market, "q": QUERIES[index], "order": "date", "maxResults": 50, "publishedAfter": datetime.fromtimestamp(now - 14 * 86400, timezone.utc).isoformat().replace("+00:00", "Z")})
            ids = [it.get("id", {}).get("videoId", "") for it in result.get("items", [])]
            ids = [vid for vid in ids if ID.fullmatch(vid)]
            putmeta(c, "discovery_cursor", cursor + 1)
            c.commit()
            report["searches"] += 1
            report["discovered"] += refresh(c, api, ids, now, market)
        putmeta(c, "last_collection", now)
        c.commit()
    finally:
        purge(c, now)
    return report


@contextmanager
def lock(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(str(path) + ".lock", "a") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def export(c, out, now=None):
    now = int(time.time()) if now is None else int(now)
    purge(c, now)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    source_path = c.execute("PRAGMA database_list").fetchone()[2]
    if out.resolve() == Path(source_path).resolve():
        raise ValueError("export target must differ from collection DB")
    fd, tmp = tempfile.mkstemp(prefix=out.name + ".", suffix=".tmp", dir=out.parent)
    os.close(fd)
    try:
        dest = sqlite3.connect(tmp)
        try:
            c.backup(dest)
            putmeta(dest, "built_at", now)
            dest.commit()
            dest.execute("VACUUM")
        finally:
            dest.close()
        os.chmod(tmp, 0o644)
        with open(tmp, "rb") as stream:
            os.fsync(stream.fileno())
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=os.environ.get("RADAR_OFFICIAL_DB", "data/official.db"))
    parser.add_argument("--quota-db", default=os.environ.get("RADAR_OFFICIAL_QUOTA_DB", "data/official-quota.db"))
    sub = parser.add_subparsers(dest="command", required=True)
    seed = sub.add_parser("seed-quota")
    seed.add_argument("--used", type=int, required=True)
    seed.add_argument("--searches", type=int, default=0)
    for command, default in (("cycle", 1), ("bootstrap", 5)):
        p = sub.add_parser(command)
        p.add_argument("--searches", type=int, default=default)
        p.add_argument("--refresh-limit", type=int, default=100)
    sub.add_parser("purge")
    sub.add_parser("stats")
    sub.add_parser("export").add_argument("--out", required=True)
    args = parser.parse_args(argv)
    budget = Budget(args.quota_db)
    if args.command == "seed-quota":
        budget.seed(args.used, args.searches)
        print(json.dumps(budget.status()))
        return 0
    with lock(args.db):
        c = connect(args.db)
        try:
            purge(c)
            if args.command in ("cycle", "bootstrap"):
                api = API(os.environ.get("RADAR_YT_API_KEY"), budget)
                result = collect(c, api, searches=args.searches, refresh_limit=args.refresh_limit)
            elif args.command == "export":
                export(c, args.out)
                result = {"exported": True}
            else:
                result = {"videos": c.execute("SELECT count(*) FROM videos").fetchone()[0], "channels": c.execute("SELECT count(*) FROM channels").fetchone()[0], "source": SOURCE}
            result["quota"] = budget.status()
            print(json.dumps(result))
        except CollectionError as exc:
            print(json.dumps({"stopped": str(exc), "quota": budget.status()}))
            return 2
        finally:
            purge(c)
            c.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
