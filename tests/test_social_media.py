import sys
from email.message import Message
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import social_media as m


def test_cached_thumbnail_offline_only_and_bad_urls_never_fetched(tmp_path, monkeypatch):
    class Response:
        def __init__(self):
            self.headers = Message()
            self.headers['Content-Type'] = 'image/jpeg'
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self, limit): return b'\xff\xd8\xff\xe0image'
    class Opener:
        def open(self, request, timeout): return Response()
    monkeypatch.setattr(m, 'build_opener', lambda *args: Opener())
    item = {'id': 'ig:TESTcode123', 'thumbnail_url': 'https://scontent.cdninstagram.com/image.jpg'}
    assert m.cache_thumbnail(item, tmp_path)
    public = m.with_thumbnail(item, tmp_path)
    assert public['thumbnail_url'].startswith('/social-thumbs/')
    assert item['thumbnail_url'].startswith('https://')
    assert not m.cache_thumbnail({**item, 'thumbnail_url': 'http://127.0.0.1/secret'}, tmp_path)
    assert not m.cache_thumbnail({**item, 'id': '../secret'}, tmp_path)
    assert m.NoRedirect().redirect_request(None, None, 302, '', {}, 'http://localhost') is None


def test_failed_or_non_image_fetch_preserves_old_cache(tmp_path, monkeypatch):
    item = {'id': 'tt:1234567890123456789', 'thumbnail_url': 'https://p.tiktokcdn.com/image.jpg'}
    old = tmp_path / m.filename(item)
    old.write_bytes(b'old')
    class Opener:
        def open(self, *args, **kwargs): raise OSError('unavailable')
    monkeypatch.setattr(m, 'build_opener', lambda *args: Opener())
    assert not m.cache_thumbnail(item, tmp_path)
    assert old.read_bytes() == b'old'
