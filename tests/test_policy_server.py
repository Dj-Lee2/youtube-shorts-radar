import json
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from http.server import ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'server'), str(ROOT/'collector')]
import official
import policy
import notes
import server


def fixture(path):
    now = int(time.time())
    c = official.connect(path)
    official.purge(c, now)
    c.execute('INSERT INTO channels VALUES(?,?,?,?,?,?,?,?)', ('UC'+'a'*22,'Channel','desc','https://yt3.ggpht.com/a',100,0,now,official.SOURCE))
    for vid, age, source in [('aaaaaaaaaaa',0,official.SOURCE),('bbbbbbbbbbb',policy.AGE,official.SOURCE),('ccccccccccc',0,'scraped')]:
        c.execute('INSERT INTO videos VALUES('+','.join('?'*16)+')',(vid,'UC'+'a'*22,'Original % title','desc','["tag"]','22','https://i.ytimg.com/vi/'+vid+'/hqdefault.jpg',now-100,30,100,2,3,now-age,'["KR"]',source,None))
        c.execute('INSERT INTO snapshots VALUES(?,?,?)',(vid,now-age,100))
    c.commit();c.close()
    return policy.PolicyStore(path), now


def test_fresh_provenance_boundary_and_search(tmp_path):
    p, now = fixture(tmp_path/'o.db')
    data, status = p.query('catalog',{},now=now)
    assert status == 200 and data['total'] == 1
    assert data['items'][0]['id'] == 'aaaaaaaaaaa'
    assert p.query('catalog',{'q':['%']},now=now)[0]['total'] == 1
    assert p.query('catalog',{'q':["' OR 1=1--"]},now=now)[0]['total'] == 0
    assert p.query('catalog',{'market':['US']},now=now)[0]['total'] == 0
    assert p.query('item/bbbbbbbbbbb',{},now=now)[1] == 404
    assert p.query('item/ccccccccccc',{},now=now)[1] == 404
    assert p.query('item/aaaaaaaaaaa',{},now=now+policy.AGE)[1] == 404
    c=sqlite3.connect(p.path);c.execute('UPDATE channels SET fetched_at=?',(now-policy.AGE,));c.commit();c.close()
    assert p.query('catalog',{},now=now)[0]['items'][0]['channel_title'] is None
    assert p.query('channel/UC'+'a'*22,{},now=now)[1] == 404


def test_tombstone_and_snapshot_expiry(tmp_path):
    p,now=fixture(tmp_path/'o.db')
    c=sqlite3.connect(p.path)
    c.execute('INSERT INTO snapshots VALUES(?,?,?)',('aaaaaaaaaaa',now-policy.AGE,30))
    c.commit()
    assert p.query('item/aaaaaaaaaaa',{},now=now)[0]['snapshots']==[[now,100]]
    c.execute('INSERT INTO tombstones VALUES(?,?,?)',('aaaaaaaaaaa',now,'unavailable'));c.commit();c.close()
    assert p.query('catalog',{},now=now)[0]['total']==0


def test_thumbnail_no_script_or_other_host():
    for v in ['javascript:alert(1)','https://ytimg.com.evil.test/a','https://user@i.ytimg.com/a','http://i.ytimg.com/a']:
        assert policy.thumbnail(v)==''
    assert policy.thumbnail('https://i.ytimg.com/a')


def test_notes_migration_preserves_authored_fields(tmp_path):
    path=tmp_path/'n.db';c=sqlite3.connect(path);c.execute(notes.SCHEMA)
    c.execute('INSERT INTO saved VALUES(?,?,?,?,?,?,?,?)',('aaaaaaaaaaa',1700000000000,'내가 쓴 메모','copied transcript','copied title','channel','copied channel',1700000000001));c.commit();c.close()
    n=notes.Notes(path,'x'*20);row=n.list()[0]
    assert (row['vid'],row['t'],row['note'],row['upd'])==('aaaaaaaaaaa',1700000000000,'내가 쓴 메모',1700000000001)
    assert all(row[k]=='' for k in ['line','title','ch','ch_title'])
    assert b'copied transcript' not in path.read_bytes()


def test_http_boundary(tmp_path,monkeypatch,capsys):
    p,now=fixture(tmp_path/'o.db');monkeypatch.setattr(server,'POLICY',p)
    monkeypatch.setattr(server,'NOTES',notes.Notes(tmp_path/'n.db','x'*20))
    srv=ThreadingHTTPServer(('127.0.0.1',0),server.H);threading.Thread(target=srv.serve_forever,daemon=True).start()
    def call(path,consent=True,method='GET',body=None,auth=False,private_gate=False):
        h={'X-Radar-Consent':policy.VERSION} if consent else {}
        if auth:h['Authorization']='Bearer '+'x'*20
        if private_gate:
            h['Authorization']='Basic ZHVtbXk6ZHVtbXk='
            h['X-Radar-Notes-Token']='x'*20
        r=urllib.request.Request('http://127.0.0.1:'+str(srv.server_address[1])+path,headers=h,method=method,data=json.dumps(body).encode() if body is not None else None)
        try:
            with urllib.request.urlopen(r) as x:return x.status,json.loads(x.read())
        except urllib.error.HTTPError as x:return x.code,json.loads(x.read())
    try:
        assert call('/api/policy',False)[0]==200
        for path in ['/api/catalog','/api/saved','/api/social?platform=instagram']:
            assert call(path,False)[0]==403
        assert call('/api/saved',False,'POST',{'vid':'aaaaaaaaaaa'},True)[0]==403
        assert call('/api/saved')[0]==401
        assert call('/api/saved',private_gate=True)[0]==200
        assert call('/api/saved',True,'POST',{'vid':'aaaaaaaaaaa','note':'x'*2001},True)[0]==400
        assert call('/api/saved/import',True,'POST',{'items':[{'id':'aaaaaaaaaaa','note':'x'*2001}]},True)[0]==400
        assert call('/api/saved',True,auth=True)[1]['n']==0
        for route in ['similar','overseas','briefing','scripts','keywords','channels','video/aaaaaaaaaaa']:
            assert call('/api/'+route)[0]==410
        assert call('/api/catalog')[1]['total']==1
        assert call('/api/saved',True,'POST',{'vid':'aaaaaaaaaaa','note':'test'},True)[0]==200
        assert call('/api/saved/all',True,'DELETE',{},True)[0]==400
        assert call('/api/saved/all',True,'DELETE',{'confirm':'delete_all_shared_notes'},True)[1]['deleted']==1
        def boom(*args,**kwargs):raise RuntimeError('private diagnostic')
        monkeypatch.setattr(p,'query',boom)
        status,result=call('/api/catalog')
        assert status==500 and 'private diagnostic' not in json.dumps(result)
        assert 'private diagnostic' in capsys.readouterr().err
    finally:srv.shutdown();srv.server_close()


def test_global_source_marker_fail_closed(tmp_path):
    p,now=fixture(tmp_path/'o.db')
    c=sqlite3.connect(p.path);c.execute("DELETE FROM meta WHERE key='source'");c.commit();c.close()
    assert p.query('catalog',{},now=now)[1]==503


def test_retired_cache_deadline_preserves_notes(tmp_path):
    import importlib.util
    spec=importlib.util.spec_from_file_location('retired',ROOT/'deploy/retired_cache.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    (tmp_path/'serve.db').write_bytes(b'old cache')
    (tmp_path/'notes.db').write_bytes(b'authored')
    assert m.run(tmp_path,'quarantine',100)['quarantined']==1
    assert m.run(tmp_path,'cleanup',100+86399)['removed']==0
    assert m.run(tmp_path,'cleanup',100+86400)['removed']==1
    assert (tmp_path/'notes.db').read_bytes()==b'authored'


def test_restored_catalog_tabs_and_filters(tmp_path):
    p,now=fixture(tmp_path/'o.db')
    c=sqlite3.connect(p.path);c.execute("UPDATE videos SET views=600 WHERE id='aaaaaaaaaaa'");c.commit()
    hot=p.query('catalog',{'tab':['hot']},now=now)[0]
    assert hot['total']==1 and hot['items'][0]['ratio']==6
    assert p.query('catalog',{'tab':['small']},now=now)[0]['total']==1
    assert p.query('catalog',{'tab':['fresh']},now=now)[0]['total']==1
    assert p.query('catalog',{'min_views':['0'],'duration':['short'],'period':['3'],'tag':['tag'],'max_subs':['100']},now=now)[0]['total']==1
    for qs in [{'min_views':['601']},{'duration':['medium']},{'max_subs':['99']},{'tag':['ta']}]:
        assert p.query('catalog',qs,now=now)[0]['total']==0
    c.execute('UPDATE channels SET subscriber_count=NULL');c.commit()
    assert p.query('catalog',{'tab':['hot']},now=now)[0]['total']==0
    assert p.query('catalog',{},now=now)[0]['items'][0]['ratio'] is None
    c.execute('UPDATE channels SET subscriber_count=0');c.commit();c.close()
    assert p.query('catalog',{},now=now)[0]['items'][0]['ratio'] is None


def test_change_requires_actual_comparable_snapshot(tmp_path):
    p,now=fixture(tmp_path/'o.db');c=sqlite3.connect(p.path)
    assert p.query('catalog',{'tab':['rising']},now=now)[0]['total']==0
    c.execute('INSERT INTO snapshots VALUES(?,?,?)',('aaaaaaaaaaa',now-23*3600,20));c.commit()
    assert p.query('catalog',{'tab':['rising']},now=now)[0]['total']==0
    c.execute('INSERT INTO snapshots VALUES(?,?,?)',('aaaaaaaaaaa',now-25*3600,40));c.commit()
    result=p.query('catalog',{'tab':['rising']},now=now)[0]
    assert result['items'][0]['change24']==60
    assert result['items'][0]['baseline_ts']==now-25*3600
    assert result['items'][0]['change_window_seconds']==25*3600
    c.execute('DELETE FROM snapshots WHERE ts=?',(now-25*3600,))
    c.execute('INSERT INTO snapshots VALUES(?,?,?)',('aaaaaaaaaaa',now-27*3600,10));c.commit();c.close()
    assert p.query('catalog',{'tab':['rising']},now=now)[0]['total']==0


def test_summary_channels_exact_tags_fresh_only(tmp_path):
    p,now=fixture(tmp_path/'o.db');c=sqlite3.connect(p.path)
    c.execute("UPDATE videos SET tags='[\"tag\",\"tag\",\"태그\"]' WHERE id='aaaaaaaaaaa'");c.commit();c.close()
    summary=p.query('summary',{},now=now)[0]
    assert summary['videos']==1 and len(summary['popular'])==1 and len(summary['recent'])==1
    channels=p.query('catalog/channels',{},now=now)[0]
    assert channels['total']==1 and channels['items'][0]['video_count']==1
    tags=p.query('catalog/tags',{},now=now)[0]
    assert {x['tag']:x['count'] for x in tags['items']}=={'tag':1,'태그':1}
    assert p.query('catalog/tags',{'market':['US']},now=now)[0]['items']==[]
    us=p.query('summary',{'market':['US']},now=now)[0]
    assert us['videos']==us['channels']==0
    assert p.query('catalog/channels',{},now=now+policy.AGE)[0]['total']==0
