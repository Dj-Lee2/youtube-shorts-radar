"""Read-only, published-cohort keyword co-occurrence map; no semantic/causal inference.

All counting stays in SQLite temporary tables. Python retains at most 36 nodes and
70 edges, not the potentially million-row source corpus. Shares are percentages.
"""
from __future__ import annotations

import re
import unicodedata

DAY = 86400
MAX_NODES = 36
MAX_EDGES = 70
TOPIC_RE = re.compile(r"^[a-z]{2,12}$")
CHANNEL_RE = re.compile(r"^UC[\w-]{22}$")
JUNK = frozenset(("shorts", "short", "쇼츠", "쇼트", "youtube", "유튜브", "fyp", "viral", "추천", "추천영상", "trending", "reels", "tiktok", "위한", "있었다", "바꾸", "돋는"))


def _str(qs, key, default=""):
    return str((qs.get(key) or [default])[0] or default).strip()


def params(qs):
    kind = "tag" if _str(qs, "kind") == "tag" else "word"
    try:
        period = int(_str(qs, "period", "7"))
    except ValueError:
        period = 7
    if period not in (1, 2, 7):
        period = 7
    topic = _str(qs, "topic")
    if not TOPIC_RE.fullmatch(topic):
        topic = ""
    return kind, period, topic


def _term(qs, key):
    # Preserve exact source association: normalized Unicode, never wildcard search.
    term = unicodedata.normalize("NFC", _str(qs, key))
    return term if len(term) <= 100 and not any(ord(x) < 32 for x in term) else ""


def _where(qs, start, now, topic):
    where, args = ["v.pub >= ?", "v.pub <= ?"], [start, now]
    hidden = [x for x in _str(qs, "xch").split(",") if CHANNEL_RE.fullmatch(x)][:100]
    if hidden:
        where.append("v.ch NOT IN (" + ",".join("?" for _ in hidden) + ")")
        args.extend(hidden)
    if topic:
        where.append("v.topic = ?")
        args.append(topic)
    return " AND ".join(where), args


def graph(c, now, qs):
    kind, period, topic = params(qs)
    focus = _term(qs, "focus")
    current_start, previous_start = now-period*DAY, now-2*period*DAY
    result = dict(kind=kind, period=period, topic=topic, now=now, focus=focus,
                  current_start=current_start, previous_start=previous_start,
                  current_videos=0, previous_videos=0, nodes=[], edges=[], groups=[],
                  method="cooccurrence", group_method="connected_components",
                  max_nodes=MAX_NODES, max_edges=MAX_EDGES)
    table, column = ("vtag", "tag") if kind == "tag" else ("vword", "word")
    exists = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
    where, args = _where(qs, previous_start, now, topic)
    names = ("mm_cohort", "mm_pairs", "mm_stats", "mm_selected", "mm_edges")
    try:
        for name in names:
            c.execute(f"DROP TABLE IF EXISTS temp.{name}")
        c.execute(f"""CREATE TEMP TABLE mm_cohort AS
            SELECT v.id, v.ch, v.pub >= ? AS current FROM v WHERE {where}""", [current_start]+args)
        counts = c.execute("SELECT COALESCE(SUM(current),0), COALESCE(SUM(NOT current),0) FROM mm_cohort").fetchone()
        current_total, previous_total = counts
        result.update(current_videos=current_total, previous_videos=previous_total)
        if not exists:
            result["unavailable"] = True
            return result
        if not current_total:
            return result
        c.execute("""CREATE TEMP TABLE mm_pairs(
            term TEXT, vid TEXT, ch TEXT, current INTEGER, PRIMARY KEY(term,vid)) WITHOUT ROWID""")
        junk = ",".join("?" for _ in JUNK)
        c.execute(f"""INSERT OR IGNORE INTO mm_pairs
            SELECT t.{column}, v.id, v.ch, v.current
            FROM mm_cohort v CROSS JOIN {table} t ON t.vid=v.id
            WHERE length(t.{column}) BETWEEN 2 AND 100 AND lower(t.{column}) NOT IN ({junk})""", sorted(JUNK))
        c.execute("CREATE INDEX mm_pairs_vid ON mm_pairs(vid,term)")
        # Keep all eligible statistics in SQLite; bounded selections only enter Python.
        c.execute("""CREATE TEMP TABLE mm_stats AS
            SELECT term, SUM(current) AS n, SUM(NOT current) AS previous_n,
                   COUNT(DISTINCT CASE WHEN current THEN ch END) AS chs,
                   SUM(current)*100.0/? AS share,
                   CASE WHEN ? > 0 THEN SUM(NOT current)*100.0/? ELSE NULL END AS previous_share
            FROM mm_pairs GROUP BY term HAVING n >= 2 AND chs >= 2""", (current_total, previous_total, previous_total))
        c.execute("CREATE UNIQUE INDEX mm_stats_term ON mm_stats(term)")
        result["eligible_terms"] = c.execute("SELECT COUNT(*) FROM mm_stats").fetchone()[0]
        selected = {}
        if focus:
            seed = c.execute("SELECT * FROM mm_stats WHERE term=?", (focus,)).fetchone()
            if seed:
                selected[focus] = dict(seed)
                # Focus may reveal neighbors outside the default top-36 selection.
                neighbors = c.execute("""SELECT s.*, COUNT(*) AS shared FROM mm_pairs a
                    JOIN mm_pairs b ON b.vid=a.vid AND b.current=1 AND b.term<>a.term
                    JOIN mm_stats s ON s.term=b.term
                    WHERE a.term=? AND a.current=1 GROUP BY b.term
                    HAVING COUNT(*)>=2 AND COUNT(DISTINCT a.ch)>=2
                    ORDER BY shared DESC, s.n DESC, s.term LIMIT ?""", (focus, MAX_NODES-1))
                for r in neighbors:
                    item = dict(r)
                    item.pop("shared")
                    selected[item["term"]] = item
        else:
            pools = ["ORDER BY n DESC, term LIMIT 18",
                     "WHERE share > COALESCE(previous_share,0) ORDER BY share-COALESCE(previous_share,0) DESC, n DESC, term LIMIT 36",
                     "ORDER BY n DESC, term LIMIT 36"]
            for pool in pools:
                for r in c.execute("SELECT * FROM mm_stats " + pool):
                    if len(selected) >= MAX_NODES:
                        break
                    selected.setdefault(r["term"], dict(r))
        if not selected:
            return result
        c.execute("CREATE TEMP TABLE mm_selected(term TEXT PRIMARY KEY) WITHOUT ROWID")
        c.executemany("INSERT INTO mm_selected VALUES(?)", [(t,) for t in selected])
        # At most 36 selected terms, so edge result cardinality is bounded by 630.
        c.execute("""CREATE TEMP TABLE mm_edges AS
            SELECT a.term AS source,b.term AS target, COUNT(*) AS n, COUNT(DISTINCT a.ch) AS chs
            FROM mm_selected s CROSS JOIN mm_pairs a ON a.term=s.term
            JOIN mm_pairs b ON b.vid=a.vid AND b.term>a.term AND b.current=1
            JOIN mm_selected t ON t.term=b.term WHERE a.current=1
            GROUP BY a.term,b.term HAVING COUNT(*)>=2 AND COUNT(DISTINCT a.ch)>=2""")
        edges = []
        for r in c.execute("SELECT * FROM mm_edges ORDER BY n DESC, source, target"):
            edge = dict(r)
            edge["strength"] = round(edge["n"]/(selected[edge["source"]]["n"] + selected[edge["target"]]["n"] - edge["n"]), 4)
            edges.append(edge)
        result["eligible_edges"] = len(edges)
        # A focus must remain connected to all shown neighbors even when dense
        # neighbor-neighbor edges would otherwise crowd seed edges out of top-70.
        if focus:
            edges.sort(key=lambda e: (focus not in (e["source"], e["target"]), -e["n"], e["source"], e["target"]))
        result["edges"] = edges[:MAX_EDGES]
        links = {t: set() for t in selected}
        for e in result["edges"]:
            links[e["source"]].add(e["target"])
            links[e["target"]].add(e["source"])
        unseen = set(selected)
        for seed in sorted(selected, key=lambda t: (-selected[t]["n"], t)):
            if seed not in unseen:
                continue
            group_id = "g" + str(len(result["groups"])+1)
            result["groups"].append({"id": group_id, "label": seed})
            stack = [seed]
            while stack:
                term = stack.pop()
                if term not in unseen:
                    continue
                unseen.remove(term)
                selected[term]["group"] = group_id
                stack.extend(links[term] & unseen)
        for item in selected.values():
            previous = item["previous_share"]
            # No earlier videos => no baseline. Do not manufacture a percentage.
            delta = item["share"]-previous if previous is not None else None
            item["delta_pp"] = round(delta, 3) if delta is not None else None
            item["trend"] = ("new" if item["previous_n"] == 0 else
                             "up" if delta is not None and delta >= .1 else
                             "down" if delta is not None and delta <= -.1 else "stable")
            item["share"] = round(item["share"], 3)
            item["previous_share"] = round(previous, 3) if previous is not None else None
        result["nodes"] = sorted(selected.values(), key=lambda x: (-x["n"], x["term"]))
        return result
    finally:
        for name in reversed(names):
            c.execute(f"DROP TABLE IF EXISTS temp.{name}")


def evidence(c, now, qs, columns="v.*"):
    # Evidence clicked from a graph must use its exact rolling-window anchor.
    # Only recent, non-future anchors are accepted; stale links use current time.
    try:
        at = int(_str(qs, "at"))
    except ValueError:
        at = now
    if now-3600 <= at <= now:
        now = at
    kind, period, topic = params(qs)
    term, other = _term(qs, "term"), _term(qs, "other")
    result = dict(kind=kind, period=period, topic=topic, now=now, term=term, other=other, items=[], total=0)
    if not term or (_str(qs, "other") and not other):
        return result
    table, column = ("vtag", "tag") if kind == "tag" else ("vword", "word")
    if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
        result["unavailable"] = True
        return result
    where, args = _where(qs, now-period*DAY, now, topic)
    # EXISTS avoids multiplication from old databases with duplicate associations.
    for value in dict.fromkeys([term, other]):
        if value:
            where += f" AND EXISTS(SELECT 1 FROM {table} t WHERE t.vid=v.id AND t.{column}=?)"
            args.append(value)
    result["total"] = c.execute("SELECT COUNT(*) FROM v WHERE " + where, args).fetchone()[0]
    result["items"] = [dict(r) for r in c.execute(f"""SELECT {columns},ch.title AS ch_title,ch.avatar AS ch_avatar
        FROM v LEFT JOIN ch ON ch.id=v.ch WHERE {where}
        ORDER BY v.views DESC NULLS LAST,v.pub DESC,v.id LIMIT 24""", args)]
    return result
