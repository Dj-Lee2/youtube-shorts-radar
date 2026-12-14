"""Read-only, provenance- and age-gated official YouTube catalog."""
import json
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit

VERSION = '2026-11-15'
AGE = 29 * 86400
SOURCE = 'youtube_data_api_v3'
NOTICE = '공식 API에서 확인한 3분 이하 영상 후보입니다. Shorts 여부·제작자 국적·전체 인기 순위를 뜻하지 않습니다.'
DISABLED = ['unofficial_collection', 'transcripts', 'comments', 'custom_scores', 'similarity', 'embedded_playback']


def scalar(qs, key, default=''):
    value = qs.get(key, default)
    return str(value[0] if isinstance(value, list) and value else value)


def integer(value, default, low, high):
    try:
        return min(high, max(low, int(value)))
    except (TypeError, ValueError):
        return default


def thumbnail(value):
    try:
        u = urlsplit(value or '')
        host = (u.hostname or '').lower()
        return value if u.scheme == 'https' and not u.username and not u.password and u.port in (None, 443) and any(host == x or host.endswith('.' + x) for x in ('ytimg.com', 'ggpht.com', 'googleusercontent.com')) else ''
    except ValueError:
        return ''


def record(row):
    d = dict(row)
    for key in ('tags', 'markets'):
        if key in d:
            try:
                v = json.loads(d[key] or '[]')
                d[key] = v if isinstance(v, list) else []
            except ValueError:
                d[key] = []
    for key in ('thumb_url', 'channel_thumb_url'):
        if key in d:
            d[key] = thumbnail(d[key])
    return d


class PolicyStore:
    def __init__(self, path):
        self.path = Path(path)

    def query(self, route, qs, notes=False, now=None):
        now = int(time.time() if now is None else now)
        if route not in ('meta', 'status', 'catalog', 'videos', 'summary', 'catalog/channels', 'catalog/tags') and not route.startswith(('item/', 'channel/')):
            return {'error': '정책 정비로 제공하지 않는 기능입니다.', 'code': 'disabled_by_policy'}, 410
        if not self.path.is_file():
            return {'error': '공식 API 자료를 준비하고 있습니다.', 'code': 'not_ready'}, 503
        try:
            with sqlite3.connect(self.path.resolve().as_uri() + '?mode=ro', uri=True, timeout=5) as c:
                c.row_factory = sqlite3.Row
                return self._query(c, route, qs, notes, now)
        except (sqlite3.Error, ValueError, TypeError):
            return {'error': '공식 자료를 일시적으로 읽을 수 없습니다.', 'code': 'unavailable'}, 503

    def _query(self, c, route, qs, notes, now):
        marker = {r[0]: json.loads(r[1]) for r in c.execute("SELECT key,value FROM meta WHERE key IN ('source','policy_version')")}
        if marker.get('source') != SOURCE or marker.get('policy_version') != VERSION:
            return {'error': '검증되지 않은 자료 저장소입니다.', 'code': 'unverified_source'}, 503
        cutoff = now - AGE
        # Stale channels never lend metadata to fresh videos. Orphans remain valid videos.
        join = ' FROM videos v LEFT JOIN channels ch ON ch.id=v.channel_id AND ch.source=? AND ch.fetched_at>? AND ch.fetched_at<=?'
        valid = 'v.source=? AND v.fetched_at>? AND v.fetched_at<=? AND v.duration BETWEEN 1 AND 180 AND NOT EXISTS (SELECT 1 FROM tombstones t WHERE t.id=v.id)'
        args = [SOURCE, cutoff, now, SOURCE, cutoff, now]
        ratio = "CASE WHEN ch.subscriber_count>0 AND COALESCE(ch.hidden_subscriber_count,0)=0 THEN v.views*1.0/ch.subscriber_count END"
        baseline = f"(SELECT sn.views FROM snapshots sn WHERE sn.video_id=v.id AND sn.ts<=v.fetched_at-86400 AND sn.ts>=v.fetched_at-93600 AND sn.ts>{cutoff} AND sn.views IS NOT NULL ORDER BY sn.ts DESC LIMIT 1)"
        baseline_ts = baseline.replace("SELECT sn.views", "SELECT sn.ts")
        change = f"(v.views-{baseline})"
        select = f'SELECT v.*,ch.title AS channel_title,ch.subscriber_count,ch.thumb_url AS channel_thumb_url,ch.fetched_at AS channel_fetched_at,{ratio} AS ratio,{change} AS change24,{baseline_ts} AS baseline_ts,(v.fetched_at-{baseline_ts}) AS change_window_seconds'
        if route == 'summary':
            qs = {'market': qs.get('market', ['all'])}
            popular, _ = self._query(c, 'catalog', {**qs,'sort':['views'],'tab':['all'],'page':['1']}, notes, now)
            recent, _ = self._query(c, 'catalog', {**qs,'sort':['recent'],'tab':['all'],'page':['1']}, notes, now)
            meta, _ = self._query(c, 'meta', {}, notes, now)
            channel_list, _ = self._query(c, 'catalog/channels', qs, notes, now)
            return dict(videos=popular['total'],channels=channel_list['total'],updated_at=meta['built_at'],recent=recent['items'][:6],popular=popular['items'][:6],notice=NOTICE), 200
        if route in ('meta', 'status'):
            n = c.execute('SELECT COUNT(*)' + join + ' WHERE ' + valid, args).fetchone()[0]
            ch = c.execute('SELECT COUNT(*) FROM channels WHERE source=? AND fetched_at>? AND fetched_at<=?', (SOURCE, cutoff, now)).fetchone()[0]
            last = c.execute('SELECT MAX(v.fetched_at)' + join + ' WHERE ' + valid, args).fetchone()[0]
            return dict(policy_mode=True, version=VERSION, now=now, built_at=last, last_success=last, videos=n, channels=ch, notes=notes, source='YouTube Data API', candidate_notice=NOTICE, markets=['KR','US','JP','BR','IN'], retention_days=29, disabled_features=DISABLED), 200
        if route.startswith('item/'):
            vid = route[5:]
            r = c.execute(select + join + ' WHERE ' + valid + ' AND v.id=?', args + [vid]).fetchone()
            if not r:
                return {'error': '현재 제공할 수 없는 영상입니다.', 'code': 'not_found'}, 404
            item = record(r)
            item['snapshots'] = [list(r) for r in c.execute('SELECT ts,views FROM snapshots WHERE video_id=? AND ts>? AND ts<=? ORDER BY ts', (vid, cutoff, now))]
            ch = c.execute('SELECT * FROM channels WHERE id=? AND source=? AND fetched_at>? AND fetched_at<=?', (item['channel_id'], SOURCE, cutoff, now)).fetchone()
            item['channel'] = record(ch) if ch else None
            return item, 200
        if route.startswith('channel/'):
            cid = route[8:]
            ch = c.execute('SELECT * FROM channels WHERE id=? AND source=? AND fetched_at>? AND fetched_at<=?', (cid, SOURCE, cutoff, now)).fetchone()
            if not ch:
                return {'error': '현재 제공할 수 없는 채널입니다.', 'code': 'not_found'}, 404
            item = record(ch)
            item['videos'] = [record(r) for r in c.execute(select + join + ' WHERE ' + valid + ' AND v.channel_id=? ORDER BY v.published_at DESC LIMIT 100', args + [cid])]
            return item, 200
        if route == 'videos':
            ids = list(dict.fromkeys(scalar(qs, 'ids').split(',')))[:200]
            if not ids or ids == ['']:
                return {'items': []}, 200
            rows = c.execute(select + join + ' WHERE ' + valid + ' AND v.id IN (' + ','.join('?' for _ in ids) + ')', args + ids)
            return {'items': [record(r) for r in rows]}, 200
        where = [valid]
        market = scalar(qs, 'market')
        if market and market != 'all':
            where.append('EXISTS (SELECT 1 FROM json_each(v.markets) WHERE value=?)')
            args.append(market)
        if route == 'catalog/channels':
            where.append('ch.id IS NOT NULL')
            q = scalar(qs, 'q').strip()[:120]
            if q:
                where.append('instr(lower(ch.title),lower(?))>0')
                args.append(q)
            clause = ' AND '.join(where)
            rows = c.execute('SELECT ch.*,COUNT(DISTINCT v.id) AS video_count' + join + ' WHERE ' + clause + ' GROUP BY ch.id ORDER BY ch.subscriber_count DESC,ch.id LIMIT 500', args)
            items = [record(r) for r in rows]
            return dict(items=items,total=c.execute('SELECT COUNT(DISTINCT ch.id)' + join + ' WHERE ' + clause, args).fetchone()[0],returned_count=len(items),limit=500,notice='수집 표본에 포함된 채널의 공개 구독자 수 순입니다. 전체 YouTube 순위가 아닙니다.'), 200
        if route == 'catalog/tags':
            # Count exact API tags, once per eligible video; no inferred topic or keyword score.
            rows = c.execute('SELECT jt.value AS tag,COUNT(DISTINCT v.id) AS count' + join + ',json_each(v.tags) jt WHERE ' + ' AND '.join(where) + " AND jt.type='text' AND length(jt.value)>0 GROUP BY jt.value ORDER BY count DESC,jt.value LIMIT 200", args)
            items = [dict(r) for r in rows]
            return dict(items=items,total=c.execute('SELECT COUNT(DISTINCT jt.value)' + join + ',json_each(v.tags) jt WHERE ' + ' AND '.join(where) + " AND jt.type='text' AND length(jt.value)>0", args).fetchone()[0],returned_count=len(items),limit=200,notice='수집 영상에 원문 그대로 등록된 태그의 영상 수입니다. 플랫폼 전체 인기·급상승 지표가 아닙니다.'), 200
        tag = scalar(qs, 'tag')[:200]
        if tag:
            where.append('EXISTS (SELECT 1 FROM json_each(v.tags) WHERE value=?)')
            args.append(tag)
        period = integer(scalar(qs, 'period'), 0, 0, 3650)
        if period:
            where.append('v.published_at>=?')
            args.append(now-period*86400)
        duration = scalar(qs, 'duration')
        if duration == 'short': where.append('v.duration<=30')
        elif duration == 'medium': where.append('v.duration>30 AND v.duration<=60')
        elif duration == 'long': where.append('v.duration>60')
        if scalar(qs, 'max_subs'):
            where.append('ch.subscriber_count<=? AND COALESCE(ch.hidden_subscriber_count,0)=0')
            args.append(integer(scalar(qs, 'max_subs'), 10000, 0, 10**12))
        tab = scalar(qs, 'tab', 'all')
        if tab == 'hot': where.append(f'({ratio})>=3')
        elif tab == 'small': where.append(f'ch.subscriber_count<10000 AND ({ratio})>=3')
        elif tab == 'rising': where.append(f'{change}>0')
        elif tab == 'fresh':
            where.append('v.published_at>=?')
            args.append(now-3*86400)
        q = scalar(qs, 'q').strip()[:120]
        if q:
            where.append('(instr(lower(v.title),lower(?))>0 OR instr(lower(COALESCE(ch.title,\'\')),lower(?))>0 OR instr(lower(v.tags),lower(?))>0)')
            args += [q] * 3
        minimum = integer(scalar(qs, 'min_views'), 0, 0, 10**15)
        if minimum:
            where.append('v.views>=?')
            args.append(minimum)
        clause = ' AND '.join(where)
        total = c.execute('SELECT COUNT(*)' + join + ' WHERE ' + clause, args).fetchone()[0]
        pages = max(1, (total + 35)//36)
        page = min(pages, integer(scalar(qs, 'page'), 1, 1, 10000))
        order = {'recent':'v.published_at DESC','ratio':ratio+' DESC','change24':change+' DESC'}.get(scalar(qs, 'sort'), 'v.views DESC')
        rows = c.execute(select + join + ' WHERE ' + clause + ' ORDER BY ' + order + ',v.id LIMIT 36 OFFSET ?', args + [(page-1)*36])
        return dict(items=[record(r) for r in rows], total=total, page=page, pages=pages, page_size=36, source='YouTube Data API', notice=NOTICE), 200
