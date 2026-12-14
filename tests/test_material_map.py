"""Map counts are real published co-occurrences, never semantic/view-growth claims."""
import sqlite3
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import material_map as mm
import server

NOW = 1794736800
DAY = 86400
A, B, C = ["UC" + x*22 for x in "abc"]


@pytest.fixture
def db():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE v(id TEXT PRIMARY KEY,ch TEXT,pub INTEGER,views INTEGER,topic TEXT,title TEXT);
        CREATE INDEX v_pub ON v(pub);
        CREATE TABLE ch(id TEXT PRIMARY KEY,title TEXT,avatar TEXT);
        CREATE TABLE vword(word TEXT,vid TEXT);
        CREATE INDEX vword_vid ON vword(vid);
        CREATE INDEX vword_word ON vword(word);
        CREATE TABLE vtag(tag TEXT,vid TEXT);
        CREATE INDEX vtag_vid ON vtag(vid);
    """)
    c.executemany("INSERT INTO ch VALUES(?,?,?)", [(x,x,"") for x in (A,B,C)])
    yield c
    c.close()


def add(c, vid, pub=NOW-1, ch=A, views=100, topic="pets", terms=("고양이",)):
    c.execute("INSERT INTO v VALUES(?,?,?,?,?,?)", (vid,ch,pub,views,topic,vid))
    for term in terms:
        c.execute("INSERT INTO vword VALUES(?,?)", (term,vid))
        c.execute("INSERT INTO vtag VALUES(?,?)", (term,vid))


def nodes(result):
    return {r["term"]:r for r in result["nodes"]}


@pytest.mark.parametrize("kind", ["word","tag"])
@pytest.mark.parametrize("period", [1,2,7])
def test_windows_duplicate_pairs_and_real_edges(db, kind, period):
    start, before = NOW-period*DAY, NOW-2*period*DAY
    add(db,"too-old",before-1)
    add(db,"previous-a",before,terms=("고양이","집사"))
    add(db,"previous-b",start-1,ch=B)
    add(db,"current-a",start,terms=("고양이","고양이","집사","새소재"))
    add(db,"current-b",NOW,ch=B,terms=("고양이","집사","새소재"))
    add(db,"future",NOW+1)
    qs={"kind":[kind],"period":[str(period)]}
    result=mm.graph(db,NOW,qs)
    assert result["current_videos"]==2 and result["previous_videos"]==2
    cat=nodes(result)["고양이"]
    assert (cat["n"],cat["previous_n"],cat["chs"],cat["share"],cat["delta_pp"],cat["trend"])==(2,2,2,100,0,"stable")
    assert nodes(result)["집사"]["trend"]=="up"
    assert nodes(result)["새소재"]["trend"]=="new"
    assert len(result["edges"])==3
    assert all(e["n"]==2 and e["chs"]==2 and e["strength"]==1 for e in result["edges"])
    assert len(result["groups"])==1
    for edge in result["edges"]:
        evidence=mm.evidence(db,NOW,{**qs,"term":[edge["source"]],"other":[edge["target"]]})
        assert evidence["total"]==edge["n"]==len(evidence["items"])
    assert not db.execute("SELECT name FROM sqlite_temp_master WHERE name LIKE 'mm_%'").fetchall()


def test_share_normalization_not_volume_growth(db):
    for i in range(4):
        add(db,f"prev{i}",NOW-DAY-1,A if i%2 else B,terms=("고양이",) if i<2 else ("기타",))
    for i in range(8):
        add(db,f"cur{i}",ch=A if i%2 else B,terms=("고양이",) if i<3 else ("기타",))
    result=nodes(mm.graph(db,NOW,{"period":["1"]}))
    cat=result["고양이"]
    assert cat["n"]==3 and cat["previous_n"]==2  # More videos, but declining prevalence.
    assert cat["share"]==37.5 and cat["previous_share"]==50
    assert cat["delta_pp"]==-12.5 and cat["trend"]=="down"


def test_no_previous_baseline_is_not_zero_growth(db):
    add(db,"a")
    add(db,"b",ch=B)
    cat=nodes(mm.graph(db,NOW,{}))["고양이"]
    assert cat["trend"]=="new" and cat["delta_pp"] is None and cat["previous_share"] is None


def test_hides_topics_single_channel_and_spam(db):
    add(db,"a",terms=("고양이","한채널","shorts","YouTube"))
    add(db,"b",terms=("고양이","한채널","shorts","YouTube"))
    add(db,"c",ch=B,terms=("고양이","shorts","YouTube"))
    add(db,"d",ch=C,topic="sports")
    assert list(nodes(mm.graph(db,NOW,{})))==["고양이"]
    assert nodes(mm.graph(db,NOW,{"topic":["pets"]}))["고양이"]["n"]==3
    hidden={"topic":["pets"],"xch":[B]}
    assert mm.graph(db,NOW,hidden)["nodes"]==[]
    assert mm.evidence(db,NOW,{**hidden,"term":["고양이"]})["total"]==2


def test_no_edge_supported_by_only_one_channel(db):
    add(db,"a",terms=("고양이","급식기"))
    add(db,"b",terms=("고양이","급식기"))
    add(db,"c",ch=B,terms=("고양이",))
    add(db,"d",ch=C,terms=("급식기",))
    result=mm.graph(db,NOW,{})
    assert len(result["nodes"])==2 and result["edges"]==[] and len(result["groups"])==2


def test_focus_can_expand_beyond_default_and_stays_connected(db):
    broad=tuple(f"소재{i:02}" for i in range(50))
    for i in range(4):
        add(db,f"main{i}",ch=A if i%2 else B,terms=broad)
    for i in range(2):
        add(db,f"rare{i}",ch=A if i else B,terms=("드문소재","드문연결"))
    result=mm.graph(db,NOW,{})
    assert len(result["nodes"])==36 and len(result["edges"])==70
    assert result["eligible_terms"]==52 and "드문소재" not in nodes(result)
    focused=mm.graph(db,NOW,{"focus":["드문소재"]})
    assert set(nodes(focused))=={"드문소재","드문연결"} and len(focused["edges"])==1
    crowded=mm.graph(db,NOW,{"focus":["소재49"]})
    assert len(crowded["nodes"])==36 and len(crowded["edges"])==70
    assert sum("소재49" in (e["source"],e["target"]) for e in crowded["edges"])==35
    assert mm.graph(db,NOW,{"focus":["없는소재"]})["nodes"]==[]


def test_exact_evidence_limit_total_and_non_mutating(db):
    for i in range(30):
        add(db,f"video{i:02}",ch=A if i%2 else B,views=i,terms=("cat","cat","급식기"))
    add(db,"notexact",terms=("cats","급식기"))
    before=db.total_changes
    result=mm.evidence(db,NOW,{"term":["cat"],"other":["급식기"]})
    assert result["total"]==30 and len(result["items"])==24
    assert [v["views"] for v in result["items"]]==list(range(29,5,-1))
    assert result["items"][0]["ch_title"]==A
    assert db.total_changes==before
    assert mm.evidence(db,NOW,{"term":["ca%"]})["total"]==0


def test_untrusted_parameters_missing_legacy_and_errors(db):
    add(db,"a")
    add(db,"b",ch=B)
    result=mm.graph(db,NOW,{"topic":["'; DROP TABLE v;--"],"kind":["vword;"],"period":["NaN"]})
    assert result["topic"]=="" and result["kind"]=="word" and result["period"]==7
    assert len(result["nodes"])==1
    assert mm.graph(db,NOW,{"focus":["' OR 1=1 --"]})["nodes"]==[]
    assert mm.evidence(db,NOW,{"term":["' OR 1=1 --"]})["total"]==0
    assert mm.evidence(db,NOW,{"term":["고양이"],"other":["x"*101]})["total"]==0
    db.execute("DROP TABLE vword")
    assert mm.graph(db,NOW,{})["unavailable"] is True
    assert mm.evidence(db,NOW,{"term":["고양이"]})["unavailable"] is True
    db.execute("ALTER TABLE vtag RENAME COLUMN tag TO broken")
    with pytest.raises(sqlite3.OperationalError):
        mm.graph(db,NOW,{"kind":["tag"]})
    assert not db.execute("SELECT name FROM sqlite_temp_master WHERE name LIKE 'mm_%'").fetchall()


def test_material_cache_preserves_window_time_and_expires(monkeypatch):
    monkeypatch.setattr(server,"db_gen",lambda: ("map-test",1))
    monkeypatch.setattr(server.time,"time",lambda: NOW)
    calls=[]
    class Handler(server._Warm):
        def _api(self,route,qs,now):
            calls.append(now)
            return self.send_json({"now":now,"nodes":[]},cache=60)
    h=Handler()
    h.api("material-map",{})
    monkeypatch.setattr(server.time,"time",lambda: NOW+1)
    h.api("material-map",{})
    assert len(calls)==1
    monkeypatch.setattr(server.time,"time",lambda: NOW+301)
    h.api("material-map",{})
    assert calls==[NOW,NOW+301]


def test_evidence_uses_recent_graph_anchor(db):
    add(db,"boundary",NOW-DAY,ch=A)
    add(db,"current",NOW,ch=B)
    add(db,"after-graph",NOW+1,ch=C)
    graph=mm.graph(db,NOW,{"period":["1"]})
    cat=nodes(graph)["고양이"]
    result=mm.evidence(db,NOW+60,{"term":["고양이"],"period":["1"],"at":[str(graph["now"])]})
    assert result["now"]==NOW
    assert result["total"]==cat["n"]==2
    assert {r["id"] for r in result["items"]}=={"boundary","current"}
    for invalid in (str(NOW-3601),str(NOW+1),"nan","' OR 1=1 --"):
        result=mm.evidence(db,NOW,{"term":["고양이"],"period":["1"],"at":[invalid]})
        assert result["now"]==NOW and result["total"]==2


def test_map_cache_revision_never_exposes_path_and_invalidates(monkeypatch):
    current_gen=[("/private/path/serve.db",11,1024,123456)]
    monkeypatch.setattr(server,"db_gen",lambda: current_gen[0])
    monkeypatch.setattr(server.time,"time",lambda: NOW)
    class Handler(server._Warm):
        def send_json(self,obj,status=200,cache=30):
            return obj
        def _api(self,route,qs,now):
            return self.send_json({"now":now},cache=60)
    h=Handler()
    for route in ("material-map","material-evidence"):
        assert h.api(route,{})["revision"]=="11:1024:123456"
    current_gen[0]=("/private/path/serve.db",12,1025,123457)
    for route in ("material-map","material-evidence"):
        assert h.api(route,{})["revision"]=="12:1025:123457"
