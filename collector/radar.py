#!/usr/bin/env python3
"""떡상레이더 수집기.

  python3 collector/radar.py init                 # DB·씨앗 준비
  python3 collector/radar.py cycle --minutes 18   # 한 바퀴(크론이 부름)
  python3 collector/radar.py extras --limit 40    # 대본·댓글(상위 영상)
  python3 collector/radar.py export               # 서빙용 DB 만들기
  python3 collector/radar.py stats
  python3 collector/radar.py rejudge [--dry-run]  # 한국 판정 다시(DB만)

  # 대본·댓글을 다른 기기에서 받을 때(VPS 주소는 유튜브가 막아 파이가 대신 받음)
  python3 collector/radar.py extras-plan --limit 30 > plan.json   # DB 있는 쪽: 받을 목록
  python3 collector/radar.py extras-fetch plan.json out.json      # 받는 쪽(DB 없이 네트워크만)
  python3 collector/radar.py extras-store out.json                # DB 있는 쪽: 저장(- 는 표준 입력)

  env RADAR_YT_API_KEY가 있으면 영상 상세·조회수 재측정은 YouTube Data API로(50개씩), 없으면 InnerTube player로.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import db  # noqa: E402
import focus_seeds  # noqa: E402
from seeds import HASHTAG_INTERVAL, HASHTAGS, SEARCH_VARIANTS, TERMS  # noqa: E402
from yt import YT, RateLimited, YTError, channel_korean, search_params, video_korean  # noqa: E402
from ytapi import YTAPI, APIError, QuotaExceeded  # noqa: E402

DAY = 86400
HOUR = 3600


def ts_of(iso: str | None) -> int | None:
    if not iso:
        return None
    try:
        return int(datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return None


# ---------------------------------------------------------------- init
def cmd_init(con, args):
    n = 0
    names = {v[0] for v in SEARCH_VARIANTS}
    for term in TERMS:
        for name, _kw, every, _pages in SEARCH_VARIANTS:
            n += con.execute("INSERT OR IGNORE INTO seeds(kind,value,variant,every) VALUES('search',?,?,?)", (term, name, every)).rowcount
            con.execute("UPDATE seeds SET every=? WHERE kind='search' AND variant=?", (every, name))
    for tag in HASHTAGS:
        n += con.execute("INSERT OR IGNORE INTO seeds(kind,value,variant,every) VALUES('hashtag',?,'',?)", (tag, HASHTAG_INTERVAL)).rowcount
    con.execute("UPDATE seeds SET every=? WHERE kind='hashtag'", (HASHTAG_INTERVAL,))
    gone = [r[0] for r in con.execute("SELECT DISTINCT variant FROM seeds WHERE kind='search'") if r[0] not in names]
    for g in gone:
        con.execute("DELETE FROM seeds WHERE kind='search' AND variant=?", (g,))
    con.commit()
    print(f"씨앗 {n}개 추가, 없어진 변형 {gone}")


# ---------------------------------------------------------------- hydrate
# 채널 탭에서 본 쇼츠 중 구독자 대비 조회수가 낮은 것은 상세를 채우지 않는다(나중에 조회수가 오르면 자동 대상)
# 추적 키워드로 찾은 쇼츠(source='focus')는 조회수가 낮아도 채운다: 사용자가 그 키워드를 빠짐없이 보려고 고른 것이라서
HYDRATE_WORTH = """(c.subs IS NULL OR v.views IS NULL OR v.views >= 50000 OR v.views*1.0/MAX(c.subs,1) >= 0.5 OR v.source = 'focus')"""
HYDRATE_WHERE = f"""v.hydrated_at IS NULL AND v.gone=0 AND COALESCE(v.korean,1)=1 AND {HYDRATE_WORTH}"""


def _apply_detail(con, r, p, t) -> None:
    """상세(player 또는 Data API, 같은 모양) 한 건을 DB에 반영."""
    db.save_license(con, r["id"], p, t)
    if not p or p.get("gone"):
        con.execute("UPDATE videos SET gone=1, hydrated_at=? WHERE id=?", (t, r["id"]))
        return
    ck = None
    if p["channel_id"]:
        cr = con.execute("SELECT korean FROM channels WHERE id=?", (p["channel_id"],)).fetchone()
        ck = cr["korean"] if cr else None
    kor = video_korean(p["title"], p["author"], p["desc"], ck)
    lockup_src = (r["source"] or "") in ("channel", "popular", "search", "hashtag", "seq", "searchv", "focus")
    length = p["length"]
    # 쇼츠는 3분까지. Data API 길이는 player보다 1초 길게(반올림) 나오는 일이 잦아 181까지 본다(40개 중 18개 실측)
    short = 1 if (0 < length <= 181 or (length == 0 and lockup_src and not p["live"])) else 0
    pub = ts_of(p["published"])
    con.execute(
        """UPDATE videos SET channel_id=?, title=?, published=?, length=?, category=?, keywords=?, descr=?,
           views=COALESCE(?, views), views_at=?, korean=?, short=?, hydrated_at=?, exact_at=? WHERE id=?""",
        (p["channel_id"], p["title"], pub, length, p["category"], json.dumps(p["keywords"][:30], ensure_ascii=False),
         p["desc"], p["views"], t, kor, short, t, t if p["views"] is not None else None, r["id"]),
    )
    db.add_snap(con, r["id"], p["views"], exact=True, ts=t)
    if p["channel_id"]:
        db.upsert_channel_stub(con, p["channel_id"], p["author"])
        if pub and kor and short:
            con.execute("UPDATE channels SET last_pub=MAX(COALESCE(last_pub,0),?) WHERE id=?", (pub, p["channel_id"]))


def hydrate(con, yt: YT, limit: int, api: YTAPI | None = None) -> int:
    rows = con.execute(
        f"""SELECT v.id, v.source, c.korean AS ck FROM videos v LEFT JOIN channels c ON c.id=v.channel_id
           WHERE {HYDRATE_WHERE}
           ORDER BY (v.source = 'focus') DESC, (v.source IN ('seq','hashtag','search','searchv')) DESC,
                    (COALESCE(v.views,0)*1.0/MAX(COALESCE(c.subs,3000),100)) DESC, v.first_seen DESC LIMIT ?""",
        (limit,),
    ).fetchall()
    done = 0
    todo = []
    for r in rows:
        t = db.now()
        if r["source"] == "searchv":
            ok = yt.is_short(r["id"])
            if ok is False:
                con.execute("UPDATE videos SET short=0, hydrated_at=? WHERE id=?", (t, r["id"]))
                con.commit()
                done += 1
                continue
        if api is None:
            _apply_detail(con, r, yt.player(r["id"]), db.now())
            done += 1
            con.commit()  # 네트워크 요청 사이에 쓰기 잠금을 쥐고 있지 않게
        else:
            todo.append(r)
    if todo:  # Data API: 50개씩 한 번에
        details = api.videos([r["id"] for r in todo])
        t = db.now()
        for r in todo:
            _apply_detail(con, r, details.get(r["id"]), t)
            done += 1
    con.commit()
    return done


# ---------------------------------------------------------------- crawl channels
def crawl(con, yt: YT, limit: int) -> int:
    t = db.now()
    rows = con.execute(
        """SELECT id, popular_at, crawled_at FROM channels
           WHERE gone=0 AND COALESCE(korean,1)=1 AND fails < 5 AND (
             crawled_at IS NULL OR
             crawled_at < ? - (CASE WHEN COALESCE(last_pub,0) > ? THEN 20*3600 ELSE 4*86400 END))
           ORDER BY crawled_at IS NOT NULL, crawled_at LIMIT ?""",
        (t, t - 14 * DAY, limit),
    ).fetchall()
    done = 0
    for r in rows:
        want_pop = r["popular_at"] is None or r["popular_at"] < t - 14 * DAY
        try:
            info = yt.channel_shorts(r["id"], popular=want_pop, pages=1)
        except YTError as e:
            con.execute("UPDATE channels SET fails=fails+1, crawled_at=? WHERE id=?", (t, r["id"]))
            db.log(con, "crawl_err", 0, f"{r['id']} {e}")
            continue
        if info.get("gone"):
            con.execute("UPDATE channels SET gone=1, crawled_at=? WHERE id=?", (t, r["id"]))
            continue
        items = info["latest"] + info["popular"]
        originals = [x[0] for x in con.execute(
            "SELECT title FROM videos WHERE channel_id=? AND hydrated_at IS NOT NULL AND gone=0 ORDER BY published DESC LIMIT 30",
            (r["id"],))]
        kor = channel_korean(info["title"], info["desc"], originals, [x["title"] for x in items])
        con.execute(
            """UPDATE channels SET title=COALESCE(NULLIF(?,''),title), handle=COALESCE(?,handle), avatar=COALESCE(?,avatar),
               descr=?, subs=COALESCE(?,subs), videos=COALESCE(?,videos), korean=COALESCE(?,korean), crawled_at=?,
               popular_at=CASE WHEN ? THEN ? ELSE popular_at END, fails=0 WHERE id=?""",
            (info["title"], info["handle"], info["avatar"], info["desc"], info["subs"], info["videos"], kor, t,
             1 if (want_pop and info["popular"]) else 0, t, r["id"]),
        )
        if info["subs"] is not None:
            con.execute("INSERT OR REPLACE INTO ch_snaps(channel_id,ts,subs) VALUES(?,?,?)", (r["id"], t, info["subs"]))
        if kor == 1:
            con.execute("UPDATE videos SET korean=1 WHERE channel_id=? AND korean=0 AND hydrated_at IS NOT NULL", (r["id"],))
        elif kor == 0:
            con.execute("UPDATE videos SET korean=0 WHERE channel_id=? AND COALESCE(korean,1)=1", (r["id"],))
        vk = 0 if kor == 0 else None
        for src, lst in (("channel", info["latest"]), ("popular", info["popular"])):
            for x in lst:
                db.upsert_stub(con, x["id"], x["title"], x["views"], src, channel_id=r["id"], korean=vk)
        done += 1
        con.commit()
    return done


# ---------------------------------------------------------------- refresh exact views
def _apply_refresh(con, vid, p, t) -> None:
    db.save_license(con, vid, p, t)
    if not p or p.get("gone"):
        con.execute("UPDATE videos SET gone=1, exact_at=? WHERE id=?", (t, vid))
    elif p["views"] is not None:
        con.execute("UPDATE videos SET views=?, views_at=?, exact_at=?, title=? WHERE id=?", (p["views"], t, t, p["title"], vid))
        db.add_snap(con, vid, p["views"], exact=True, ts=t)
    else:
        con.execute("UPDATE videos SET exact_at=? WHERE id=?", (t, vid))


def refresh(con, yt: YT, limit: int, api: YTAPI | None = None) -> int:
    t = db.now()
    rows = con.execute(
        """SELECT v.id FROM videos v LEFT JOIN channels c ON c.id=v.channel_id
           WHERE v.korean=1 AND v.short=1 AND v.gone=0 AND v.hydrated_at IS NOT NULL AND v.published IS NOT NULL AND (
             (v.published > ? AND v.exact_at < ?) OR
             (v.published > ? AND v.exact_at < ?) OR
             (v.published > ? AND v.exact_at < ? AND (v.views >= 100000 OR v.views*1.0/MAX(COALESCE(c.subs,0),1) >= 1)) OR
             (v.exact_at < ? AND v.views >= 500000))
           ORDER BY v.published DESC LIMIT ?""",
        (t - 2 * DAY, t - 3 * HOUR, t - 7 * DAY, t - 8 * HOUR, t - 30 * DAY, t - DAY, t - 7 * DAY, limit),
    ).fetchall()
    if api is not None:
        if not rows:
            return 0
        details = api.videos([r["id"] for r in rows])
        t2 = db.now()
        for r in rows:
            _apply_refresh(con, r["id"], details.get(r["id"]), t2)
        con.commit()
        return len(rows)
    done = 0
    for r in rows:
        p = yt.player(r["id"])
        _apply_refresh(con, r["id"], p, db.now())
        done += 1
        con.commit()  # 네트워크 요청 사이에 쓰기 잠금을 쥐고 있지 않게
    con.commit()
    return done


# ---------------------------------------------------------------- discover
def discover_step(con, yt: YT) -> int:
    t = db.now()
    step = db.get_state(con, "discover_step", 0)
    db.set_state(con, "discover_step", step + 1)
    if step % 3 == 2:
        return seq_walk(con, yt)
    # 추적 키워드(화면에서 고른 것) 씨앗이 차례가 됐으면 먼저 돈다. 간격(every)이 있어 보통 씨앗을 굶기지 않는다
    s = con.execute(
        """SELECT kind, value, variant FROM seeds WHERE last_run IS NULL OR last_run < ? - every
           ORDER BY kind IN ('fsearch','fhashtag') DESC, last_run IS NOT NULL, last_run,
                    kind='hashtag' DESC, variant='s_any' DESC, RANDOM() LIMIT 1""",
        (t,),
    ).fetchone()
    if not s:
        return seq_walk(con, yt)
    if s["kind"] in ("search", "fsearch"):
        variants = focus_seeds.FOCUS_VARIANTS if s["kind"] == "fsearch" else SEARCH_VARIANTS
        var = next((v for v in variants if v[0] == s["variant"]), None)
        if var is None:
            con.execute("DELETE FROM seeds WHERE kind=? AND value=? AND variant=?", (s["kind"], s["value"], s["variant"]))
            con.commit()
            return 1
        items = yt.search_shorts(s["value"], search_params(**var[1]), pages=var[3])
        src = "focus" if s["kind"] == "fsearch" else "search"
    elif s["kind"] == "fhashtag":
        tag = focus_seeds.hashtag_of(s["value"])
        items = yt.hashtag_shorts(tag, pages=focus_seeds.FOCUS_HASHTAG_PAGES) if tag else []
        src = "focus"
    else:
        items = yt.hashtag_shorts(s["value"], pages=3)
        src = "hashtag"
    fresh = 0
    for x in items:
        if x.get("channel_id") and not x.get("maybe"):
            db.upsert_channel_stub(con, x["channel_id"])
        new = db.upsert_stub(con, x["id"], x["title"], x["views"], "searchv" if x.get("maybe") else src,
                             channel_id=x.get("channel_id"))
        fresh += new
        if src == "focus" and not new and not x.get("maybe"):
            # 채널 목록에서 먼저 본 쇼츠라도 추적 키워드에 걸렸으면 상세 채우기 차례를 앞당긴다
            con.execute("UPDATE videos SET source='focus' WHERE id=? AND hydrated_at IS NULL AND source IN ('channel','popular')", (x["id"],))
    con.execute(
        "UPDATE seeds SET last_run=?, runs=runs+1, found=found+?, fresh=fresh+? WHERE kind=? AND value=? AND variant=?",
        (t, len(items), fresh, s["kind"], s["value"], s["variant"]),
    )
    con.commit()
    db.log(con, "discover", fresh, f"{s['kind']}:{s['value']}:{s['variant']} found={len(items)}")
    return 1


def seq_walk(con, yt: YT) -> int:
    t = db.now()
    rows = con.execute(
        """SELECT id FROM videos WHERE korean=1 AND short=1 AND gone=0 AND published > ?
           ORDER BY views DESC LIMIT 300""",
        (t - 7 * DAY,),
    ).fetchall()
    if not rows:
        rows = con.execute("SELECT id FROM videos WHERE korean=1 AND short=1 AND gone=0 ORDER BY views DESC LIMIT 300").fetchall()
    if not rows:
        return 0
    seed = random.choice(rows)["id"]
    ids = yt.reel_sequence(seed, steps=4)
    fresh = sum(db.upsert_stub(con, vid, None, None, "seq") for vid in ids)
    con.commit()
    db.log(con, "seq", fresh, f"seed={seed} got={len(ids)}")
    return 1


# ---------------------------------------------------------------- cycle
def pending_hydrate(con) -> int:
    return con.execute(f"SELECT COUNT(*) FROM videos v LEFT JOIN channels c ON c.id=v.channel_id WHERE {HYDRATE_WHERE}").fetchone()[0]


API_BATCH = 50
API_DAILY = min(8000, max(0, int(os.environ.get("RADAR_API_DAILY", "8000"))))  # 하루 10,000단위 중 이만큼만 쓴다
# 하루치를 한꺼번에 쓰지 않게 한 바퀴(20분)마다 나눠 쓴다: 쌓인 상세 대기열이 아침에 할당량을 다 먹으면
# 그날 남은 시간 동안 조회수 재측정(24시간 증가 계산)이 멈추기 때문. 재측정 몫은 따로 남겨 둔다.
API_PER_RUN = int(os.environ.get("RADAR_API_PER_RUN", str(API_DAILY // 72)))
API_REFRESH_RESERVE = 12


def _api_day(t: int) -> str:
    """Actual Pacific day, shared with the persistent request reservation ledger."""
    from official import pacific_day
    return pacific_day(t)


def api_for(con, t: int) -> YTAPI | None:
    key = os.environ.get("RADAR_YT_API_KEY", "").strip()
    if not key:
        return None
    if (db.get_state(con, "api_rest_until", 0) or 0) > t:
        return None
    if db.get_state(con, "api_day", "") == _api_day(t) and (db.get_state(con, "api_used", 0) or 0) >= API_DAILY:
        return None
    return YTAPI(key)


def api_count(con, t: int, run: int) -> dict:
    day = _api_day(t)
    used = (db.get_state(con, "api_used", 0) or 0) if db.get_state(con, "api_day", "") == day else 0
    db.set_state(con, "api_day", day)
    db.set_state(con, "api_used", used + run)
    return {"run": run, "today": used + run}


def api_rest(con, why: str) -> None:
    """할당량 초과: 1시간 쉬고 다시(하루 한도면 그동안 계속 막혀 1시간마다 한 번만 확인)."""
    db.set_state(con, "api_rest_until", db.now() + HOUR)
    db.log(con, "api_quota", 0, why)
    con.commit()


def cmd_cycle(con, args):
    t = db.now()
    cd = db.get_state(con, "cooldown_until", 0)
    if cd and cd > t:
        print(f"쉬는 중: {datetime.fromtimestamp(cd):%H:%M}까지")
        return
    yt = YT(pace=args.pace)
    try:  # 추적 키워드 목록을 씨앗에 맞춘다. 못 읽어도 수집은 평소대로
        focus_seeds.sync(con)
    except Exception as e:  # noqa: BLE001
        db.log(con, "focus_err", 0, f"sync {type(e).__name__}: {e}")
        con.commit()
    api_mode = bool(os.environ.get("RADAR_YT_API_KEY", "").strip())
    api = api0 = api_for(con, t)
    # API 모드인데 지금 쓸 수 없으면(할당량·쉬는 중) 상세 조회는 건너뛴다. player로 돌리면 VPS 주소는 봇 확인에 막혀
    # 찾기까지 함께 쉬게 된다.
    batch = API_BATCH if api else (0 if api_mode else 20)
    deadline = time.monotonic() + args.minutes * 60
    totals = {"hydrate": 0, "crawl": 0, "refresh": 0, "discover": 0, "licenses": 0}
    it = 0
    try:
        # One bounded batch per cycle also refreshes old low-view CC claims.
        if api and api.calls < API_PER_RUN - API_REFRESH_RESERVE:
            try:
                from licenses import collect
                totals["licenses"] = collect(con, api, 50)["checked"]
            except QuotaExceeded as e:
                api_rest(con, str(e))
                api, batch = None, 0
            except APIError as e:
                db.log(con, "api_err", 0, str(e))
                con.commit()
                api, batch = None, 0
        while time.monotonic() < deadline:
            n = 0
            it += 1
            try:
                h_ok = api is None or api.calls < API_PER_RUN - API_REFRESH_RESERVE
                k = hydrate(con, yt, batch if h_ok else 0, api); totals["hydrate"] += k; n += k
                if time.monotonic() >= deadline:
                    break
                k = crawl(con, yt, 3); totals["crawl"] += k; n += k
                if time.monotonic() >= deadline:
                    break
                r_ok = api is None or api.calls < API_PER_RUN
                k = refresh(con, yt, batch if r_ok else 0, api); totals["refresh"] += k; n += k
            except QuotaExceeded as e:  # 할당량이 다 되면 상세 조회만 쉬고 찾기는 계속
                api_rest(con, str(e))
                api = None
                batch = 0
                continue
            except APIError as e:
                db.log(con, "api_err", 0, str(e))
                con.commit()
                api = None
                batch = 0
                continue
            if time.monotonic() >= deadline:
                break
            # 큐가 넘치면 발굴은 3번에 1번만(폭을 넓히는 일은 멈추지 않는다)
            if pending_hydrate(con) < args.queue_cap or it % 3 == 0 or n == 0:
                k = discover_step(con, yt); totals["discover"] += k; n += k
            if n == 0:
                break
        db.set_state(con, "backoff", 0)
    except RateLimited as e:
        b = db.get_state(con, "backoff", 0) or 0
        wait = min(6 * HOUR, max(30 * 60, b * 2 or 30 * 60))
        db.set_state(con, "backoff", wait)
        db.set_state(con, "cooldown_until", db.now() + wait)
        db.log(con, "ratelimited", 0, str(e))
        con.commit()
        print(f"차단 신호: {e} → {wait // 60}분 휴식")
    used = api_count(con, t, api0.calls if api0 else 0)
    db.log(con, "cycle", yt.requests, json.dumps({**totals, "api": used["run"]}))
    con.commit()
    try:
        focus_seeds.report(con)
    except Exception as e:  # noqa: BLE001
        db.log(con, "focus_err", 0, f"report {type(e).__name__}: {e}")
        con.commit()
    print(json.dumps({**totals, "requests": yt.requests, "api_units": used["run"], "api_today": used["today"],
                      "pending": pending_hydrate(con)}, ensure_ascii=False))


# ---------------------------------------------------------------- extras (대본·댓글)
SUB_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/148 Safari/537.36"
SUB_PAUSE_AFTER = 3  # 한 회차에 자막 429가 이만큼 나면 남은 쇼츠는 자막 없이 댓글·좋아요만(자막은 6시간 뒤 다시)


def json3_text(d: dict) -> str:
    lines = []
    for ev in d.get("events") or []:
        segs = ev.get("segs")
        if not segs:
            continue
        s = "".join(x.get("utf8", "") for x in segs).strip()
        if s and s != "\n":
            sec = (ev.get("tStartMs") or 0) / 1000
            lines.append(f"[{int(sec // 60)}:{int(sec % 60):02d}] {s}")
    return "\n".join(lines)


def pick_ko_sub(info: dict) -> str | None:
    """info.json에서 받을 한국어 자막 하나(json3 주소). None이면 「자막 없음」(유튜브가 한국어 자막을 안 줌).
    수동 ko → 수동 ko-* → 자동 ko-orig(음성 인식 원문) → 자동 ko(번역) → 자동 ko-*.
    자동 ko와 ko-orig는 같은 주소라, 예전처럼 yt-dlp로 둘 다 받으면 요청만 두 배가 됐다."""
    subs, auto = info.get("subtitles") or {}, info.get("automatic_captions") or {}
    order = ([(subs, "ko")] + [(subs, k) for k in sorted(subs) if k.startswith("ko-")]
             + [(auto, "ko-orig"), (auto, "ko")] + [(auto, k) for k in sorted(auto) if k.startswith("ko-") and k != "ko-orig"])
    for src, k in order:
        for tr in src.get(k) or []:
            if tr.get("ext") == "json3" and tr.get("url"):
                return tr["url"]
    return None


def fetch_sub(url: str, timeout: float = 20) -> str:
    """자막 json3를 받아 대본 글로. 요청 제한은 urllib.error.HTTPError(code=429)로 올라간다."""
    req = urllib.request.Request(url, headers={"User-Agent": SUB_UA, "Accept-Language": "ko,en;q=0.5"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read().decode("utf-8")
    if not body.strip():
        raise ValueError("빈 자막 응답")
    return json3_text(json.loads(body))


def ytdlp_info(vid: str, td: str, comments: bool):
    """yt-dlp로 info.json(+인기 댓글). 자막은 여기서 받지 않는다(자막 429가 댓글까지 날리지 않게)."""
    cmd = ["yt-dlp", "--skip-download", "--no-warnings", "--quiet", "-i", "--write-info-json"]
    if comments:
        cmd += ["--write-comments", "--extractor-args", "youtube:max_comments=40,all,0,0;comment_sort=top;lang=ko"]
    cmd += ["-o", f"{td}/%(id)s.%(ext)s", f"https://www.youtube.com/shorts/{vid}"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return None, "timeout"
    info_p = Path(td) / f"{vid}.info.json"
    if not info_p.exists():
        return None, (p.stderr or "")[-300:] or "no info"
    return json.loads(info_p.read_text()), ""


def get_sub(info: dict, rest: bool):
    """(대본 또는 None, 자막 실패 사유 또는 None, 결과 칸). 대본 ''은 「자막 없음」."""
    url = pick_ko_sub(info)
    if url is None:
        return "", None, "sub_none"
    if rest:
        return None, "HTTP Error 429 (이번 회차 자막 쉼)", "sub_rest"
    try:
        return fetch_sub(url), None, "sub_ok"
    except urllib.error.HTTPError as e:
        return None, f"HTTP Error {e.code}: {e.reason}", "sub_429" if e.code == 429 else "sub_fail"
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as e:
        return None, f"{type(e).__name__}: {e}"[:200], "sub_fail"


def extras_summary(st: dict) -> dict:
    """수집 로그 한 줄: 요청 제한(429) 비율 = 429 난 요청 ÷ 유튜브에 보낸 요청(yt-dlp + 자막)."""
    reqs = st["tried"] + st["sub_ok"] + st["sub_429"] + st["sub_fail"]
    n429 = st["info_429"] + st["sub_429"]
    subs = st["sub_ok"] + st["sub_429"] + st["sub_fail"]
    return {**st, "requests": reqs, "r429": round(n429 / reqs, 3) if reqs else 0.0,
            "sub_r429": round(st["sub_429"] / subs, 3) if subs else 0.0}


def extras_queue(con, now):
    """대본·댓글 수집 순서(export.extras_plan). 평소 대비는 서빙 DB와 같은 방식(채널 한국 쇼츠 조회수 중앙값)으로 계산."""
    import export
    from collections import defaultdict
    rows = con.execute(
        """SELECT v.id, v.channel_id, v.published, v.views, c.subs FROM videos v LEFT JOIN channels c ON c.id=v.channel_id
           WHERE v.korean=1 AND v.short=1 AND v.gone=0 AND v.published IS NOT NULL AND v.channel_id IS NOT NULL"""
    ).fetchall()
    per_ch = defaultdict(list)
    for r in rows:
        per_ch[r["channel_id"]].append((r["views"], None, None))
    meds = export.channel_medians(per_ch)
    items = [(r["id"], r["published"], r["views"], export.rel_of(r["views"], *meds[r["channel_id"]]),
              round(r["views"] / r["subs"], 3) if (r["views"] is not None and r["subs"]) else None) for r in rows]
    extras = {r[0]: tuple(r[1:]) for r in con.execute("SELECT video_id, fetched_at, err, sub_err, sub_at FROM extras")}
    return export.extras_plan(items, extras, now)[0]


def _x_fail(con, vid, t, err):
    """실패는 기록만 하고 export.x_retry_after 뒤에 다시 시도(예전엔 영영 건너뜀).
    갱신하다 실패한 쇼츠는 이미 모은 대본을 덮지 않고 fetched_at만 당겨 다음 갱신을 미룬다."""
    con.execute(
        """INSERT INTO extras(video_id,fetched_at,err) VALUES(?,?,?)
           ON CONFLICT(video_id) DO UPDATE SET fetched_at=excluded.fetched_at,
             err=CASE WHEN extras.err IS NULL THEN NULL ELSE excluded.err END""",
        (vid, t, err),
    )
    con.commit()


def extras_plan_items(con, t: int, limit: int, queue: list[str] | None = None) -> list[dict]:
    """이번 회차에 받을 쇼츠와 받는 방식. sub_only=댓글은 있고 대본만 다시, keep=대본이 있어 자막은 안 받음(14일 갱신)."""
    import export
    out = []
    for vid in (extras_queue(con, t) if queue is None else queue)[:limit]:
        old = con.execute("SELECT fetched_at, err, transcript, sub_err FROM extras WHERE video_id=?", (vid,)).fetchone()
        have = old is not None and old["err"] is None and old["fetched_at"] is not None
        sub_only = have and old["sub_err"] is not None and old["fetched_at"] >= t - export.X_REFRESH
        keep = have and old["sub_err"] is None and bool(old["transcript"])
        out.append({"vid": vid, "sub_only": bool(sub_only), "keep": bool(keep)})
    return out


EXTRAS_KEYS = ("tried", "ok", "sub_only", "sub_ok", "sub_none", "sub_429", "sub_fail", "sub_rest", "sub_keep", "info_429", "info_fail")


def extras_fetch(plan: list[dict], st: dict, on_result) -> None:
    """네트워크만(DB 없이): 쇼츠마다 ① yt-dlp로 info·댓글·좋아요 ② 한국어 자막 하나. 결과는 on_result(dict)로."""
    for it in plan:
        vid, sub_only = it["vid"], it["sub_only"]
        rest = st["sub_429"] >= SUB_PAUSE_AFTER
        if sub_only and rest:
            continue  # 자막만 받으러 갈 쇼츠는 이번 회차엔 건너뜀(대기열에 그대로 남는다)
        st["tried"] += 1
        with tempfile.TemporaryDirectory() as td:
            info, err = ytdlp_info(vid, td, comments=not sub_only)
        if info is None:
            if "bot" in err.lower():
                print("봇 확인 요구 — 중단")
                break
            st["info_429" if "429" in err else "info_fail"] += 1
            on_result({"vid": vid, "sub_only": sub_only, "err": err})
            if "429" in err:
                time.sleep(15)  # 요청 제한이면 조금 쉬었다 다음 쇼츠로
            continue
        st["ok"] += 1
        if it["keep"]:  # 이미 대본이 있는 쇼츠의 14일 갱신은 댓글·좋아요만(자막 요청을 아낀다)
            transcript, sub_err, kind = None, None, "sub_keep"
        else:
            transcript, sub_err, kind = get_sub(info, rest)
        st[kind] += 1
        if sub_only:
            st["sub_only"] += 1
        comments = None if sub_only else [
            {"a": c.get("author"), "t": (c.get("text") or "")[:400], "l": c.get("like_count"), "ts": c.get("timestamp")}
            for c in (info.get("comments") or []) if not c.get("parent") or c.get("parent") == "root"
        ][:40]
        on_result({"vid": vid, "sub_only": sub_only, "keep": it["keep"], "err": None, "transcript": transcript,
                   "sub_err": sub_err, "likes": info.get("like_count"), "comment_count": info.get("comment_count"),
                   "comments": comments})
        time.sleep(10 if kind == "sub_429" else 1.5)


def extras_store(con, res: dict, t: int) -> None:
    """extras_fetch 결과 한 건을 DB에. 자막 실패가 예전 대본을 지우지 않고, 댓글만 있는 쇼츠는 대본 칸만 고친다."""
    vid = res["vid"]
    if res.get("err") is not None:
        if res["sub_only"]:  # 댓글은 그대로 두고 대본 재시도만 미룬다
            con.execute("UPDATE extras SET sub_err=?, sub_at=? WHERE video_id=?", (res["err"], t, vid))
            con.commit()
        else:
            _x_fail(con, vid, t, res["err"])
        return
    old = con.execute("SELECT transcript FROM extras WHERE video_id=?", (vid,)).fetchone()
    if res.get("keep"):
        transcript, sub_err, sub_at = (old["transcript"] if old else None), None, None
    else:
        transcript, sub_err, sub_at = res["transcript"], res["sub_err"], t
        if transcript is None and old is not None:
            transcript = old["transcript"]
    if res["sub_only"]:
        con.execute(
            """UPDATE extras SET transcript=?, sub_err=?, sub_at=?, likes=COALESCE(?, likes),
                 comment_count=COALESCE(?, comment_count) WHERE video_id=?""",
            (transcript, sub_err, sub_at, res.get("likes"), res.get("comment_count"), vid),
        )
    else:
        con.execute(
            """INSERT INTO extras(video_id,fetched_at,transcript,comments,likes,comment_count,err,sub_err,sub_at)
               VALUES(?,?,?,?,?,?,NULL,?,?)
               ON CONFLICT(video_id) DO UPDATE SET fetched_at=excluded.fetched_at, transcript=excluded.transcript,
                 comments=excluded.comments, likes=excluded.likes, comment_count=excluded.comment_count, err=NULL,
                 sub_err=excluded.sub_err, sub_at=COALESCE(excluded.sub_at, extras.sub_at)""",
            (vid, t, transcript, json.dumps(res.get("comments") or [], ensure_ascii=False), res.get("likes"),
             res.get("comment_count"), sub_err, sub_at),
        )
    con.commit()


def extras_finish(con, st: dict, queue_len: int) -> None:
    out = extras_summary(st)
    out["queue"] = queue_len
    db.log(con, "extras", st["ok"], json.dumps(out))
    con.commit()
    print(json.dumps(out, ensure_ascii=False))
    print(f"요청 제한(429): {st['info_429'] + st['sub_429']}/{out['requests']}회 ({out['r429']:.0%}), "
          f"자막 {st['sub_ok']}개 받음·{st['sub_none']}개 자막 없음·{st['sub_429'] + st['sub_fail'] + st['sub_rest']}개 다음에 다시")


def cmd_extras(con, args):
    """대본·댓글 모으기(DB와 네트워크가 같은 기기). 자막이 요청 제한(429) 등으로 실패해도 댓글·좋아요는 저장하고
    sub_err에 남겨 6시간 뒤 대본만 다시 받는다(export.extras_plan why='sub'). info에 한국어 자막이 아예 없으면
    대본 ''(「자막 없음」)으로 끝낸다."""
    t = db.now()
    queue = extras_queue(con, t)
    st = dict.fromkeys(EXTRAS_KEYS, 0)
    extras_fetch(extras_plan_items(con, t, args.limit, queue), st, lambda r: extras_store(con, r, t))
    extras_finish(con, st, len(queue))


def cmd_extras_plan(con, args):
    t = db.now()
    queue = extras_queue(con, t)
    print(json.dumps({"t": t, "queue": len(queue), "items": extras_plan_items(con, t, args.limit, queue)}, ensure_ascii=False))


def cmd_extras_fetch(args):
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
    st = dict.fromkeys(EXTRAS_KEYS, 0)
    results = []
    extras_fetch(plan["items"], st, results.append)
    Path(args.out).write_text(json.dumps({"t": plan["t"], "queue": plan.get("queue", 0), "st": st, "results": results},
                                         ensure_ascii=False), encoding="utf-8")
    print(json.dumps(extras_summary(st), ensure_ascii=False))


def cmd_extras_store(con, args):
    raw = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
    d = json.loads(raw)
    for r in d["results"]:
        extras_store(con, r, int(d["t"]))
    st = {k: int((d.get("st") or {}).get(k, 0)) for k in EXTRAS_KEYS}
    extras_finish(con, st, int(d.get("queue", 0)))


# ---------------------------------------------------------------- stats
def cmd_stats(con, args):
    q = lambda s, *a: con.execute(s, a).fetchone()[0]  # noqa: E731
    t = db.now()
    out = {
        "videos_total": q("SELECT COUNT(*) FROM videos"),
        "korean_shorts": q("SELECT COUNT(*) FROM videos WHERE korean=1 AND short=1 AND gone=0"),
        "pending_hydrate": pending_hydrate(con),
        "channels": q("SELECT COUNT(*) FROM channels"),
        "channels_korean": q("SELECT COUNT(*) FROM channels WHERE korean=1"),
        "channels_crawled": q("SELECT COUNT(*) FROM channels WHERE crawled_at IS NOT NULL"),
        "snaps": q("SELECT COUNT(*) FROM snaps"),
        "extras": q("SELECT COUNT(*) FROM extras WHERE err IS NULL"),
        "extras_no_sub": q("SELECT COUNT(*) FROM extras WHERE err IS NULL AND transcript='' AND sub_err IS NULL"),
        "extras_sub_retry": q("SELECT COUNT(*) FROM extras WHERE err IS NULL AND sub_err IS NOT NULL"),
        "seeds_run": q("SELECT COUNT(*) FROM seeds WHERE last_run IS NOT NULL"),
        "seeds_total": q("SELECT COUNT(*) FROM seeds"),
        "cooldown_until": db.get_state(con, "cooldown_until", 0),
        "detail_source": "api" if os.environ.get("RADAR_YT_API_KEY", "").strip() else "player",
        "api_day": db.get_state(con, "api_day", ""),
        "api_used": db.get_state(con, "api_used", 0),
        "api_rest_until": db.get_state(con, "api_rest_until", 0),
        "last_24h_requests": q("SELECT COALESCE(SUM(n),0) FROM runlog WHERE action='cycle' AND ts > ?", t - DAY),
    }
    print(json.dumps(out, ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- rejudge
def cmd_rejudge(con, args):
    """이미 모은 채널·쇼츠의 한국 판정을 지금 규칙으로 다시 한다(네트워크 없이 DB만)."""
    originals, lockups = {}, {}
    for cid, title, hyd in con.execute("SELECT channel_id, title, hydrated_at IS NOT NULL FROM videos WHERE channel_id IS NOT NULL AND gone=0"):
        (originals if hyd else lockups).setdefault(cid, []).append(title)
    ch_new, flips = {}, {"1→0": [], "0→1": []}
    for c in con.execute("SELECT id, title, descr, korean FROM channels WHERE korean IS NOT NULL").fetchall():
        k = channel_korean(c["title"], c["descr"], originals.get(c["id"], []), lockups.get(c["id"], []))
        if k is None:
            k = c["korean"]
        ch_new[c["id"]] = k
        if k != c["korean"]:
            flips[f"{c['korean']}→{k}"].append((c["id"], c["title"]))
    ch_title = dict(con.execute("SELECT id, title FROM channels").fetchall())
    vflips = {"1→0": 0, "0→1": 0}
    vupd = []
    for v in con.execute("SELECT id, channel_id, title, descr, korean FROM videos WHERE hydrated_at IS NOT NULL AND gone=0").fetchall():
        k = video_korean(v["title"], ch_title.get(v["channel_id"]), v["descr"], ch_new.get(v["channel_id"]))
        if k != v["korean"] and v["korean"] in (0, 1):
            vflips[f"{v['korean']}→{k}"] += 1
            vupd.append((k, v["id"]))
    if not args.dry_run:
        for key, val in (("1→0", 0), ("0→1", 1)):
            for cid, _ in flips[key]:
                con.execute("UPDATE channels SET korean=? WHERE id=?", (val, cid))
                # 상세를 아직 안 채운 목록 쇼츠는 채널 판정을 따른다(0이면 수집 대상에서 빠짐)
                con.execute("UPDATE videos SET korean=? WHERE channel_id=? AND hydrated_at IS NULL", (0 if val == 0 else None, cid))
        con.executemany("UPDATE videos SET korean=? WHERE id=?", vupd)
        con.commit()
        db.log(con, "rejudge", len(vupd), json.dumps({k: len(v) for k, v in flips.items()}))
        con.commit()
    print(json.dumps({"dry_run": args.dry_run, "channels": {k: len(v) for k, v in flips.items()}, "videos": vflips,
                      "sample": {k: [t for _, t in v[:12]] for k, v in flips.items()}}, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    c = sub.add_parser("cycle")
    c.add_argument("--minutes", type=float, default=18)
    c.add_argument("--pace", type=float, default=0.8)
    c.add_argument("--queue-cap", type=int, default=400)
    e = sub.add_parser("extras")
    e.add_argument("--limit", type=int, default=40)
    ep = sub.add_parser("extras-plan")
    ep.add_argument("--limit", type=int, default=30)
    ef = sub.add_parser("extras-fetch")
    ef.add_argument("plan")
    ef.add_argument("out")
    es = sub.add_parser("extras-store")
    es.add_argument("file")
    x = sub.add_parser("export")
    x.add_argument("--out", default=str(db.DATA / "serve.db"))
    sub.add_parser("stats")
    lic = sub.add_parser("licenses", help="공식 API로 기존 쇼츠 라이선스 확인")
    lic.add_argument("--limit", type=int, default=1000)
    lic.add_argument("--ids", help="기존 한국 쇼츠 ID를 쉼표로 지정(최대 limit개)")
    rj = sub.add_parser("rejudge")
    rj.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    if args.cmd == "extras-fetch":  # 받는 쪽은 DB가 없다
        cmd_extras_fetch(args)
        return
    con = db.connect()
    if args.cmd == "licenses":
        from licenses import command
        command(con, args)
        return
    if args.cmd == "export":
        import export
        export.build(con, Path(args.out))
        return
    {"init": cmd_init, "cycle": cmd_cycle, "extras": cmd_extras, "extras-plan": cmd_extras_plan,
     "extras-store": cmd_extras_store, "stats": cmd_stats, "rejudge": cmd_rejudge}[args.cmd](con, args)


if __name__ == "__main__":
    main()
