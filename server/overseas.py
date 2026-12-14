"""Read-only international discovery API; independent of atomic domestic exports."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

COUNTRIES = [("US", "미국"), ("JP", "일본"), ("BR", "브라질"), ("IN", "인도")]
LANGUAGES = {"en": "영어", "ja": "일본어", "pt": "포르투갈어", "hi": "힌디어", "es": "스페인어", "zh": "중국어", "ar": "아랍어", "fr": "프랑스어", "de": "독일어", "id": "인도네시아어", "zxx": "언어 없음", "und": "언어 미확인", "unknown": "언어 미확인"}
TOPICS = {"humor": "유머·상황극", "food": "먹방·요리", "animal": "동물", "star": "연예·음악", "drama": "드라마·영화", "info": "지식·정보", "life": "생활 꿀팁", "money": "돈·경제", "news": "뉴스·이슈", "fit": "운동·건강", "sports": "스포츠", "beauty": "뷰티·패션", "game": "게임", "car": "자동차", "people": "사람·일상"}
COVERAGE = "국가는 검색 지역 설정입니다. 제작자 국적·현지 순위가 아니며, 제한된 검색 표본입니다. 언어는 YouTube 메타데이터 또는 번역 언어 감지 기준입니다."
MESSAGES = {"not_ready": "해외 쇼츠 첫 수집을 준비 중입니다.", "no_api_key": "해외 수집 API 설정을 확인 중입니다.", "collecting": "해외 쇼츠를 수집 중입니다.", "ok": "최근 해외 쇼츠 수집이 완료되었습니다.", "partial": "일부 지역 수집이 지연되어 기존 결과와 함께 표시합니다.", "empty": "이번 수집에서 새 결과를 확보하지 못했습니다.", "error": "최근 수집이 지연되었습니다. 마지막 저장 결과를 표시합니다.", "rate_limited": "YouTube 요청 제한으로 해외 수집을 잠시 쉬고 있습니다.", "quota_cooldown": "YouTube 할당량 제한으로 수집을 잠시 쉬고 있습니다."}


def scalar(qs, name, default=""):
    value = qs.get(name, default)
    if isinstance(value, (tuple, list)):
        value = value[0] if value else default
    return str(value) if value is not None else default


def integer(value, default, low, high):
    try:
        return max(low, min(high, int(value)))
    except (ValueError, TypeError):
        return default


class Overseas:
    def __init__(self, path):
        self.path = Path(path)

    def _connect(self):
        if not self.path.is_file():
            return None
        c = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
        c.row_factory = sqlite3.Row
        return c

    def _status(self, c):
        meta = {r[0]: json.loads(r[1]) for r in c.execute("SELECT key,value FROM meta")} if c else {}
        status = meta.get("status", "not_ready")
        abandoned = status == "collecting" and time.time() - (meta.get("last_run") or 0) > 900
        if abandoned:
            status = "error"
        total = c.execute("SELECT COUNT(*) FROM videos").fetchone()[0] if c else 0
        translated = c.execute("SELECT COUNT(*) FROM videos WHERE translation_status='translated'").fetchone()[0] if c else 0
        last = meta.get("last_success")
        return {"status": status, "message": MESSAGES.get(status, MESSAGES["error"]), "total": total,
                "translated": translated, "last_run": meta.get("last_run"), "last_success": last,
                "stale": bool(last and time.time() - last > 86400), "last_stored": meta.get("last_stored", 0),
                "markets": meta.get("markets", {}), "coverage_note": COVERAGE, "translation_note": "기계 번역입니다. 설명은 원문 설명의 발췌 번역이며 영상 내용을 분석한 요약이 아닙니다."}

    def status(self):
        c = None
        try:
            c = self._connect()
            return self._status(c)
        except (sqlite3.Error, OSError, ValueError):
            return {**self._status(None), "status": "error", "message": MESSAGES["error"]}
        finally:
            if c:
                c.close()

    @staticmethod
    def _item(row, regions):
        d = dict(row)
        try:
            d["tags"] = json.loads(d.get("tags") or "[]")
        except ValueError:
            d["tags"] = []
        d.update({"ch": d.get("channel_id"), "author": d.get("channel_title"), "ch_title": d.get("channel_title"),
                  "upd": d.get("updated_at"), "first_seen": d.get("discovered_at"), "regions": regions,
                  "translation_source": "Google Translate (공개 번역)" if d.get("translation_status") == "translated" else "번역 미제공",
                  "summary_source": "설명 발췌 번역 · 영상 내용 분석 아님", "topic_name": TOPICS.get(d.get("topic"), "기타"),
                  "vph": round((d.get("views") or 0) / max(1, (time.time() - d["pub"]) / 3600), 1) if d.get("pub") else None,
                  "source": "overseas", "url": "https://www.youtube.com/shorts/" + d["id"]})
        return d

    def detail(self, vid):
        c = None
        try:
            c = self._connect()
            if not c:
                return None
            row = c.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone()
            if not row:
                return None
            regions = [r[0] for r in c.execute("SELECT region FROM sightings WHERE video_id=? ORDER BY region", (vid,))]
            return self._item(row, regions)
        except (sqlite3.Error, OSError):
            return None
        finally:
            if c:
                c.close()

    def browse(self, qs):
        limit = integer(scalar(qs, "limit"), 24, 1, 50)
        page = integer(scalar(qs, "page"), 1, 1, 10000)
        filters = {"countries": [{"code": k, "name": v} for k, v in COUNTRIES], "languages": [],
                   "topics": [{"slug": k, "name": v} for k, v in TOPICS.items()]}
        result = {"items": [], "total": 0, "page": page, "pages": 0, "limit": limit, "filters": filters, "meta": self._status(None)}
        c = None
        try:
            c = self._connect()
            if not c:
                return result
            result["meta"] = self._status(c)
            filters["languages"] = [{"code": r[0], "name": LANGUAGES.get(r[0], r[0]), "count": r[1]}
                                    for r in c.execute("SELECT language,COUNT(*) FROM videos GROUP BY language ORDER BY COUNT(*) DESC")]
            clauses, values = ["v.shorts_verified=1"], []
            country = scalar(qs, "country", scalar(qs, "region"))[:8]
            if country:
                clauses.append("EXISTS (SELECT 1 FROM sightings s WHERE s.video_id=v.id AND s.region=?)")
                values.append(country.upper())
            for field, key in (("language", "lang"), ("topic", "topic")):
                val = scalar(qs, key)[:30]
                if val:
                    clauses.append(f"v.{field}=?")
                    values.append(val)
            period = integer(scalar(qs, "period"), 0, 0, 3650)
            if period:
                clauses.append("v.pub>=?")
                values.append(int(time.time()) - period * 86400)
            views = integer(scalar(qs, "views"), 0, 0, 10**12)
            if views:
                clauses.append("v.views>=?")
                values.append(views)
            query = scalar(qs, "q").strip()[:120]
            if query:
                needle = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
                clauses.append("(v.title LIKE ? ESCAPE '\\' OR v.title_ko LIKE ? ESCAPE '\\' OR v.channel_title LIKE ? ESCAPE '\\')")
                values.extend([needle] * 3)
            where = " AND ".join(clauses)
            total = c.execute("SELECT COUNT(*) FROM videos v WHERE " + where, values).fetchone()[0]
            pages = (total + limit - 1) // limit
            page = min(page, max(1, pages))
            sorts = {"views": "v.views DESC", "recent": "v.pub DESC", "found": "v.discovered_at DESC",
                     "vph": "CASE WHEN v.pub IS NULL THEN NULL ELSE v.views * 3600.0 / MAX(3600,unixepoch()-v.pub) END DESC"}
            order = sorts.get(scalar(qs, "sort"), sorts["views"])
            rows = c.execute(f"SELECT v.* FROM videos v WHERE {where} ORDER BY {order},v.id LIMIT ? OFFSET ?", values + [limit, (page - 1) * limit]).fetchall()
            regions = {}
            if rows:
                ids = [r["id"] for r in rows]
                for row in c.execute("SELECT video_id,region FROM sightings WHERE video_id IN (" + ",".join("?" for _ in ids) + ") ORDER BY region", ids):
                    regions.setdefault(row[0], []).append(row[1])
            result.update(items=[self._item(r, regions.get(r["id"], [])) for r in rows], total=total, page=page, pages=pages)
            return result
        except (sqlite3.Error, OSError, ValueError):
            result["meta"].update(status="error", message=MESSAGES["error"])
            return result
        finally:
            if c:
                c.close()
