"""Separate, bounded Instagram Reels/TikTok sample corpus; never a global ranking.

No network calls or credentials live here. Writers pass normalized public records;
readers open SQLite read-only so a missing corpus cannot create a misleading DB.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

PLATFORMS = {"instagram": "인스타 릴스", "tiktok": "틱톡"}
TOPICS = {"humor": "유머·상황극", "food": "먹방·요리", "animal": "동물", "star": "연예·음악", "drama": "드라마·영화", "info": "지식·정보", "life": "생활 꿀팁", "money": "돈·경제", "news": "뉴스·이슈", "fit": "운동·건강", "sports": "스포츠", "beauty": "뷰티·패션", "game": "게임", "car": "자동차", "people": "사람·일상"}
COVERAGE = "무료 시험에서 선택한 검색어·해시태그의 제한된 수집 표본입니다. 플랫폼 전체 인기 순위가 아니며 플랫폼 간 조회수를 직접 비교하지 않습니다."
MESSAGES = {"not_ready": "아직 수집된 자료가 없습니다.", "collecting": "소량 시험 수집 중입니다.", "ok": "무료 시험 자료 수집이 완료되었습니다.", "partial": "일부 자료만 수집되어 기존 자료와 함께 표시합니다.", "empty": "이번 수집에서 유효한 영상을 찾지 못했습니다.", "error": "수집이 지연되었습니다. 마지막 저장 자료를 유지합니다.", "budget_paused": "무료 사용 한도 보호를 위해 수집을 멈췄습니다."}
ID_RE = re.compile(r"(?:ig:[A-Za-z0-9_-]{5,30}|tt:[0-9]{10,30})\Z")
COLUMNS = ("id platform native_id url title caption title_ko summary_ko language language_source tags topic pub dur views likes comments author ch_title thumbnail_url discovered_at updated_at source query metric_source metric_note translation_status").split()


def _text(value, limit=10000):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value)[:limit] if isinstance(value, str) else ""


def _number(value, integer=True):
    if value is None or isinstance(value, bool):
        return None
    try:
        n = float(value)
        if not math.isfinite(n) or n < 0 or n > 10**15:
            return None
        return int(n) if integer else n
    except (TypeError, ValueError, OverflowError):
        return None


def _timestamp(value):
    n = _number(value)
    if n is not None:
        return n if 0 < n < 10**11 else None
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        n = int(d.timestamp())
        return n if n > 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def safe_thumbnail(value):
    value = _text(value, 6000)
    try:
        u = urlsplit(value)
        if u.scheme != "https" or u.username or u.password or u.port not in (None, 443):
            return ""
        host = (u.hostname or "").lower()
        allowed = ("cdninstagram.com", "fbcdn.net", "tiktokcdn.com", "tiktokcdn-us.com", "tiktokcdn-eu.com", "tiktokcdn-eu.net", "tiktokcdn-us.net", "byteoversea.com", "ibytedtos.com", "ibyteimg.com", "muscdn.com")
        return value if any(host == x or host.endswith("." + x) for x in allowed) else ""
    except ValueError:
        return ""


def normalize(platform, row, observed_at=None, query=""):
    """Normalize a public Apify record. Invalid/photo/non-Reel rows return None.

    igPlayCount is Instagram-only. videoPlayCount can include Facebook; fallback
    is expressly marked instead of silently advertising it as Instagram views.
    """
    if platform not in PLATFORMS or not isinstance(row, dict):
        return None
    now = int(observed_at if observed_at is not None else time.time())
    if platform == "instagram":
        native = str(row.get("shortCode") or "")
        if row.get("type") != "Video" or str(row.get("productType", "")).lower() != "clips" or not re.fullmatch(r"[A-Za-z0-9_-]{5,30}", native):
            return None
        caption = _text(row.get("caption"))
        author = _text(row.get("ownerUsername"), 100)
        title = caption.splitlines()[0][:240] if caption.strip() else "제목 없는 릴스"
        views = _number(row.get("igPlayCount"))
        metric_source, metric_note = "igPlayCount", "Instagram 재생 수"
        if views is None:
            views = _number(row.get("videoPlayCount"))
            metric_source, metric_note = "videoPlayCount", "제공된 재생 수 · Facebook 재생이 포함될 수 있습니다"
        item = {"id": "ig:" + native, "url": "https://www.instagram.com/reel/" + native + "/", "pub": _timestamp(row.get("timestamp")), "dur": _number(row.get("videoDuration"), False), "likes": _number(row.get("likesCount")), "comments": _number(row.get("commentsCount")), "ch_title": _text(row.get("ownerFullName"), 200) or author, "thumbnail_url": safe_thumbnail(row.get("displayUrl"))}
        raw_tags = row.get("hashtags") or []
    else:
        native = str(row.get("id") or "")
        if not re.fullmatch(r"[0-9]{10,30}", native) or row.get("isSlideshow") or row.get("isPhoto") or row.get("imagePost") or row.get("imagePostInfo") or row.get("imagePostContent") or row.get("type") in ("photo", "image", "slideshow"):
            return None
        video = row.get("videoMeta") if isinstance(row.get("videoMeta"), dict) else {}
        if not video or _number(video.get("duration"), False) in (None, 0):
            return None
        a = row.get("authorMeta") if isinstance(row.get("authorMeta"), dict) else {}
        author = _text(a.get("name"), 100)
        if not re.fullmatch(r"[A-Za-z0-9_.]{1,64}", author):
            return None
        caption = _text(row.get("text"))
        title = caption.splitlines()[0][:240] if caption.strip() else "제목 없는 틱톡"
        views = _number(row.get("playCount"))
        metric_source, metric_note = "playCount", "TikTok 조회 수"
        item = {"id": "tt:" + native, "url": "https://www.tiktok.com/@" + author + "/video/" + native, "pub": _timestamp(row.get("createTimeISO") or row.get("createTime")), "dur": _number(video.get("duration"), False), "likes": _number(row.get("diggCount")), "comments": _number(row.get("commentCount")), "ch_title": _text(a.get("nickName"), 200) or author, "thumbnail_url": safe_thumbnail(video.get("coverUrl") or video.get("originalCoverUrl"))}
        raw_tags = row.get("hashtags") or []
    tags = []
    for tag in raw_tags if isinstance(raw_tags, list) else []:
        tag = _text(tag.get("name") if isinstance(tag, dict) else tag, 100).lstrip("#").strip()
        if tag and tag not in tags:
            tags.append(tag)
    item.update(platform=platform, native_id=native, title=title, caption=caption, title_ko="", summary_ko="", language="unknown", language_source="unknown", tags=tags[:100], topic="", views=views, author=author, discovered_at=now, updated_at=now, source="social", query=_text(query, 200), metric_source=metric_source if views is not None else "unknown", metric_note=metric_note if views is not None else "재생·조회 수 미제공", translation_status="unavailable")
    language = _text(row.get("textLanguage"), 20).lower() if platform == "tiktok" else ""
    if re.fullmatch(r"[a-z]{2,3}(?:-[a-z]{2,4})?", language):
        item.update(language=language, language_source="provider_caption_language")
    return item


def connect(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("CREATE TABLE IF NOT EXISTS videos (" + ",".join(f"{key} " + ("INTEGER" if key in ("pub", "views", "likes", "comments", "discovered_at", "updated_at") else "REAL" if key == "dur" else "TEXT") + (" PRIMARY KEY" if key == "id" else "") for key in COLUMNS) + ")")
    c.execute("CREATE INDEX IF NOT EXISTS social_platform_views ON videos(platform,views DESC)")
    c.execute("CREATE TABLE IF NOT EXISTS meta (platform TEXT PRIMARY KEY, value TEXT NOT NULL)")
    c.commit()
    return c


def _set_status(c, platform, status, now, query="", stored=0):
    if platform not in PLATFORMS or status not in MESSAGES:
        raise ValueError("Invalid platform or status")
    old = c.execute("SELECT value FROM meta WHERE platform=?", (platform,)).fetchone()
    meta = json.loads(old[0]) if old else {}
    meta.update(status=status, last_run=now, last_stored=stored)
    if query:
        meta["query"] = _text(query, 200)
    if stored:
        meta["last_success"] = now
    c.execute("INSERT INTO meta VALUES (?,?) ON CONFLICT(platform) DO UPDATE SET value=excluded.value", (platform, json.dumps(meta, ensure_ascii=False)))


def set_status(path, platform, status, *, observed_at=None, query="", message=""):
    """Record safe enumerated status, not provider errors potentially containing secrets."""
    c = connect(path)
    try:
        with c:
            _set_status(c, platform, status, int(observed_at if observed_at is not None else time.time()), query)
    finally:
        c.close()


def upsert_batch(path, items, platform, *, status="ok", observed_at=None, query="", message=""):
    """Atomically update validated canonical records; failures never clear old data."""
    if platform not in PLATFORMS or status not in MESSAGES:
        raise ValueError("Invalid platform or status")
    now = int(observed_at if observed_at is not None else time.time())
    c = connect(path)
    stored, rejected = 0, 0
    seen = set()
    try:
        with c:
            for supplied in items:
                if not isinstance(supplied, dict):
                    rejected += 1
                    continue
                item = dict(supplied)
                vid = item.get("id", "")
                prefix = "ig:" if platform == "instagram" else "tt:"
                if not isinstance(vid, str) or not ID_RE.fullmatch(vid) or not vid.startswith(prefix) or item.get("platform") != platform or set(COLUMNS) - item.keys():
                    rejected += 1
                    continue
                native = vid.split(":", 1)[1]
                if platform == "tiktok" and (not isinstance(item.get("author"), str) or not re.fullmatch(r"[A-Za-z0-9_.]{1,64}", item["author"])):
                    rejected += 1
                    continue
                expected = "https://www.instagram.com/reel/" + native + "/" if platform == "instagram" else "https://www.tiktok.com/@" + item["author"] + "/video/" + native
                if item["url"] != expected or item["native_id"] != native:
                    rejected += 1
                    continue
                item["thumbnail_url"] = safe_thumbnail(item["thumbnail_url"])
                item["source"] = "social"
                item["updated_at"] = now
                for metric in ("views", "likes", "comments"):
                    item[metric] = _number(item[metric])
                item["tags"] = json.dumps(item["tags"] if isinstance(item["tags"], list) else [], ensure_ascii=False)
                old = c.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone()
                if old:
                    item["discovered_at"] = old["discovered_at"]
                    if old["caption"] == item["caption"]:
                        for field in ("title_ko", "summary_ko", "topic"):
                            if not item.get(field):
                                item[field] = old[field]
                        for field in ("language", "language_source"):
                            if not item.get(field) or item[field] in ("unknown", "und"):
                                item[field] = old[field]
                        if item.get("title_ko") and item.get("translation_status") != "translated":
                            item["translation_status"] = old["translation_status"]
                else:
                    item["discovered_at"] = now
                placeholders = ",".join("?" for _ in COLUMNS)
                updates = ",".join(f"{k}=excluded.{k}" for k in COLUMNS if k != "id")
                c.execute(f"INSERT INTO videos ({','.join(COLUMNS)}) VALUES ({placeholders}) ON CONFLICT(id) DO UPDATE SET {updates}", [item.get(k) for k in COLUMNS])
                seen.add(vid)
            stored = len(seen)
            _set_status(c, platform, "empty" if not stored and status == "ok" else status, now, query, stored)
        total = c.execute("SELECT COUNT(*) FROM videos WHERE platform=?", (platform,)).fetchone()[0]
        return {"stored": stored, "rejected": rejected, "total": total}
    finally:
        c.close()


def _scalar(qs, key, default=""):
    v = qs.get(key, default)
    if isinstance(v, (list, tuple)):
        v = v[0] if v else default
    return str(v) if v is not None else default


def _int(value, default, low, high):
    try:
        return min(high, max(low, int(value)))
    except (TypeError, ValueError):
        return default


class Social:
    def __init__(self, path):
        self.path = Path(path)

    def _connect(self):
        if not self.path.is_file():
            return None
        c = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
        c.row_factory = sqlite3.Row
        return c

    def _status(self, c):
        platforms = {}
        for platform in PLATFORMS:
            row = c.execute("SELECT value FROM meta WHERE platform=?", (platform,)).fetchone() if c else None
            meta = json.loads(row[0]) if row else {}
            state = meta.get("status", "not_ready")
            if state == "collecting" and time.time() - (meta.get("last_run") or 0) > 1800:
                state = "error"
            total = c.execute("SELECT COUNT(*) FROM videos WHERE platform=?", (platform,)).fetchone()[0] if c else 0
            platforms[platform] = {**meta, "status": state, "message": MESSAGES.get(state, MESSAGES["error"]), "total": total, "stale": bool(meta.get("last_success") and time.time() - meta["last_success"] > 86400)}
        return {"platforms": platforms, "total": sum(p["total"] for p in platforms.values()), "coverage_note": COVERAGE, "automatic_collection": False, "translation_note": "기계 번역 · 설명 발췌이며 영상 내용을 분석한 요약이 아닙니다."}

    def status(self):
        c = None
        try:
            c = self._connect()
            return self._status(c)
        except (sqlite3.Error, OSError, ValueError, TypeError):
            result = self._status(None)
            for item in result["platforms"].values():
                item.update(status="error", message=MESSAGES["error"])
            return result
        finally:
            if c:
                c.close()

    @staticmethod
    def _item(row):
        item = dict(row)
        try:
            item["tags"] = json.loads(item["tags"] or "[]")
        except ValueError:
            item["tags"] = []
        item.update(ch=item["author"], upd=item["updated_at"], first_seen=item["discovered_at"], topic_name=TOPICS.get(item["topic"], "기타"), metric_label="재생" if item["platform"] == "instagram" else "조회", metric_name=("제공 재생 수" if item.get("metric_source") == "videoPlayCount" else "Instagram 재생") if item["platform"] == "instagram" else "TikTok 조회", translation_source="기계 번역" if item["translation_status"] == "translated" else "번역 미제공", summary_source="설명 발췌 번역 · 영상 내용 분석 아님")
        return item

    def detail(self, vid):
        if not isinstance(vid, str) or not ID_RE.fullmatch(vid):
            return None
        c = None
        try:
            c = self._connect()
            row = c.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone() if c else None
            return self._item(row) if row else None
        except (sqlite3.Error, OSError, ValueError):
            return None
        finally:
            if c:
                c.close()

    def browse(self, qs):
        platform = _scalar(qs, "platform")
        limit = _int(_scalar(qs, "limit"), 24, 1, 50)
        page = _int(_scalar(qs, "page"), 1, 1, 10000)
        result = {"items": [], "total": 0, "page": page, "pages": 0, "limit": limit, "platform": platform, "filters": {"platforms": [{"code": p, "name": n} for p, n in PLATFORMS.items()], "topics": [{"slug": s, "name": n} for s, n in TOPICS.items()]}, "meta": self._status(None)}
        if platform not in PLATFORMS:
            result["error"] = "platform_required"
            return result
        c = None
        try:
            c = self._connect()
            if not c:
                return result
            result["meta"] = self._status(c)
            clauses, values = ["platform=?"], [platform]
            topic = _scalar(qs, "topic")[:40]
            if topic:
                clauses.append("topic=?")
                values.append(topic)
            period = _int(_scalar(qs, "period"), 0, 0, 3650)
            if period:
                clauses.append("pub>=?")
                values.append(int(time.time()) - period * 86400)
            minviews = _scalar(qs, "minviews", _scalar(qs, "views"))
            if minviews != "":
                clauses.append("views>=?")
                values.append(_int(minviews, 0, 0, 10**15))
            query = _scalar(qs, "q").strip()[:120]
            if query:
                needle = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
                fields = ("title", "caption", "title_ko", "summary_ko", "author", "ch_title", "tags")
                clauses.append("(" + " OR ".join(f"{field} LIKE ? ESCAPE '\\'" for field in fields) + ")")
                values.extend([needle] * len(fields))
            where = " AND ".join(clauses)
            total = c.execute("SELECT COUNT(*) FROM videos WHERE " + where, values).fetchone()[0]
            pages = (total + limit - 1) // limit
            page = min(page, max(1, pages))
            order = {"views": "views DESC", "recent": "pub DESC", "found": "discovered_at DESC"}.get(_scalar(qs, "sort"), "views DESC")
            rows = c.execute(f"SELECT * FROM videos WHERE {where} ORDER BY {order},id LIMIT ? OFFSET ?", values + [limit, (page - 1) * limit]).fetchall()
            result.update(items=[self._item(r) for r in rows], total=total, pages=pages, page=page)
            return result
        except (sqlite3.Error, OSError, ValueError, TypeError):
            result["error"] = "unavailable"
            return result
        finally:
            if c:
                c.close()
