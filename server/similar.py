"""Bounded, explainable material retrieval; ranking points are not probabilities.

This module is deliberately independent of collector modules: deployments ship server/.
Only collected domestic videos are searched, never all of YouTube. Transcripts are
optional immutable content (an old fetched timestamp does not invalidate their words).
"""
from __future__ import annotations

import license_info

from collections import Counter
import json
import math
import re
import unicodedata

DAY = 86400
CANDIDATE_LIMIT = 600
PER_TERM_LIMIT = 250
TRANSCRIPT_SCAN_LIMIT = 800
TEXT_LIMIT = 12000
STOP = set("""
진짜 정말 너무 그냥 이거 저거 그거 이게 그게 하는 있는 없는 했다 하기 영상 쇼츠 사람 우리 오늘 지금
이제 이런 그런 저런 어떤 무슨 대체 같은 때문 위해 하나 그리고 하지만 결국 바로 모든 다른 가장 이번 제일 완전
다시 계속 많이 많은 어떻게 무엇 한번 처음 하면 되는 된다 한다 합니다 입니다 있다 없다 했던 하고 해서 근데 여러분
이건 그건 저건 뭐야 뭐가 무조건 절대 아직 벌써 더는 더욱 아니 아닌 아니라 것을 것이 있다 없다 하다 해요
이유 방법 순간 하루 동안 만에 요즘 이렇게 저렇게 그렇게 같이 혼자 몰래 갑자기 제대로 아무도 실제 실제로 없이 알고
진짜로 정말로 역시 드디어 이미 함께 직접 모두 누가 내가 나는 나도 나를 나의 너는 너도 받은 만든 만드 못한 걸린 나온
나오 맞는 내린 쓰는 생기 생긴 안되 마세요 먹는 않는 보면 가면 좋은 와서 보니 봤더니 했더니 하는데 있는데
가는 오는 사는 알려주 알려드 해야 있을까 할까 될까 됩니다 했습니다 있습니다 없습니다 말하 다들 없던 레전드 역대급
shorts short youtube youtubeshorts video videos viral trending trend shortsfeed shortsviral reel reels fyp foryou 추천 추천영상
the and of to in is for on with you my it this that are be at by from top feat funny amazing wow how why what when your our
fun cute laugh comedy entertainment 웃긴 개웃긴 웃긴영상 모음 모음집 웃음 재미 재미있는 귀여운 유머 반응 시간 다음 차례 누구 누구세요 우리집 비법 공개
like subscribe channel watch full new best must dont not was were have has just all can get will out but about into than then
""".split())
JOSA = ("에서는", "에게서", "이라는", "으로는", "에서", "에게", "한테", "으로", "처럼", "까지", "부터", "보다", "라는", "이랑", "은", "는", "을", "를", "의", "에")
# Small, inspectable bilingual vocabulary, not machine translation or semantic AI.
# Format words only add a bonus after substantive material evidence is found.
CONCEPT_GROUPS = (
    ("감자", "potato", "potatoes"), ("치즈", "cheese", "cheesy"),
    ("고양이", "cat", "cats", "kitten"), ("강아지", "개", "dog", "dogs", "puppy"),
    ("자동차", "차량", "car", "cars"), ("자전거", "bicycle", "bike"),
    ("장난감", "toy", "toys"), ("공구", "tool", "tools"),
    ("목재", "나무", "wood", "wooden"), ("녹슨", "녹제거", "rust", "rusty"),
    ("달걀", "계란", "egg", "eggs"),
    ("복원", "복구", "수리", "restoration", "restore", "repair"),
    ("전후비교", "beforeafter"), ("랭킹", "ranking", "rankings"),
    ("실험", "experiment", "experiments"), ("만들기", "diy", "tutorial"),
)
CANONICAL = {word: group[0] for group in CONCEPT_GROUPS for word in group}
ALIASES = {group[0]: group for group in CONCEPT_GROUPS}
FORMATS = {"복원", "전후비교", "랭킹", "실험", "만들기", "방법", "비교", "리뷰", "review"}
WORD_RE = re.compile(r"[0-9A-Za-z가-힣]+")
VID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
CH_RE = re.compile(r"^UC[A-Za-z0-9_-]{22}$")


def tokens(text, limit=40):
    out = []
    for word in WORD_RE.findall(unicodedata.normalize("NFC", str(text or "")[:TEXT_LIMIT]).lower()):
        if word[0].isdigit() or word in STOP or re.fullmatch(r"top\d*", word):
            continue
        if "가" <= word[-1] <= "힣":
            for suffix in JOSA:
                if len(word) > len(suffix) + 1 and word.endswith(suffix):
                    word = word[:-len(suffix)]
                    break
            else:
                if len(word) >= 4 and word[-1] in "이가도":
                    word = word[:-1]
        if len(word) < 2 or word in STOP or (word.isascii() and len(word) < 3):
            continue
        if word not in out:
            out.append(word)
            if len(out) >= limit:
                break
    return out


def _value(qs, key, default=""):
    values = qs.get(key)
    return str(values[0])[:1000] if isinstance(values, (list, tuple)) and values else default


def _number(qs, key, default, low, high):
    try:
        return min(high, max(low, int(_value(qs, key))))
    except (ValueError, OverflowError):
        return default


def _tags(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, TypeError):
            value = value.split(",")
    return value[:40] if isinstance(value, list) else []


def _canonical(words):
    return {CANONICAL.get(word, word) for word in words}


def _features(item, transcript=""):
    title_text = (item.get("title_ko") or "") + " " + (item.get("title") or "")
    title = set(tokens(re.sub(r"#\S+", " ", title_text)))
    hashtags = re.findall(r"#([^\s#]+)", title_text)
    tags = set(tokens(" ".join(str(x) for x in _tags(item.get("tags")) + hashtags)))
    return _canonical(title), _canonical(tags), _canonical(tokens(transcript, 60))


def search(c, now, qs, source=None):
    """parse_qs input; optional normalized overseas source supplied by caller.

    seed required; missing/invalid source is returned empty for caller's 400/404.
    period=0 means all dates; exclude_channel=1 defaults to other channels.
    total is qualified matches in the bounded pool, not an exhaustive corpus count.
    """
    seed = _value(qs, "seed") or _value(qs, "id")
    period = _number(qs, "period", 0, 0, 3650)
    limit = _number(qs, "limit", 24, 1, 60)
    exclude_channel = _value(qs, "exclude_channel", "1") != "0"
    topic = _value(qs, "topic")
    topic = topic if re.fullmatch(r"[a-z]{2,12}", topic) else ""
    hidden = [x for x in _value(qs, "xch").split(",") if CH_RE.fullmatch(x)][:100]
    out = {"source": None, "items": [], "total": 0, "method": "title_tags_transcript_v1",
           "score_label": "소재 일치 점수 (확률 아님)", "candidate_limit": CANDIDATE_LIMIT,
           "truncated": False, "searched": 0, "empty_reason": "",
           "scope": "수집된 국내 쇼츠에서 검색", "filters": {"period": period, "topic": topic,
           "exclude_channel": exclude_channel, "limit": limit}}
    social_seed = bool(source and source.get("source") == "social" and source.get("id") == seed
                       and re.fullmatch(r"(?:ig:[A-Za-z0-9_-]{5,30}|tt:[0-9]{10,30})", seed))
    if not VID_RE.fullmatch(seed) and not social_seed:
        out["empty_reason"] = "invalid_seed"
        return out
    tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    cols = {r[1] for r in c.execute("PRAGMA table_info(v)")}
    rel = "" if "rel" in cols else ", NULL AS rel"
    channel = "LEFT JOIN ch ON ch.id=v.ch" if "ch" in tables else ""
    channel_cols = ", ch.title AS ch_title, ch.avatar AS ch_avatar" if channel else ", NULL AS ch_title, NULL AS ch_avatar"
    select = f"SELECT v.*{rel}{channel_cols}{license_info.columns(c)} FROM v {channel}"
    if source is None:
        result = c.execute(select + " WHERE v.id=?", (seed,)).fetchone()
        source = dict(result) if result else None
    if not source or source.get("id") != seed:
        out["empty_reason"] = "source_not_found"
        return out
    source = dict(source)
    out["source"] = source
    source_text, source_fetched = "", None
    if "extra" in tables:
        extra = c.execute("SELECT substr(transcript,1,?), fetched FROM extra WHERE vid=?", (TEXT_LIMIT, seed)).fetchone()
        if extra:
            source_text, source_fetched = extra[0] or "", extra[1]
    title, tags, transcript = _features(source, source_text)
    out["source_transcript"] = {"available": bool(source_text.strip()), "fetched": source_fetched}
    source_formats = (title | tags | transcript) & FORMATS
    out["formats"] = sorted(source_formats)
    # Retain title order, then tags and transcript, rather than alphabetic truncation.
    ordered = tokens((source.get("title_ko") or "") + " " + (source.get("title") or ""))
    ordered += sorted(tags) + tokens(source_text, 60)
    source_terms = []
    for term in ordered:
        term = CANONICAL.get(term, term)
        if term not in FORMATS and term not in source_terms:
            source_terms.append(term)
    source_terms = source_terms[:36]
    title, tags, transcript = title - FORMATS, tags - FORMATS, (transcript - FORMATS) & set(source_terms)
    out["terms"] = source_terms
    if not source_terms:
        out["empty_reason"] = "insufficient_terms"
        return out

    conditions, args = ["v.id<>?"], [seed]
    if period:
        conditions.append("v.pub>=?")
        args.append(int(now) - period * DAY)
    if topic:
        conditions.append("v.topic=?")
        args.append(topic)
    if exclude_channel and source.get("ch"):
        conditions.append("v.ch<>?")
        args.append(source["ch"])
    if hidden:
        conditions.append("v.ch NOT IN (" + ",".join("?" for _ in hidden) + ")")
        args += hidden
    where = " AND ".join(conditions)
    candidates, hits = {}, Counter()
    term_frequency = {}
    for term in source_terms:
        found = set()
        for table, col in (("vword", "word"), ("vtag", "tag")):
            if table not in tables:
                continue
            rows = c.execute(
                f"SELECT DISTINCT v.id FROM {table} t JOIN v ON v.id=t.vid WHERE t.{col} IN ({','.join('?' for _ in ALIASES.get(term, (term,)))}) AND {where} "
                "ORDER BY v.pub DESC LIMIT ?", list(ALIASES.get(term, (term,))) + args + [PER_TERM_LIMIT + 1]).fetchall()
            if len(rows) > PER_TERM_LIMIT:
                out["truncated"] = True
            found.update(r[0] for r in rows[:PER_TERM_LIMIT])
        term_frequency[term] = len(found)
        for vid in found:
            hits[vid] += 3 if term in title else 2 if term in tags else 1

    # A bounded transcript reservoir permits actual transcript-only discovery.
    # Avoid scanning entire text corpus or returning comments as topical evidence.
    transcript_by_id = {}
    if "extra" in tables:
        rows = c.execute(
            "SELECT e.vid, substr(e.transcript,1,?) AS transcript FROM extra e JOIN v ON v.id=e.vid "
            f"WHERE {where} AND e.transcript IS NOT NULL AND e.transcript<>'' "
            "ORDER BY e.fetched DESC, e.vid LIMIT ?", [TEXT_LIMIT] + args + [TRANSCRIPT_SCAN_LIMIT + 1]).fetchall()
        if len(rows) > TRANSCRIPT_SCAN_LIMIT:
            out["truncated"] = True
        for r in rows[:TRANSCRIPT_SCAN_LIMIT]:
            text = r[1] or ""
            shared = _canonical(tokens(text, 60)) & set(source_terms)
            if len(shared) >= 2:
                hits[r[0]] += len(shared)
                transcript_by_id[r[0]] = text
    # Old exports without indexes still work, but intentionally scan a finite sample.
    if not {"vword", "vtag"} & tables:
        rows = c.execute(select + f" WHERE {where} ORDER BY v.pub DESC LIMIT ?", args + [CANDIDATE_LIMIT + 1]).fetchall()
        out["truncated"] |= len(rows) > CANDIDATE_LIMIT
        for r in rows[:CANDIDATE_LIMIT]:
            candidates[r["id"]] = dict(r)
    ids = [vid for vid, _ in sorted(hits.items(), key=lambda item: (-item[1], item[0]))[:CANDIDATE_LIMIT]]
    out["truncated"] |= len(hits) > CANDIDATE_LIMIT
    if ids:
        placeholders = ",".join("?" for _ in ids)
        candidates.update((r["id"], dict(r)) for r in c.execute(select + f" WHERE v.id IN ({placeholders})", ids))
        if "extra" in tables:
            transcript_by_id.update((r[0], r[1] or "") for r in c.execute(
                f"SELECT vid, substr(transcript,1,?) FROM extra WHERE vid IN ({placeholders})", [TEXT_LIMIT] + ids))
    out["searched"] = len(candidates)
    raw_source = set(tokens((source.get("title_ko") or "") + " " + (source.get("title") or "") + " " + " ".join(map(str, _tags(source.get("tags")))) + " " + source_text, 100))
    for item in candidates.values():
        ct, cg, cx = _features(item, transcript_by_id.get(item["id"], ""))
        format_match = source_formats & (ct | cg | cx)
        ct, cg, cx = ct - FORMATS, cg - FORMATS, cx - FORMATS
        title_match = title & ct
        tag_match = tags & cg
        cross_match = (title & cg) | (tags & ct)
        text_match = (title | tags | transcript) & cx | (transcript & (ct | cg))
        # A topic match or a single incidental transcript word alone is not evidence.
        if not (title_match or tag_match or cross_match or len(text_match) >= 2):
            continue
        def weight(words):
            return sum(1 + min(2.0, math.log(1 + PER_TERM_LIMIT / (1 + term_frequency.get(w, 0)))) for w in words)
        score = weight(title_match) * 4 + weight(tag_match) * 3 + weight(cross_match) * 2 + weight(text_match) * .7
        same_topic = bool(source.get("topic") and source["topic"] != "other" and source["topic"] == item.get("topic"))
        if same_topic:
            score += 1
        score += min(2, len(format_match))
        reasons = []
        raw_candidate = set(tokens((item.get("title") or "") + " " + " ".join(map(str, _tags(item.get("tags")))) + " " + transcript_by_id.get(item["id"], ""), 100))
        for label, words in (("제목", title_match), ("해시태그", tag_match), ("제목·태그 교차", cross_match), ("대본", text_match)):
            if words:
                related = any(w not in raw_source or w not in raw_candidate for w in words)
                reasons.append(label + (" 관련어: " if related else " 일치: ") + " · ".join(sorted(words)[:4]))
        if same_topic:
            reasons.append("같은 소재 분류")
        if format_match:
            reasons.append("같은 구성: " + " · ".join(sorted(format_match)))
        item.update(score=round(score, 1), reasons=reasons, matched_terms=sorted(title_match | tag_match | cross_match | text_match)[:12],
                    transcript_used=bool(text_match))
        out["items"].append(item)
    out["items"].sort(key=lambda item: (-item["score"], -(item.get("pub") or 0), item["id"]))
    out["total"] = len(out["items"])
    out["items"] = out["items"][:limit]
    if not out["items"]:
        out["empty_reason"] = "no_matches"
    return out
