"""Published-cohort discovery: no historical-view-growth claims or duplicated joins."""
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import server

NOW = int(datetime(2026, 11, 13, 12, tzinfo=timezone.utc).timestamp())
DAY = server.DAY
CH_A, CH_B, CH_C = ["UC" + x * 22 for x in "abc"]


@pytest.fixture
def db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE v(id TEXT PRIMARY KEY, ch TEXT, pub INTEGER, views INTEGER, mult REAL, topic TEXT);
        CREATE INDEX v_pub ON v(pub);
        CREATE TABLE vword(word TEXT, vid TEXT);
        CREATE INDEX vword_vid ON vword(vid);
        CREATE TABLE vtag(tag TEXT, vid TEXT);
        CREATE INDEX vtag_vid ON vtag(vid);
    """)
    yield c
    c.close()


def add(c, vid, pub, ch=CH_A, views=100, mult=3, topic="pets", terms=("고양이",)):
    c.execute("INSERT INTO v VALUES(?,?,?,?,?,?)", (vid, ch, pub, views, mult, topic))
    for term in terms:
        c.execute("INSERT INTO vword VALUES(?,?)", (term, vid))
        c.execute("INSERT INTO vtag VALUES(?,?)", (term, vid))


@pytest.mark.parametrize("kind", ["word", "tag"])
@pytest.mark.parametrize("days", [1, 2, 7])
def test_cohort_boundaries_and_dedup(db, kind, days):
    start, before = NOW - days * DAY, NOW - 2 * days * DAY
    add(db, "old", before-1, views=99999)
    add(db, "prev1", before, views=99999)
    add(db, "prev2", start-1, views=99999)
    add(db, "cur1", start, terms=("고양이", "고양이", "신규"), views=150, mult=2)
    add(db, "cur2", NOW-1, ch=CH_B, terms=("고양이", "신규"), views=200, mult=5)
    add(db, "cur3", NOW, ch=CH_C, views=300, mult=None)
    add(db, "future", NOW+1, views=99999)
    result = server.discover(db, NOW, {"kind": [kind], "period": [str(days)]})
    items = {r["term"]: r for r in result["items"]}
    cat = items["고양이"]
    assert result["current_start"] == start and result["previous_start"] == before
    assert result["current_videos"] == 3 and result["previous_videos"] == 2
    assert (cat["n"], cat["previous_n"], cat["change_pct"]) == (3, 2, 50.0)
    assert (cat["views"], cat["chs"], cat["hits"], cat["best"], cat["top_vid"]) == (650, 3, 1, 5, "cur3")
    assert items["신규"]["change_pct"] is None and items["신규"]["previous_n"] == 0
    assert sum(d["n"] for d in cat["series"]) == 5
    assert len(cat["series"]) == days * 2 + 1  # KST partial edge calendar days included
    assert cat["series"][-1] == {"day": "2026-11-13", "n": 2}
    assert cat["series"][0]["n"] == 1
    assert not db.execute("SELECT name FROM sqlite_temp_master WHERE name LIKE 'discover_%'").fetchall()


def test_topics_hidden_channels_and_single_channel_exclusion(db):
    add(db, "a", NOW-5, ch=CH_A, terms=("고양이", "한채널"))
    add(db, "b", NOW-4, ch=CH_A, terms=("고양이", "한채널"))
    add(db, "c", NOW-3, ch=CH_B)
    add(db, "d", NOW-2, ch=CH_C, topic="sports")
    add(db, "e", NOW-DAY-1, ch=CH_A, topic="sports")
    assert [x["term"] for x in server.discover(db, NOW, {})["items"]] == ["고양이"]
    pets = server.discover(db, NOW, {"topic": ["pets"], "period": ["1"]})
    assert pets["current_videos"] == 3 and pets["previous_videos"] == 0
    assert pets["items"][0]["n"] == 3
    hidden = server.discover(db, NOW, {"topic": ["pets"], "xch": [CH_B]})
    assert hidden["current_videos"] == 2 and hidden["items"] == []
    invalid = server.discover(db, NOW, {"topic": ["'; DROP TABLE v;--"], "kind": ["bad"], "period": ["999"]})
    assert invalid["topic"] == "" and invalid["kind"] == "word" and invalid["period"] == 7
    assert invalid["current_videos"] == 5


def test_series_uses_kst_midnight_not_utc_and_fills_real_zero_days(db):
    midnight = int(datetime(2026, 11, 12, 15, tzinfo=timezone.utc).timestamp())
    add(db, "before", midnight-1)
    add(db, "after", midnight, ch=CH_B)
    result = server.discover(db, NOW, {"period": ["2"]})
    series = result["items"][0]["series"]
    assert series[-2:] == [{"day": "2026-11-12", "n": 1}, {"day": "2026-11-13", "n": 1}]
    assert all(x["n"] == 0 for x in series[:-2])


def test_empty_legacy_and_actual_database_errors(db):
    assert server.discover(db, NOW, {})["items"] == []
    add(db, "a", NOW)
    db.execute("DROP TABLE vword")
    result = server.discover(db, NOW, {})
    assert result["unavailable"] is True and result["items"] == [] and result["current_videos"] == 1
    # Only missing legacy term tables are graceful; genuine schema failures must not look like empty data.
    db.execute("ALTER TABLE vtag RENAME COLUMN tag TO broken")
    with pytest.raises(sqlite3.OperationalError):
        server.discover(db, NOW, {"kind": ["tag"]})
    assert not db.execute("SELECT name FROM sqlite_temp_master WHERE name LIKE 'discover_%'").fetchall()


def test_selection_includes_growth_and_new_cohorts(db):
    for i in range(75):
        term = f"popular{i:02}"
        add(db, f"p{i}a", NOW-1, ch=CH_A, views=100000, terms=(term,))
        add(db, f"p{i}b", NOW-1, ch=CH_B, views=100000, terms=(term,))
        add(db, f"p{i}old1", NOW-DAY-1, terms=(term,))
        add(db, f"p{i}old2", NOW-DAY-1, terms=(term,))
    add(db, "growold", NOW-DAY-1, terms=("성장",))
    for i in range(3):
        add(db, f"growth{i}", NOW-1, ch=(CH_A if i == 0 else CH_B), views=1, terms=("성장", "신규"))
    result = server.discover(db, NOW, {"period": ["1"]})
    terms = {x["term"] for x in result["items"]}
    assert len(terms) == 60 and {"성장", "신규"} <= terms


def test_api_cache_keeps_cohort_time_and_invalidates_on_generation(db, monkeypatch):
    add(db, "a", NOW-100)
    add(db, "b", NOW-50, ch=CH_B)
    monkeypatch.setattr(server, "conn", lambda: db)
    monkeypatch.setattr(server, "vcols", lambda c: "v.id")
    monkeypatch.setattr(server.time, "time", lambda: NOW)
    monkeypatch.setattr(server, "_CACHE", {})
    monkeypatch.setattr(server, "_CACHE_GEN", [None])
    first = server._Warm()
    first.api("discover", {"period": ["1"]}, gen="first")
    assert first.sent[1] == 200 and first.sent[0]["current_videos"] == 2
    add(db, "c", NOW-10, ch=CH_C)
    monkeypatch.setattr(server.time, "time", lambda: NOW+60)
    cached = server._Warm()
    cached.api("discover", {"period": ["1"]}, gen="first")
    assert cached.sent[0]["now"] == NOW and cached.sent[0]["current_videos"] == 2
    refreshed = server._Warm()
    refreshed.api("discover", {"period": ["1"]}, gen="second")
    assert refreshed.sent[0]["now"] == NOW+60 and refreshed.sent[0]["current_videos"] == 3
