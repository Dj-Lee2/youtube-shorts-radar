"""키워드 추적: 서버 저장·쓰기 보호·추천 키워드·수집기 씨앗 맞추기."""
import json
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collector"))
sys.path.insert(0, str(ROOT / "server"))
import export  # noqa: E402
import focus as focus_mod  # noqa: E402
import server  # noqa: E402
from test_core import _fixture_db  # noqa: E402

DAY = 86400


def test_clean_term():
    assert focus_mod.clean_term("  #세무사   시험 ") == "세무사 시험"
    assert focus_mod.clean_term("MMA 2026") == "mma 2026"
    for bad in ("", "a", "가" * 31, "100%", "a_b", "<b>", "--", None, 3, "줄\n바꿈" * 20):
        assert focus_mod.clean_term(bad) is None, bad


def test_focus_store(tmp_path):
    f = focus_mod.Focus(tmp_path / "focus.db")
    assert f.list() == []
    assert f.add("세무사", now=100) == ("added", 1)
    assert f.add("세무사") == ("exists", 1)
    assert f.add("고경표", now=200) == ("added", 2)
    assert [x["term"] for x in f.list()] == ["고경표", "세무사"]  # 나중에 넣은 것 먼저
    for i in range(focus_mod.ITEMS_MAX - 2):
        assert f.add(f"키워드{i}")[0] == "added"
    assert f.add("넘침") == ("full", focus_mod.ITEMS_MAX)
    assert f.remove("세무사") == (True, focus_mod.ITEMS_MAX - 1)
    assert f.remove("세무사") == (False, focus_mod.ITEMS_MAX - 1)


def _pick_db(path, now):
    """최근 3일에 「세무사」가 여러 채널에서 갑자기 늘고, 「일상」은 늘 같은 양인 서빙 DB."""
    c = sqlite3.connect(path)
    c.executescript("""CREATE TABLE v(id TEXT PRIMARY KEY, ch TEXT, title TEXT, pub INTEGER, views INTEGER, mult REAL, g24 INTEGER);
        CREATE TABLE vword(word TEXT, vid TEXT, PRIMARY KEY(word, vid)) WITHOUT ROWID;
        CREATE TABLE vtag(tag TEXT, vid TEXT, PRIMARY KEY(tag, vid)) WITHOUT ROWID;""")
    n = 0

    def add(word, days_ago, ch, table="vword", hit=False):
        nonlocal n
        n += 1
        vid = f"v{n:010d}"
        c.execute("INSERT INTO v VALUES(?,?,?,?,?,?,?)", (vid, ch, word, now - int(days_ago * DAY), 50000 if hit else 500, 5.0 if hit else 0.5, 100))
        c.execute(f"INSERT INTO {table} VALUES(?,?)", (word, vid))
        return vid
    for i in range(12):
        add("세무사", 0.2 + i * 0.2, f"ch{i % 6}", hit=i < 4)
    add("세무사", 9, "ch1")
    for i in range(10):
        vid = add("세무사시험", 0.3 + i * 0.2, f"ch{i % 5}", table="vtag")
        c.execute("INSERT INTO vword VALUES('세무사시험',?)", (vid,))
    for d in range(17):
        for k in range(4):
            add("일상", d + 0.1 * k, f"d{k}")
    for i in range(9):  # 한 채널만 몰아 올린 말은 유행으로 치지 않는다
        add("혼자말", 0.1 + i * 0.1, "solo")
    for i in range(9):
        add("쇼츠", 0.1 + i * 0.1, f"s{i}", table="vtag")
    c.commit()
    c.close()


def test_picks(tmp_path):
    now = int(time.time())
    _pick_db(tmp_path / "serve.db", now)
    c = sqlite3.connect(tmp_path / "serve.db")
    c.row_factory = sqlite3.Row
    out = focus_mod.picks(c, now)
    terms = [x["term"] for x in out["items"]]
    assert terms == ["세무사"], terms  # 늘 같은 「일상」·한 채널 「혼자말」·일반 태그 「쇼츠」는 빠진다
    top = out["items"][0]
    assert top["related"] == ["세무사시험"] and top["n"] == 12 and top["prev"] == 1 and top["chs"] == 6 and top["hits"] == 4
    assert top["lift"] > 3 and top["top_vid"]
    assert focus_mod._variant("세무사", "세무사시험") and not focus_mod._variant("리트", "래브라도리트리버")


@pytest.fixture
def site(tmp_path, monkeypatch):
    export.build(_fixture_db(tmp_path / "radar.db"), tmp_path / "serve.db")
    monkeypatch.setattr(server, "DB", tmp_path / "serve.db")
    monkeypatch.setattr(server, "PRIVATE", True)
    monkeypatch.setattr(server, "FOCUS", focus_mod.Focus(tmp_path / "focus.db"))
    server._HAS_REL.clear()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(method, path, body=None, headers=None):
        h = {"X-Radar-Focus": "1"} if headers is None else headers
        data = json.dumps(body).encode() if body is not None else None
        if data:
            h = {**h, "Content-Type": "application/json"}
        req = urllib.request.Request(base + path, data=data, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")
    yield call
    srv.shutdown()
    srv.server_close()


def test_focus_api(site, monkeypatch):
    call = site
    assert call("GET", "/api/focus") == (200, {"items": [], "n": 0, "max": focus_mod.ITEMS_MAX, "now": pytest.approx(time.time(), abs=5)})
    st, j = call("POST", "/api/focus", {"term": " #요리 "})
    assert st == 200 and j["term"] == "요리" and j["added"] and j["n"] == 1
    assert call("POST", "/api/focus", {"term": "요리"})[1]["added"] is False
    assert call("POST", "/api/focus", {"term": "x"})[0] == 400
    assert call("POST", "/api/focus", {"nope": 1})[0] == 400
    # 다른 사이트가 빌려 보내는 요청은 막는다: 화면 머리글 없음, 출처가 다른 사이트
    assert call("POST", "/api/focus", {"term": "남의것"}, headers={})[0] == 403
    assert call("POST", "/api/focus", {"term": "남의것"}, headers={"X-Radar-Focus": "1", "Sec-Fetch-Site": "cross-site"})[0] == 403
    assert call("POST", "/api/focus", {"term": "남의것"}, headers={"X-Radar-Focus": "1", "Origin": "https://evil.example"})[0] == 403
    assert call("DELETE", "/api/focus/%EC%9A%94%EB%A6%AC", headers={})[0] == 403
    st, j = call("GET", "/api/focus")
    assert st == 200 and [x["term"] for x in j["items"]] == ["요리"]
    it = j["items"][0]
    assert {"n", "n7", "hits7", "new_24h", "series", "top", "runs", "last_run"} <= set(it) and len(it["series"]) == 14
    brief = call("GET", "/api/focus?brief=1")[1]["items"][0]
    assert "series" not in brief and brief["term"] == "요리"
    assert call("GET", "/api/focus/picks")[0] == 200
    assert call("DELETE", "/api/focus/%EC%9A%94%EB%A6%AC") == (200, {"ok": True, "term": "요리", "deleted": True, "n": 0})
    # 공식 모드에서는 쓰기 경로가 없다
    monkeypatch.setattr(server, "PRIVATE", False)
    assert call("POST", "/api/focus", {"term": "요리"}, headers={"X-Radar-Focus": "1", "X-Radar-Consent": server.policy_mod.VERSION})[0] == 404


def test_timing_api(site):
    st, j = site("GET", "/api/timing?period=30")
    assert st == 200 and len(j["grid"]) == 7 and all(len(r) == 24 for r in j["grid"]) and len(j["durs"]) == 6
    assert j["total"] == sum(c["n"] for r in j["grid"] for c in r) and j["hits"] == sum(c["hits"] for r in j["grid"] for c in r)
    assert site("GET", "/api/timing?period=7")[1]["period"] == 30  # 정해 둔 기간만


class _FocusYT:
    def __init__(self):
        self.calls = []

    def search_shorts(self, query, params, pages=1):
        self.calls.append(("search", query, pages))
        return [{"id": "focusvid001", "title": "세무사 시험 후기", "views": 100, "channel_id": "UC" + "f" * 22},
                {"id": "oldvideo001", "title": "세무사 브이로그", "views": 200, "channel_id": "UC" + "f" * 22}]

    def hashtag_shorts(self, tag, pages=2):
        self.calls.append(("hashtag", tag, pages))
        return [{"id": "focusvid002", "title": "#세무사시험", "views": 5, "channel_id": None}]

    def reel_sequence(self, seed, steps=3):
        self.calls.append(("seq", seed, steps))
        return []


def test_collector_focus_seeds(tmp_path, monkeypatch):
    import db
    import focus_seeds
    import radar
    fpath = tmp_path / "srv" / "focus.db"
    fpath.parent.mkdir()
    monkeypatch.setenv("RADAR_SERVE_OUT", str(fpath.parent / "serve.db"))
    monkeypatch.delenv("RADAR_FOCUS_DB", raising=False)
    assert focus_seeds.focus_path() == fpath
    con = db.connect(tmp_path / "radar.db")
    radar.cmd_init(con, None)
    base = con.execute("SELECT COUNT(*) FROM seeds").fetchone()[0]
    assert focus_seeds.sync(con) == {"focus": 0, "added": 0, "gone": 0}  # focus.db가 없어도 평소대로
    store = focus_mod.Focus(fpath)
    store.add("세무사 시험", now=1)
    assert focus_seeds.sync(con)["added"] == 4  # 검색 3종 + 해시태그
    assert focus_seeds.sync(con)["added"] == 0
    # 채널 목록에서 먼저 본 쇼츠가 추적 키워드에 걸리면 상세 채우기 차례가 앞당겨진다
    db.upsert_channel_stub(con, "UC" + "f" * 22)
    db.upsert_stub(con, "oldvideo001", "세무사 브이로그", 10, "channel", channel_id="UC" + "f" * 22)
    con.execute("UPDATE channels SET subs=1000000 WHERE id=?", ("UC" + "f" * 22,))
    con.commit()
    assert radar.pending_hydrate(con) == 0  # 구독자 대비 조회수가 낮아 평소엔 채우지 않는 쇼츠
    yt = _FocusYT()
    db.set_state(con, "discover_step", 0)
    for _ in range(6):
        radar.discover_step(con, yt)
    done = [c for c in yt.calls if c[0] != "seq"]
    # 보통 씨앗(수백 개, 한 번도 안 돈 것)보다 추적 씨앗 4개가 먼저 돈다
    assert sorted(done) == sorted([("search", "세무사 시험", 2), ("search", "세무사 시험", 3), ("search", "세무사 시험", 4), ("hashtag", "세무사시험", 3)]), done
    src = dict(con.execute("SELECT id, source FROM videos"))
    assert src == {"focusvid001": "focus", "focusvid002": "focus", "oldvideo001": "focus"}
    assert radar.pending_hydrate(con) == 3
    first = con.execute(f"SELECT v.id FROM videos v LEFT JOIN channels c ON c.id=v.channel_id WHERE {radar.HYDRATE_WHERE} LIMIT 1").fetchone()
    assert first is not None
    # 한 번 돈 추적 씨앗은 간격이 지날 때까지 다시 돌지 않고, 보통 씨앗 차례가 된다
    yt.calls.clear()
    radar.discover_step(con, yt)
    assert yt.calls and yt.calls[0][1] != "세무사 시험"
    # 결과를 화면용으로 적는다
    assert focus_seeds.report(con)
    row = store.list()[0]
    assert row["runs"] == 4 and row["found"] == 7 and row["fresh"] == 2 and row["last_run"]
    # 화면에서 빼면 씨앗도 빠지고 보통 씨앗은 그대로
    store.remove("세무사 시험")
    assert focus_seeds.sync(con)["gone"] == 1
    assert con.execute("SELECT COUNT(*) FROM seeds WHERE kind IN ('fsearch','fhashtag')").fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM seeds").fetchone()[0] == base
    # focus.db를 읽지 못하면 씨앗을 건드리지 않는다
    store.add("남길 것", now=5)
    focus_seeds.sync(con)
    fpath.write_bytes(b"not a database")
    assert focus_seeds.terms(fpath) is None and focus_seeds.sync(con) == {"focus": None}
    assert con.execute("SELECT COUNT(*) FROM seeds WHERE kind='fsearch'").fetchone()[0] == 3
    assert focus_seeds.hashtag_of("a b") == "ab" and focus_seeds.hashtag_of("a&b") is None


def test_latin_words_match_on_word_boundary(tmp_path, monkeypatch):
    """영문 검색어는 낱말로만 걸린다(「mma」≠「teammate」). 숫자·한글이 붙은 꼴과 한글 검색어의 부분 일치는 그대로. 두 검색 방식이 같은 결과."""
    con = _fixture_db(tmp_path / "radar.db")
    ch = con.execute("SELECT id FROM channels LIMIT 1").fetchone()[0]
    now = int(time.time())
    rows = {"mmavideo001": "MMA 시상식 직캠", "mmavideo002": "Sorry, my teammate has a plan", "mmavideo003": "무대 #mma2026",
            "mmavideo004": "세무사시험 후기", "mmavideo005": "summary 요약"}
    for vid, title in rows.items():
        con.execute("""INSERT INTO videos(id,channel_id,title,published,length,views,views_at,korean,short,first_seen,hydrated_at,exact_at,source)
                       VALUES(?,?,?,?,30,5000,?,1,1,?,?,?,'search')""", (vid, ch, title, now - 3600, now, now, now, now))
    con.commit()
    export.build(con, tmp_path / "serve.db")
    monkeypatch.setattr(server, "DB", tmp_path / "serve.db")
    server._HAS_REL.clear()
    c = server.conn()

    def found(q, c_arg):
        w, a = server.video_filters({"q": [q], "period": ["0"], "tab": ["all"]}, now, c_arg)
        return sorted(r[0] for r in c.execute(f"SELECT v.id FROM v WHERE {w}", a) if r[0].startswith("mmavideo"))
    for q, want in (("mma", ["mmavideo001", "mmavideo003"]), ("MMA", ["mmavideo001", "mmavideo003"]), ("세무사", ["mmavideo004"]),
                    ("team", []), ("summary", ["mmavideo005"])):
        assert found(q, c) == want, q          # 검색용 표
        assert found(q, None) == want, q       # 예전 방식
    assert server._wb("AI로 만든", "ai") == 1 and server._wb("daily", "ai") == 0 and server._wb(None, "ai") == 0


def test_app_js_function_names_unique():
    """app.js는 한 파일에 함수 선언을 모아 둔다: 같은 이름을 두 번 선언하면 뒤의 것이 앞의 것을 조용히 덮는다
    (키워드 칸 그리기 함수가 상세 닫을 때 커서를 돌려놓는 focusItem을 덮었던 일)."""
    import re
    js = (ROOT / "server/static/app.js").read_text(encoding="utf-8")
    names = re.findall(r"^(?:async )?function (\w+)\(", js, re.M)
    assert len(names) > 100
    assert not sorted({n for n in names if names.count(n) > 1})
