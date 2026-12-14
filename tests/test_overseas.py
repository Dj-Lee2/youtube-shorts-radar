"""International provenance, collection filtering, failure and query boundaries."""
import importlib.util
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collector"))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


collector = load("overseas_collector", ROOT / "collector/overseas.py")
server = load("overseas_server", ROOT / "server/overseas.py")


def video(vid="abcdefghijk", **extra):
    return {"id": vid, "title": "Funny cat", "length": 45, "language": "unknown", "language_source": "unknown",
            "author": "Animals", "channel_id": "channel", "channel_country": None, "desc": "A cat jumps",
            "published": "2026-11-12T00:00:00Z", "views": 100000, "likes": 100, "keywords": ["cat"], **extra}


def tr(text):
    return ("웃긴 고양이" if text == "Funny cat" else "고양이가 뛰어오릅니다", "en")


def test_region_is_not_language_or_nationality_and_real_translation(tmp_path):
    path = tmp_path / "overseas.db"
    c = collector.connect(path)
    collector.store_video(c, video(), [("JP", "猫")], int(time.time()), tr)
    c.close()
    item = server.Overseas(path).detail("abcdefghijk")
    assert item["regions"] == ["JP"]
    assert item["language"] == "en"
    assert item["language_source"] == "translation_detected"
    assert item["channel_country"] is None
    assert item["title_ko"] == "웃긴 고양이"
    assert item["summary_ko"] == "고양이가 뛰어오릅니다"
    assert "분석 아님" in item["summary_source"]


def test_translation_failure_is_honest_and_retryable(tmp_path):
    c = collector.connect(tmp_path / "overseas.db")
    collector.store_video(c, video(), [("US", "cat")], 10, lambda _: ("", "unknown"))
    first = dict(c.execute("SELECT * FROM videos").fetchone())
    assert first["translation_status"] == "unavailable"
    assert first["title_ko"] == first["summary_ko"] == ""
    assert first["language"] == "unknown"
    collector.store_video(c, video(), [("JP", "猫")], 20, tr)
    second = dict(c.execute("SELECT * FROM videos").fetchone())
    assert second["translation_status"] == "translated"
    assert second["discovered_at"] == 10
    assert c.execute("SELECT COUNT(*) FROM sightings").fetchone()[0] == 2
    c.close()


def test_official_audio_language_takes_priority(tmp_path):
    c = collector.connect(tmp_path / "overseas.db")
    collector.store_video(c, video(language="ja", language_source="api_audio"), [("US", "cat")], 10, tr)
    row = c.execute("SELECT language,language_source FROM videos").fetchone()
    assert tuple(row) == ("ja", "api_audio")
    c.close()


def test_domestic_live_and_long_video_rejected(tmp_path):
    c = collector.connect(tmp_path / "overseas.db")
    for extra in [{"title": "고양이가 웃겨요"}, {"language": "ko"}, {"channel_country": "KR"}, {"length": 181}, {"length": 0}, {"live": True}, {"gone": True}]:
        assert not collector.store_video(c, video(**extra), [("US", "cat")], 10, tr)
    assert not collector.store_video(c, video(), [("US", "cat")], 10, lambda _: ("고양이", "ko"))
    assert c.execute("SELECT COUNT(*) FROM videos").fetchone()[0] == 0
    c.close()


def test_browse_filters_pagination_and_escape(tmp_path):
    path = tmp_path / "overseas.db"
    c = collector.connect(path)
    for i in range(5):
        collector.store_video(c, video(vid=f"samplevid{i:02d}", views=i*10000, title="100% cat" if i == 0 else "Funny cat"), [("JP" if i % 2 else "US", "cat")], int(time.time()), tr)
    c.close()
    api = server.Overseas(path)
    result = api.browse({"country": ["US"], "views": ["10000"], "limit": ["1"], "page": ["2"], "sort": ["views"]})
    assert result["total"] == 2 and result["pages"] == 2
    assert result["items"][0]["views"] == 20000
    assert api.browse({"q": ["%"]})["total"] == 1
    assert api.browse({"country": ["' OR 1=1 --"]})["total"] == 0
    assert api.browse({"lang": ["en"]})["total"] == 5
    assert api.browse({"page": ["999"], "limit": ["2"]})["page"] == 3
    assert api.browse({"topic": ["animal"]})["total"] == 5
    assert api.browse({"sort": ["vph"]})["items"]


def test_missing_database_not_created_by_api(tmp_path):
    path = tmp_path / "missing.db"
    api = server.Overseas(path)
    assert api.browse({})["meta"]["status"] == "not_ready"
    assert api.status()["total"] == 0
    assert api.detail("abcdefghijk") is None
    assert not path.exists()


def test_duration_candidate_requires_short_verification(tmp_path, monkeypatch):
    class FakeYT:
        _conn = None
        def __init__(self, *args):
            pass
        def search_shorts(self, *args, **kwargs):
            return [{"id": "longwatch01", "maybe": True}, {"id": "abcdefghijk", "maybe": False}]
        def is_short(self, vid):
            return False
    class FakeAPI:
        calls = 0
        def __init__(self, key):
            pass
    seen = []
    def meta(api, ids):
        seen.extend(ids)
        return {vid: video(vid) for vid in ids}
    monkeypatch.setattr(collector, "LocalizedYT", FakeYT)
    monkeypatch.setattr(collector, "YTAPI", FakeAPI)
    monkeypatch.setattr(collector, "metadata", meta)
    original_store = collector.store_video
    monkeypatch.setattr(collector, "store_video", lambda c, v, s, n: original_store(c, v, s, n, tr))
    result = collector.collect(tmp_path / "overseas.db", "unused", markets=["US"])
    assert result["stored"] == 1
    assert seen == ["abcdefghijk"]


def test_no_key_and_quota_failures_preserve_previous_data(tmp_path, monkeypatch):
    path = tmp_path / "overseas.db"
    c = collector.connect(path)
    collector.store_video(c, video(), [("US", "cat")], int(time.time()), tr)
    c.close()
    assert collector.collect(path, "")["status"] == "no_api_key"
    assert server.Overseas(path).detail("abcdefghijk")
    class FakeYT:
        _conn = None
        def __init__(self, *args):
            pass
        def search_shorts(self, *args, **kwargs):
            return [{"id": "abcdefghijk"}]
    def quota(*args):
        raise collector.QuotaExceeded("redacted")
    monkeypatch.setattr(collector, "LocalizedYT", FakeYT)
    monkeypatch.setattr(collector, "metadata", quota)
    assert collector.collect(path, "unused", markets=["US"])["status"] == "quota_cooldown"
    assert server.Overseas(path).detail("abcdefghijk")


def test_localized_client_does_not_mutate_global_context(monkeypatch):
    captured = []
    monkeypatch.setattr(collector.YT, "_post", lambda self, ep, body: captured.append(body))
    collector.LocalizedYT("JP", "ja")._post("search", {"query": "猫"})
    assert captured[0]["context"]["client"]["gl"] == "JP"
    assert captured[0]["context"]["client"]["hl"] == "ja"
    assert collector.CLIENT["gl"] == "KR"


def test_description_change_refreshes_translation(tmp_path):
    c = collector.connect(tmp_path / "overseas.db")
    collector.store_video(c, video(), [("US", "cat")], 10, tr)
    calls = []
    def changed(text):
        calls.append(text)
        return ("새 설명" if text == "New description" else "웃긴 고양이", "en")
    collector.store_video(c, video(desc="New description"), [("US", "cat")], 20, changed)
    assert "New description" in calls
    assert c.execute("SELECT summary_ko FROM videos").fetchone()[0] == "새 설명"
    c.close()


def test_domestic_quota_cooldown_respected_readonly(tmp_path):
    import json
    path = tmp_path / "domestic.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE state(key PRIMARY KEY,value)")
    c.execute("INSERT INTO state VALUES('api_rest_until',?)", (json.dumps(int(time.time())+100),))
    c.commit()
    c.close()
    assert collector.domestic_quota_paused(path, int(time.time()))
    result = collector.collect(tmp_path / "overseas.db", "unused", domestic_db=path)
    assert result["status"] == "quota_cooldown"
    assert server.Overseas(tmp_path / "overseas.db").status()["status"] == "quota_cooldown"


def test_translation_excludes_hashtags_not_original_title(tmp_path):
    c = collector.connect(tmp_path / "overseas.db")
    calls = []
    def translation(text):
        calls.append(text)
        return ("웃긴 고양이", "en")
    collector.store_video(c, video(title="Funny cat #shorts #cat", desc="A jumping cat #shorts"), [("US", "cat")], 10, translation)
    assert calls == ["Funny cat", "A jumping cat"]
    assert c.execute("SELECT title FROM videos").fetchone()[0] == "Funny cat #shorts #cat"
    c.close()


def test_sparse_market_falls_back_and_reports_coverage(tmp_path, monkeypatch):
    class FakeYT:
        _conn = None
        def __init__(self, *args):
            self.calls = 0
        def search_shorts(self, query, params, pages):
            self.calls += 1
            return [] if self.calls == 1 else [{"id": "abcdefghijk"}]
    class FakeAPI:
        calls = 0
        def __init__(self, key):
            pass
    monkeypatch.setattr(collector, "LocalizedYT", FakeYT)
    monkeypatch.setattr(collector, "YTAPI", FakeAPI)
    monkeypatch.setattr(collector, "metadata", lambda api, ids: {v: video(v) for v in ids})
    original = collector.store_video
    monkeypatch.setattr(collector, "store_video", lambda c, v, s, n: original(c, v, s, n, tr))
    result = collector.collect(tmp_path / "overseas.db", "unused", markets=["US"])
    assert result["stored"] == 1
    assert result["markets"]["US"]["stored"] == 1
    assert result["status"] == "ok"


def test_summary_failure_retries_without_retranslating_title(tmp_path):
    c = collector.connect(tmp_path / "overseas.db")
    collector.store_video(c, video(), [("US", "cat")], 10,
                          lambda text: ("웃긴 고양이", "en") if text == "Funny cat" else ("", "unknown"))
    assert c.execute("SELECT summary_ko FROM videos").fetchone()[0] == ""
    calls = []
    def retry(text):
        calls.append(text)
        return "고양이가 뛰어오릅니다", "en"
    collector.store_video(c, video(), [("US", "cat")], 20, retry)
    assert calls == ["A cat jumps"]
    assert tuple(c.execute("SELECT title_ko,summary_ko FROM videos").fetchone()) == ("웃긴 고양이", "고양이가 뛰어오릅니다")
    c.close()


def test_public_rate_limit_stops_all_markets_and_persists_cooldown(tmp_path, monkeypatch):
    calls = []
    class FakeYT:
        _conn = None
        def __init__(self, region, *args):
            calls.append(region)
        def search_shorts(self, *args, **kwargs):
            raise collector.RateLimited("429")
    monkeypatch.setattr(collector, "LocalizedYT", FakeYT)
    monkeypatch.setattr(collector, "metadata", lambda *args: (_ for _ in ()).throw(AssertionError("no hydrate after 429")))
    path = tmp_path / "overseas.db"
    result = collector.collect(path, "unused", markets=["US", "JP"])
    assert calls == ["US"]
    assert result["status"] == "rate_limited" and result["stored"] == 0
    assert result["markets"]["US"]["attempted"]
    assert not result["markets"]["JP"]["attempted"]
    assert collector.collect(path, "unused", markets=["US", "JP"])["status"] == "rate_limited"
    assert calls == ["US"]


def test_domestic_public_cooldown_and_abandoned_run(tmp_path):
    import json
    path = tmp_path / "domestic.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE state(key PRIMARY KEY,value)")
    c.execute("INSERT INTO state VALUES('cooldown_until',?)", (json.dumps(int(time.time())+100),))
    c.commit()
    c.close()
    assert collector.domestic_quota_paused(path, int(time.time()))
    path = tmp_path / "overseas.db"
    c = collector.connect(path)
    collector.set_meta(c, "status", "collecting")
    collector.set_meta(c, "last_run", int(time.time()) - 1800)
    c.close()
    result = server.Overseas(path).status()
    assert result["status"] == "error" and not result["stale"]


def test_translation_429_cools_down_without_more_requests(monkeypatch):
    calls = []
    class FakeConnection:
        def __init__(self, *args, **kwargs):
            calls.append(1)
        def request(self, *args, **kwargs):
            pass
        def getresponse(self):
            return self
        status = 429
        def read(self, *args):
            return b""
        def close(self):
            pass
    monkeypatch.setattr(collector, "_TRANSLATION_REST_UNTIL", 0)
    monkeypatch.setattr(collector, "_TRANSLATION_LAST_REQUEST", 0)
    monkeypatch.setattr(collector.http.client, "HTTPSConnection", FakeConnection)
    assert collector.translate("title") == ("", "unknown")
    assert collector.translate("next title") == ("", "unknown")
    assert calls == [1]


def test_deadline_before_hydration_reports_partial(tmp_path, monkeypatch):
    clock = [0]
    calls = []
    class FakeYT:
        _conn = None
        def __init__(self, *args):
            pass
        def search_shorts(self, *args, **kwargs):
            calls.append(1)
            clock[0] = 100
            return [{"id": "abcdefghijk"}]
    monkeypatch.setattr(collector.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(collector, "LocalizedYT", FakeYT)
    monkeypatch.setattr(collector, "metadata", lambda *args: (_ for _ in ()).throw(AssertionError("no hydrate after deadline")))
    result = collector.collect(tmp_path / "overseas.db", "unused", markets=["US"], deadline_seconds=30, max_videos=16)
    assert result["status"] == "partial" and "time_budget" in result["errors"]
    assert calls == [1]
