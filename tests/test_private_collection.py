"""Restored private collection uses one atomic API budget; all transport is fake."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "collector"))
import official
import radar
import ytapi


class FakeHTTPS:
    status = 200
    body = b'{"items": []}'
    requested = 0

    def __init__(self, *args, **kwargs):
        pass

    def request(self, *args, **kwargs):
        type(self).requested += 1

    def getresponse(self):
        return self

    def read(self):
        return self.body

    def close(self):
        pass


@pytest.fixture
def transport(monkeypatch):
    monkeypatch.setattr(FakeHTTPS, "requested", 0)
    monkeypatch.setattr(FakeHTTPS, "status", 200)
    monkeypatch.setattr(FakeHTTPS, "body", b'{"items": []}')
    monkeypatch.setattr(ytapi, "_IPv4HTTPS", FakeHTTPS)
    return FakeHTTPS


def test_private_api_requires_seeded_existing_ledger(tmp_path, monkeypatch, transport):
    path = tmp_path / "official-quota.db"
    monkeypatch.setenv("RADAR_OFFICIAL_QUOTA_DB", str(path))
    client = ytapi.YTAPI("fixture")
    with pytest.raises(ytapi.QuotaExceeded, match="unseeded"):
        client.videos(["abcdefghijk"])
    assert transport.requested == 0
    official.Budget(path).seed(7912)
    client.videos(["abcdefghijk"])
    assert transport.requested == 1
    assert official.Budget(path).status()["used"] == 7913


def test_mixed_collectors_atomic_budget_does_not_reset_or_overrun(tmp_path, transport):
    path = tmp_path / "quota.db"
    official.Budget(path).seed(7994)

    def run(index):
        budget = official.Budget(path)
        try:
            if index % 2:
                official.API("fixture", budget, lambda *args: {}).get("videos", {})
            else:
                ytapi.YTAPI("fixture", budget=budget).videos(["abcdefghijk"])
            return True
        except (official.QuotaStop, ytapi.QuotaExceeded):
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(run, range(24))) == 6
    budget = official.Budget(path)
    assert budget.status()["used"] == 8000
    budget.seed(0)
    assert budget.status()["used"] == 8000


def test_failed_transport_consumes_reservation(tmp_path, monkeypatch, transport):
    budget = official.Budget(tmp_path / "quota.db")
    budget.seed(7912)

    def fail(*args, **kwargs):
        assert budget.status()["used"] == 7913
        raise OSError("fixture")

    monkeypatch.setattr(transport, "request", fail)
    with pytest.raises(ytapi.APIError, match="연결 실패"):
        ytapi.YTAPI("fixture", budget=budget).videos(["abcdefghijk"])
    assert budget.status()["used"] == 7913


def test_upstream_quota_stop_blocks_other_collectors(tmp_path, monkeypatch, transport):
    budget = official.Budget(tmp_path / "quota.db")
    budget.seed(7912)
    monkeypatch.setattr(transport, "status", 403)
    monkeypatch.setattr(transport, "body", b'{"error":{"errors":[{"reason":"quotaExceeded"}]}}')
    with pytest.raises(ytapi.QuotaExceeded):
        ytapi.YTAPI("fixture", budget=budget).videos(["abcdefghijk"])
    assert budget.status()["blocked"]
    with pytest.raises(official.QuotaStop):
        official.API("fixture", budget, lambda *args: pytest.fail("network after block")).get("videos", {})
    assert transport.requested == 1


def test_legacy_telemetry_uses_real_pacific_dst():
    now = datetime.fromisoformat("2026-07-15T07:30:00+00:00").timestamp()
    assert radar._api_day(now) == official.pacific_day(now) == "2026-07-15"


@pytest.mark.parametrize("mode", [None, "private"])
@pytest.mark.parametrize("name", ["cycle", "publish", "extras", "overseas"])
def test_wrapper_mode_dispatch_without_network(tmp_path, monkeypatch, mode, name):
    """Execute retained wrappers with only timed workloads stubbed; no API calls."""
    import os
    import shlex
    import subprocess

    root = Path(__file__).resolve().parents[1]
    deploy = tmp_path / "deploy"
    deploy.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    capture = tmp_path / "calls"
    timeout = bin_dir / "timeout"
    timeout.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$TEST_CAPTURE"\ncase "$*" in *extras-fetch*) for arg do :; done; printf \'{}\' > "$arg";; esac\n')
    timeout.chmod(0o755)
    flock = bin_dir / "flock"
    flock.write_text("#!/bin/sh\nexit 0\n")
    flock.chmod(0o755)
    body = (root / "deploy" / (name + ".sh")).read_text()
    # Isolate PATH and lock files while leaving dispatch/config behavior intact.
    body = body.replace('export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin"',
                        "export PATH=" + shlex.quote(str(bin_dir) + ":/usr/bin:/bin"))
    body = body.replace("/tmp/radar-", str(tmp_path / "lock-"))
    script = deploy / (name + ".sh")
    script.write_text(body)
    config = ""
    if mode:
        config += "RADAR_MODE=private\n"
    (deploy / "local.env").write_text(config)
    for key in list(os.environ):
        if key.startswith("RADAR_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("TEST_CAPTURE", str(capture))
    subprocess.run(["bash", str(script)], cwd=tmp_path, check=True, capture_output=True)
    called = capture.read_text() if capture.exists() else ""
    if mode == "private":
        assert ("collector/overseas.py" if name == "overseas" else "collector/radar.py") in called
        assert "collector/official.py" not in called
    elif name in ("cycle", "publish"):
        assert "collector/official.py" in called
        assert "collector/radar.py" not in called
    else:
        assert called == ""
