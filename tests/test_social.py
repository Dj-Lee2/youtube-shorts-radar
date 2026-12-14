"""Social corpus contracts against real actor-shaped public metadata."""
import importlib.util
import json
import sqlite3
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("social_server", ROOT / "server/social.py")
social = importlib.util.module_from_spec(spec)
spec.loader.exec_module(social)


def ig(**values):
    # Fields and combined-count relationship copied from an actual sampled Reel.
    return {"type": "Video", "productType": "clips", "shortCode": "Dfpqupch702", "caption": "DIY lifehacks #diy", "ownerUsername": "lifehackerin", "ownerFullName": "Lifehackerin", "videoPlayCount": 364323, "igPlayCount": 237163, "fbPlayCount": 127160, "timestamp": "2026-11-12T18:10:05.000Z", "videoDuration": 17.280000686645508, "likesCount": 3418, "commentsCount": 713, "displayUrl": "https://scontent-arn2-1.cdninstagram.com/v/photo.jpg?sig=public", "hashtags": ["diy", "lifehacks"], **values}


def tt(**values):
    return {"id": "7123456789012345678", "text": "A cat #cat", "createTime": 1794499200, "playCount": 10000, "diggCount": 200, "commentCount": 11, "authorMeta": {"name": "example.cat", "nickName": "Cat videos"}, "videoMeta": {"duration": 42, "coverUrl": "https://p16-sign.tiktokcdn-us.com/cover.jpg"}, "hashtags": [{"name": "cat"}], **values}


def test_instagram_real_schema_does_not_conflate_facebook():
    item = social.normalize("instagram", ig(), 100, "lifehacks")
    assert item["id"] == "ig:Dfpqupch702"
    assert item["url"] == "https://www.instagram.com/reel/Dfpqupch702/"
    assert item["views"] == 237163 != 364323
    assert item["metric_source"] == "igPlayCount"
    assert item["pub"] == 1794507005
    assert item["source"] == "social"
    assert item["language"] == "unknown"
    assert item["title_ko"] == ""


def test_instagram_fallback_is_explicit_and_long_reels_allowed():
    item = social.normalize("instagram", ig(igPlayCount=None, videoDuration=240))
    assert item["views"] == 364323
    assert "Facebook" in item["metric_note"]
    assert item["dur"] == 240


@pytest.mark.parametrize("change", [{"type": "Image"}, {"productType": "feed"}, {"shortCode": "../evil"}, {"shortCode": "abc"}, {"productType": None}])
def test_reject_non_reels_invalid_ids(change):
    assert social.normalize("instagram", ig(**change)) is None


@pytest.mark.parametrize("value", [None, -1, "hidden", float("inf"), float("nan"), True])
def test_missing_and_invalid_metrics_never_become_zero(value):
    item = social.normalize("instagram", ig(igPlayCount=value, videoPlayCount=value, likesCount=value, commentsCount=value))
    assert item["views"] is item["likes"] is item["comments"] is None


def test_real_zero_retained():
    assert social.normalize("instagram", ig(igPlayCount=0))["views"] == 0


def test_tiktok_shape_and_canonical_url():
    item = social.normalize("tiktok", tt(webVideoUrl="javascript:alert(1)"), 123, "cat")
    assert item["id"] == "tt:7123456789012345678"
    assert item["url"] == "https://www.tiktok.com/@example.cat/video/7123456789012345678"
    assert item["views"] == 10000 and item["tags"] == ["cat"]


@pytest.mark.parametrize("change", [{"isSlideshow": True}, {"imagePost": {"images": ["x"]}}, {"videoMeta": {}}, {"videoMeta": {"duration": 0}}, {"authorMeta": {"name": "@evil/path"}}, {"id": "x"}])
def test_tiktok_photo_bad_id_or_unsafe_author_rejected(change):
    assert social.normalize("tiktok", tt(**change)) is None


@pytest.mark.parametrize("url", ["javascript:alert(1)", "http://p16.tiktokcdn.com/a", "https://tiktokcdn.com.evil.test/a", "https://evil.test@cdninstagram.com/a", "https://127.0.0.1/a", "https://cdninstagram.com:444/a", "https://cdninstagram.com:evil/a"])
def test_thumbnail_allowlist(url):
    assert social.safe_thumbnail(url) == ""


def test_upsert_dedup_first_seen_and_translation_retention(tmp_path):
    db = tmp_path / "social.db"
    item = social.normalize("instagram", ig(), 100)
    item.update(title_ko="생활 꿀팁", summary_ko="설명 발췌", language="de", language_source="translation_detected", topic="life", translation_status="translated")
    assert social.upsert_batch(db, [item, item], "instagram", observed_at=100)["stored"] == 1
    item = social.normalize("instagram", ig(igPlayCount=250000), 200)
    social.upsert_batch(db, [item], "instagram", observed_at=200)
    result = social.Social(db).detail(item["id"])
    assert result["discovered_at"] == 100 and result["updated_at"] == 200
    assert result["views"] == 250000 and result["title_ko"] == "생활 꿀팁"
    assert result["language"] == "de"
    item = social.normalize("instagram", ig(caption="new caption"), 300)
    social.upsert_batch(db, [item], "instagram", observed_at=300)
    assert social.Social(db).detail(item["id"])["title_ko"] == ""


def test_failure_and_empty_preserve_old_rows(tmp_path):
    db = tmp_path / "social.db"
    social.upsert_batch(db, [social.normalize("instagram", ig())], "instagram", observed_at=100)
    social.set_status(db, "instagram", "error", observed_at=200, message="SECRET provider error")
    api = social.Social(db)
    status = api.status()
    assert status["total"] == 1 and status["platforms"]["instagram"]["last_success"] == 100
    assert status["platforms"]["instagram"]["stale"] is True
    assert "SECRET" not in json.dumps(status)
    social.upsert_batch(db, [], "instagram", observed_at=300)
    assert api.status()["platforms"]["instagram"]["status"] == "empty"
    assert len(api.browse({"platform": ["instagram"]})["items"]) == 1


def test_readonly_missing_and_corrupt_database(tmp_path):
    path = tmp_path / "missing.db"
    api = social.Social(path)
    assert api.status()["total"] == 0 and not path.exists()
    assert api.detail("ig:Dfpqupch702") is None
    assert api.browse({"platform": "instagram"})["total"] == 0
    path.write_text("not SQLite")
    assert api.status()["platforms"]["instagram"]["status"] == "error"
    assert api.browse({"platform": "instagram"})["error"] == "unavailable"


def test_platform_boundaries_literal_query_and_null_filter(tmp_path):
    db = tmp_path / "social.db"
    now = int(time.time())
    first = social.normalize("instagram", ig(caption="100%_useful <script>x</script>", igPlayCount=0), now)
    first["topic"] = "life"
    first["pub"] = now  # Keep period-filter fixture current.
    second = social.normalize("instagram", ig(shortCode="ABCDEFghijk", caption="ordinary", igPlayCount=None, videoPlayCount=None), now)
    second["pub"] = now - 100 * 86400
    social.upsert_batch(db, [first, second], "instagram", observed_at=now)
    social.upsert_batch(db, [social.normalize("tiktok", tt())], "tiktok")
    api = social.Social(db)
    assert api.browse({})["error"] == "platform_required"
    assert api.browse({"platform": "all"})["items"] == []
    assert api.browse({"platform": ["instagram"], "q": ["%_"]})["total"] == 1
    assert api.browse({"platform": "instagram", "q": "' OR 1=1 --"})["total"] == 0
    assert api.browse({"platform": "instagram", "minviews": "0"})["total"] == 1
    assert api.browse({"platform": "instagram", "topic": "life"})["total"] == 1
    assert api.browse({"platform": "instagram", "period": "7"})["total"] == 1
    assert api.browse({"platform": "tiktok"})["total"] == 1
    data = api.browse({"platform": "instagram", "limit": "10000", "page": "9999", "sort": "views; DROP TABLE videos"})
    assert data["limit"] == 50 and data["page"] == 1 and data["total"] == 2
    # API keeps text as data. Rendering layer must escape it, not insert HTML.
    assert "<script>" in api.detail(first["id"])["title"]
    assert api.detail("ig:x' OR 1=1") is None


def test_tampered_canonical_record_rejected(tmp_path):
    item = social.normalize("instagram", ig())
    item["url"] = "javascript:alert(1)"
    result = social.upsert_batch(tmp_path / "social.db", [item, None], "instagram")
    assert result == {"stored": 0, "rejected": 2, "total": 0}


def test_transaction_rolls_back_batch_on_error(tmp_path):
    db = tmp_path / "social.db"
    first = social.normalize("instagram", ig())
    social.upsert_batch(db, [first], "instagram", observed_at=100)
    good = social.normalize("instagram", ig(shortCode="NEWNEWnew12"))
    broken = social.normalize("instagram", ig(shortCode="BROKENnew12"))
    broken["title"] = {"invalid": "database value"}
    with pytest.raises(sqlite3.Error):
        social.upsert_batch(db, [good, broken], "instagram", observed_at=200)
    assert social.Social(db).status()["total"] == 1
    assert social.Social(db).detail(first["id"])["updated_at"] == 100


def test_partial_translation_refresh_retains_summary(tmp_path):
    db = tmp_path / "social.db"
    first = social.normalize("tiktok", tt(textLanguage="en"))
    assert first["language_source"] == "provider_caption_language"
    first.update(title_ko="고양이", summary_ko="고양이 설명", translation_status="translated")
    social.upsert_batch(db, [first], "tiktok")
    second = social.normalize("tiktok", tt(textLanguage="en"))
    second.update(title_ko="새로운 고양이", translation_status="translated")
    social.upsert_batch(db, [second], "tiktok")
    assert social.Social(db).detail(first["id"])["summary_ko"] == "고양이 설명"


def test_abandoned_collection_reports_error_without_deleting(tmp_path):
    db = tmp_path / "social.db"
    social.upsert_batch(db, [social.normalize("instagram", ig())], "instagram", observed_at=100)
    social.set_status(db, "instagram", "collecting", observed_at=200)
    status = social.Social(db).status()["platforms"]["instagram"]
    assert status["status"] == "error" and status["total"] == 1


def test_combined_ig_metric_label_is_not_instagram_only(tmp_path):
    db = tmp_path / "social.db"
    item = social.normalize("instagram", ig(igPlayCount=None))
    social.upsert_batch(db, [item], "instagram")
    data = social.Social(db).detail(item["id"])
    assert data["metric_name"] == "제공 재생 수"
    assert "Facebook" in data["metric_note"]
