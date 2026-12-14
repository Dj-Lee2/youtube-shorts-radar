"""No live Actor calls: verify free-only gates and crash-safe launch semantics."""
import copy
import importlib.util
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("social_collector", ROOT / "collector/social_collect.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def account_data():
    now = datetime.now(timezone.utc)
    cycle = {"startAt": (now - timedelta(days=1)).isoformat(), "endAt": (now + timedelta(days=29)).isoformat()}
    return [
        {"plan": {"tier": "FREE", "monthlyBasePriceUsd": 0, "monthlyUsageCreditsUsd": 5, "isEnabled": True}, "isPaying": False},
        {"monthlyUsageCycle": cycle, "limits": {"maxMonthlyUsageUsd": 5}, "current": {"monthlyUsageUsd": 0.2, "activeActorJobCount": 0}},
        {"usageCycle": copy.deepcopy(cycle), "totalUsageCreditsUsdAfterVolumeDiscount": 0.3},
    ]


def mutate(data, path, value):
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value


@pytest.mark.parametrize("path,value", [
    ((0, "plan", "tier"), "STARTER"),
    ((0, "plan", "monthlyBasePriceUsd"), 1),
    ((0, "plan", "monthlyBasePriceUsd"), None),
    ((0, "plan", "monthlyBasePriceUsd"), float("nan")),
    ((0, "plan", "monthlyUsageCreditsUsd"), None),
    ((0, "plan", "monthlyUsageCreditsUsd"), float("inf")),
    ((0, "plan", "isEnabled"), False),
    ((0, "plan", "isEnabled"), 1),
    ((0, "isPaying"), True),
    ((0, "isPaying"), None),
    ((1, "current", "activeActorJobCount"), 1),
    ((1, "current", "activeActorJobCount"), None),
    ((1, "current", "monthlyUsageUsd"), -1),
    ((1, "current", "monthlyUsageUsd"), "0"),
    ((1, "limits", "maxMonthlyUsageUsd"), False),
    ((2, "totalUsageCreditsUsdAfterVolumeDiscount"), None),
    ((2, "totalUsageCreditsUsdAfterVolumeDiscount"), float("nan")),
    ((2, "usageCycle", "endAt"), "wrong"),
])
def test_free_guard_fail_closed(path, value):
    data = account_data()
    mutate(data, path, value)
    with pytest.raises(m.BudgetGuard):
        m.free_guard(*data, 0.5)


def test_missing_and_stale_cycle_rejected():
    with pytest.raises(m.BudgetGuard):
        m.free_guard({}, {}, {}, .5)
    data = account_data()
    with pytest.raises(m.BudgetGuard, match="inactive_usage_cycle"):
        m.free_guard(*data, .5, now=0)


def test_guard_uses_lower_allowance_higher_usage_and_buffer():
    data = account_data()
    assert m.free_guard(*data, .5) == 4.7
    data[1]["limits"]["maxMonthlyUsageUsd"] = 1
    data[2]["totalUsageCreditsUsdAfterVolumeDiscount"] = .401
    with pytest.raises(m.BudgetGuard, match="insufficient"):
        m.free_guard(*data, .5)
    data[2]["totalUsageCreditsUsdAfterVolumeDiscount"] = .4
    assert round(m.free_guard(*data, .5), 2) == .6


def raw_reel():
    return {"type": "Video", "productType": "clips", "shortCode": "TESTcode123", "caption": "DIY project", "ownerUsername": "test", "igPlayCount": 10, "timestamp": "2026-11-12T00:00:00Z", "videoDuration": 15}


class FakeClient:
    def __init__(self, *, ambiguous=False, state="SUCCEEDED", paid=False):
        self.calls = []
        self.data = account_data()
        self.ambiguous = ambiguous
        self.state = state
        if paid:
            self.data[0]["isPaying"] = True

    def request(self, method, path, body=None, params=None):
        self.calls.append((method, path, body, params))
        if path in ("users/me", "users/me/limits", "users/me/usage/monthly"):
            return self.data[("users/me", "users/me/limits", "users/me/usage/monthly").index(path)]
        if method == "POST":
            if self.ambiguous:
                raise m.SafeError("provider_request_failed")
            return {"id": "testRun123"}
        if path.startswith("actor-runs/"):
            return {"status": self.state, "defaultDatasetId": "dataSet123"}
        if path.startswith("datasets/"):
            return [raw_reel()] * 11
        raise AssertionError(path)


def tr(text):
    return "한글 " + text, "en"


def test_success_exact_one_capped_post_and_ten_limit(tmp_path):
    client = FakeClient()
    path = tmp_path / "social.db"
    result = m.collect(path, "instagram", client=client, translator=tr)
    assert result["stored"] == 1 and result["manual_trial"] is True
    posts = [c for c in client.calls if c[0] == "POST"]
    assert len(posts) == 1
    assert posts[0][3] == {"maxTotalChargeUsd": .05, "timeout": 300, "restartOnError": "false"}
    assert posts[0][2]["resultsLimit"] == 10 and posts[0][2]["resultsType"] == "reels"
    assert client.calls[-1][3]["limit"] == 10
    journal = path.with_name(path.name + ".trial.json")
    assert json.loads(journal.read_text())["state"] == "complete"
    assert journal.stat().st_mode & 0o777 == 0o600
    saved = m.social.Social(path).detail("ig:TESTcode123")
    assert saved["title_ko"] == "한글 DIY project"


def test_paid_guard_prevents_any_post(tmp_path):
    client = FakeClient(paid=True)
    path = tmp_path / "social.db"
    with pytest.raises(m.BudgetGuard):
        m.collect(path, "instagram", client=client, translator=tr)
    assert not any(c[0] == "POST" for c in client.calls)
    assert m.social.Social(path).status()["platforms"]["instagram"]["status"] == "budget_paused"


def test_ambiguous_post_is_journaled_and_not_retried(tmp_path):
    client = FakeClient(ambiguous=True)
    path = tmp_path / "social.db"
    with pytest.raises(m.SafeError, match="provider_request_failed"):
        m.collect(path, "instagram", client=client)
    assert json.loads(path.with_name(path.name + ".trial.json").read_text())["state"] == "launch_uncertain"
    with pytest.raises(m.SafeError, match="ambiguous_launch"):
        m.collect(path, "instagram", client=client)
    assert len([c for c in client.calls if c[0] == "POST"]) == 1


def test_running_trial_resumes_without_duplicate_post(tmp_path):
    client = FakeClient(state="RUNNING")
    path = tmp_path / "social.db"
    with pytest.raises(m.SafeError, match="pending_resume"):
        m.collect(path, "instagram", client=client, poll_seconds=0)
    with pytest.raises(m.SafeError, match="resume_existing"):
        m.collect(path, "tiktok", client=client, poll_seconds=0)
    client.state = "SUCCEEDED"
    result = m.collect(path, "instagram", client=client, translator=tr)
    assert result["stored"] == 1
    assert len([c for c in client.calls if c[0] == "POST"]) == 1


def test_corrupt_journal_blocks_launch(tmp_path):
    path = tmp_path / "social.db"
    path.with_name(path.name + ".trial.json").write_text("broken")
    client = FakeClient()
    with pytest.raises(m.SafeError, match="journal_unreadable"):
        m.collect(path, "instagram", client=client)
    assert not client.calls


def test_failed_run_preserves_database(tmp_path):
    path = tmp_path / "social.db"
    m.social.upsert_batch(path, [m.social.normalize("instagram", raw_reel())], "instagram")
    with pytest.raises(m.SafeError, match="provider_run_failed"):
        m.collect(path, "instagram", client=FakeClient(state="FAILED"))
    assert m.social.Social(path).status()["total"] == 1


def test_tiktok_input_recent_and_all_optional_costs_disabled():
    payload = m.actor_input("tiktok", "life hacks")
    assert payload["videoSearchDateFilter"] == "PAST_MONTH"
    assert payload["videoSearchSorting"] == "LATEST"
    assert payload["searchSection"] == "/video"
    assert payload["resultsPerPage"] == 10
    assert payload["searchQueries"] == ["life hacks"]
    assert payload["aiVideoDescription"] is payload["aiVideoSummary"] is False
    assert payload["commentsPerPost"] == 0 and payload["maxFollowersPerProfile"] == 0
    assert all(v is False for k, v in payload.items() if k.startswith("shouldDownload"))


def test_no_secret_in_client_error(monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("token=PRIVATEVALUE")
    monkeypatch.setattr(m, "urlopen", fail)
    with pytest.raises(m.SafeError) as error:
        m.Client("PRIVATEVALUE").request("GET", "users/me")
    assert str(error.value) == "provider_request_failed"


def test_journal_write_failure_prevents_post(tmp_path, monkeypatch):
    client = FakeClient()
    def fail(*args, **kwargs):
        raise m.SafeError("journal_write_failed")
    monkeypatch.setattr(m, "_journal_write", fail)
    with pytest.raises(m.SafeError, match="journal_write_failed"):
        m.collect(tmp_path / "social.db", "instagram", client=client)
    assert not any(c[0] == "POST" for c in client.calls)


def test_per_database_lock_prevents_concurrent_post(tmp_path):
    import fcntl
    path = tmp_path / "social.db"
    lock_path = path.with_name(path.name + ".trial.lock")
    with open(lock_path, "w") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        client = FakeClient()
        with pytest.raises(m.SafeError, match="trial_already_running"):
            m.collect(path, "instagram", client=client)
        assert not client.calls


def test_collector_calls_offline_thumbnail_cache_without_mutating_source(tmp_path):
    seen = []
    def cache(item, directory):
        seen.append((item["id"], directory))
        return False
    path = tmp_path / "social.db"
    result = m.collect(path, "instagram", client=FakeClient(), translator=tr, cache=cache)
    assert result["stored"] == 1
    assert len(seen) == 1
    assert seen[0] == ("ig:TESTcode123", tmp_path / "social-thumbs")
