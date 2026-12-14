"""Behavioral fixtures for explainable, bounded similarity retrieval."""
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import similar

NOW = 1800000000


def db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
    CREATE TABLE v(id TEXT PRIMARY KEY,ch TEXT,title TEXT,pub INTEGER,dur INTEGER,cat TEXT,
      views INTEGER,subs INTEGER,mult REAL,g24 INTEGER,g7 INTEGER,vph REAL,tags TEXT,
      first_seen INTEGER,upd INTEGER,extra INTEGER,topic TEXT,rel REAL);
    CREATE TABLE ch(id TEXT PRIMARY KEY,title TEXT,avatar TEXT);
    CREATE TABLE vword(word TEXT,vid TEXT,PRIMARY KEY(word,vid));
    CREATE TABLE vtag(tag TEXT,vid TEXT,PRIMARY KEY(tag,vid));
    CREATE TABLE extra(vid TEXT PRIMARY KEY,transcript TEXT,fetched INTEGER);
    """)
    return c


def add(c, vid, title, ch="UC" + "b" * 22, tags=(), topic="food", days=1, transcript=None):
    c.execute("INSERT OR IGNORE INTO ch VALUES(?,?,?)", (ch, "채널 " + ch[-1], "avatar"))
    c.execute("INSERT INTO v(id,ch,title,pub,dur,views,subs,mult,tags,topic) VALUES(?,?,?,?,30,10000,1000,10,?,?)",
              (vid, ch, title, NOW - days * similar.DAY, json.dumps(tags), topic))
    c.executemany("INSERT INTO vword VALUES(?,?)", [(word, vid) for word in similar.tokens(title)])
    c.executemany("INSERT INTO vtag VALUES(?,?)", [(word, vid) for word in tags])
    if transcript is not None:
        # Very old fetch timestamps must remain usable: video words do not expire.
        c.execute("INSERT INTO extra VALUES(?,?,?)", (vid, transcript, NOW - 500 * similar.DAY))


def query(c, **kwargs):
    return similar.search(c, NOW, {k: [str(v)] for k, v in {"seed": "source00001", **kwargs}.items()})


def test_rank_and_explanation_uses_real_words_not_topic_alone():
    c = db()
    add(c, "source00001", "감자 치즈 요리", ch="UC" + "a" * 22, tags=["감자"])
    add(c, "match000001", "감자 치즈 튀김", tags=["감자"])
    add(c, "weaker00001", "치즈 만드는 법")
    add(c, "unrelated01", "연어 덮밥 레시피")
    out = query(c)
    assert [x["id"] for x in out["items"]] == ["match000001", "weaker00001"]
    first = out["items"][0]
    assert first["score"] > out["items"][1]["score"]
    assert first["ch_title"] and first["rel"] is None
    assert "제목 일치: 감자 · 치즈" in first["reasons"]
    assert "해시태그 일치: 감자" in first["reasons"]
    assert "확률 아님" in out["score_label"]


def test_social_seed_requires_normalized_source_and_uses_korean_translation():
    c = db()
    add(c, "match000001", "감자 치즈 튀김", tags=["감자"])
    for seed in ("ig:ABCdef12345", "tt:7290000000000000000"):
        qs = {"seed": [seed]}
        source = {"id": seed, "source": "social", "title": "Potato cheese", "title_ko": "감자 치즈", "tags": ["감자"]}
        out = similar.search(c, NOW, qs, source=source)
        assert out["source"]["id"] == seed
        assert out["items"][0]["id"] == "match000001"
        assert not similar.search(c, NOW, qs)["items"]
        assert not similar.search(c, NOW, qs, source={**source, "id": "other"})["items"]
        assert not similar.search(c, NOW, qs, source={**source, "source": "other"})["items"]


def test_default_same_channel_exclusion_and_opt_in():
    c = db()
    add(c, "source00001", "감자 치즈")
    add(c, "match000001", "감자 치즈")
    assert query(c)["items"] == []
    assert query(c, exclude_channel=0)["items"][0]["id"] == "match000001"
    assert all(x["id"] != "source00001" for x in query(c, exclude_channel=0)["items"])


def test_period_topic_hidden_channels_apply_before_retrieval():
    c = db()
    add(c, "source00001", "감자 치즈", ch="UC" + "a" * 22)
    add(c, "match000001", "감자 치즈", days=1)
    add(c, "oldmatch001", "감자 치즈", days=90)
    add(c, "othertopic1", "감자 치즈", topic="pets")
    out = query(c, period=7, topic="food")
    assert [x["id"] for x in out["items"]] == ["match000001"]
    assert query(c, xch="UC" + "b" * 22)["items"] == []


def test_generic_words_never_create_similarity():
    c = db()
    add(c, "source00001", "진짜 역대급 레전드 영상 shorts", ch="UC" + "a" * 22, tags=["shorts", "viral", "fyp"])
    add(c, "match000001", "진짜 레전드 shorts", tags=["shorts", "viral"])
    assert query(c)["empty_reason"] == "insufficient_terms"


def test_transcripts_discover_without_title_overlap_and_old_fetch_is_usable():
    c = db()
    add(c, "source00001", "감자 치즈 요리", ch="UC" + "a" * 22, transcript="전분 바삭 튀김 비법")
    add(c, "match000001", "한식 비법 공개", transcript="감자 치즈 전분 바삭 튀김")
    add(c, "incidental1", "신기한 순간", transcript="감자 하나가 떨어졌다")
    out = query(c)
    assert out["source_transcript"]["available"]
    assert out["source_transcript"]["fetched"] < NOW - 180 * similar.DAY
    assert [x["id"] for x in out["items"]] == ["match000001"]
    assert out["items"][0]["transcript_used"]
    assert any(x.startswith("대본 일치:") for x in out["items"][0]["reasons"])


def test_missing_optional_transcripts_and_rel_are_supported():
    c = db()
    add(c, "source00001", "감자 치즈", ch="UC" + "a" * 22)
    add(c, "match000001", "감자 치즈")
    c.execute("DROP TABLE extra")
    c.execute("ALTER TABLE v DROP COLUMN rel")
    out = query(c)
    assert len(out["items"]) == 1
    assert out["items"][0]["rel"] is None
    assert not out["source_transcript"]["available"]


def test_invalid_missing_seed_and_malicious_filters_are_bounded():
    c = db()
    add(c, "source00001", "감자 치즈", ch="UC" + "a" * 22)
    add(c, "match000001", "감자 치즈")
    assert query(c, seed="")["empty_reason"] == "invalid_seed"
    assert query(c, seed="' OR 1=1 --")["empty_reason"] == "invalid_seed"
    assert query(c, seed="missing0001")["empty_reason"] == "source_not_found"
    out = query(c, topic="food' OR 1=1 --", period="NaN", limit="1e99999", xch="' OR 1=1 --")
    assert len(out["items"]) == 1
    assert out["filters"] == {"period": 0, "topic": "", "exclude_channel": True, "limit": 24}
    assert query(c, limit=999999)["filters"]["limit"] == 60
    assert query(c, limit=-1)["filters"]["limit"] == 1
    assert c.execute("SELECT count(*) FROM v").fetchone()[0] == 2


def test_overseas_translated_seed_queries_domestic_without_mutation():
    c = db()
    add(c, "match000001", "감자 치즈 요리")
    source = {"id": "source00001", "title": "Cheesy potato snack", "title_ko": "감자 치즈 간식",
              "tags": [], "ch": "UC" + "a" * 22, "foreign": True, "topic": "food"}
    out = similar.search(c, NOW, {"seed": ["source00001"]}, source=source)
    assert out["source"]["foreign"]
    assert out["items"][0]["id"] == "match000001"
    assert out["items"][0]["matched_terms"] == ["감자", "치즈"]
    assert "score" not in source


def test_candidate_limits_report_truncation_and_stable_ties():
    c = db()
    add(c, "source00001", "감자 치즈", ch="UC" + "a" * 22)
    for i in range(260):
        add(c, f"match{i:06d}", "감자 치즈")
    out = query(c, limit=5)
    assert out["truncated"]
    assert out["searched"] <= similar.CANDIDATE_LIMIT
    assert out["total"] == similar.PER_TERM_LIMIT
    assert len(out["items"]) == 5
    assert query(c, limit=5)["items"] == out["items"]


def test_unicode_normalization_particles_and_malformed_tags():
    import unicodedata
    c = db()
    add(c, "source00001", unicodedata.normalize("NFD", "고양이가 감자를"), ch="UC" + "a" * 22)
    add(c, "match000001", "고양이 감자")
    c.execute("UPDATE v SET tags='not JSON' WHERE id='match000001'")
    assert query(c)["items"][0]["matched_terms"] == ["감자", "고양이"]


def test_transparent_bilingual_synonyms_and_formats_require_material_evidence():
    c = db()
    add(c, "match000001", "녹슨 공구 수리")
    add(c, "unrelated01", "운동화 복구")
    source = {"id": "source00001", "title": "Rusty tool restoration", "tags": [], "ch": "UC" + "a" * 22}
    out = similar.search(c, NOW, {"seed": ["source00001"]}, source=source)
    assert [x["id"] for x in out["items"]] == ["match000001"]
    assert out["formats"] == ["복원"]
    assert "같은 구성: 복원" in out["items"][0]["reasons"]
    assert any("관련어" in reason for reason in out["items"][0]["reasons"])
    source["title"] = "Amazing restoration"
    assert similar.search(c, NOW, {"seed": ["source00001"]}, source=source)["empty_reason"] == "insufficient_terms"
