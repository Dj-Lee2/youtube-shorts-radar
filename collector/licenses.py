"""Bounded official licence backfill; no discovery, guessed licences, or alternate keys."""
from __future__ import annotations

import json
import re

import db
from ytapi import APIError, QuotaExceeded

REFRESH = 30 * 86400
MAX_LIMIT = 10000
ELIGIBLE = "v.korean=1 AND v.short=1 AND v.gone=0 AND v.published IS NOT NULL AND v.channel_id IS NOT NULL"


def candidates(con, now, limit, ids=None):
    limit = max(0, min(MAX_LIMIT, int(limit)))
    if ids is not None:
        selected = list(dict.fromkeys(ids))[:limit]
        if any(not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) for vid in selected):
            raise ValueError("영상 ID는 11자리 YouTube ID여야 합니다")
        out = []
        for i in range(0, len(selected), 500):
            part = selected[i:i + 500]
            marks = ",".join("?" for _ in part)
            keep = {r[0] for r in con.execute(f"SELECT v.id FROM videos v WHERE {ELIGIBLE} AND v.id IN ({marks})", part)}
            out.extend(vid for vid in part if vid in keep)
        return out
    out = []
    # Known CC expiry takes precedence; new inventory next; remaining stale records last.
    for condition, order, params in (
        ("l.license='creativeCommon' AND l.checked_at<=?", "l.checked_at, v.id", (now - REFRESH,)),
        ("l.video_id IS NULL", "v.published DESC, v.id", ()),
        ("l.checked_at<=? AND (l.license IS NULL OR l.license!='creativeCommon')", "l.checked_at, v.id", (now - REFRESH,)),
    ):
        remaining = limit - len(out)
        if not remaining:
            break
        out.extend(r[0] for r in con.execute(
            f"""SELECT v.id FROM videos v LEFT JOIN video_licenses l ON l.video_id=v.id
                WHERE {ELIGIBLE} AND {condition} ORDER BY {order} LIMIT ?""", (*params, remaining)))
    return out


def collect(con, api, limit, ids=None):
    todo = candidates(con, db.now(), limit, ids)
    result = {"selected": len(todo), "checked": 0, "cc": 0, "standard": 0, "unknown": 0}
    for offset in range(0, len(todo), 50):
        batch = todo[offset:offset + 50]
        details = api.licenses(batch)
        checked = db.now()
        for vid in batch:
            detail = details.get(vid)
            if not db.save_license(con, vid, detail, checked):
                continue
            result["checked"] += 1
            value = detail.get("license") if not detail.get("gone") else None
            result["cc" if value == "creativeCommon" else "standard" if value == "youtube" else "unknown"] += 1
        # Preserve completed work if a subsequent network batch fails.
        con.commit()
    return result


def command(con, args):
    import radar
    limit = max(0, min(MAX_LIMIT, int(args.limit)))
    ids = [part.strip() for part in args.ids.split(",") if part.strip()] if args.ids else None
    # Validate before opening any network request.
    if ids is not None and any(not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) for vid in ids):
        raise SystemExit("영상 ID는 11자리 YouTube ID여야 합니다")
    started = db.now()
    api = radar.api_for(con, started)
    if api is None:
        print(json.dumps({"checked": 0, "status": "api_unavailable"}))
        return
    try:
        result = collect(con, api, limit, ids)
        db.log(con, "licenses", result["checked"], json.dumps(result))
        print(json.dumps(result, ensure_ascii=False))
    except QuotaExceeded:
        radar.api_rest(con, "licenses quota stop")
        print(json.dumps({"status": "quota_stop", "completed_batches_preserved": True}))
    except APIError as exc:
        # Exception type only: never accidentally log key-bearing provider text.
        db.log(con, "licenses_error", 0, type(exc).__name__)
        print(json.dumps({"status": "api_error", "completed_batches_preserved": True}))
    finally:
        radar.api_count(con, started, api.calls)
        con.commit()
