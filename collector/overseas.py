#!/usr/bin/env python3
"""Bounded international Shorts discovery, isolated from the Korean corpus.

Market is the search's gl context, never an assertion of creator nationality.
Only API metadata or translation language detection supplies video language.
No API search quota: public Shorts search + batched official metadata.
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode

from topics import classify
from yt import CLIENT, YT, RateLimited, YTError, is_korean, search_params
from ytapi import YTAPI, APIError, QuotaExceeded, parse_video

MARKETS = {
    "US": ("en", "미국", ["cooking shorts", "funny animals shorts", "science facts shorts", "life hacks shorts", "fitness shorts", "comedy shorts"]),
    "JP": ("ja", "일본", ["料理 ショート", "猫 犬 ショート", "雑学 ショート", "ライフハック ショート", "筋トレ ショート", "コント ショート"]),
    "BR": ("pt", "브라질", ["receitas shorts", "animais engraçados shorts", "curiosidades shorts", "dicas shorts", "exercícios shorts", "humor shorts"]),
    "IN": ("hi", "인도", ["खाना shorts", "जानवर shorts", "विज्ञान shorts", "life hacks shorts", "fitness shorts", "comedy shorts"]),
}
SCHEMA = """
CREATE TABLE IF NOT EXISTS videos (
 id TEXT PRIMARY KEY, title TEXT NOT NULL, title_ko TEXT NOT NULL DEFAULT '',
 summary_ko TEXT NOT NULL DEFAULT '', translation_revision INTEGER NOT NULL DEFAULT 0, translation_status TEXT NOT NULL DEFAULT 'unavailable',
 language TEXT NOT NULL DEFAULT 'unknown', language_source TEXT NOT NULL DEFAULT 'unknown',
 channel_id TEXT, channel_title TEXT, channel_country TEXT, description TEXT, tags TEXT,
 topic TEXT, pub INTEGER, dur INTEGER, views INTEGER, likes INTEGER,
 discovered_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, shorts_verified INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS sightings (
 video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE, region TEXT NOT NULL,
 query TEXT NOT NULL, first_seen INTEGER NOT NULL, last_seen INTEGER NOT NULL,
 PRIMARY KEY(video_id,region)
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS overseas_views ON videos(views DESC);
CREATE INDEX IF NOT EXISTS overseas_pub ON videos(pub DESC);
CREATE INDEX IF NOT EXISTS overseas_language ON videos(language,pub DESC);
CREATE INDEX IF NOT EXISTS overseas_topic ON videos(topic,pub DESC);
CREATE INDEX IF NOT EXISTS overseas_refresh ON videos(updated_at);
CREATE INDEX IF NOT EXISTS overseas_region ON sightings(region,video_id);
"""


class LocalizedYT(YT):
    def __init__(self, region, language, **kwargs):
        super().__init__(**kwargs)
        self.client = {**CLIENT, "gl": region, "hl": language, "timeZone": "UTC"}

    def _post(self, endpoint, body):
        return super()._post(endpoint, {**body, "context": {"client": self.client}})


def connect(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(path), timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA foreign_keys=ON")
    c.executescript(SCHEMA)
    if "translation_revision" not in {r[1] for r in c.execute("PRAGMA table_info(videos)")}:
        c.execute("ALTER TABLE videos ADD COLUMN translation_revision INTEGER NOT NULL DEFAULT 0")
        c.commit()
    return c


def set_meta(c, key, value):
    c.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, json.dumps(value, ensure_ascii=False)))
    c.commit()


def get_meta(c, key, default=None):
    row = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


_TRANSLATION_REST_UNTIL = 0.0
_TRANSLATION_LAST_REQUEST = 0.0


def translate(text, timeout=8):
    """Best-effort public machine translation; failure never creates Korean prose."""
    global _TRANSLATION_REST_UNTIL, _TRANSLATION_LAST_REQUEST
    if not text.strip() or time.monotonic() < _TRANSLATION_REST_UNTIL:
        return "", "unknown"
    gap = 0.2 - (time.monotonic() - _TRANSLATION_LAST_REQUEST)
    if gap > 0:
        time.sleep(gap)
    _TRANSLATION_LAST_REQUEST = time.monotonic()
    query = urlencode({"client": "gtx", "sl": "auto", "tl": "ko", "dt": "t", "q": text[:1800]})
    conn = http.client.HTTPSConnection("translate.googleapis.com", timeout=timeout)
    try:
        conn.request("GET", "/translate_a/single?" + query, headers={"User-Agent": "shortradar/1"})
        response = conn.getresponse()
        data = response.read(150_000)
        if response.status == 429:
            _TRANSLATION_REST_UNTIL = time.monotonic() + 3600
        if response.status != 200:
            return "", "unknown"
        parsed = json.loads(data)
        translated = "".join(x[0] for x in parsed[0] if x and isinstance(x[0], str))
        language = parsed[2] if len(parsed) > 2 and isinstance(parsed[2], str) else "unknown"
        return translated.strip(), language.split("-")[0].lower()
    except (OSError, http.client.HTTPException, ValueError, TypeError, IndexError):
        return "", "unknown"
    finally:
        conn.close()


def metadata(api, ids):
    videos, channel_ids = {}, set()
    for offset in range(0, len(ids), 50):
        raw = api._get("videos", {"part": "snippet,contentDetails,statistics", "id": ",".join(ids[offset:offset+50]), "maxResults": 50})
        for item in raw.get("items", []):
            video = parse_video(item)
            sn = item.get("snippet", {})
            language = sn.get("defaultAudioLanguage") or sn.get("defaultLanguage")
            video["language"] = language.split("-")[0].lower() if language else "unknown"
            video["language_source"] = "api_audio" if sn.get("defaultAudioLanguage") else "api_default" if language else "unknown"
            videos[video["id"]] = video
            if video.get("channel_id"):
                channel_ids.add(video["channel_id"])
    countries = {}
    ordered = sorted(channel_ids)
    for offset in range(0, len(ordered), 50):
        raw = api._get("channels", {"part": "snippet", "id": ",".join(ordered[offset:offset+50]), "maxResults": 50})
        for item in raw.get("items", []):
            countries[item["id"]] = item.get("snippet", {}).get("country")
    for video in videos.values():
        video["channel_country"] = countries.get(video.get("channel_id"))
    return videos


def timestamp(value):
    try:
        return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
    except (ValueError, AttributeError, TypeError):
        return None


def store_video(c, video, sightings, now, translator=translate):
    """Returns False for domestic, invalid or non-Short videos; caller verifies URL."""
    if (not 0 < video.get("length", 0) <= 180 or video.get("live") or video.get("gone")
            or video.get("language") == "ko" or video.get("channel_country") == "KR"
            or is_korean(video.get("title"))):
        return False
    previous = c.execute("SELECT * FROM videos WHERE id=?", (video["id"],)).fetchone()
    title_ko, summary_ko, detected = "", "", "unknown"
    if previous and previous["title"] == video["title"] and previous["translation_status"] == "translated" and previous["translation_revision"] == 1:
        title_ko = previous["title_ko"]
        if previous["description"] == video.get("desc", ""):
            summary_ko = previous["summary_ko"]
        detected = previous["language"] if previous["language_source"] == "translation_detected" else "unknown"
    else:
        translation_title = re.sub(r"[#＃][^\s#＃]+", "", video["title"]).strip()
        title_ko, detected = translator(translation_title) if translation_title else ("", "unknown")
    # A successful title must not freeze an earlier failed description translation.
    # Retry only the missing/changed excerpt; retain the known-good title.
    description_excerpt = re.sub(r"[#＃][^\s#＃]+", "", video.get("desc", "")[:600]).strip()
    if title_ko and not summary_ko and description_excerpt:
        summary_ko, _ = translator(description_excerpt)
    if detected == "ko":
        return False
    language = video.get("language", "unknown")
    language_source = video.get("language_source", "unknown")
    if language == "unknown" and detected != "unknown":
        language, language_source = detected, "translation_detected"
    row = {
        "id": video["id"], "title": video["title"], "title_ko": title_ko, "summary_ko": summary_ko,
        "translation_status": "translated" if title_ko else "unavailable", "translation_revision": 1, "language": language,
        "language_source": language_source, "channel_id": video.get("channel_id"), "channel_title": video.get("author"),
        "channel_country": video.get("channel_country"), "description": video.get("desc", ""),
        "tags": json.dumps(video.get("keywords", []), ensure_ascii=False),
        "topic": classify(title_ko or video["title"], keywords=" ".join(video.get("keywords", [])), descr=summary_ko, category=video.get("category")),
        "pub": timestamp(video.get("published")), "dur": video["length"], "views": video.get("views"), "likes": video.get("likes"),
        "discovered_at": previous["discovered_at"] if previous else now, "updated_at": now, "shorts_verified": 1,
    }
    cols = list(row)
    updates = ",".join(f"{k}=excluded.{k}" for k in cols if k != "id")
    c.execute(f"INSERT INTO videos ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)}) ON CONFLICT(id) DO UPDATE SET {updates}", list(row.values()))
    for region, query in sightings:
        c.execute("INSERT INTO sightings VALUES (?,?,?,?,?) ON CONFLICT(video_id,region) DO UPDATE SET query=excluded.query,last_seen=excluded.last_seen", (video["id"], region, query, now, now))
    c.commit()
    return True


def domestic_quota_paused(path, now):
    """Read-only courtesy to the main collector's quota/cooldown policy."""
    if not path or not Path(path).is_file():
        return False
    c = None
    try:
        c = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
        state = {r[0]: json.loads(r[1]) for r in c.execute(
            "SELECT key,value FROM state WHERE key IN ('api_rest_until','cooldown_until','api_day','api_used')")}
        from official import pacific_day
        day = pacific_day(now)
        return (state.get("api_rest_until", 0) > now or state.get("cooldown_until", 0) > now or
                (state.get("api_day") == day and state.get("api_used", 0) >= int(os.environ.get("RADAR_API_DAILY", "8000"))))
    except (sqlite3.Error, OSError, ValueError, TypeError):
        return True  # A present but unreadable quota ledger is not permission to consume more.
    finally:
        if c:
            c.close()


def collect(path, key, max_videos=64, markets=None, deadline_seconds=540, domestic_db=None):
    c = connect(path)
    now = int(time.time())
    started = time.monotonic()
    set_meta(c, "last_run", now)
    if not key:
        set_meta(c, "status", "no_api_key")
        set_meta(c, "last_stored", 0)
        set_meta(c, "api_units", 0)
        c.close()
        return {"status": "no_api_key", "stored": 0}
    if get_meta(c, "cooldown_until", 0) > now or domestic_quota_paused(domestic_db, now):
        status = get_meta(c, "cooldown_reason", "quota_cooldown") if get_meta(c, "cooldown_until", 0) > now else "quota_cooldown"
        set_meta(c, "status", status)
        set_meta(c, "last_stored", 0)
        set_meta(c, "api_units", 0)
        c.close()
        return {"status": status, "stored": 0}
    run = get_meta(c, "run_index", 0)
    set_meta(c, "status", "collecting")
    api = YTAPI(key)
    candidates, clients, errors, market_stats = {}, {}, [], {}
    chosen = markets or list(MARKETS)
    market_stats = {region: {"query": MARKETS[region][2][run % len(MARKETS[region][2])],
                             "candidates": 0, "stored": 0, "attempted": False} for region in chosen}
    count = 0
    try:
        per_market = max(1, max_videos // len(chosen))
        for region in chosen:
            language, _, queries = MARKETS[region]
            client = LocalizedYT(region, language)
            clients[region] = client
            query = queries[run % len(queries)]
            market_stats[region]["attempted"] = True
            try:
                items = client.search_shorts(query, search_params(upload=4), pages=1)
                if len(items) < per_market and time.monotonic() - started <= deadline_seconds:
                    fallback = client.search_shorts(query, search_params(), pages=1)
                    items = list({x["id"]: x for x in items + fallback}.values())
                for item in items[:per_market]:
                    if time.monotonic() - started > deadline_seconds:
                        break
                    if not re.fullmatch(r"[\w-]{11}", item.get("id", "")):
                        continue
                    # lockups with reelWatchEndpoint or /shorts/ are authoritative;
                    # short-duration ordinary search results still require URL verification.
                    if item.get("maybe") and client.is_short(item["id"]) is not True:
                        continue
                    candidates.setdefault(item["id"], []).append((region, query))
                    market_stats[region]["candidates"] += 1
                if not market_stats[region]["candidates"]:
                    errors.append(region + ":no_verified_candidates")
            except RateLimited:
                errors.append(region + ":RateLimited")
                raise  # Stop all markets and metadata requests, not just this region.
            except (YTError, OSError, ValueError) as exc:
                errors.append(region + ":" + type(exc).__name__)
            if time.monotonic() - started > deadline_seconds:
                errors.append("time_budget")
                break
        if time.monotonic() - started > deadline_seconds:
            errors = list(dict.fromkeys(errors + ["time_budget"]))
            set_meta(c, "status", "partial")
            set_meta(c, "last_stored", 0)
            set_meta(c, "markets", market_stats)
            set_meta(c, "last_errors", errors)
            set_meta(c, "api_units", api.calls)
            return {"status": "partial", "stored": 0, "markets": market_stats, "errors": errors, "api_units": api.calls}
        # Refresh bounded oldest measurements; missing videos are removed, not frozen forever.
        refresh = [r[0] for r in c.execute("SELECT id FROM videos WHERE updated_at<? ORDER BY updated_at LIMIT 16", (now - 86400,))]
        ids = list(dict.fromkeys(list(candidates) + refresh))
        hydrated = metadata(api, ids) if ids else {}
        for vid in refresh:
            if vid not in hydrated:
                c.execute("DELETE FROM videos WHERE id=?", (vid,))
        c.commit()
        for vid, video in hydrated.items():
            if time.monotonic() - started > deadline_seconds:
                errors.append("time_budget")
                break
            if store_video(c, video, candidates.get(vid, []), now):
                count += 1
                for region, _ in candidates.get(vid, []):
                    market_stats[region]["stored"] += 1
            elif c.execute("SELECT 1 FROM videos WHERE id=?", (vid,)).fetchone():
                c.execute("DELETE FROM videos WHERE id=?", (vid,))
                c.commit()
        # Bound storage and keep active discovery useful; final purge happens only after collection.
        c.execute("DELETE FROM videos WHERE discovered_at<? AND pub<?", (now - 180*86400, now - 180*86400))
        c.commit()
        if count:
            set_meta(c, "last_success", int(time.time()))
        for region in chosen:
            if market_stats.get(region, {}).get("candidates") and not market_stats[region]["stored"]:
                errors.append(region + ":no_stored_videos")
        status = "partial" if errors else "ok" if count else "empty"
        set_meta(c, "status", status)
        set_meta(c, "run_index", run + 1)
        set_meta(c, "last_errors", errors)
        set_meta(c, "markets", market_stats)
        set_meta(c, "last_stored", count)
        set_meta(c, "api_units", api.calls)
        return {"status": status, "stored": count, "candidates": len(candidates), "api_units": api.calls, "errors": errors, "markets": market_stats}
    except (RateLimited, QuotaExceeded) as exc:
        status = "rate_limited" if isinstance(exc, RateLimited) else "quota_cooldown"
        set_meta(c, "cooldown_until", int(time.time()) + 3600)
        set_meta(c, "cooldown_reason", status)
        set_meta(c, "status", status)
        set_meta(c, "last_stored", count)
        set_meta(c, "markets", market_stats)
        set_meta(c, "last_errors", errors or [type(exc).__name__])
        set_meta(c, "api_units", api.calls)
        return {"status": status, "stored": count, "markets": market_stats, "api_units": api.calls}
    except (APIError, sqlite3.Error, OSError, ValueError) as exc:
        # Never log raw API exceptions or request URLs (keys).
        set_meta(c, "status", "error")
        set_meta(c, "last_errors", [type(exc).__name__])
        set_meta(c, "last_stored", count)
        set_meta(c, "markets", market_stats)
        set_meta(c, "api_units", api.calls)
        return {"status": "error", "stored": count, "error": type(exc).__name__}
    finally:
        for client in clients.values():
            if client._conn:
                client._conn.close()
        c.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=os.environ.get("RADAR_OVERSEAS_DB", "data/overseas.db"))
    parser.add_argument("--max-videos", type=int, default=64)
    parser.add_argument("--domestic-db", default=os.environ.get("RADAR_COLLECT_DB", "data/radar.db"))
    parser.add_argument("--markets", default="US,JP,BR,IN")
    parser.add_argument("--seconds", type=int, default=540)
    args = parser.parse_args()
    markets = [x for x in args.markets.split(",") if x in MARKETS]
    if not markets:
        parser.error("no supported markets")
    result = collect(args.db, os.environ.get("RADAR_YT_API_KEY", ""), min(200, max(4, args.max_videos)), markets, max(30, min(900, args.seconds)), args.domestic_db)
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result["status"] in ("error", "no_api_key") else 0


if __name__ == "__main__":
    raise SystemExit(main())
