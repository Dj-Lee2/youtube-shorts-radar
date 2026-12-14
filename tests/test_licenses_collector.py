"""Official evidence only; all network responses are fixtures."""
from pathlib import Path
import sqlite3
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'collector'))
import db
import export
import licenses
import radar
import ytapi


def video(con, vid='abcdefghijk', pub=1234, gone=0):
    con.execute("INSERT OR REPLACE INTO videos(id,channel_id,title,published,length,views,korean,short,hydrated_at,exact_at,gone) VALUES(?,'UCtest','고양이',?,45,12345,1,1,1,1,?)", (vid, pub, gone))
    con.execute("INSERT OR IGNORE INTO channels(id,title,subs,korean) VALUES('UCtest','채널',100,1)")
    con.commit()


@pytest.fixture
def con(tmp_path):
    c = db.connect(tmp_path / 'radar.db')
    yield c
    c.close()


@pytest.mark.parametrize('value,expected', [('creativeCommon', 'creativeCommon'), ('youtube', 'youtube'), ('bogus', None), (None, None)])
def test_official_status_enum(value, expected):
    p = ytapi.parse_video({'id': 'abcdefghijk', 'status': {'license': value}})
    assert p['license'] == expected
    assert p['license_source'] == 'youtube-api'
    assert ytapi.parse_video({'id': 'abcdefghijk'})['license_source'] is None


def test_api_requests_status_and_marks_missing_unknown(monkeypatch):
    api = ytapi.YTAPI('fixture')
    calls = []
    def fake(path, params):
        calls.append(params)
        return {'items': [{'id': 'abcdefghijk'}]}
    monkeypatch.setattr(api, '_get', fake)
    out = api.videos(['abcdefghijk', 'missing1234'])
    assert 'status' in calls[0]['part'].split(',')
    assert out['abcdefghijk']['license'] is None
    assert out['abcdefghijk']['license_source'] == 'youtube-api'
    assert out['missing1234']['gone'] and out['missing1234']['license_source'] == 'youtube-api'
    api.licenses(['abcdefghijk'])
    assert calls[-1]['part'] == 'status'


def test_unofficial_does_not_renew_or_replace_and_official_revokes(con):
    video(con)
    db.save_license(con, 'abcdefghijk', {'license': 'creativeCommon', 'license_source': 'youtube-api'}, 10)
    for p in (None, {}, {'license': 'youtube'}, {'gone': True}, {'license_source': 'player', 'license': 'creativeCommon'}):
        assert not db.save_license(con, 'abcdefghijk', p, 20)
    assert tuple(con.execute('SELECT license,checked_at FROM video_licenses').fetchone()) == ('creativeCommon', 10)
    db.save_license(con, 'abcdefghijk', {'license_source': 'youtube-api', 'gone': True}, 30)
    assert tuple(con.execute('SELECT license,checked_at FROM video_licenses').fetchone()) == (None, 30)
    db.save_license(con, 'abcdefghijk', {'license_source': 'youtube-api', 'license': 'creativeCommon'}, 5)
    assert tuple(con.execute('SELECT license,checked_at FROM video_licenses').fetchone()) == (None, 30)


def test_hydrate_and_no_views_refresh_persist_license(con):
    video(con)
    detail = ytapi.parse_video({'id': 'abcdefghijk', 'status': {'license': 'creativeCommon'}})
    radar._apply_detail(con, {'id': 'abcdefghijk', 'source': 'search'}, detail, 100)
    assert con.execute('SELECT license FROM video_licenses').fetchone()[0] == 'creativeCommon'
    radar._apply_refresh(con, 'abcdefghijk', {'views': None, 'license': 'youtube', 'license_source': 'youtube-api'}, 200)
    assert tuple(con.execute('SELECT license,checked_at FROM video_licenses').fetchone()) == ('youtube', 200)
    radar._apply_refresh(con, 'abcdefghijk', {'gone': True, 'license_source': 'youtube-api'}, 300)
    assert tuple(con.execute('SELECT license,checked_at FROM video_licenses').fetchone()) == (None, 300)


def test_candidate_order_and_freshness(con):
    now = 10 * licenses.REFRESH
    for vid, pub, value, ts in [('oldcc000001', 1, 'creativeCommon', 1), ('new00000001', 200, None, None), ('new00000002', 300, None, None), ('oldyt000001', 500, 'youtube', 1), ('fresh000001', 900, 'creativeCommon', now)]:
        video(con, vid, pub)
        if ts is not None:
            db.save_license(con, vid, {'license': value, 'license_source': 'youtube-api'}, ts)
    assert licenses.candidates(con, now, 10) == ['oldcc000001', 'new00000002', 'new00000001', 'oldyt000001']
    assert licenses.candidates(con, now, 2) == ['oldcc000001', 'new00000002']
    assert licenses.candidates(con, now, -5) == []
    with pytest.raises(ValueError):
        licenses.candidates(con, now, 50, ['SQL injection'])


def test_completed_batch_survives_later_failure(con, tmp_path):
    for i in range(51):
        video(con, f'vid{i:08d}')
    class Fake:
        n = 0
        def licenses(self, ids):
            self.n += 1
            if self.n == 2:
                raise ytapi.APIError('fixture')
            return {vid: {'license': 'youtube', 'license_source': 'youtube-api'} for vid in ids}
    with pytest.raises(ytapi.APIError):
        licenses.collect(con, Fake(), 51)
    other = sqlite3.connect(tmp_path / 'radar.db')
    assert other.execute('SELECT COUNT(*) FROM video_licenses').fetchone()[0] == 50
    other.close()


@pytest.mark.parametrize('old_db', [False, True])
def test_export_separate_table_preserves_old_video_shape(con, tmp_path, old_db):
    video(con)
    video(con, 'gone0000001', gone=1)
    if old_db:
        con.execute('DROP TABLE video_licenses')
    else:
        for vid in ('abcdefghijk', 'gone0000001'):
            db.save_license(con, vid, {'license': 'creativeCommon', 'license_source': 'youtube-api'}, 100)
    con.commit()
    target = tmp_path / 'serve.db'
    export.build(con, target)
    serve = sqlite3.connect(target)
    assert len(serve.execute('SELECT * FROM v').fetchone()) == 18
    assert serve.execute('SELECT * FROM licenses').fetchall() == ([] if old_db else [('abcdefghijk', 'creativeCommon', 100)])
    serve.close()


def test_status_only_transport_uses_existing_quota_ledger(tmp_path, monkeypatch):
    import official
    budget = official.Budget(tmp_path / 'quota.db')
    budget.seed(7999)
    class Response:
        status = 200
        def __init__(self, *args, **kwargs):
            pass
        def request(self, *args, **kwargs):
            assert budget.status()['used'] == 8000
        def getresponse(self):
            return self
        def read(self):
            return b'{"items": []}'
        def close(self):
            pass
    monkeypatch.setattr(ytapi, '_IPv4HTTPS', Response)
    api = ytapi.YTAPI('fixture', budget=budget)
    assert api.licenses(['abcdefghijk'])['abcdefghijk']['license'] is None
    with pytest.raises(ytapi.QuotaExceeded):
        api.licenses(['abcdefghijk'])
    assert budget.status()['used'] == 8000


def test_candidate_limit_is_capped_and_explicit_ids_are_existing_only(con):
    video(con)
    video(con, 'gone0000001', gone=1)
    assert licenses.candidates(con, 100, 50000, ['abcdefghijk', 'abcdefghijk', 'gone0000001', 'unknown0001']) == ['abcdefghijk']
