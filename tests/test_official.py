"""Official path tests use deterministic fixtures, never live API requests."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collector"))
import official as o

NOW = 1800000000
VID = "abcdefghijk"


def item(vid=VID, **parts):
    return {"id": vid, "snippet": {"channelId": "UC_one", "title": "Original", "description": "Full description", "publishedAt": "2026-11-01T01:00:00Z", "tags": ["one"], "categoryId": "27", "thumbnails": {"high": {"url": "https://i.ytimg.com/a.jpg"}}}, "contentDetails": {"duration": "PT1M"}, "statistics": {"viewCount": "100", "likeCount": "10", "commentCount": "2"}, "status": {"privacyStatus": "public", "uploadStatus": "processed", "madeForKids": False}, **parts}


def channel():
    return {"id": "UC_one", "snippet": {"title": "Channel", "description": "About"}, "statistics": {"subscriberCount": "12", "hiddenSubscriberCount": False}}


class FixtureAPI:
    def __init__(self, videos=None, channels=None):
        self.videos = [item()] if videos is None else videos
        self.channels = [channel()] if channels is None else channels
        self.calls = []

    def get(self, endpoint, params):
        self.calls.append((endpoint, params))
        return {"items": self.videos if endpoint == "videos" else self.channels if endpoint == "channels" else [{"id": {"videoId": VID}}]}


def populated(tmp_path):
    c = o.connect(tmp_path / "official.db")
    o.refresh(c, FixtureAPI(), [VID], NOW, "KR")
    return c


def test_key_missing_never_falls_back(tmp_path):
    with pytest.raises(o.CollectionError, match="no fallback"):
        o.API("", o.Budget(tmp_path / "budget"))


def test_quota_seed_required_and_reservation_precedes_transport(tmp_path):
    budget = o.Budget(tmp_path / "budget", now=NOW)
    calls = []
    api = o.API("dummy", budget, lambda *args: calls.append(args))
    with pytest.raises(o.QuotaStop, match="unseeded"):
        api.get("search", {})
    assert calls == []
    budget.seed(7900)
    def fail(*args):
        assert budget.status()["used"] == 8000
        raise RuntimeError("fixture")
    api.transport = fail
    with pytest.raises(RuntimeError):
        api.get("search", {})
    with pytest.raises(o.QuotaStop):
        api.get("videos", {})
    assert budget.status()["used"] == 8000
    budget.seed(0)
    assert budget.status()["used"] == 8000


def test_quota_concurrent_reservations_never_overrun(tmp_path):
    budget = o.Budget(tmp_path / "budget", now=NOW)
    budget.seed(7995)
    def reserve(_):
        try:
            budget.reserve("videos")
            return True
        except o.QuotaStop:
            return False
    with ThreadPoolExecutor(max_workers=10) as pool:
        result = list(pool.map(reserve, range(30)))
    assert sum(result) == 5
    assert o.Budget(tmp_path / "budget", now=NOW).status()["used"] == 8000


def test_daily_search_ceiling_pacific_day_and_block(tmp_path):
    # UTC midnight is not the Pacific reset (winter PST).
    before = datetime.fromisoformat("2026-11-15T07:59:59+00:00").timestamp()
    budget = o.Budget(tmp_path / "budget", now=before)
    budget.seed(0)
    for _ in range(48):
        budget.reserve("search")
    with pytest.raises(o.QuotaStop):
        budget.reserve("search")
    budget.reserve("videos")
    budget.block()
    budget.seed(0)  # cannot undo block
    with pytest.raises(o.QuotaStop):
        budget.reserve("videos")
    assert budget.status()["day"] == "2026-11-14"
    tomorrow = o.Budget(tmp_path / "budget", now=before + 2)
    tomorrow.reserve("search")
    assert tomorrow.status()["used"] == 100
    assert tomorrow.status()["day"] == "2026-11-15"


def test_full_refresh_all_fields_and_nullable_values(tmp_path):
    c = populated(tmp_path)
    newer = item(snippet={"channelId": "UC_one", "title": "Changed", "description": "", "tags": [], "categoryId": "1", "publishedAt": "2026-11-02T00:00:00Z"}, statistics={}, status={"privacyStatus": "public", "uploadStatus": "processed"}, contentDetails={"duration": "PT2M"})
    ch = channel()
    ch["statistics"] = {"hiddenSubscriberCount": True, "subscriberCount": "999"}
    o.refresh(c, FixtureAPI([newer], [ch]), [VID], NOW + 50, "JP")
    row = dict(c.execute("SELECT * FROM videos").fetchone())
    assert row["title"] == "Changed" and row["description"] == ""
    assert row["views"] is None and row["likes"] is None and row["comment_count"] is None
    assert row["thumb_url"] == "" and row["made_for_kids"] is None
    assert row["duration"] == 120 and json.loads(row["tags"]) == []
    assert json.loads(row["markets"]) == ["JP", "KR"]
    assert row["fetched_at"] == NOW + 50 and row["source"] == o.SOURCE
    assert c.execute("SELECT subscriber_count FROM channels").fetchone()[0] is None


@pytest.mark.parametrize("video", [None, item(status={"privacyStatus": "private", "uploadStatus": "processed"}), item(contentDetails={"duration": "PT181S"}), item(contentDetails={"duration": "PT0S"}), item(status={}), item(snippet={"channelId": "UC_one", "liveBroadcastContent": "live"})])
def test_missing_private_ineligible_purge_all_copies(tmp_path, video):
    c = populated(tmp_path)
    o.refresh(c, FixtureAPI([] if video is None else [video]), [VID], NOW + 1)
    assert c.execute("SELECT count(*) FROM videos").fetchone()[0] == 0
    assert c.execute("SELECT count(*) FROM snapshots").fetchone()[0] == 0
    assert c.execute("SELECT id FROM tombstones").fetchone()[0] == VID


def test_missing_channel_deletes_related_video(tmp_path):
    c = populated(tmp_path)
    o.refresh(c, FixtureAPI(channels=[]), [VID], NOW + 1)
    assert c.execute("SELECT count(*) FROM videos").fetchone()[0] == 0
    assert c.execute("SELECT count(*) FROM channels").fetchone()[0] == 0


def test_strict_ttl_and_deleted_snapshot_purge(tmp_path):
    c = populated(tmp_path)
    c.execute("INSERT INTO snapshots VALUES(?,?,?)", ("orphan", NOW, 10))
    o.purge(c, NOW + o.TTL - 1)
    assert c.execute("SELECT count(*) FROM videos").fetchone()[0] == 1
    assert c.execute("SELECT count(*) FROM snapshots").fetchone()[0] == 1
    o.purge(c, NOW + o.TTL)
    assert c.execute("SELECT count(*) FROM videos").fetchone()[0] == 0
    assert c.execute("SELECT count(*) FROM channels").fetchone()[0] == 0
    assert c.execute("SELECT count(*) FROM snapshots").fetchone()[0] == 0


def test_stats_history_expires_even_when_video_refreshed(tmp_path):
    c = populated(tmp_path)
    o.refresh(c, FixtureAPI(), [VID], NOW + o.TTL - 1)
    o.purge(c, NOW + o.TTL)
    assert c.execute("SELECT count(*) FROM snapshots").fetchone()[0] == 1
    assert c.execute("SELECT ts FROM snapshots").fetchone()[0] == NOW + o.TTL - 1


def test_purge_even_when_network_fails_and_refresh_has_priority(tmp_path):
    c = populated(tmp_path)
    api = FixtureAPI()
    o.collect(c, api, NOW + 86401)
    assert api.calls[0][0] == "videos"
    assert api.calls[2][0] == "search"
    search = api.calls[2][1]
    assert search["type"] == "video" and search["videoDuration"] == "short"
    assert search["regionCode"] == "KR"
    class Failing:
        def get(self, *args):
            raise o.QuotaStop("fixture")
    with pytest.raises(o.QuotaStop):
        o.collect(c, Failing(), NOW + 86401 + o.TTL)
    assert c.execute("SELECT count(*) FROM videos").fetchone()[0] == 0


def test_atomic_export_drops_expired_data_and_marks_source(tmp_path):
    c = populated(tmp_path)
    out = tmp_path / "serve.db"
    o.export(c, out, NOW)
    with sqlite3.connect(out) as old:
        assert old.execute("SELECT count(*) FROM videos").fetchone()[0] == 1
        o.export(c, out, NOW + o.TTL)
        # Existing readers hold a consistent old inode, server TTL still required.
        assert old.execute("SELECT count(*) FROM videos").fetchone()[0] == 1
    with sqlite3.connect(out) as new:
        assert new.execute("SELECT count(*) FROM videos").fetchone()[0] == 0
        assert json.loads(new.execute("SELECT value FROM meta WHERE key='source'").fetchone()[0]) == o.SOURCE
    with pytest.raises(ValueError):
        o.export(c, tmp_path / "official.db", NOW + o.TTL)


def test_nonofficial_future_rows_fail_closed(tmp_path):
    c = populated(tmp_path)
    c.execute("UPDATE videos SET source='scraped'")
    o.purge(c, NOW)
    assert not c.execute("SELECT 1 FROM videos").fetchone()
    o.refresh(c, FixtureAPI(), [VID], NOW + 1)
    o.purge(c, NOW)
    assert not c.execute("SELECT 1 FROM videos").fetchone()


def test_cli_purges_before_missing_key(tmp_path, monkeypatch, capsys):
    c = populated(tmp_path)
    c.execute("UPDATE videos SET fetched_at=1")
    c.commit()
    c.close()
    monkeypatch.delenv("RADAR_YT_API_KEY", raising=False)
    assert o.main(["--db", str(tmp_path / "official.db"), "--quota-db", str(tmp_path / "quota"), "cycle"]) == 2
    with sqlite3.connect(tmp_path / "official.db") as c:
        assert c.execute("SELECT count(*) FROM videos").fetchone()[0] == 0
    assert "no fallback" in capsys.readouterr().out


def test_official_collector_has_no_unofficial_fallback():
    # Scheduler mode isolation is exercised through real shell dispatch in
    # test_private_collection.py; the official collector itself remains isolated.
    source = (ROOT / "collector/official.py").read_text()
    assert "import yt" not in source and "YT(" not in source


def test_storage_bound_and_tombstone_ttl(tmp_path, monkeypatch):
    c = populated(tmp_path)
    monkeypatch.setattr(o, "MAX_VIDEOS", 2)
    o.refresh(c, FixtureAPI([item("ABCDEFGHIJK"), item("01234567890")]), ["ABCDEFGHIJK", "01234567890"], NOW + 1, "US")
    o.purge(c, NOW + 1)
    assert c.execute("SELECT count(*) FROM videos").fetchone()[0] == 2
    assert c.execute("SELECT count(*) FROM snapshots").fetchone()[0] == 2
    assert c.execute("SELECT reason FROM tombstones WHERE id=?", (VID,)).fetchone()[0] == "cache_limit"
    o.purge(c, NOW + 1 + o.TTL)
    assert not c.execute("SELECT 1 FROM tombstones WHERE id=?", (VID,)).fetchone()


def test_deletions_persist_if_channel_refresh_fails(tmp_path):
    c = populated(tmp_path)
    class FailedChannel(FixtureAPI):
        def get(self, endpoint, params):
            if endpoint == "channels":
                raise o.CollectionError("unavailable")
            return {"items": [item("ABCDEFGHIJK")]}
    with pytest.raises(o.CollectionError):
        o.refresh(c, FailedChannel(), [VID, "ABCDEFGHIJK"], NOW + 1)
    with sqlite3.connect(tmp_path / "official.db") as second:
        assert not second.execute("SELECT 1 FROM videos WHERE id=?", (VID,)).fetchone()
        assert second.execute("SELECT reason FROM tombstones WHERE id=?", (VID,)).fetchone()[0] == "unavailable"
