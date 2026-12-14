"""Private mode restores real routing while retaining auth and error boundaries."""
import sys, time, json
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "collector"))
sys.path.insert(0, str(ROOT / "server"))
import export, server
from test_core import _fixture_db

@pytest.fixture(autouse=True)
def private_mode(monkeypatch):
    monkeypatch.setattr(server, "PRIVATE", True)
    server._HAS_REL.clear()

def test_server_500_hides_raw(tmp_path, monkeypatch, capsys):
    """읽기 API가 터져도 응답에는 일반 문구·code=server만, 원문(database is locked)은 서버 로그(stderr)에만. 없는 채널·영상은 404, 모양이 틀린 ID는 400."""
    import threading, urllib.request, urllib.error
    from http.server import ThreadingHTTPServer
    sys.path.insert(0, str(ROOT / "server"))
    import server
    export.build(_fixture_db(tmp_path / "radar.db"), tmp_path / "serve.db")
    monkeypatch.setattr(server, "DB", tmp_path / "serve.db")
    server._HAS_REL.clear()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def get(path):
        try:
            with urllib.request.urlopen(base + path, timeout=10) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    try:
        assert get("/api/channel/UC" + "x" * 22)[0] == 404
        assert get("/api/video/zzzzzzzzzzz")[0] == 404
        assert get("/api/channel/nope")[0] == 400
        real = server.H.api

        def boom(self, route, qs):
            if route == "briefing":
                raise sqlite3.OperationalError("database is locked")
            return real(self, route, qs)
        monkeypatch.setattr(server.H, "api", boom)
        st, raw = get("/api/briefing")
        js = json.loads(raw)
        assert st == 500 and js["code"] == "server" and "locked" not in raw and "다시 시도" in js["error"]
        assert "database is locked" in capsys.readouterr().err
        assert get("/api/meta")[0] == 200
    finally:
        srv.shutdown()
        srv.server_close()


def test_hidden_channels_api(tmp_path, monkeypatch):
    """숨긴 채널(xch=): 쇼츠 목록·브리핑 줄·떡상 채널·대본 모음·채널 순위에서 빠지고, 모양이 틀린 ID는 무시. 채널 화면·ids=·chs=는 그대로."""
    import threading, urllib.request
    from http.server import ThreadingHTTPServer
    sys.path.insert(0, str(ROOT / "server"))
    import server
    con = _fixture_db(tmp_path / "radar.db")
    now = int(time.time())
    mid = "UCc" + "0" * 21
    con.execute("INSERT INTO channels(id,title,subs,korean) VALUES(?,'중간채널',1000,1)", (mid,))
    for i, views in enumerate([3000, 3000, 3000, 3000, 30000]):
        con.execute("INSERT INTO videos(id,channel_id,title,published,length,views,views_at,korean,short,first_seen) VALUES(?,?,?,?,?,?,?,1,1,?)",
                    (f"mid{i:08d}", mid, f"중간 채널 쇼츠 {i}", now - 3600 * (i + 2), 30, views, now, now))
    for vid in ("mid00000004", "big00000004"):
        con.execute("INSERT INTO extras(video_id,fetched_at,transcript,comments) VALUES(?,?,?,'[]')", (vid, now, "첨 문장입니다. 둘째 문장."))
    con.commit()
    export.build(con, tmp_path / "serve.db")
    monkeypatch.setattr(server, "DB", tmp_path / "serve.db")
    server._HAS_REL.clear()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    get = lambda p: json.loads(urllib.request.urlopen(base + p, timeout=10).read())
    big = "UCa" + "0" * 21
    try:
        allv = get("/api/videos?tab=all&period=0&views=0&limit=120")
        hid = get(f"/api/videos?tab=all&period=0&views=0&limit=120&xch={mid},{big},nope")
        assert allv["total"] == 12 and hid["total"] == 2 and {v["ch"] for v in hid["items"]} == {"UCb" + "0" * 21}
        # 검색에서도 빠지고, 모양이 틀린 값만 있으면 걸러 내지 않는다
        assert get(f"/api/videos?tab=all&period=0&views=0&q=%EC%A4%91%EA%B0%84&xch={mid}")["total"] == 0
        assert get("/api/videos?tab=all&period=0&views=0&xch=nope,UCzz")["total"] == 12
        # 참고함(ids=)·찜(chs=)은 화면이 xch를 안 붙이므로 그대로
        assert get(f"/api/videos?tab=all&period=0&views=0&chs={mid}")["total"] == 5
        b0, b1 = get("/api/briefing"), get(f"/api/briefing?xch={mid}")
        assert "mid00000004" in [v["id"] for v in b0["top"]] and mid in [c["id"] for c in b0["channels"]]
        assert not any(v["ch"] == mid for k in ("top", "fast", "small") for v in b1[k])
        assert mid not in [c["id"] for c in b1["channels"]]
        assert b1["stats"] == b0["stats"]  # 숫자 카드는 수집 규모라 그대로
        s0, s1 = get("/api/scripts"), get(f"/api/scripts?xch={mid}")
        assert {v["id"] for v in s0["items"]} == {"mid00000004", "big00000004"} and [v["id"] for v in s1["items"]] == ["big00000004"]
        c0, c1 = get("/api/channels?period=0&mult=1"), get(f"/api/channels?period=0&mult=1&xch={mid}")
        assert mid in [c["id"] for c in c0["items"]] and mid not in [c["id"] for c in c1["items"]]
        assert get(f"/api/channel/{mid}?xch={mid}")["n"] == 5  # 숨긴 채널 화면은 그대로 열린다
        many = ",".join(f"UC{i:022d}" for i in range(150))
        assert len(server.xch_of({"xch": [many]})) == server.XCH_MAX
    finally:
        srv.shutdown()
        srv.server_close()


def _css_tokens():
    """style.css의 라이트(:root)·다크(명시적 data-theme) 색 토큰"""
    import re
    css = (ROOT / "server" / "static" / "style.css").read_text()
    light_src = css.split('html[data-theme="dark"]')[0]
    dark_src = css.split('html[data-theme="dark"]')[1].split("}")[0]
    tok = lambda s: dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", s))
    light = tok(light_src)
    return light, {**light, **tok(dark_src)}


def _ratio(a, b):
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    la, lb = lum(a), lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)
