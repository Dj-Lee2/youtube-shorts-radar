import sys, sqlite3, json, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collector"))
from parse import parse_count
from yt import search_params, seq_params, is_korean
import export


def test_parse_count():
    assert parse_count("조회수 6.8만회") == 68000
    assert parse_count("구독자 374만명") == 3740000
    assert parse_count("1.2천") == 1200
    assert parse_count("조회수 804,273회") == 804273
    assert parse_count("3.1억") == 310000000
    assert parse_count("조회수 없음") == 0
    assert parse_count("") is None


def test_params():
    assert search_params() == "EgIQCQ=="
    assert search_params(upload=3) == "EgQIAxAJ"
    assert search_params(upload=3, sort=3, kind=1, duration=1) == "CAMSBggDEAEYAQ=="
    assert seq_params("QvMjNxpMmPo") == "CgtRdk1qTnhwTW1Qbw=="


def test_korean():
    import unicodedata
    assert is_korean("수능 주식 문제")
    assert not is_korean("Funny cat", None, "")
    # 해시태그 도배만 한글이면 한국어가 아니다
    assert not is_korean("#한국여행#서울여행#한국일상 #K드라마 #joseon")
    assert is_korean("오늘 점심 #먹방")
    # 맥에서 올린 풀어쓴 자모(NFD)와 낱자도 한글
    assert is_korean(unicodedata.normalize("NFD", "역대급 얼음 깨기"))
    assert is_korean("ㅋㅋㅋ")
    assert not is_korean("ㅤㅤ✦ @rain")  # 빈칸 대용 한글 채움 문자(U+3164)


def test_channel_korean():
    from yt import channel_korean, video_korean, is_foreign
    spam = "#한국여행#서울여행#한국일상#한국생활#한국음식#맛집#먹방#KPOP"
    # 벵골어 채널이 한국 해시태그만 도배 → 비한국
    assert channel_korean("মেয়ে আমি ভালো ", "", [spam, spam, "কি একানে #reels"], []) == 0
    assert channel_korean("Md Samad", "", [spam, spam, spam], []) == 0
    # 영어 제목 채널, 목록 제목만 자동 번역된 한글 → 원래 제목 기준 비한국
    assert channel_korean("PawnVault", "", ["Testing Cars Using Rubber Bands", "This Girl Ruined a Sculpture"],
                          ["고무줄로 자동차 시험", "조각상을 망친 소녀"]) == 0
    # 베트남어
    assert channel_korean("Khánh Dương Xe Tải", "Xe tải đường dài", ["Cuộc sống vui vẻ trên xe tải"], []) == 0
    # 한국 채널: 채널명 한글, 또는 영문 채널명이라도 제목 절반 이상 한국어
    assert channel_korean("불펌아님", "", ["Funny clip #shorts"], []) == 1
    assert channel_korean("GUGU", "", ["오늘의 레전드", "역대급 반전", "English one"], []) == 1
    # 일본어 태그 한 개 섞인 한국 골프 채널은 그대로 한국
    assert channel_korean("몽땅골프", "", ["비 오는날 우산 #골프 #golf #ゴルフ"], []) == 1
    assert channel_korean("Unknown", "", [], []) is None
    assert not is_foreign("하트 ♥ ㅋㅋ")  # 기호는 다른 문자권이 아니다
    # 쇼츠: 채널 판정을 따르고, 없으면 제목
    assert video_korean("Funny", "x", "", 1) == 1
    assert video_korean("오늘 점심", "x", "", 0) == 0
    assert video_korean("오늘 점심", "x", "", None) == 1
    assert video_korean(spam, "Md", "", None) == 0
    assert video_korean("ভালো ভালো", "x", "한국", None) == 0


def test_rejudge(tmp_path, capsys):
    import db, radar, argparse
    con = db.connect(tmp_path / "radar.db")
    bad, good = "UCx" + "0" * 21, "UCy" + "0" * 21
    spam = "#한국여행#서울여행#한국일상#한국생활"
    con.execute("INSERT INTO channels(id,title,korean) VALUES(?,'Md Samad',1)", (bad,))
    con.execute("INSERT INTO channels(id,title,korean) VALUES(?,'한국채널',1)", (good,))
    for i in range(3):
        con.execute("INSERT INTO videos(id,channel_id,title,korean,short,hydrated_at) VALUES(?,?,?,1,1,1)", (f"bad{i:08d}", bad, spam))
        con.execute("INSERT INTO videos(id,channel_id,title,korean,short,hydrated_at) VALUES(?,?,?,1,1,1)", (f"gud{i:08d}", good, "오늘의 영상"))
    con.execute("INSERT INTO videos(id,channel_id,title,korean) VALUES('badlockup01',?, 'x', NULL)", (bad,))
    con.commit()
    radar.cmd_rejudge(con, argparse.Namespace(dry_run=True))
    assert con.execute("SELECT korean FROM channels WHERE id=?", (bad,)).fetchone()[0] == 1  # 미리보기는 안 바꿈
    radar.cmd_rejudge(con, argparse.Namespace(dry_run=False))
    k = dict(con.execute("SELECT id, korean FROM channels"))
    assert k[bad] == 0 and k[good] == 1
    v = dict(con.execute("SELECT id, korean FROM videos"))
    assert all(v[f"bad{i:08d}"] == 0 for i in range(3)) and all(v[f"gud{i:08d}"] == 1 for i in range(3))
    assert v["badlockup01"] == 0
    capsys.readouterr()


def test_growth():
    D = 86400
    pts = [(0, 100), (D, 1100), (2 * D, 1600)]
    assert export.growth(pts, D, None) == 500
    # 하루가 안 된 새 쇼츠는 전부 24시간 안에 난 조회수
    assert export.growth([(5000, 900)], D, 1000) == 900
    # 기록이 짧고 오래된 쇼츠는 알 수 없음
    assert export.growth([(10 * D, 900)], D, 0) is None
    assert export.velocity([(0, 0), (7200, 2000)]) == 1000.0
    assert export.velocity([(0, 0), (60, 2000)]) is None


def test_tags():
    assert export.tags_of("웃긴 #강아지 #Shorts 영상", "#강아지 #일상", "[]") == ["강아지", "일상"]


def test_topics():
    from topics import classify, TOPICS
    assert classify("고양이 집사 브이로그") == "animal"
    assert classify("직장인 퇴근 후 두바이 먹방") == "food"
    assert classify("나스닥 5% 폭락인데 우리엔 호재?") == "money"
    assert classify("롤러코스터 타는 법") != "game"
    assert classify("아무 낱말도 없는 제목", category="News & Politics") == "news"
    assert classify("", category=None) == "people"
    assert len({slug for slug, _, _ in TOPICS}) == len(TOPICS)


def test_words():
    assert export.words_of("고양이가 휴가를 떠난 이유 #shorts ㅋㅋ") == ["고양이", "휴가", "떠난"]
    assert export.words_of("미국에서 10월 7만 달러 the") == ["미국", "달러"]
    assert export.words_of("전문가 강아지도") == ["전문가", "강아지"]
    # 제목 틀 낱말(이유·방법·하루)·동사 조각(받은·생기는)·한 글자+조사(돈이·앞에서)·TOP5는 키워드가 아니다
    assert export.words_of("하루 만에 돈이 생기는 방법 앞에서 집에서 받은 TOP5 top 비트코인") == ["비트코인"]


def test_merge_words():
    rows = [("아빠가", "a"), ("아빠", "b"), ("아빠", "c"), ("고양이", "d"), ("고양이", "e"),
            ("사람들", "f"), ("사람이", "g"), ("아이들", "h"), ("아빠", "a")]
    got = export.merge_words(rows)
    # 아빠가→아빠(뗀 꼴이 더 자주 나옴), 고양이는 '고양'이 없어 그대로, 사람들·사람이는 불용어 '사람'이라 버림,
    # 아이들은 '아이'가 없어 그대로, 같은 쇼츠에 두 꼴이 있으면 하나로
    assert got == [("고양이", "d"), ("고양이", "e"), ("아빠", "a"), ("아빠", "b"), ("아빠", "c"), ("아이들", "h")]


def test_rel():
    per = {"a": [(100, None, 0), (200, None, 0), (300, None, 0), (400, None, 0), (None, None, 0), (500, None, 0)],
           "b": [(10, None, 0)] * 4}
    meds = export.channel_medians(per)
    assert meds["a"] == (300, 5)
    assert meds["b"] == (10, 4)
    assert export.rel_of(900, *meds["a"]) == 3.0
    # 표본 5개 미만 채널은 평소 대비를 내지 않는다
    assert export.rel_of(100, *meds["b"]) is None
    assert export.rel_of(None, 300, 5) is None
    assert export.rel_of(5, 0, 9) is None


def _fixture_db(path):
    import db
    con = db.connect(path)
    now = int(time.time())
    big, small = "UCa" + "0" * 21, "UCb" + "0" * 21
    con.execute("INSERT INTO channels(id,title,subs,korean) VALUES(?,'큰채널',100000,1)", (big,))
    con.execute("INSERT INTO channels(id,title,subs,korean) VALUES(?,'작은채널',1000,1)", (small,))
    for i, views in enumerate([1000, 2000, 3000, 4000, 30000]):
        con.execute("INSERT INTO videos(id,channel_id,title,published,length,views,views_at,korean,short,first_seen) VALUES(?,?,?,?,?,?,?,1,1,?)",
                    (f"big{i:08d}", big, f"큰 채널 쇼츠 {i}", now - 3600 * (i + 2), 30, views, now, now))
    for i, views in enumerate([500, 9000]):
        con.execute("INSERT INTO videos(id,channel_id,title,published,length,views,views_at,korean,short,first_seen) VALUES(?,?,?,?,?,?,?,1,1,?)",
                    (f"sml{i:08d}", small, f"작은 채널 쇼츠 {i}", now - 3600 * (i + 2), 30, views, now, now))
    con.commit()
    return con


def test_export_rel(tmp_path):
    con = _fixture_db(tmp_path / "radar.db")
    out = tmp_path / "serve.db"
    export.build(con, out)
    s = sqlite3.connect(out)
    rel = dict(s.execute("SELECT id, rel FROM v"))
    assert rel["big00000004"] == 10.0  # 30000 ÷ 중앙값 3000
    assert rel["big00000000"] == round(1000 / 3000, 3)
    assert rel["sml00000001"] is None  # 쇼츠 2개뿐인 채널
    meta = {k: json.loads(v) for k, v in s.execute("SELECT k, v FROM meta")}
    assert meta["n_rel"] == 5
    # 현황 화면용: 수집 시작 시각, 두 번 이상 잰 쇼츠 수(스냅샷 없는 fixture라 0)
    assert meta["since"] == con.execute("SELECT MIN(first_seen) FROM videos").fetchone()[0]
    assert meta["remeasured"] == 0
    assert dict(s.execute("SELECT id, med_views FROM ch"))["UCb" + "0" * 21] == 4750


def test_server_rel_sort(tmp_path):
    import os
    sys.path.insert(0, str(ROOT / "server"))
    import server
    # 옛 serve.db(rel 컬럼 없음)에서도 죽지 않고 구독자 대비로 정렬한다
    old = tmp_path / "old.db"
    c = sqlite3.connect(old)
    c.execute("CREATE TABLE v(id, ch, title, pub, dur, cat, views, subs, mult, g24, g7, vph, tags, first_seen, upd, extra, topic)")
    c.commit()
    server.DB = old
    server._HAS_REL.clear()
    assert not server.has_rel(c)
    assert server.order_of(c, "rel") == server.SORTS["mult"]
    assert server.vcols(c).endswith("NULL AS rel")
    c.execute(f"SELECT {server.vcols(c)} FROM v").fetchall()
    # 새 serve.db
    con = _fixture_db(tmp_path / "radar.db")
    new = tmp_path / "serve.db"
    export.build(con, new)
    os.utime(new, ns=(1, 1))
    server.DB = new
    c2 = server.conn()
    assert server.has_rel(c2)
    assert server.order_of(c2, "rel") == "v.rel DESC"
    ids = [r["id"] for r in c2.execute(f"SELECT {server.vcols(c2)} FROM v ORDER BY {server.order_of(c2, 'rel')} NULLS LAST")]
    assert ids[0] == "big00000004" and ids[-1].startswith("sml")


def test_channel_rank():
    sys.path.insert(0, str(ROOT / "server"))
    import server
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE v(id, ch, views)")
    c.executemany("INSERT INTO v VALUES (?,?,?)", [("a", "X", 500), ("b", "X", 100), ("c", "X", 300), ("d", "X", None), ("e", "Y", 9999)])
    assert server.channel_rank(c, "X", 500) == (1, 4)
    assert server.channel_rank(c, "X", 300) == (2, 4)
    assert server.channel_rank(c, "X", 100) == (3, 4)
    assert server.channel_rank(c, "X", None) == (None, 4)
    assert server.channel_rank(c, "Y", 9999) == (1, 1)
    assert server.channel_rank(c, "Z", 10) == (1, 0)


def test_briefing_top_by_rel(tmp_path):
    import os
    sys.path.insert(0, str(ROOT / "server"))
    import server
    con = _fixture_db(tmp_path / "radar.db")
    now = int(time.time())
    # 구독자 1천·평소 3천 회 채널의 3만 회 쇼츠: 구독자 대비 ×30, 평소 대비 ×10
    mid = "UCc" + "0" * 21
    con.execute("INSERT INTO channels(id,title,subs,korean) VALUES(?,'중간채널',1000,1)", (mid,))
    for i, views in enumerate([3000, 3000, 3000, 3000, 30000]):
        con.execute("INSERT INTO videos(id,channel_id,title,published,length,views,views_at,korean,short,first_seen) VALUES(?,?,?,?,?,?,?,1,1,?)",
                    (f"mid{i:08d}", mid, f"중간 채널 쇼츠 {i}", now - 3600 * (i + 2), 30, views, now, now))
    # 쇼츠 2개뿐인 채널의 5만 회 쇼츠: 구독자 대비 ×50이지만 평소 대비 없음
    tiny = "UCd" + "0" * 21
    con.execute("INSERT INTO channels(id,title,subs,korean) VALUES(?,'작은채널2',1000,1)", (tiny,))
    for i, views in enumerate([50000, 900]):
        con.execute("INSERT INTO videos(id,channel_id,title,published,length,views,views_at,korean,short,first_seen) VALUES(?,?,?,?,?,?,?,1,1,?)",
                    (f"tny{i:08d}", tiny, f"작은 채널 쇼츠 {i}", now - 3600 * (i + 2), 30, views, now, now))
    con.commit()
    out = tmp_path / "serve.db"
    export.build(con, out)
    os.utime(out, ns=(2, 2))
    server.DB = out
    server._HAS_REL.clear()
    b = server.briefing(server.conn(), now)
    assert b["top_sort"] == "rel"
    ids = [v["id"] for v in b["top"]]
    # 구독자 대비는 ×50이 높지만 평소 대비가 없어 뒤로 간다
    assert ids[0] == "mid00000004" and ids[-1] == "tny00000000"
    assert "rel" in b["top"][0]
    # 조회수 1만 미만은 구독자 대비 ×3 이상이어도 브리핑·숫자 카드에서 빠진다(sml00000001 9천 회 ×9, mid0~3 3천 회 ×3)
    assert "sml00000001" not in ids and not any(i.startswith("mid0000000") and i != "mid00000004" for i in ids)
    assert [v["id"] for v in b["small"]] == ["tny00000000", "mid00000004"]
    assert b["stats"]["hits_7d"] == 2 and b["stats"]["mega_7d"] == 2 and b["stats"]["small_30d"] == 2
    assert b["min_views"] == 10000
    # 사이드바 개수(meta)도 같은 하한
    meta = {k: json.loads(v) for k, v in sqlite3.connect(out).execute("SELECT k, v FROM meta")}
    assert meta["n_hot"] == 2 and meta["n_small"] == 2 and meta["min_views"] == 10000


def test_export_nfc_title(tmp_path):
    import unicodedata
    con = _fixture_db(tmp_path / "radar.db")
    nfd = unicodedata.normalize("NFD", "역대급 얼음 깨기 #얼음")
    con.execute("UPDATE videos SET title=? WHERE id='big00000004'", (nfd,))
    con.commit()
    out = tmp_path / "serve.db"
    export.build(con, out)
    s = sqlite3.connect(out)
    assert s.execute("SELECT title FROM v WHERE id='big00000004'").fetchone()[0] == "역대급 얼음 깨기 #얼음"
    assert s.execute("SELECT COUNT(*) FROM vtag WHERE tag='얼음' AND vid='big00000004'").fetchone()[0] == 1


def test_extras_plan():
    now = 10_000_000
    D = 86400
    items = [
        # vid, pub, views, rel, mult
        ("tier0_hi", now - D, 50_000, 12.0, 0.5),      # 평소 대비 ×12 → 맨 앞
        ("tier0_lo", now - D, 20_000, 3.5, 40.0),      # 평소 대비 ×3.5
        ("tier1", now - D, 2_000_000, None, 900.0),    # 평소 대비 없음 → 구독자 대비로 ②
        ("tier2", now - D, 800_000, 1.2, 2.0),         # 채널 평소 수준이지만 30만+ → ③
        ("low_views", now - D, 9_000, 20.0, 50.0),     # 1만 미만
        ("old", now - 61 * D, 5_000_000, 9.0, 9.0),    # 60일 지남
        ("normal", now - D, 50_000, 1.1, 0.8),         # 배수 모두 ×3 미만, 30만 미만
        ("have", now - D, 90_000, 30.0, 30.0),         # 이미 모음(최근)
        ("stale", now - D, 90_000, 4.0, 4.0),          # 14일 지난 대본 → 갱신 대상
        ("err_wait", now - D, 90_000, 25.0, 1.0),      # 1시간 전 429 → 6시간 뒤 재시도
        ("err_due", now - D, 90_000, 5.0, 1.0),        # 7시간 전 429 → 다시 대기열
        ("err_hard", now - D, 90_000, 6.0, 1.0),       # 하루 전 다른 오류 → 3일 기다림
    ]
    extras = {
        "have": (now - D, None), "stale": (now - 15 * D, None),
        "err_wait": (now - 3600, "HTTP Error 429: Too Many Requests"),
        "err_due": (now - 7 * 3600, "HTTP Error 429: Too Many Requests"),
        "err_hard": (now - D, "Video unavailable"),
    }
    queue, state = export.extras_plan(items, extras, now)
    assert queue == ["tier0_hi", "err_due", "stale", "tier0_lo", "tier1", "tier2"]
    assert state["tier0_hi"] == (1, "queued", None)
    assert state["err_due"] == (2, "err", None)
    assert state["tier2"] == (6, "queued", None)
    assert state["err_wait"] == (None, "err", now - 3600 + 6 * 3600)
    assert state["err_hard"] == (None, "err", now - D + 3 * D)
    assert state["low_views"][1] == "views" and state["old"][1] == "old" and state["normal"][1] == "score"
    # 이미 대본이 있는 쇼츠는 안내가 필요 없다(갱신 대기여도)
    assert "have" not in state and "stale" not in state


def test_export_xq(tmp_path):
    con = _fixture_db(tmp_path / "radar.db")
    now = int(time.time())
    con.execute("INSERT INTO extras(video_id,fetched_at,err) VALUES('sml00000001',?,'HTTP Error 429')", (now - 3600,))
    con.commit()
    out = tmp_path / "serve.db"
    export.build(con, out)
    s = sqlite3.connect(out)
    xq = {r[0]: r[1:] for r in s.execute("SELECT vid, pos, why, retry FROM xq")}
    assert xq["big00000004"] == (1, "queued", None)  # 평소 대비 ×10, 조회수 3만
    assert xq["big00000000"] == (None, "views", None)
    assert xq["sml00000001"] == (None, "views", None)  # 실패 기록이 있어도 1만 미만이면 대상 아님
    meta = {k: json.loads(v) for k, v in s.execute("SELECT k, v FROM meta")}
    assert meta["x_queue"] == 1 and meta["x_per_run"] == 30 and meta["x_every_h"] == 2

    sys.path.insert(0, str(ROOT / "server"))
    import server
    s.row_factory = sqlite3.Row
    info = server.extras_queue_info(s, "big00000004")
    assert info["pos"] == 1 and info["why"] == "queued" and info["per_run"] == 30 and info["queue"] == 1
    assert server.extras_queue_info(s, "없는영상") is None
    # 옛 serve.db(xq 없음)에서도 죽지 않는다
    old = sqlite3.connect(":memory:")
    old.row_factory = sqlite3.Row
    assert server.extras_queue_info(old, "big00000004") is None


def test_extras_queue_and_fail(tmp_path):
    import radar
    con = _fixture_db(tmp_path / "radar.db")
    now = int(time.time())
    assert radar.extras_queue(con, now) == ["big00000004"]
    # 실패 기록 → 6시간 동안 대기열에서 빠진다
    radar._x_fail(con, "big00000004", now, "HTTP Error 429: Too Many Requests")
    assert radar.extras_queue(con, now) == []
    assert radar.extras_queue(con, now + 6 * 3600 + 1) == ["big00000004"]
    # 갱신하다 실패해도 이미 모은 대본은 지우지 않는다
    con.execute("INSERT OR REPLACE INTO extras(video_id,fetched_at,transcript,err) VALUES('big00000003',?,'[0:01] 안녕',NULL)", (now - 20 * 86400,))
    radar._x_fail(con, "big00000003", now, "timeout")
    r = con.execute("SELECT transcript, err, fetched_at FROM extras WHERE video_id='big00000003'").fetchone()
    assert tuple(r) == ("[0:01] 안녕", None, now)


def _ko_info(manual=None, auto=None, comments=None):
    tr = lambda u: [{"ext": "srv1", "url": u + "&fmt=srv1"}, {"ext": "json3", "url": u}]  # noqa: E731
    return {"subtitles": {k: tr(u) for k, u in (manual or {}).items()},
            "automatic_captions": {k: tr(u) for k, u in (auto or {}).items()},
            "comments": comments or [], "like_count": 77, "comment_count": 5}


def test_pick_ko_sub():
    import radar
    # 수동 한국어 자막이 먼저, 자동은 음성 인식 원문(ko-orig) → 번역(ko)
    assert radar.pick_ko_sub(_ko_info({"ko": "M"}, {"ko-orig": "A", "ko": "A"})) == "M"
    assert radar.pick_ko_sub(_ko_info({"en": "E"}, {"ko": "T", "ko-orig": "A"})) == "A"
    assert radar.pick_ko_sub(_ko_info(auto={"ko": "T", "en": "E"})) == "T"
    # 한국어가 없거나 json3가 없으면 「자막 없음」
    assert radar.pick_ko_sub(_ko_info(auto={"en": "E"})) is None
    assert radar.pick_ko_sub({"automatic_captions": {"ko": [{"ext": "vtt", "url": "x"}]}}) is None
    assert radar.pick_ko_sub({}) is None
    assert radar.json3_text({"events": [{"tStartMs": 61500, "segs": [{"utf8": "안녕"}, {"utf8": "하세요"}]}, {"segs": [{"utf8": "\n"}]}]}) == "[1:01] 안녕하세요"


def test_extras_plan_sub_retry():
    now = 10_000_000
    D = 86400
    items = [("sub_wait", now - D, 90_000, 9.0, 1.0), ("sub_due", now - D, 90_000, 8.0, 1.0),
             ("sub_old", now - 70 * D, 90_000, 8.0, 1.0), ("nosub", now - D, 90_000, 7.0, 1.0)]
    extras = {
        "sub_wait": (now - 3 * 3600, None, "HTTP Error 429: Too Many Requests", now - 3 * 3600),  # 3시간 전 자막만 429
        "sub_due": (now - D, None, "HTTP Error 429: Too Many Requests", now - 7 * 3600),
        "sub_old": (now - D, None, "HTTP Error 429", now - D),
        "nosub": (now - D, None, None, now - D),  # 자막 없음(대본 '')은 다시 받지 않는다
    }
    queue, state = export.extras_plan(items, extras, now)
    assert queue == ["sub_due"]
    assert state["sub_due"] == (1, "sub", None)
    assert state["sub_wait"] == (None, "sub", now - 3 * 3600 + 6 * 3600)
    assert state["sub_old"] == (None, "sub", None)
    assert "nosub" not in state


def test_cmd_extras_keeps_comments_on_sub_429(tmp_path, monkeypatch, capsys):
    import argparse, urllib.error, db, radar
    con = _fixture_db(tmp_path / "radar.db")
    now = int(time.time())
    calls = []
    cm = [{"author": "@a", "text": "웃기다", "like_count": 3, "timestamp": now, "parent": "root"}]

    def fake_info(vid, td, comments):
        calls.append(("info", vid, comments))
        return _ko_info(auto={"ko-orig": "U", "ko": "U"}, comments=cm if comments else []), ""

    def sub_429(url, timeout=20):
        calls.append(("sub", url))
        raise urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)

    monkeypatch.setattr(db, "now", lambda: now)
    monkeypatch.setattr(radar, "ytdlp_info", fake_info)
    monkeypatch.setattr(radar, "fetch_sub", sub_429)
    monkeypatch.setattr(radar.time, "sleep", lambda s: None)
    args = argparse.Namespace(limit=5)
    radar.cmd_extras(con, args)
    # 자막 요청은 한 번(ko·ko-orig 같은 주소를 두 번 받지 않음), 댓글·좋아요는 저장
    assert calls == [("info", "big00000004", True), ("sub", "U")]
    r = con.execute("SELECT transcript, comments, likes, err, sub_err, sub_at FROM extras WHERE video_id='big00000004'").fetchone()
    assert r["transcript"] is None and r["err"] is None and "429" in r["sub_err"] and r["sub_at"] == now
    assert json.loads(r["comments"])[0]["t"] == "웃기다" and r["likes"] == 77
    log = json.loads(con.execute("SELECT detail FROM runlog WHERE action='extras'").fetchone()[0])
    assert log["sub_429"] == 1 and log["requests"] == 2 and log["r429"] == 0.5
    assert "요청 제한(429): 1/2회" in capsys.readouterr().out
    # 서빙 DB: 댓글은 있고 대본만 6시간 뒤 다시(why='sub')
    out = tmp_path / "serve.db"
    export.build(con, out)
    s = sqlite3.connect(out)
    assert s.execute("SELECT pos, why, retry FROM xq WHERE vid='big00000004'").fetchone() == (None, "sub", now + 6 * 3600)
    assert s.execute("SELECT transcript FROM extra WHERE vid='big00000004'").fetchone() == (None,)

    # 6시간 뒤: 대본만 다시(yt-dlp는 댓글 없이), 받은 대본 저장·댓글은 그대로
    calls.clear()
    monkeypatch.setattr(db, "now", lambda: now + 6 * 3600 + 5)
    monkeypatch.setattr(radar, "fetch_sub", lambda url, timeout=20: calls.append(("sub", url)) or "[0:00] 대본")
    radar.cmd_extras(con, args)
    assert calls == [("info", "big00000004", False), ("sub", "U")]
    r = con.execute("SELECT transcript, comments, sub_err, fetched_at FROM extras WHERE video_id='big00000004'").fetchone()
    assert r["transcript"] == "[0:00] 대본" and r["sub_err"] is None and r["fetched_at"] == now
    assert json.loads(r["comments"])[0]["t"] == "웃기다"
    # 대본이 있으면 14일 갱신 때 자막은 다시 받지 않는다
    calls.clear()
    monkeypatch.setattr(db, "now", lambda: now + 15 * 86400)
    radar.cmd_extras(con, args)
    assert calls == [("info", "big00000004", True)]
    assert con.execute("SELECT transcript FROM extras WHERE video_id='big00000004'").fetchone()[0] == "[0:00] 대본"


def test_cmd_extras_no_ko_sub_and_pause(tmp_path, monkeypatch):
    import argparse, urllib.error, radar
    con = _fixture_db(tmp_path / "radar.db")
    monkeypatch.setattr(radar, "ytdlp_info", lambda vid, td, comments: (_ko_info(auto={"en": "E"}), ""))
    monkeypatch.setattr(radar, "fetch_sub", lambda *a, **k: (_ for _ in ()).throw(AssertionError("자막 없는데 요청함")))
    monkeypatch.setattr(radar.time, "sleep", lambda s: None)
    radar.cmd_extras(con, argparse.Namespace(limit=5))
    r = con.execute("SELECT transcript, sub_err FROM extras WHERE video_id='big00000004'").fetchone()
    assert tuple(r) == ("", None)  # 「자막 없음」은 확정, 다시 시도하지 않음
    assert radar.extras_queue(con, int(time.time()) + 86400) == []
    # 한 회차에 429가 SUB_PAUSE_AFTER번 나면 남은 쇼츠는 자막을 쉬고 6시간 뒤로
    assert radar.get_sub(_ko_info(auto={"ko": "T"}), rest=True) == (None, "HTTP Error 429 (이번 회차 자막 쉼)", "sub_rest")
    assert export.x_retry_after("HTTP Error 429 (이번 회차 자막 쉼)") == 6 * 3600


def test_db_migrate_extras(tmp_path):
    import db
    p = tmp_path / "old.db"
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE extras(video_id TEXT PRIMARY KEY, fetched_at INTEGER, transcript TEXT, comments TEXT, likes INTEGER, comment_count INTEGER, err TEXT)")
    c.execute("INSERT INTO extras(video_id, fetched_at, transcript) VALUES('a', 1, '')")
    c.commit()
    c.close()
    con = db.connect(p)
    cols = [r[1] for r in con.execute("PRAGMA table_info(extras)")]
    assert cols[-2:] == ["sub_err", "sub_at"]
    db.migrate(con)  # 두 번 불러도 괜찮다
    assert tuple(con.execute("SELECT transcript, sub_err FROM extras").fetchone()) == ("", None)


def test_hook_line():
    sys.path.insert(0, str(ROOT / "server"))
    import notes
    tx = "[0:00] 지삼제처럼\n[0:02] 결국에는 그 가치가 드러날 거다.\n[0:03] 일단 이렇게 보는 부분이"
    assert notes.hook_line(tx) == "지삼제처럼 결국에는 그 가치가 드러날 거다."
    # [음악]·>> 표시·빈 줄은 빼고, 너무 짧은 첫 문장(예.)은 다음 문장까지
    tx2 = "[0:05] [음악]\n[0:06] >> 예.\n[0:08] 세상에서 가장 비싼 동전이라며 400억 원을 부른 남자. 다음"
    assert notes.hook_line(tx2) == "예. 세상에서 가장 비싼 동전이라며 400억 원을 부른 남자."
    long = "\n".join(f"[0:{i:02d}] 아주 긴 말이 끝없이 이어지는 조각 {i}" for i in range(30))
    assert len(notes.hook_line(long)) == notes.LINE_MAX and notes.hook_line(long).endswith("…")
    assert notes.hook_line(None) == "" and notes.hook_line("") == ""


def test_notes_store(tmp_path):
    sys.path.insert(0, str(ROOT / "server"))
    import notes
    off = notes.Notes(tmp_path / "n0.db", "짧음")
    assert not off.enabled and off.check("Bearer 짧음", "example-client-1") == "off"
    tok = "t" * 20
    n = notes.Notes(tmp_path / "notes.db", tok)
    assert n.check(f"Bearer {tok}", "example-client-1") == "ok"
    assert n.check(tok, "example-client-1") == "ok"  # Bearer 없이도
    assert n.check("Bearer " + "x" * 20, "example-client-1") == "bad"
    assert n.check(None, "example-client-1") == "bad"
    # 같은 주소에서 10번 틀리면 맞는 토큰도 잠시 막고, 다른 주소는 그대로
    for _ in range(notes.FAIL_MAX):
        n.check("Bearer nope", "example-client-2")
    assert n.check(f"Bearer {tok}", "example-client-2") == "limit"
    assert n.check(f"Bearer {tok}", "example-client-3") == "ok"
    # 토큰 없이 온 요청은 틀린 횟수에 넣지 않는다(점검 스크립트가 주인 접속을 막지 않게)
    for _ in range(notes.FAIL_MAX + 5):
        assert n.check(None, "example-client-4") == "bad"
    assert n.check(f"Bearer {tok}", "example-client-4") == "ok"

    item, cnt = n.put("aaaaaaaaaaa", note=" 훅이 좋다 ", t=1_700_000_000_000, snap={"title": "제목", "ch": "UCx", "ch_title": "채널", "line": "첫 줄"})
    assert cnt == 1 and item["note"] == "훅이 좋다" and item["t"] == 1_700_000_000_000 and item["line"] == ""
    # 다시 담기(note 없음)는 메모를 지우지 않고, note를 주면 메모만 바꾼다
    item, _ = n.put("aaaaaaaaaaa")
    assert item["note"] == "훅이 좋다" and item["title"] == ""
    item, _ = n.put("aaaaaaaaaaa", note="x" * 3000)
    assert len(item["note"]) == notes.NOTE_MAX
    try:
        n.put("나쁜id")
        assert False
    except ValueError:
        pass
    # 옮겨 오기: 이미 있는 건 서버 쪽 그대로, 잘못된 id·중복은 버림, 대본 첫 줄이 빈 항목은 읽을 때 채움
    added, cnt, skipped = n.import_items([{"id": "aaaaaaaaaaa", "t": 1}, {"id": "bbbbbbbbbbb", "t": 1_710_000_000_000},
                                          {"id": "bbbbbbbbbbb"}, {"id": "../etc"}, "x", {"vid": "ccccccccccc", "t": "zz"}])
    assert (added, cnt, skipped) == (2, 3, 0)
    items = n.list(fill=lambda vids: {v: f"{v} 첫 줄" for v in vids if v == "bbbbbbbbbbb"})
    assert [x["vid"] for x in items][0] == "ccccccccccc"  # t가 이상하면 지금 시각
    by = {x["vid"]: x for x in items}
    assert by["aaaaaaaaaaa"]["note"] == "x" * notes.NOTE_MAX
    assert by["bbbbbbbbbbb"]["line"] == "" and by["ccccccccccc"]["line"] == ""
    assert {x["vid"]: x["line"] for x in n.list()}["bbbbbbbbbbb"] == ""  # 채운 값은 저장됨
    assert n.delete("aaaaaaaaaaa") == (1, 2) and n.delete("aaaaaaaaaaa") == (0, 2)
    import os, stat
    assert stat.S_IMODE(os.stat(tmp_path / "notes.db").st_mode) == 0o600


def test_saved_api(tmp_path, monkeypatch):
    """실제 HTTP로: 토큰 없으면 401, 꺼져 있으면 503, 담기·메모·옮기기·빼기, meta.notes, 토큰은 응답에 안 나감."""
    import threading, urllib.request, urllib.error
    from http.server import ThreadingHTTPServer
    sys.path.insert(0, str(ROOT / "server"))
    import server, notes
    con = _fixture_db(tmp_path / "radar.db")
    con.execute("INSERT INTO extras(video_id,fetched_at,transcript,comments) VALUES('big00000004',?,?,'[]')",
                (int(time.time()), "[0:00] [음악]\n[0:01] 이거 모르면 손해입니다.\n[0:03] 다음 줄"))
    con.commit()
    export.build(con, tmp_path / "serve.db")
    tok = "s3cret-" + "z" * 20
    monkeypatch.setattr(server, "DB", tmp_path / "serve.db")
    monkeypatch.setattr(server, "NOTES", notes.Notes(tmp_path / "notes.db", tok))
    import official, policy
    oc = official.connect(tmp_path / "official.db")
    official.purge(oc)
    oc.close()
    monkeypatch.setattr(server, "POLICY", policy.PolicyStore(tmp_path / "official.db"))
    server._HAS_REL.clear()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    def call(method, path, body=None, token=tok, ip=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=data, method=method)
        req.add_header("X-Radar-Consent", "2026-11-15")
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        if ip:
            req.add_header("X-Forwarded-For", ip)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                raw = r.read().decode()
                return r.status, json.loads(raw), r.headers.get("Cache-Control"), raw
        except urllib.error.HTTPError as e:
            raw = e.read().decode()
            return e.code, json.loads(raw), e.headers.get("Cache-Control"), raw

    try:
        assert call("GET", "/api/meta", token=None)[1]["notes"] is True
        st, js, cc, _ = call("GET", "/api/saved", token=None)
        assert st == 401 and js["code"] == "token" and cc == "no-store"
        assert call("POST", "/api/saved", {"vid": "big00000004"}, token="wrong" * 8)[0] == 401
        assert call("DELETE", "/api/saved/big00000004", token=None)[0] == 401
        st, js, _, raw = call("POST", "/api/saved", {"vid": "big00000004", "note": "도입 훅 참고"})
        assert st == 200 and js["n"] == 1 and tok not in raw
        it = js["item"]
        assert it["note"] == "도입 훅 참고" and it["line"] == "" and it["title"] == "" and it["ch_title"] == ""
        assert call("POST", "/api/saved", {"vid": "big00000004", "note": 3})[0] == 400
        assert call("POST", "/api/saved", {"vid": "../../x"})[0] == 400
        st, js, _, _ = call("POST", "/api/saved/import", {"items": [{"id": "big00000004", "t": 1}, {"id": "sml00000001", "t": 1_720_000_000_000}, {"id": "없는쇼츠000"}]})
        assert st == 200 and js["added"] == 1 and js["n"] == 2
        st, js, cc, _ = call("GET", "/api/saved")
        assert st == 200 and cc == "no-store" and js["n"] == 2
        by = {x["vid"]: x for x in js["items"]}
        assert by["big00000004"]["note"] == "도입 훅 참고" and by["sml00000001"]["title"] == ""
        assert call("POST", "/api/saved", {"vid": "sml00000001", "note": "썸네일 글자"})[1]["item"]["note"] == "썸네일 글자"
        st, js, _, _ = call("DELETE", "/api/saved/big00000004")
        assert st == 200 and js["deleted"] == 1 and js["n"] == 1
        assert call("POST", "/api/nope", {})[0] == 404
            # 큰 요청·깨진 JSON
        st, js, _, _ = call("POST", "/api/saved", {"vid": "sml00000001", "note": "가" * 70000})
        assert st == 413
        # 같은 주소 토큰 10번 틀리면 429(다른 주소는 영향 없음)
        for _ in range(notes.FAIL_MAX):
            call("GET", "/api/saved", token="nope" * 5, ip="example-client-5")
        assert call("GET", "/api/saved", ip="example-client-5")[0] == 429
        assert call("GET", "/api/saved", ip="example-client-6")[0] == 200
        # 토큰이 없으면 서버 저장 꺼짐(503), meta.notes false
        monkeypatch.setattr(server, "NOTES", notes.Notes(tmp_path / "notes.db", ""))
        assert call("GET", "/api/saved")[0] == 503
        assert call("GET", "/api/meta", token=None)[1]["notes"] is False
    finally:
        srv.shutdown()
        srv.server_close()


# Legacy live HTTP ranking tests were replaced by test_policy_server.py:
# consent, official-only responses, disabled endpoints, and fail-closed errors.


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


def test_color_tokens_contrast():
    # 보조 글자·증가 숫자·강조 글자는 놓이는 바탕마다 4.5:1, 배지 칠은 흰 글자 4.5:1(두 테마 같은 값)
    for name, t in zip(("light", "dark"), _css_tokens()):
        pairs = [("muted", b) for b in ("bg", "panel", "panel-2")] + [("up", b) for b in ("bg", "panel")] \
            + [("accent-text", b) for b in ("accent-soft", "panel", "bg")] + [("ink-2", "panel-2")]
        for fg, bg in pairs:
            assert _ratio(t[fg], t[bg]) >= 4.5, (name, fg, bg, round(_ratio(t[fg], t[bg]), 2))
        assert _ratio("#ffffff", t["accent-solid"]) >= 4.5, (name, "accent-solid")
        assert _ratio("#ffffff", t["accent-deep"]) >= 4.5, (name, "accent-deep")
        assert _ratio(t["accent"], t["bg"]) >= 3, (name, "focus ring")
    light, dark = _css_tokens()
    assert light["accent-solid"] == dark["accent-solid"]
    assert light["accent-deep"] == dark["accent-deep"]
    # 배지 칠은 토큰 값 그대로(color-mix는 탐지기가 못 읽어 흰 바탕으로 오판, 옛 브라우저는 규칙 통째로 버림)
    css = (ROOT / "server" / "static" / "style.css").read_text()
    import re
    assert not re.search(r"\.t-mult[^{]*\{[^}]*color-mix", css)


def test_css_type_scale():
    # 글자 크기는 rem(브라우저 기본 글자 크기를 키우면 함께 커짐), 11px 미만 없음, 모바일 입력칸 16px, 제목 계단 h1 ÷ h2 1.25 이상
    import re
    css = (ROOT / "server/static/style.css").read_text(encoding="utf-8")
    assert not re.findall(r"font(?:-size)?:\s*[\d.]+px", css)
    sizes = [float(x) * 16 for x in re.findall(r"font(?:-size)?:\s*([\d.]+)rem", css)]
    assert sizes and min(sizes) >= 11, min(sizes)
    mobile = css[css.index("@media (max-width: 820px)"):]
    mobile = mobile[:mobile.index("\n}\n")]
    rule = re.search(r"([^{}\n]*)\{\s*font-size:\s*1rem;\s*\}", mobile)
    assert rule and all(s in rule.group(1) for s in (".search input", "select.sel", ".note-row input")), rule
    h1 = float(re.search(r"\.top-title h1 \{[^}]*font-size:\s*([\d.]+)rem", css).group(1))
    h2 = float(re.search(r"\.bsec-h h2 \{[^}]*font-size:\s*([\d.]+)rem", css).group(1))
    assert h1 / h2 >= 1.25, (h1, h2)
    js = (ROOT / "server/static/app.js").read_text(encoding="utf-8")
    assert "<h4" not in js and not re.findall(r"font-size:\s*[\d.]+px", js)


def test_hover_only_on_hover_pointers():
    # :hover 꾸밈은 마우스처럼 hover가 되는 기기에서만(터치에서 눌린 뒤 hover 모양이 남지 않게)
    import re
    css = (ROOT / "server/static/style.css").read_text(encoding="utf-8")
    depth, ctx, bad = 0, [], []
    for line in css.split("\n"):
        stack_before = list(ctx)
        for m in re.finditer(r"@media[^{]*\{|\{|\}", line):
            t = m.group(0)
            if t == "}":
                ctx.pop()
            else:
                ctx.append("hover" if "(hover: hover)" in t else "media" if t.startswith("@media") else "rule")
        if ":hover" in line and "hover" not in stack_before and not re.search(r"@media \(hover: hover\)[^{]*\{[^{}]*:hover", line):
            bad.append(line.strip()[:60])
    assert not bad, bad


def _api_item(vid, ch, title="한국 쇼츠 제목", views="12345", dur="PT31S", cat="22", tags=None):
    return {"id": vid, "snippet": {"title": title, "channelId": ch, "channelTitle": "채널", "publishedAt": "2026-11-01T03:04:05Z",
                                   "categoryId": cat, "tags": tags or ["먹방"], "description": "설명", "liveBroadcastContent": "none"},
            "contentDetails": {"duration": dur}, "statistics": {"viewCount": views, "likeCount": "10"}}


def test_ytapi_parse():
    import ytapi
    assert ytapi.iso_duration("PT1M5S") == 65 and ytapi.iso_duration("PT31S") == 31 and ytapi.iso_duration("P0D") == 0
    assert ytapi.iso_duration("PT1H") == 3600 and ytapi.iso_duration("") == 0 and ytapi.iso_duration("bad") == 0
    p = ytapi.parse_video(_api_item("aaaaaaaaaaa", "UC" + "x" * 22))
    assert p["views"] == 12345 and p["length"] == 31 and p["category"] == "People & Blogs" and p["keywords"] == ["먹방"]
    assert p["published"] == "2026-11-01T03:04:05Z" and p["live"] is False and p["gone"] is False and p["likes"] == 10
    # 숨긴 조회수·없는 값은 None
    q = ytapi.parse_video({"id": "b", "snippet": {}, "statistics": {}})
    assert q["views"] is None and q["category"] is None and q["length"] == 0


class _FakeAPI:
    def __init__(self, items=None, exc=None):
        self.items, self.exc, self.calls, self.asked = items or {}, exc, 0, []

    def videos(self, ids):
        import ytapi
        self.calls += 1
        self.asked.append(list(ids))
        if self.exc:
            raise self.exc
        return {v: (ytapi.parse_video(self.items[v]) if v in self.items else {"id": v, "gone": True}) for v in ids}


class _NoPlayerYT:
    requests = 0

    def player(self, vid):
        raise AssertionError("API 모드에서 player를 부름")

    def is_short(self, vid):
        return True


def test_hydrate_and_refresh_with_api(tmp_path, monkeypatch):
    import db, radar
    con = db.connect(tmp_path / "radar.db")
    ch = "UC" + "k" * 22
    for vid in ("newvideo001", "newvideo002"):
        db.upsert_stub(con, vid, None, None, "seq")
    con.commit()
    api = _FakeAPI({"newvideo001": _api_item("newvideo001", ch)})  # 002는 응답에 없음 = 삭제·비공개
    assert radar.hydrate(con, _NoPlayerYT(), 50, api) == 2
    assert api.calls == 1 and sorted(api.asked[0]) == ["newvideo001", "newvideo002"]  # 한 번에 묶어서
    r = con.execute("SELECT * FROM videos WHERE id='newvideo001'").fetchone()
    assert (r["views"], r["length"], r["short"], r["korean"], r["category"]) == (12345, 31, 1, 1, "People & Blogs")
    assert r["published"] == radar.ts_of("2026-11-01T03:04:05Z") and r["exact_at"] is not None
    assert con.execute("SELECT gone FROM videos WHERE id='newvideo002'").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM snaps WHERE video_id='newvideo001' AND exact=1").fetchone()[0] == 1
    # 재측정: 3시간 지난 새 쇼츠를 API로
    now = int(time.time())
    con.execute("UPDATE videos SET published=?, exact_at=? WHERE id='newvideo001'", (now - 3600, now - 4 * 3600))
    con.commit()
    api2 = _FakeAPI({"newvideo001": _api_item("newvideo001", ch, views="20000")})
    monkeypatch.setattr(db, "now", lambda: now + 10)
    assert radar.refresh(con, _NoPlayerYT(), 50, api2) == 1
    assert con.execute("SELECT views FROM videos WHERE id='newvideo001'").fetchone()[0] == 20000


def test_cycle_api_quota_rests_without_player(tmp_path, monkeypatch, capsys):
    import argparse, db, radar, ytapi
    con = db.connect(tmp_path / "radar.db")
    db.upsert_stub(con, "newvideo001", None, None, "seq")
    con.commit()
    monkeypatch.setenv("RADAR_YT_API_KEY", "test-key")
    fake = _FakeAPI(exc=ytapi.QuotaExceeded("videos HTTP 403 quotaExceeded"))
    monkeypatch.setattr(radar, "YTAPI", lambda key: fake)
    monkeypatch.setattr(radar, "YT", lambda pace: _NoPlayerYT())
    monkeypatch.setattr(radar, "crawl", lambda con, yt, n: 0)
    monkeypatch.setattr(radar, "discover_step", lambda con, yt: 0)
    radar.cmd_cycle(con, argparse.Namespace(pace=0.8, minutes=0.05, queue_cap=400))
    assert fake.calls == 1
    assert db.get_state(con, "api_rest_until", 0) > time.time()
    assert db.get_state(con, "api_used", 0) == 1
    assert con.execute("SELECT COUNT(*) FROM runlog WHERE action='api_quota'").fetchone()[0] == 1
    # 쉬는 동안: API를 만들지 않고 상세 조회는 건너뜀(player로 돌리지 않음)
    fake.calls = 0
    radar.cmd_cycle(con, argparse.Namespace(pace=0.8, minutes=0.05, queue_cap=400))
    assert fake.calls == 0
    out = capsys.readouterr().out
    assert '"api_units": 0' in out


def test_extras_remote_roundtrip(tmp_path, monkeypatch, capsys):
    """VPS(DB)에서 plan → 파이(네트워크)에서 fetch → VPS에서 store 하면 한 기기에서 cmd_extras를 돌린 것과 같다."""
    import argparse, urllib.error, db, radar
    now = int(time.time())
    monkeypatch.setattr(db, "now", lambda: now)
    monkeypatch.setattr(radar.time, "sleep", lambda s: None)
    cm = [{"author": "@a", "text": "웃기다", "like_count": 3, "timestamp": now, "parent": "root"}]
    monkeypatch.setattr(radar, "ytdlp_info", lambda vid, td, comments: (_ko_info(auto={"ko": "U"}, comments=cm if comments else []), ""))
    monkeypatch.setattr(radar, "fetch_sub", lambda url, timeout=20: "[0:00] 대본")
    # 한 기기
    a = _fixture_db(tmp_path / "a.db")
    radar.cmd_extras(a, argparse.Namespace(limit=5))
    # 두 기기(같은 자료)
    b = _fixture_db(tmp_path / "b.db")
    capsys.readouterr()
    radar.cmd_extras_plan(b, argparse.Namespace(limit=5))
    plan = tmp_path / "plan.json"
    plan.write_text(capsys.readouterr().out)
    out = tmp_path / "out.json"
    radar.cmd_extras_fetch(argparse.Namespace(plan=str(plan), out=str(out)))
    radar.cmd_extras_store(b, argparse.Namespace(file=str(out)))
    q = "SELECT video_id, transcript, comments, likes, err, sub_err, sub_at, fetched_at FROM extras ORDER BY video_id"
    assert [tuple(r) for r in a.execute(q)] == [tuple(r) for r in b.execute(q)] != []
    la = json.loads(a.execute("SELECT detail FROM runlog WHERE action='extras'").fetchone()[0])
    lb = json.loads(b.execute("SELECT detail FROM runlog WHERE action='extras'").fetchone()[0])
    assert la == lb


def test_cycle_api_per_run_budget(tmp_path, monkeypatch):
    """한 바퀴에 쓰는 API 단위는 RADAR_API_PER_RUN까지, 상세 대기열은 재측정 몫을 남기고 멈춘다."""
    import argparse, db, radar
    con = db.connect(tmp_path / "radar.db")
    for i in range(400):
        db.upsert_stub(con, f"v{i:010d}", None, None, "seq")
    con.commit()
    monkeypatch.setenv("RADAR_YT_API_KEY", "test-key")
    monkeypatch.setattr(radar, "API_PER_RUN", 15)
    monkeypatch.setattr(radar, "API_BATCH", 2)
    fake = _FakeAPI()
    monkeypatch.setattr(radar, "YTAPI", lambda key: fake)
    monkeypatch.setattr(radar, "YT", lambda pace: _NoPlayerYT())
    monkeypatch.setattr(radar, "crawl", lambda con, yt, n: 0)
    monkeypatch.setattr(radar, "discover_step", lambda con, yt: 0)
    radar.cmd_cycle(con, argparse.Namespace(pace=0.8, minutes=0.05, queue_cap=10**6))
    assert fake.calls == 15 - radar.API_REFRESH_RESERVE  # 상세는 예산-재측정 몫까지만
    assert db.get_state(con, "api_used", 0) == fake.calls


def test_ytapi_errors():
    import ytapi
    body = json.dumps({"error": {"errors": [{"reason": "quotaExceeded"}], "message": "The request cannot be completed"}}).encode()
    assert isinstance(ytapi._error_of(403, body, "videos"), ytapi.QuotaExceeded)
    body = json.dumps({"error": {"errors": [{"reason": "forbidden"}], "details": [{"reason": "API_KEY_IP_ADDRESS_BLOCKED"}],
                                 "message": "IP restriction"}}).encode()
    e = ytapi._error_of(403, body, "videos")
    assert type(e) is ytapi.APIError and "API_KEY_IP_ADDRESS_BLOCKED" in str(e)
    assert "HTTP 500" in str(ytapi._error_of(500, b"not json", "videos"))


def test_server_cache_follows_serve_db(tmp_path):
    """집계 캐시: 같은 serve.db면 그대로 주고, 파일이 바뀌면(새 판) 비운다. 브리핑 공통 집계도 판마다 다시 계산."""
    import os
    sys.path.insert(0, str(ROOT / "server"))
    import server
    con = _fixture_db(tmp_path / "radar.db")
    out = tmp_path / "serve.db"
    export.build(con, out)
    server.DB = out
    server._HAS_REL.clear()
    g1 = server.db_gen()
    key = server.cache_key("tags", {"period": ["7"], "mult": ["3"]})
    assert key == server.cache_key("tags", {"mult": ["3"], "period": ["7"]})
    server.cache_put(key, g1, ({"items": [1]}, 30))
    assert server.cache_get(key, g1) == ({"items": [1]}, 30)
    now = int(time.time())
    b1 = server.briefing(server.conn(), now)
    # 새 판: 같은 경로에 다시 만들어 바꿔 끼움 → 판 번호가 달라지고 옛 캐시는 안 나온다
    out2 = tmp_path / "serve2.db"
    con.execute("UPDATE videos SET views = views + 1")
    con.commit()
    export.build(con, out2)
    os.replace(out2, out)
    g2 = server.db_gen()
    assert g2 != g1 and server.cache_get(key, g2) is None
    b2 = server.briefing(server.conn(), now)
    assert b2["stats"]["videos"] == b1["stats"]["videos"] and b2["stats"] is not b1["stats"]


def test_search_uses_vs_table_same_results(tmp_path):
    """검색: 검색용 표(vs)로 찾은 결과가 예전 방식(v 제목·해시태그·채널 이름·핸들 직접 훑기)과 같다. 여러 낱말은 모두 들어간 것만."""
    sys.path.insert(0, str(ROOT / "server"))
    import server
    con = _fixture_db(tmp_path / "radar.db")
    out = tmp_path / "serve.db"
    export.build(con, out)
    server.DB = out
    server._HAS_REL.clear()
    c = server.conn()
    assert server.has_vs(c)
    now = int(time.time())
    titles = [r[0] for r in c.execute("SELECT title FROM v")]
    chs = [r[0] for r in c.execute("SELECT title FROM ch WHERE title IS NOT NULL")]
    probes = {w for t in titles for w in t.split()[:2]} | {x[:2] for x in chs} | {"없는낱말", "쇼츠 0"}
    for q in sorted(probes):
        qs = {"q": [q], "period": ["0"]}
        w1, a1 = server.video_filters(qs, now, c)
        new = sorted(r[0] for r in c.execute(f"SELECT v.id FROM v WHERE {w1}", a1))
        w0, a0 = server.video_filters(qs, now)
        old = sorted(r[0] for r in c.execute(f"SELECT v.id FROM v WHERE {w0}", a0))
        assert new == old, q
    # 결과가 QM_MAX를 넘는 흔한 글자는 예전 방식으로 돌아가도 같은 결과
    keep = server.QM_MAX
    try:
        server.QM_MAX = 1
        qs = {"q": ["쇼츠"], "period": ["0"]}
        w1, a1 = server.video_filters(qs, now, c)
        assert "temp.qm" not in w1
        assert sorted(r[0] for r in c.execute(f"SELECT v.id FROM v WHERE {w1}", a1)) == \
            sorted(r[0] for r in c.execute(f"SELECT v.id FROM v WHERE {server.video_filters(qs, now)[0]}", server.video_filters(qs, now)[1]))
    finally:
        server.QM_MAX = keep
