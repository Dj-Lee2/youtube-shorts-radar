#!/usr/bin/env python3
"""MANUAL free-plan social trial. No scheduler, retries of POST, or paid fallback.

APIFY_TOKEN is read only from the environment. A durable launch journal prevents
an ambiguous POST/host crash from silently launching a duplicate paid Actor.
An uncertain journal requires operator reconciliation, not deletion and retry.
"""
from __future__ import annotations

import argparse
import fcntl
import importlib.util
import json
import math
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("social_corpus", ROOT / "server/social.py")
social = importlib.util.module_from_spec(spec)
spec.loader.exec_module(social)

ACTORS = {"instagram": "apify~instagram-hashtag-scraper", "tiktok": "clockworks~tiktok-scraper"}
CAPS = {"instagram": 0.05, "tiktok": 0.50}
TERMINAL = {"SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT"}


class SafeError(Exception):
    """Only static, non-sensitive codes may be exposed to CLI output."""


class BudgetGuard(SafeError):
    pass


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise BudgetGuard("unverified_usage")
    return float(value)


def _data(value):
    return value.get("data", value) if isinstance(value, dict) else value


def free_guard(account, limits, usage, cap, now=None):
    """Return remaining credit only if every free-plan and usage assertion holds."""
    account, limits, usage = map(_data, (account, limits, usage))
    now = time.time() if now is None else now
    try:
        plan = account["plan"]
        if plan["tier"] != "FREE" or plan["isEnabled"] is not True or account["isPaying"] is not False or _finite(plan["monthlyBasePriceUsd"]) != 0:
            raise BudgetGuard("free_plan_required")
        cycle = limits["monthlyUsageCycle"]
        other = usage["usageCycle"]
        if cycle != other:
            raise BudgetGuard("usage_cycle_mismatch")
        dates = [datetime.fromisoformat(cycle[k].replace("Z", "+00:00")) for k in ("startAt", "endAt")]
        if any(x.tzinfo is None for x in dates) or not dates[0].timestamp() <= now <= dates[1].timestamp():
            raise BudgetGuard("inactive_usage_cycle")
        if _finite(limits["current"]["activeActorJobCount"]) != 0:
            raise BudgetGuard("active_actor_exists")
        allowance = min(_finite(plan["monthlyUsageCreditsUsd"]), _finite(limits["limits"]["maxMonthlyUsageUsd"]))
        consumed = max(_finite(limits["current"]["monthlyUsageUsd"]), _finite(usage["totalUsageCreditsUsdAfterVolumeDiscount"]))
        remaining = allowance - consumed
        if remaining + 1e-9 < _finite(cap) + 0.10:
            raise BudgetGuard("insufficient_free_credit")
        return remaining
    except BudgetGuard:
        raise
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        raise BudgetGuard("unverified_account") from None


def actor_input(platform, query):
    if not isinstance(query, str) or not query.strip() or len(query) > 120 or any(ord(c) < 32 for c in query):
        raise SafeError("invalid_query")
    if platform == "instagram":
        if not re.fullmatch(r"[\w]{1,100}", query, re.UNICODE):
            raise SafeError("invalid_hashtag")
        return {"hashtags": [query], "keywordSearch": False, "resultsType": "reels", "resultsLimit": 10}
    if platform != "tiktok":
        raise SafeError("invalid_platform")
    return {"resultsPerPage": 10, "shouldDownloadVideos": False, "shouldDownloadCovers": False, "shouldDownloadSlideshowImages": False, "shouldDownloadAvatars": False, "shouldDownloadMusicCovers": False, "downloadSubtitlesOptions": "NEVER_DOWNLOAD_SUBTITLES", "aiVideoDescription": False, "aiVideoSummary": False, "commentsPerPost": 0, "topLevelCommentsPerPost": 0, "maxRepliesPerComment": 0, "maxFollowersPerProfile": 0, "maxFollowingPerProfile": 0, "scrapeRelatedVideos": False, "scrapeRelatedSearchWords": False, "scrapeAdditionalAuthorMeta": False, "proxyCountryCode": "None", "searchQueries": [query], "searchSection": "/video", "videoSearchSorting": "LATEST", "videoSearchDateFilter": "PAST_MONTH"}


class Client:
    def __init__(self, token):
        if not token or not isinstance(token, str):
            raise SafeError("missing_apify_token")
        self.token = token

    def request(self, method, path, body=None, params=None):
        # Fixed origin and caller-built paths only; never log URL/headers/body.
        url = "https://api.apify.com/v2/" + path.lstrip("/")
        if params:
            url += "?" + urlencode(params)
        data = json.dumps(body).encode() if body is not None else None
        request = Request(url, data=data, method=method, headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json", "User-Agent": "shortradar-manual-free-trial/1"})
        try:
            with urlopen(request, timeout=30) as response:
                raw = response.read(10_000_001)
                if len(raw) > 10_000_000:
                    raise SafeError("provider_response_too_large")
                return _data(json.loads(raw))
        except SafeError:
            raise
        except Exception:
            raise SafeError("provider_request_failed") from None


def _journal_write(path, data):
    """Atomic and durable even across a crash between journal and network call."""
    temporary = path.with_name(path.name + ".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w") as stream:
            json.dump(data, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        dirfd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    except Exception:
        raise SafeError("journal_write_failed") from None


def _journal_read(path):
    if not path.exists():
        return None
    try:
        value = json.loads(path.read_text())
        if not isinstance(value, dict) or value.get("state") not in ("launch_uncertain", "running", "complete", "failed"):
            raise ValueError()
        return value
    except Exception:
        raise SafeError("journal_unreadable_reconcile_required") from None


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9]{5,100}", value):
        raise SafeError("invalid_provider_identifier")
    return value


def enrich(items, translator=None):
    if translator is None:
        sys.path.insert(0, str(ROOT / "collector"))
        from overseas import translate
        translator = translate
    sys.path.insert(0, str(ROOT / "collector"))
    from topics import classify
    for item in items:
        try:
            title, detected = translator(item["title"])
            summary, _ = translator(item["caption"][:1200]) if item["caption"] else ("", "unknown")
            item.update(title_ko=title, summary_ko=summary, translation_status="translated" if title else "unavailable")
            if item["language"] in ("unknown", "und") and detected not in ("unknown", "und", ""):
                item.update(language=detected, language_source="translation_detected")
        except Exception:
            pass  # Keep genuine original text; never invent a translation.
        item["topic"] = classify(item["title_ko"] or item["title"], keywords=" ".join(item["tags"]), descr=item["summary_ko"])
    return items


def collect(db, platform, query=None, *, client=None, translator=None, cache=None, poll_seconds=330, sleep=time.sleep, monotonic=time.monotonic):
    if platform not in ACTORS:
        raise SafeError("invalid_platform")
    query = query or ("lifehacks" if platform == "instagram" else "life hacks")
    payload = actor_input(platform, query)
    db = Path(db)
    db.parent.mkdir(parents=True, exist_ok=True)
    lock_path = db.with_name(db.name + ".trial.lock")
    journal_path = db.with_name(db.name + ".trial.json")
    lock = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SafeError("trial_already_running") from None
        client = client or Client(os.environ.get("APIFY_TOKEN"))
        journal = _journal_read(journal_path)
        if journal and journal["state"] == "launch_uncertain":
            raise SafeError("ambiguous_launch_reconcile_required")
        if journal and journal["state"] == "running":
            if journal.get("platform") != platform or journal.get("query") != query:
                raise SafeError("resume_existing_trial_first")
            run_id = _identifier(journal.get("run_id"))
        else:
            account = client.request("GET", "users/me")
            limits = client.request("GET", "users/me/limits")
            usage = client.request("GET", "users/me/usage/monthly")
            free_guard(account, limits, usage, CAPS[platform])
            journal = {"state": "launch_uncertain", "platform": platform, "query": query, "created_at": int(time.time()), "cap_usd": CAPS[platform]}
            _journal_write(journal_path, journal)
            social.set_status(db, platform, "collecting", query=query)
            # EXACTLY ONE POST. Never automatically retry, including timeout/5xx.
            run = client.request("POST", "acts/" + ACTORS[platform] + "/runs", payload, {"maxTotalChargeUsd": CAPS[platform], "timeout": 300, "restartOnError": "false"})
            run_id = _identifier(run.get("id") if isinstance(run, dict) else None)
            journal.update(state="running", run_id=run_id)
            _journal_write(journal_path, journal)
        deadline = monotonic() + min(330, max(0, poll_seconds))
        while True:
            run = client.request("GET", "actor-runs/" + run_id)
            state = run.get("status") if isinstance(run, dict) else None
            if state in TERMINAL:
                break
            if monotonic() >= deadline:
                raise SafeError("trial_pending_resume_same_command")
            sleep(min(5, max(0, deadline - monotonic())))
        if state != "SUCCEEDED":
            journal.update(state="failed", finished_at=int(time.time()), result=state)
            _journal_write(journal_path, journal)
            raise SafeError("provider_run_failed")
        dataset_id = _identifier(run.get("defaultDatasetId"))
        rows = client.request("GET", "datasets/" + dataset_id + "/items", params={"format": "json", "clean": "true", "limit": 10})
        if not isinstance(rows, list):
            raise SafeError("invalid_dataset")
        now = int(time.time())
        items = list({item["id"]: item for row in rows[:10] if (item := social.normalize(platform, row, now, query)) is not None}.values())
        if cache is None:
            sys.path.insert(0, str(ROOT / "server"))
            from social_media import cache_thumbnail
            cache = cache_thumbnail
        for item in items:
            cache(item, db.parent / "social-thumbs")
        items = enrich(items, translator)
        result = social.upsert_batch(db, items, platform, query=query, observed_at=now)
        journal.update(state="complete", finished_at=now, stored=result["stored"])
        _journal_write(journal_path, journal)
        return {"platform": platform, **result, "manual_trial": True}
    except BudgetGuard:
        social.set_status(db, platform, "budget_paused", query=query)
        raise
    except SafeError:
        social.set_status(db, platform, "error", query=query)
        raise
    except Exception:
        social.set_status(db, platform, "error", query=query)
        raise SafeError("trial_failed_safe") from None
    finally:
        os.close(lock)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--platform", required=True, choices=tuple(ACTORS))
    parser.add_argument("--query")
    parser.add_argument("--db", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(collect(args.db, args.platform, args.query), ensure_ascii=False))
        return 0
    except SafeError as error:
        print(json.dumps({"status": "blocked", "reason": str(error)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
