"""참고함 서버 저장: notes.db(serve.db와 분리, push.sh가 덮지 않음) + 토큰 확인.

토큰은 env RADAR_WRITE_TOKEN(VPS /etc/radar/notes.env, 저장소에 넣지 않음). 토큰이 없거나 짧으면
서버 저장은 꺼지고 화면은 지금처럼 이 브라우저(localStorage)에만 담는다. 메모가 개인 기록이라
읽기(GET)도 토큰이 있어야 한다.
"""
from __future__ import annotations

import hmac
import os
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path

VID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
NOTE_MAX = 2000      # 메모 글자 수
LINE_MAX = 100       # 대본 첫 줄 글자 수
ITEMS_MAX = 2000     # 참고함에 담을 수 있는 쇼츠 수
IMPORT_MAX = 500     # 한 번에 옮겨 올 수 있는 수(localStorage는 200개까지)
BODY_MAX = 64 * 1024
TOKEN_MIN = 16
FAIL_MAX, FAIL_WINDOW = 10, 600  # 같은 주소에서 토큰 10번 틀리면 10분 쉼

SCHEMA = """CREATE TABLE IF NOT EXISTS saved(
  vid TEXT PRIMARY KEY,
  t INTEGER NOT NULL,              -- 담은 시각(ms, 화면 localStorage와 같은 단위)
  note TEXT NOT NULL DEFAULT '',   -- 왜 담았나
  line TEXT NOT NULL DEFAULT '',   -- 대본 첫 줄(대본이 나중에 들어오면 읽을 때 채움)
  title TEXT NOT NULL DEFAULT '',  -- 담을 때 제목·채널(쇼츠가 서빙 DB에서 빠져도 보이게)
  ch TEXT NOT NULL DEFAULT '',
  ch_title TEXT NOT NULL DEFAULT '',
  upd INTEGER NOT NULL             -- 마지막 수정(ms)
)"""
COLS = ("vid", "t", "note", "line", "title", "ch", "ch_title", "upd")

_TS_RE = re.compile(r"^\[\d+:\d{2}(?::\d{2})?\]\s*")
_TAG_RE = re.compile(r"\[[^\]\n]{1,12}\]|>>")
_END_RE = re.compile(r"[.?!…](?=\s|$)")


def hook_line(tx, maxlen=LINE_MAX):
    """대본(「[0:02] 조각」 줄들)에서 첫 문장. 시각·[음악]류·>> 표시는 뺀다. 첫 문장이 8자 미만(예. 네.)이면 다음 문장까지."""
    parts, size = [], 0
    for ln in (tx or "").splitlines():
        ln = " ".join(_TAG_RE.sub(" ", _TS_RE.sub("", ln.strip())).split())
        if ln:
            parts.append(ln)
            size += len(ln) + 1
            if size > maxlen * 2:
                break
    text = " ".join(parts)
    for m in _END_RE.finditer(text):
        if m.end() >= 8:
            text = text[:m.end()]
            break
    if len(text) > maxlen:
        text = text[:maxlen - 1].rstrip() + "…"
    return text


def now_ms():
    return int(time.time() * 1000)


class Notes:
    def __init__(self, path, token):
        self.path = Path(path)
        self.token = (token or "").strip()
        self.lock = threading.Lock()
        self.fails: dict[str, list[float]] = {}
        self.ready = False

    @property
    def enabled(self):
        return len(self.token) >= TOKEN_MIN

    # ------------------------------------------------------------ 토큰
    def check(self, header, ip):
        """Authorization 머리글 확인 → 'ok' | 'off' | 'bad' | 'limit'."""
        if not self.enabled:
            return "off"
        now = time.time()
        with self.lock:
            for k in [k for k, ts in self.fails.items() if not ts or ts[-1] < now - FAIL_WINDOW]:
                del self.fails[k]
            recent = [x for x in self.fails.get(ip, []) if x >= now - FAIL_WINDOW]
            if len(recent) >= FAIL_MAX:
                return "limit"
        given = (header or "").strip()
        if given[:7].lower() == "bearer ":
            given = given[7:].strip()
        if not given:
            return "bad"  # 토큰 없이 온 요청은 맞히기 시도가 아니라서 틀린 횟수에 넣지 않는다
        if hmac.compare_digest(given.encode(), self.token.encode()):
            return "ok"
        with self.lock:
            self.fails.setdefault(ip, []).append(now)
            self.fails[ip] = self.fails[ip][-FAIL_MAX:]
        return "bad"

    # ------------------------------------------------------------ 저장소
    def connect(self):
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA secure_delete=ON")
        if not self.ready:
            c.execute(SCHEMA)
            changed = c.execute("UPDATE saved SET line='', title='', ch='', ch_title='' WHERE line<>'' OR title<>'' OR ch<>'' OR ch_title<>''").rowcount
            c.commit()
            if changed:
                c.execute("VACUUM")
            try:
                os.chmod(self.path, 0o600)  # 개인 메모라 서비스 계정만 읽게
            except OSError:
                pass
            self.ready = True
        return c

    @contextmanager
    def db(self):
        c = self.connect()
        try:
            with c:
                yield c
        finally:
            c.close()

    def count(self, c):
        return c.execute("SELECT COUNT(*) FROM saved").fetchone()[0]

    def get(self, c, vid):
        r = c.execute("SELECT * FROM saved WHERE vid=?", (vid,)).fetchone()
        return {k: r[k] for k in COLS} if r else None

    def list(self, fill=None):
        """담은 순서(최근 먼저). fill(vid들) → {vid: 대본 첫 줄}: 첫 줄이 빈 항목을 그 사이 들어온 대본으로 채운다."""
        with self.lock, self.db() as c:
            items = [{k: r[k] for k in COLS} for r in c.execute("SELECT * FROM saved ORDER BY t DESC, vid")]
            return items

    def put(self, vid, note=None, t=None, snap=None):
        """담기(없으면 새로, 있으면 메모만 바꿈). note=None이면 메모는 그대로. → (항목, 전체 수) | (None, 'full')."""
        if not VID_RE.match(vid or ""):
            raise ValueError("vid")
        note = None if note is None else str(note)[:NOTE_MAX].strip()
        snap = {}  # API metadata must never be persisted with user notes
        with self.lock, self.db() as c:
            cur = self.get(c, vid)
            up = now_ms()
            if cur:
                if note is not None:
                    c.execute("UPDATE saved SET note=?, upd=? WHERE vid=?", (note, up, vid))
            else:
                if self.count(c) >= ITEMS_MAX:
                    return None, "full"
                tt = t if isinstance(t, int) and 1_500_000_000_000 <= t <= up + 86_400_000 else up
                c.execute("INSERT INTO saved(vid, t, note, line, title, ch, ch_title, upd) VALUES (?,?,?,?,?,?,?,?)",
                          (vid, tt, note or "", str(snap.get("line") or "")[:LINE_MAX], str(snap.get("title") or "")[:300],
                           str(snap.get("ch") or "")[:40], str(snap.get("ch_title") or "")[:200], up))
            return self.get(c, vid), self.count(c)

    def import_items(self, items, snap=None):
        """이 브라우저 참고함([{id|vid, t, note?}]) 옮겨 오기. 이미 서버에 있는 쇼츠는 서버 쪽(메모)을 그대로 둔다."""
        rows = []
        for x in (items or [])[:IMPORT_MAX]:
            if not isinstance(x, dict):
                continue
            vid = str(x.get("vid") or x.get("id") or "")
            if VID_RE.match(vid):
                rows.append((vid, x.get("t"), str(x.get("note") or "")[:NOTE_MAX].strip()))
        added = 0
        with self.lock, self.db() as c:
            have = {r[0] for r in c.execute("SELECT vid FROM saved")}
            todo, seen = [], set(have)
            for r in rows:  # 같은 쇼츠가 두 번 오면 앞의 것(최근에 담은 쪽)
                if r[0] not in seen:
                    seen.add(r[0])
                    todo.append(r)
            room = max(0, ITEMS_MAX - len(have))
            up = now_ms()
            for vid, t, note in todo[:room]:
                s = {}  # preserve user-authored fields only
                tt = t if isinstance(t, int) and 1_500_000_000_000 <= t <= up + 86_400_000 else up
                c.execute("INSERT OR IGNORE INTO saved(vid, t, note, line, title, ch, ch_title, upd) VALUES (?,?,?,?,?,?,?,?)",
                          (vid, tt, note, str(s.get("line") or "")[:LINE_MAX], str(s.get("title") or "")[:300],
                           str(s.get("ch") or "")[:40], str(s.get("ch_title") or "")[:200], up))
                added += 1
            return added, self.count(c), len(todo) - min(len(todo), room)

    def delete(self, vid):
        with self.lock, self.db() as c:
            n = c.execute("DELETE FROM saved WHERE vid=?", (vid,)).rowcount
            return n, self.count(c)

    def delete_all(self):
        with self.lock, self.db() as c:
            n = c.execute("DELETE FROM saved").rowcount
            return n, 0
