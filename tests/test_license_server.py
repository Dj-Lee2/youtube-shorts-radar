"""No unknown/expired observation may leak into the CC filter or badge metadata."""
import json
import sqlite3
import sys
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'collector'))
sys.path.insert(0,str(ROOT/'server'))
import license_info, server, export
from test_core import _fixture_db

def test_cached_response_revalidated_without_mutating_cache():
    checked = 2000000000
    item = dict(license='creativeCommon', license_checked_at=checked, license_source='youtube-api')
    cached = {'items': [item], 'nested': {'top': [item]}, 'total': 1}
    assert license_info.fresh_response(cached, checked)['items'][0]['license'] == 'creativeCommon'
    result = license_info.fresh_response(cached, checked + license_info.MAX_AGE + 1)
    assert result['items'][0]['license'] is None
    assert result['nested']['top'][0]['license_source'] is None
    assert cached['items'][0]['license'] == 'creativeCommon'

@pytest.fixture
def observed():
    c=sqlite3.connect(':memory:');c.row_factory=sqlite3.Row
    c.executescript('CREATE TABLE v(id TEXT PRIMARY KEY); CREATE TABLE licenses(vid TEXT PRIMARY KEY,license TEXT,checked_at INTEGER);')
    now=2000000000
    for vid,license,checked in [('cc','creativeCommon',now),('std','youtube',now-1),('old','creativeCommon',now-license_info.MAX_AGE-1),('edge','creativeCommon',now-license_info.MAX_AGE),('null',None,now),('bad','cc-by',now),('future','creativeCommon',now+1),('missing',None,None)]:
        c.execute('INSERT INTO v VALUES(?)',(vid,))
        if checked is not None:c.execute('INSERT INTO licenses VALUES(?,?,?)',(vid,license,checked))
    yield c,now
    c.close()

def selected(c,now,choice):
    where,args=license_info.condition(c,choice,now)
    return {r[0] for r in c.execute('SELECT v.id FROM v WHERE '+where,args)}

def test_exact_license_and_stale_unknown(observed):
    c,now=observed
    assert selected(c,now,'creativeCommon')=={'cc','edge'}
    assert selected(c,now,'youtube')=={'std'}
    assert selected(c,now,'unknown')=={'old','null','bad','future','missing'}
    items={r['id']:dict(r) for r in c.execute('SELECT v.id'+license_info.columns(c,now)+' FROM v')}
    assert items['cc']['license']=='creativeCommon' and items['cc']['license_source']=='youtube-api'
    for vid in ('old','null','bad','future','missing'):
        assert items[vid]['license'] is None and items[vid]['license_source'] is None
    assert items['old']['license_checked_at']==now-license_info.MAX_AGE-1

def test_old_database_fail_closed(observed):
    c,now=observed;c.execute('DROP TABLE licenses')
    assert not selected(c,now,'creativeCommon') and not selected(c,now,'youtube')
    assert len(selected(c,now,'unknown'))==8
    assert all(r['license'] is None for r in c.execute('SELECT v.id'+license_info.columns(c,now)+' FROM v'))
    assert license_info.condition(None,'creativeCommon',now)==('0=1',[])

def test_invalid_license_is_not_sql(observed):
    c,now=observed
    assert len(selected(c,now,"creativeCommon';DROP TABLE v--"))==8
    assert c.execute('SELECT count(*) FROM v').fetchone()[0]==8

def test_http_license_filter_count_detail_and_legacy(tmp_path,monkeypatch):
    source=_fixture_db(tmp_path/'radar.db');out=tmp_path/'serve.db';export.build(source,out)
    c=sqlite3.connect(out);ids=[r[0] for r in c.execute('SELECT id FROM v ORDER BY id')];now=int(time.time())
    c.execute('CREATE TABLE IF NOT EXISTS licenses(vid TEXT PRIMARY KEY,license TEXT,checked_at INTEGER)')
    c.executemany('INSERT INTO licenses VALUES(?,?,?)',[(ids[0],'creativeCommon',now),(ids[1],'youtube',now),(ids[2],'creativeCommon',now-31*86400)])
    c.commit();c.close();source.close()
    monkeypatch.setattr(server,'PRIVATE',True);monkeypatch.setattr(server,'DB',out);server._HAS_REL.clear()
    srv=ThreadingHTTPServer(('127.0.0.1',0),server.H);threading.Thread(target=srv.serve_forever,daemon=True).start()
    def get(p):return json.load(urllib.request.urlopen(f'http://127.0.0.1:{srv.server_address[1]}/api/'+p))
    try:
        cc=get('videos?tab=all&period=0&license=creativeCommon');assert cc['total']==1 and cc['items'][0]['id']==ids[0]
        assert cc['items'][0]['license_source']=='youtube-api'
        assert get('videos?tab=all&period=0&license=youtube')['total']==1
        unknown=get('videos?tab=all&period=0&license=unknown');assert unknown['total']==len(ids)-2
        assert all(v['license'] is None for v in unknown['items'])
        assert get('video/'+ids[0])['license']=='creativeCommon'
        assert get('video/'+ids[2])['license'] is None
        # A nonmatching normal filter still intersects CC rather than bypassing it.
        assert get('videos?tab=all&period=0&license=creativeCommon&q=zzzzunknown')['total']==0
        c=sqlite3.connect(out);c.execute('DROP TABLE licenses');c.commit();c.close()
        assert get('videos?tab=all&period=0&license=creativeCommon')['total']==0
        assert get('videos?tab=all&period=0&license=unknown')['total']==len(ids)
    finally:srv.shutdown();srv.server_close()
