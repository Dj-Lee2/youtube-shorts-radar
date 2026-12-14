"""YouTube license observations; missing/expired metadata must never imply CC."""
from __future__ import annotations
import time

MAX_AGE = 30 * 86400
VALUES = ('creativeCommon', 'youtube')


def fresh_response(obj, now=None):
    """Revalidate cached observations without mutating shared cached objects."""
    now = int(time.time()) if now is None else int(now)
    if isinstance(obj, list):
        return [fresh_response(item, now) for item in obj]
    if not isinstance(obj, dict):
        return obj
    result = {key: fresh_response(value, now) for key, value in obj.items()}
    if 'license' in result:
        checked = result.get('license_checked_at')
        if (result.get('license_source') != 'youtube-api'
                or result['license'] not in VALUES
                or not isinstance(checked, (int, float))
                or not now - MAX_AGE <= checked <= now):
            result['license'] = None
            result['license_source'] = None
    return result


def available(c):
    return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='licenses'").fetchone() is not None


def valid(now):
    return f"l.checked_at BETWEEN {int(now)-MAX_AGE} AND {int(now)} AND l.license IN ('creativeCommon','youtube')"


def columns(c, now=None):
    if not available(c):
        return ', NULL AS license, NULL AS license_checked_at, NULL AS license_source'
    now = int(time.time()) if now is None else int(now)
    good = valid(now)
    return (f", (SELECT l.license FROM licenses l WHERE l.vid=v.id AND {good}) AS license"
            ", (SELECT l.checked_at FROM licenses l WHERE l.vid=v.id) AS license_checked_at"
            f", (SELECT 'youtube-api' FROM licenses l WHERE l.vid=v.id AND {good}) AS license_source")


def condition(c, choice, now):
    if choice not in (*VALUES, 'unknown'):
        return '1=1', []
    if c is None or not available(c):
        return ('1=1' if choice == 'unknown' else '0=1'), []
    good = valid(now)
    if choice == 'unknown':
        return f'v.id NOT IN (SELECT l.vid FROM licenses l WHERE {good})', []
    return f'v.id IN (SELECT l.vid FROM licenses l WHERE {good} AND l.license=?)', [choice]
