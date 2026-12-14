"""수집 DB → 서빙용 DB(serve.db).

화면이 바로 쓰도록 구독자 대비(mult)·평소 대비(rel)·24시간/7일 증가·속도·해시태그를 미리 계산해 둔다.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import statistics
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote

from topics import TOPICS, classify

DAY = 86400
HOUR = 3600
REL_MIN_N = 5  # 평소 대비를 내려면 채널 쇼츠가 이만큼은 모여야 한다
MIN_VIEWS = 10_000  # 떡상 쇼츠·작은 채널 대박·브리핑의 기본 조회수 하한(화면 필터로 해제 가능)
# 대본·댓글(extras) 수집 대상과 순서 — radar.py extras와 상세 패널 '수집 대기 N번째'가 같은 extras_plan을 쓴다
X_WINDOW = 60 * DAY  # 게시 60일 안
X_SCORE = 3.0  # 평소 대비 또는 구독자 대비 ×3 이상(조회수 MIN_VIEWS 이상)
X_BIG_VIEWS = 300_000  # 이만큼이면 배수와 상관없이 모은다
X_REFRESH = 14 * DAY  # 모은 쇼츠는 14일 뒤 댓글·좋아요 다시
X_PER_RUN = 30  # deploy/extras.sh 기본 RADAR_EXTRAS
X_EVERY_H = 2  # crontab 35 */2
TAG_RE = re.compile(r"#([0-9A-Za-z_가-힣ㄱ-ㆎ]{1,30})")
WORD_RE = re.compile(r"[0-9A-Za-z가-힣]+")
# 떼어낼 조사(긴 것부터). '이·가·도' 같은 한 글자 조사는 아래에서 네 글자 이상 낱말에만 뗀다
JOSA = ("에서는", "에게서", "이라는", "으로는", "에서", "에게", "한테", "으로", "처럼", "까지", "부터", "보다",
        "라는", "이랑", "은", "는", "을", "를", "의", "에")
STOP = set("""
진짜 정말 너무 그냥 이거 저거 그거 이게 그게 하는 있는 없는 했다 하기 영상 쇼츠 shorts short 사람 우리 오늘 지금
이제 이런 그런 저런 어떤 무슨 대체 같은 때문 위해 하나 그리고 하지만 결국 바로 모든 다른 가장 이번 제일 완전
다시 계속 많이 많은 어떻게 무엇 한번 처음 하면 되는 된다 한다 합니다 입니다 있다 없다 했던 하고 해서 근데 여러분
이건 그건 저건 뭐야 뭐가 무조건 절대 아직 벌써 더는 더욱 또 그러다 아니 아닌 아니라 것 것을 것이 수가 때 안 못
있다면 없으면 있어 없어 하다 해요 했어 했음 주는 보는 본 보고 하니 하자 있음 되고 되면 됐다 되었다
이유 방법 순간 하루 동안 만에 요즘 이렇게 저렇게 그렇게 같이 혼자 몰래 갑자기 제대로 아무도 실제 실제로 없이 알고
진짜로 정말로 역시 드디어 이미 함께 직접 모두 누가 내가 나는 나도 나를 나의 너는 너도 돈이 딸이 원이 집에 말이 하나로
받은 만든 만드 못한 걸린 나온 나오 맞는 내린 쓰는 올랐다 벌어지 벌어진 잃은 넘은 만난 하면서 모르 통하 좋아하
생기 생긴 안되 마세요 먹는 않는 터지 보여주 놀란 보면 가면 좋은 와서 건드리면 보니 봤더니 했더니 하는데 있는데
가는 오는 사는 알려주 알려드 해야 하면서도 있을까 할까 될까 됩니다 했습니다 있습니다 없습니다
말하 다들 없던 딸의
the and of to in is for on with you my it this that are be at by from top feat
""".split())
# 세 글자 이상 낱말 끝 '이·가·도·들'은 뗀 꼴이 같은 데이터에 그만큼 자주 나올 때만 합친다(아빠가→아빠, 고양이·댕댕이는 그대로)
MERGE_TAIL = "이가도들"
MULTI_JOSA = tuple(j for j in JOSA if len(j) >= 2)

SERVE_SCHEMA = """
CREATE TABLE v(
  id TEXT PRIMARY KEY, ch TEXT, title TEXT, pub INTEGER, dur INTEGER, cat TEXT,
  views INTEGER, subs INTEGER, mult REAL, g24 INTEGER, g7 INTEGER, vph REAL,
  tags TEXT, first_seen INTEGER, upd INTEGER, extra INTEGER DEFAULT 0, topic TEXT, rel REAL
);
CREATE TABLE ch(
  id TEXT PRIMARY KEY, title TEXT, handle TEXT, avatar TEXT, subs INTEGER,
  n INTEGER, hits INTEGER, best REAL, med_views INTEGER, last_pub INTEGER, subs_g7 INTEGER
);
CREATE TABLE snap(vid TEXT, ts INTEGER, views INTEGER, PRIMARY KEY(vid, ts)) WITHOUT ROWID;
CREATE TABLE chsnap(ch TEXT, ts INTEGER, subs INTEGER, PRIMARY KEY(ch, ts)) WITHOUT ROWID;
CREATE TABLE vtag(tag TEXT, vid TEXT, PRIMARY KEY(tag, vid)) WITHOUT ROWID;
CREATE TABLE vword(word TEXT, vid TEXT, PRIMARY KEY(word, vid)) WITHOUT ROWID;
CREATE TABLE extra(vid TEXT PRIMARY KEY, transcript TEXT, comments TEXT, likes INTEGER, ccount INTEGER, fetched INTEGER);
CREATE TABLE xq(vid TEXT PRIMARY KEY, pos INTEGER, why TEXT, retry INTEGER);
CREATE TABLE licenses(vid TEXT PRIMARY KEY, license TEXT, checked_at INTEGER);
CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
-- 검색용 좁은 표: 제목·해시태그·채널 이름·핸들을 한 칸에. 넓은 v를 세 칸씩 훑는 대신 이 칸 하나만 훑는다(검색 2~3초 → 0.3초)
CREATE TABLE vs(vid TEXT, txt TEXT);
"""
SERVE_INDEXES = """
CREATE INDEX v_pub ON v(pub);
CREATE INDEX v_mult ON v(mult);
CREATE INDEX v_views ON v(views);
CREATE INDEX v_g24 ON v(g24);
CREATE INDEX v_ch ON v(ch);
CREATE INDEX v_first ON v(first_seen);
CREATE INDEX vtag_vid ON vtag(vid);
CREATE INDEX vword_vid ON vword(vid);
CREATE INDEX v_topic ON v(topic);
CREATE INDEX v_rel ON v(rel);
"""


def channel_medians(per_ch):
    """채널별 (쇼츠 조회수 중앙값, 조회수를 아는 쇼츠 수). 하나도 없으면 (None, 0)."""
    out = {}
    for ch, lst in per_ch.items():
        views = [v for v, _, _ in lst if v is not None]
        out[ch] = (int(statistics.median(views)) if views else None, len(views))
    return out


def rel_of(views, med, n):
    """평소 대비 = 조회수 ÷ 그 채널 쇼츠 조회수 중앙값. 표본이 REL_MIN_N개 미만이면 None."""
    if views is None or not med or n < REL_MIN_N:
        return None
    return round(views / med, 3)


def x_retry_after(err):
    """실패 뒤 다시 시도까지 기다릴 시간. 요청 제한·시간 초과는 6시간, 그 밖은 3일."""
    e = (err or "").lower()
    return 6 * HOUR if ("429" in e or "timeout" in e or "too many" in e) else 3 * DAY


def x_skip_reason(views, rel, mult, pub, now):
    """대본 수집 대상이 아니면 이유('old'|'views'|'score'), 대상이면 None."""
    if pub is None or pub <= now - X_WINDOW:
        return "old"
    if views is None or views < MIN_VIEWS:
        return "views"
    if views >= X_BIG_VIEWS or (rel or 0) >= X_SCORE or (mult or 0) >= X_SCORE:
        return None
    return "score"


def x_rank(rel, mult, views):
    """대본 수집 순서 키(작을수록 먼저)."""
    if rel is not None and rel >= X_SCORE:
        tier, score = 0, rel
    elif rel is None:
        tier, score = 1, mult or 0
    else:
        tier, score = 2, rel
    return (tier, -score, -(mult or 0), -(views or 0))


def extras_plan(items, extras, now):
    """대본·댓글 수집 순서.

    items: [(vid, pub, views, rel, mult)], extras: {vid: (fetched_at, err[, sub_err, sub_at])}.
    순서(x_rank): ① 평소 대비 ×3 이상(채널이 평소보다 터뜨린 쇼츠) 평소 대비 높은 순
    → ② 평소 대비를 아직 못 내는 채널(쇼츠 5개 미만) 구독자 대비 높은 순
    → ③ 나머지(채널 평소 수준의 조회수 30만+ 등) 평소 대비 높은 순.
    수집한 한국 쇼츠 대부분이 조회수 30만+라 대상은 넓고, 순서가 하루 수집량(360개)을 어디에 쓸지 정한다.
    돌려줌: (queue=[vid...], state={vid: (pos 또는 None, why, retry_at)}) — state는 아직 대본이 없는 쇼츠와
    댓글은 모았는데 자막만 못 가져온 쇼츠(sub_err)만.
    why: 'queued' | 'err'(지난 시도 실패) | 'sub'(자막만 실패 → 대본만 다시) | 'old' | 'views' | 'score'.
    """
    due, state = [], {}
    for vid, pub, views, rel, mult in items:
        fetched, err, sub_err, sub_at = (tuple(extras.get(vid, ())) + (None,) * 4)[:4]
        have = fetched is not None and err is None
        why = x_skip_reason(views, rel, mult, pub, now)
        if why:
            if not have:
                state[vid] = (None, why, None)
            elif sub_err:
                state[vid] = (None, "sub", None)  # 대상에서 빠져 더 시도하지 않음
            continue
        if have:
            if sub_err:
                retry = (sub_at or fetched) + x_retry_after(sub_err)
                if retry > now and fetched >= now - X_REFRESH:
                    state[vid] = (None, "sub", retry)
                    continue
                state[vid] = (None, "sub", None)
                due.append((vid, rel, mult, views))
            elif fetched < now - X_REFRESH:
                due.append((vid, rel, mult, views))
            continue
        if fetched is not None:  # 지난번 실패
            retry = fetched + x_retry_after(err)
            if retry > now:
                state[vid] = (None, "err", retry)
                continue
            state[vid] = (None, "err", None)
        else:
            state[vid] = (None, "queued", None)
        due.append((vid, rel, mult, views))
    due.sort(key=lambda x: x_rank(x[1], x[2], x[3]))
    queue = [d[0] for d in due]
    for i, vid in enumerate(queue, 1):
        if vid in state:
            state[vid] = (i, state[vid][1], None)
    return queue, state


def growth(points, window, published):
    """points: [(ts, views)] 오름차순. window 동안 늘어난 조회수(없으면 None)."""
    if not points:
        return None
    t1, v1 = points[-1]
    older = [p for p in points if p[0] <= t1 - window * 0.75]
    if older:
        target = t1 - window
        t0, v0 = min(older, key=lambda p: abs(p[0] - target))
        if t1 > t0:
            return max(0, int((v1 - v0) / (t1 - t0) * window))
    if published and t1 > published and t1 - published <= window * 1.3:
        age = t1 - published
        return v1 if age <= window else int(v1 * window / age)
    return None


def velocity(points):
    """최근 조회수 속도(시간당). 2시간 이상 떨어진 마지막 두 점."""
    if len(points) < 2:
        return None
    t1, v1 = points[-1]
    for t0, v0 in reversed(points[:-1]):
        if t1 - t0 >= 2 * HOUR:
            return max(0.0, (v1 - v0) / ((t1 - t0) / HOUR))
    return None


def thin(points, now):
    """차트용: 3일 안은 1시간, 그 이전은 6시간에 한 점."""
    out = []
    last_bucket = None
    for ts, v in points:
        step = HOUR if ts > now - 3 * DAY else 6 * HOUR
        b = (ts // step, step)
        if b == last_bucket and out:
            out[-1] = (ts, v)
        else:
            out.append((ts, v))
            last_bucket = b
    return out


def tags_of(title, descr, keywords_json):
    tags = []
    for src in (title or "", descr or ""):
        for m in TAG_RE.findall(src):
            t = m.lower()
            if t not in tags and t not in ("shorts", "short", "쇼츠", "유튜브쇼츠", "youtubeshorts"):
                tags.append(t)
    return tags[:20]


def words_of(title):
    """제목에서 키워드 후보 낱말. 해시태그·숫자·자모·불용어를 빼고 끝 조사를 떼어낸다."""
    text = re.sub(r"#\S+", " ", title or "").lower()
    out = []
    for w in WORD_RE.findall(text):
        if w[0].isdigit() or re.fullmatch(r"top\d*", w):
            continue
        # 한 글자 낱말+두 글자 이상 조사(앞에서·집에서·길에서)는 뗀 뒤 한 글자라 버린다
        if any(len(w) == len(j) + 1 and w.endswith(j) for j in MULTI_JOSA):
            continue
        if "가" <= w[-1] <= "힣":
            for j in JOSA:
                if len(w) > len(j) + 1 and w.endswith(j):
                    w = w[: -len(j)]
                    break
            else:
                # 한 글자 조사는 네 글자 이상일 때만(고양이가→고양이, 고양이·전문가는 그대로)
                if len(w) >= 4 and w[-1] in "이가도":
                    w = w[:-1]
        if len(w) < 2 or w in STOP or (w.isascii() and len(w) < 3):
            continue
        if w not in out:
            out.append(w)
    return out[:12]


def merge_words(wrows):
    """(낱말, 쇼츠) 목록에서 조사·복수 꼴을 데이터 근거로 합친다. 뗀 꼴이 불용어면 버린다(사람이·사람들)."""
    cnt = Counter(w for w, _ in wrows)
    out = set()
    for w, vid in wrows:
        if len(w) >= 3 and w[-1] in MERGE_TAIL and "가" <= w[-2] <= "힣":
            b = w[:-1]
            if b in STOP:
                continue
            if cnt.get(b, 0) >= cnt[w]:
                w = b
        out.add((w, vid))
    return sorted(out)


def build(con: sqlite3.Connection, out: Path):
    t0 = time.time()
    now = int(time.time())
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    for p in (tmp, Path(str(tmp) + "-journal")):
        if p.exists():
            p.unlink()
    s = sqlite3.connect(tmp)
    s.execute("PRAGMA journal_mode=OFF")
    s.execute("PRAGMA synchronous=OFF")
    s.executescript(SERVE_SCHEMA)

    vids = con.execute(
        """SELECT v.id, v.channel_id, v.title, v.published, v.length, v.category, v.keywords, v.descr,
                  v.views, v.views_at, v.first_seen, c.subs, c.title AS ch_title
           FROM videos v LEFT JOIN channels c ON c.id=v.channel_id
           WHERE v.korean=1 AND v.short=1 AND v.gone=0 AND v.published IS NOT NULL AND v.channel_id IS NOT NULL"""
    ).fetchall()
    keep = {r["id"] for r in vids}

    # 스냅샷 한 번에 읽기(최근 60일)
    exact = defaultdict(list)
    rounded = defaultdict(list)
    for vid, ts, views, ex in con.execute(
        "SELECT video_id, ts, views, exact FROM snaps WHERE ts > ? ORDER BY video_id, ts", (now - 60 * DAY,)
    ):
        if vid in keep:
            (exact if ex else rounded)[vid].append((ts, views))

    x_rows = {r[0]: tuple(r[1:]) for r in con.execute("SELECT video_id, fetched_at, err, sub_err, sub_at FROM extras")}
    extra_ids = {k for k, x in x_rows.items() if x[1] is None}

    vrows, srows, trows, wrows = [], [], [], []
    per_ch = defaultdict(list)
    remeasured = 0
    for r in vids:
        pts = exact.get(r["id"]) or []
        if len(pts) < 2 and len(rounded.get(r["id"], [])) >= 2 and (r["views"] or 0) >= 50_000:
            pts = rounded[r["id"]]
        remeasured += len(pts) >= 2
        views = r["views"]
        if pts and (views is None or pts[-1][0] >= (r["views_at"] or 0)):
            views = pts[-1][1]
        subs = r["subs"]
        mult = round(views / subs, 3) if (views is not None and subs) else None
        g24 = growth(pts, DAY, r["published"])
        g7 = growth(pts, 7 * DAY, r["published"])
        vph = velocity(pts)
        # 맥에서 올린 제목은 한글이 풀어쓴 자모(NFD)로 와서 검색·태그·소재 판정이 빗나간다 → 모아쓰기(NFC)로
        title, descr, kw = (unicodedata.normalize("NFC", x) if x else x for x in (r["title"], r["descr"], r["keywords"]))
        tags = tags_of(title, descr, kw)
        topic = classify(title, " ".join(tags), kw, descr, r["ch_title"], r["category"])
        vrows.append((r["id"], r["channel_id"], title, r["published"], r["length"], r["category"], views, subs, mult,
                      g24, g7, round(vph, 1) if vph is not None else None, " ".join(tags), r["first_seen"],
                      (pts[-1][0] if pts else r["views_at"]), 1 if r["id"] in extra_ids else 0, topic))
        for ts, v in thin(pts, now):
            srows.append((r["id"], ts, v))
        for tg in tags:
            trows.append((tg, r["id"]))
        for w in words_of(title):
            wrows.append((w, r["id"]))
        per_ch[r["channel_id"]].append((views, mult, r["published"]))

    meds = channel_medians(per_ch)
    vrows = [row + (rel_of(row[6], *meds.get(row[1], (None, 0))),) for row in vrows]
    s.executemany("INSERT INTO v VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", vrows)
    # Older collector databases have no licence records. Keep unknown separate from standard.
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='video_licenses'").fetchone():
        s.executemany("INSERT INTO licenses VALUES(?,?,?)", (
            (vid, value if value in ('creativeCommon', 'youtube') else None, checked)
            for vid, value, checked in con.execute("SELECT video_id,license,checked_at FROM video_licenses")
            if vid in keep
        ))
    x_queue, x_state = extras_plan([(r[0], r[3], r[6], r[17], r[8]) for r in vrows], x_rows, now)
    s.executemany("INSERT INTO xq VALUES(?,?,?,?)", [(vid, *st) for vid, st in x_state.items()])
    s.executemany("INSERT OR IGNORE INTO snap VALUES(?,?,?)", srows)
    s.executemany("INSERT OR IGNORE INTO vtag VALUES(?,?)", trows)
    s.executemany("INSERT OR IGNORE INTO vword VALUES(?,?)", merge_words(wrows))

    chrows = []
    ch_ids = list(per_ch)
    for i in range(0, len(ch_ids), 500):
        part = ch_ids[i:i + 500]
        q = ",".join("?" * len(part))
        for c in con.execute(f"SELECT id, title, handle, avatar, subs FROM channels WHERE id IN ({q})", part):
            lst = per_ch[c["id"]]
            avatar = re.sub(r"=s\d+-", "=s88-", c["avatar"]) if c["avatar"] else None
            mults = [m for _, m, _ in lst if m is not None]
            subs_g7 = None
            snaps = con.execute("SELECT ts, subs FROM ch_snaps WHERE channel_id=? ORDER BY ts", (c["id"],)).fetchall()
            if len(snaps) >= 2:
                last = snaps[-1]
                old = [x for x in snaps if x[0] <= last[0] - 5 * DAY]
                if old:
                    subs_g7 = last[1] - old[-1][1]
            for ts, sb in snaps[-60:]:
                s.execute("INSERT OR IGNORE INTO chsnap VALUES(?,?,?)", (c["id"], ts, sb))
            chrows.append((c["id"], c["title"], unquote(c["handle"]) if c["handle"] else None, avatar, c["subs"], len(lst),
                           sum(1 for m in mults if m >= 3), max(mults) if mults else None,
                           meds.get(c["id"], (None, 0))[0],
                           max((p for _, _, p in lst if p), default=None), subs_g7))
    s.executemany("INSERT INTO ch VALUES(?,?,?,?,?,?,?,?,?,?,?)", chrows)
    # 칸 사이는 띄어쓰기라 검색어(띄어쓰기로 나눈 낱말)가 제목 끝과 해시태그 앞에 걸쳐 잡히지 않는다
    s.execute("""INSERT INTO vs SELECT v.id, coalesce(v.title, '') || ' ' || coalesce(v.tags, '') || ' ' || coalesce(ch.title, '') || ' ' || coalesce(ch.handle, '')
                 FROM v LEFT JOIN ch ON ch.id = v.ch""")

    for r in con.execute("SELECT video_id, transcript, comments, likes, comment_count, fetched_at FROM extras WHERE err IS NULL"):
        if r[0] in keep:
            s.execute("INSERT INTO extra VALUES(?,?,?,?,?,?)", tuple(r))

    cats = con.execute(
        "SELECT category, COUNT(*) FROM videos WHERE korean=1 AND short=1 AND gone=0 AND category IS NOT NULL GROUP BY 1 ORDER BY 2 DESC"
    ).fetchall()
    last_cycle = con.execute("SELECT MAX(ts) FROM runlog WHERE action='cycle'").fetchone()[0]
    tstat = defaultdict(lambda: [0, 0])
    for r in vrows:
        tstat[r[16]][0] += 1
        if r[8] is not None and r[8] >= 3:
            tstat[r[16]][1] += 1
    topics = [[slug, name, tstat[slug][0], tstat[slug][1]] for slug, name, _ in TOPICS]
    month = now - 30 * DAY
    meta = {
        "built_at": now,
        "videos": len(vrows),
        "channels": len(chrows),
        "new_24h": sum(1 for r in vrows if r[13] and r[13] > now - DAY),
        "pub_24h": sum(1 for r in vrows if r[3] and r[3] > now - DAY),
        "cats": [[c[0], c[1]] for c in cats],
        "topics": topics,
        "n_hot": sum(1 for r in vrows if r[8] is not None and r[8] >= 3 and r[3] >= month and (r[6] or 0) >= MIN_VIEWS),
        "n_fresh": sum(1 for r in vrows if r[3] >= now - 3 * DAY),
        "n_small": sum(1 for r in vrows if r[7] is not None and r[7] < 10_000 and r[8] is not None and r[8] >= 10 and r[3] >= month
                       and (r[6] or 0) >= MIN_VIEWS),
        "min_views": MIN_VIEWS,
        "n_extra": sum(1 for r in vrows if r[15]),
        "x_queue": len(x_queue),
        "x_per_run": X_PER_RUN,
        "x_every_h": X_EVERY_H,
        "n_rel": sum(1 for r in vrows if r[17] is not None),
        "rel_min_n": REL_MIN_N,
        "last_cycle": last_cycle,
        "snaps": len(srows),
        "remeasured": remeasured,
        "since": con.execute("SELECT MIN(first_seen) FROM videos").fetchone()[0],
    }
    for k, v in meta.items():
        s.execute("INSERT INTO meta VALUES(?,?)", (k, json.dumps(v, ensure_ascii=False)))
    s.executescript(SERVE_INDEXES)
    s.commit()
    s.execute("VACUUM")
    s.close()
    os.replace(tmp, out)
    print(json.dumps({"out": str(out), "videos": len(vrows), "channels": len(chrows), "snaps": len(srows),
                      "tags": len(trows), "secs": round(time.time() - t0, 1)}, ensure_ascii=False))
