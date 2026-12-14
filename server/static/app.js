'use strict';

/* ================= 상수 ================= */
const PERIODS = [['1', '24시간'], ['3', '3일'], ['7', '7일'], ['30', '30일'], ['90', '90일'], ['365', '1년'], ['0', '전체']];
const SUBS = [['', '전체'], ['0', '1천 미만'], ['1', '1천~1만'], ['2', '1만~10만'], ['3', '10만~100만'], ['4', '100만+']];
const HOT_MIN = [['3', '×3+'], ['10', '×10+'], ['30', '×30+'], ['100', '×100+']];
const MULTS = [['', '전체'], ['1', '×1+'], ['3', '×3+'], ['10', '×10+']];
/* 조회수 '0'=전체. 떡상·작은 채널·소재는 기본 1만+라서 빈 값 대신 '0'으로 해제를 주소에 남긴다 */
const VIEWS = [['0', '전체'], ['10000', '1만+'], ['100000', '10만+'], ['1000000', '100만+']];
const LICENSES = [['', '전체'], ['creativeCommon', 'CC BY'], ['youtube', '표준 YouTube'], ['unknown', '미확인·재확인 필요']];
const DURS = [['', '전체'], ['s', '30초 이하'], ['m', '31~60초'], ['l', '1분 초과']];
const SORTS = [['rel', '평소 대비순'], ['mult', '구독자 대비순'], ['views', '조회수순'], ['g24', '24시간 증가순'], ['vph', '시간당 조회수순'], ['g7', '7일 증가순'], ['recent', '최신 업로드순'], ['found', '새로 발견순']];
/* 두 배수 지표: 이름을 화면 전체에서 이것으로만 부른다 */
const METRIC = {
  rel: { name: '평소 대비', short: '평소', how: '조회수 ÷ 그 채널 쇼츠 조회수의 중간값' },
  mult: { name: '구독자 대비', short: '구독', how: '조회수 ÷ 채널 구독자 수' },
};
const CATS = {
  'Comedy': '코미디', 'Entertainment': '엔터테인먼트', 'People & Blogs': '인물·블로그', 'Education': '교육',
  'Howto & Style': '노하우·스타일', 'Gaming': '게임', 'Film & Animation': '영화·애니', 'Music': '음악', 'Sports': '스포츠',
  'Pets & Animals': '동물', 'Science & Technology': '과학·기술', 'News & Politics': '뉴스·정치', 'Autos & Vehicles': '자동차',
  'Travel & Events': '여행', 'Nonprofits & Activism': '비영리',
};
const VIEWS_META = {
  brief: { title: '오늘의 브리핑', desc: '이번 주 떡상·지금 크는 쇼츠·작은 채널 대박·뜨는 소재를 한 화면에 모았습니다.', defaults: {} },
  hot: { title: '떡상 쇼츠', desc: '조회수 1만 회가 넘고 구독자 대비 ×3 이상 나온 쇼츠를, 그 채널 평소 조회수보다 몇 배 더 나왔는지(평소 대비) 순으로 봅니다.', defaults: { period: '30', hot_min: '3', views: '10000', sort: 'rel' } },
  rising: { title: '지금 도는 중', desc: '최근 24시간 조회수가 전체의 10% 이상 늘고 있는 쇼츠. 재측정된 조회수 증가를 기준으로 봅니다.', defaults: { period: '7', sort: 'g24' } },
  fresh: { title: '갓 올라온 쇼츠', desc: '올라온 지 3일 안 된 쇼츠. 초반부터 치고 나가는 소재를 먼저 봅니다.', defaults: { sort: 'mult' } },
  small: { title: '작은 채널 대박', desc: '구독자 1만 명이 안 되는 채널에서 조회수 1만 회, 구독자 대비 ×10을 넘긴 쇼츠. 채널 힘 없이 소재만으로 터진 사례입니다.', defaults: { period: '30', views: '10000', sort: 'mult' } },
  all: { title: '전체 쇼츠', desc: '수집한 한국 쇼츠 전체. 필터로 좁혀 보세요.', defaults: { period: '7', sort: 'views' } },
  topic: { title: '소재', desc: '', defaults: { period: '30', views: '10000', sort: 'rel' } },
  channels: { title: '떡상 채널', desc: '떡상 쇼츠(구독자 대비 기준 이상)를 많이 낸 채널 순위.', defaults: { period: '30', mult: '3', sort: 'hits' } },
  tags: { title: '뜨는 해시태그', desc: '떡상 쇼츠에 자주 붙은 해시태그. 눌러서 해당 쇼츠만 모아 봅니다.', defaults: { period: '7', mult: '3' } },
  keywords: { title: '뜨는 키워드', desc: '떡상 쇼츠 제목에 자주 나온 낱말. 두 채널 이상에서 쓴 것만 모았습니다.', defaults: { period: '7', mult: '3' } },
  map: { title: '소재 지도', desc: '연결된 키워드에서 다음 영상의 실마리를 찾으세요. 점을 누르면 실제 쇼츠가 열립니다.', defaults: { period: '7', kind: 'word', topic: '' } },
  focus: { title: '키워드 추적', desc: '지금 뜨는 키워드를 골라 두면 수집기가 그 키워드를 더 자주·더 깊게 찾습니다.', defaults: {} },
  timing: { title: '업로드 패턴', desc: '떡상 쇼츠가 올라온 요일·시각과 길이 분포. 수집한 표본을 센 값입니다.', defaults: { period: '30', topic: '' } },
  discover: { title: '소재 흐름', desc: '키워드·해시태그의 게시량 변화와 조회수를 비교하고, 다음 쇼츠의 소재를 찾아보세요.', defaults: { period: '7', kind: 'word', topic: '' } },
  similar: { title: '비슷한 소재 찾기', desc: '기준 쇼츠와 제목·해시태그·소재·수집 대본의 단서가 겹치는 국내 쇼츠를 찾습니다. 점수와 추천 근거를 함께 확인하세요.', defaults: { period: '0', exclude_channel: '1', limit: '24' } },
  overseas: { title: '해외 선점', desc: '해외 시장에서 발견한 쇼츠를 한국어로 살펴보고, 비슷한 국내 사례를 비교하세요. 국내에 없는 소재라는 뜻은 아닙니다.', defaults: { period: '30', views: '0', sort: 'views', page: '1' } },
  reels: { title: '인스타 릴스', desc: '선택한 해시태그로 수집한 릴스를 살펴보고, 국내 쇼츠와 소재를 비교하세요.', defaults: { period: '0', views: '0', sort: 'found', page: '1' } },
  tiktok: { title: '틱톡', desc: '선택한 검색어로 수집한 틱톡 영상을 살펴보고, 국내 쇼츠와 소재를 비교하세요.', defaults: { period: '0', views: '0', sort: 'found', page: '1' } },
  explore: { title: '나의 탐색', desc: '자주 찾는 키워드·해시태그·필터를 저장해 두고 한 번에 다시 열어보세요.', defaults: {} },
  scripts: { title: '대본 모음', desc: '떡상 쇼츠의 자막 대본. 첫 문장을 나란히 놓고 후킹을 비교해 보세요.', defaults: { sort: 'rel' } },
  saved: { title: '참고함', desc: '담아 둔 쇼츠와 담은 이유.', defaults: {} },
  watch: { title: '찜한 채널', desc: '찜한 채널들의 쇼츠를 한데 모아 봅니다. 숨긴 채널도 여기서 풉니다. 둘 다 이 브라우저에 저장됩니다.', defaults: { sort: 'recent' } },
  status: { title: '수집 현황', desc: '수집 규모와 날짜별 분포.', defaults: {} },
  channel: { title: '채널', desc: '', defaults: { sort: 'views' } },
};
const LIST_VIEWS = ['hot', 'rising', 'fresh', 'small', 'all', 'topic'];
const OVERSEAS_COUNTRIES = [['US', '미국'], ['JP', '일본'], ['BR', '브라질'], ['IN', '인도']];
const OVERSEAS_LANGUAGES = [['en', '영어'], ['ja', '일본어'], ['pt', '포르투갈어'], ['hi', '힌디어'], ['zxx', '언어 없음'], ['und', '언어 미확인'], ['unknown', '미확인']];
const PAGE = 60;
const TOPIC_SHOW = 6;

/* 소재 이름: meta.topics = [[slug, name, n, hits]] */
function topics() { return S.meta?.topics || []; }
function topicName(slug) { return (topics().find(t => t[0] === slug) || [])[1] || ''; }

/* 찜한 채널은 이 브라우저(localStorage)에만 둔다. 참고함은 아래 SV(서버 또는 이 브라우저) */
const store = {
  get(k) { try { const v = JSON.parse(localStorage.getItem('radar.' + k) || '[]'); return Array.isArray(v) ? v : []; } catch { return []; } },
  set(k, v) { try { localStorage.setItem('radar.' + k, JSON.stringify(v)); } catch { toast('이 브라우저에는 저장할 수 없습니다'); } navCounts(); },
};

/* ================= 참고함 =================
   토큰이 있고 서버 저장이 켜져 있으면(meta.notes) 서버 notes.db(/api/saved), 아니면 이 브라우저(localStorage radar.saved).
   항목 = {id, t(담은 시각 ms), note(왜 담았나), line(대본 첫 줄), title, ch, ch_title}.
   토큰은 localStorage radar.token에만 두고 X-Radar-Notes-Token 머리글로만 보낸다(주소·화면에 남기지 않음). */
const LOCAL_MAX = 500, NOTE_MAX = 2000;
const SV = { mode: 'local', items: null, ready: null, err: '' };
function getToken() { try { return localStorage.getItem('radar.token') || ''; } catch { return ''; } }
function setToken(t) { try { if (t) localStorage.setItem('radar.token', t); else localStorage.removeItem('radar.token'); } catch { /* 사생활 보호 모드 */ } }
async function savedApi(method, path = '', body) {
  const headers = { 'X-Radar-Notes-Token': getToken() };
  if (body) headers['Content-Type'] = 'application/json';
  let r;
  try { r = await fetch('/api/saved' + path, { method, headers, body: body ? JSON.stringify(body) : undefined, cache: 'no-store' }); }
  catch { const e = new Error('서버에 연결하지 못했습니다. 잠시 뒤 다시 시도해 주세요.'); e.code = 'net'; throw e; }
  const j = await r.json().catch(() => ({}));
  // 참고함 API 문구(notes 쪽)는 화면용으로 쓴 것만 보인다. code 없는 응답(프록시 오류 등)은 일반 문구
  if (!r.ok) { const e = new Error(j.code && j.error ? j.error : '서버에 저장하지 못했습니다. 잠시 뒤 다시 시도해 주세요.'); e.code = j.code || 'http'; throw e; }
  return j;
}
const svNorm = x => ({ id: x.vid || x.id, t: x.t || 0, note: x.note || '', line: x.line || '', title: x.title || '', ch: x.ch || '', ch_title: x.ch_title || '' });
function savedList() {
  if (SV.mode === 'server') return [...SV.items.values()].sort((a, b) => b.t - a.t);
  return store.get('saved').filter(x => x && x.id).map(svNorm);
}
function savedGet(id) { return SV.mode === 'server' ? SV.items.get(id) || null : savedList().find(x => x.id === id) || null; }
function isSaved(id) { return !!savedGet(id); }
async function loadServerSaved() {
  const j = await savedApi('GET');
  SV.items = new Map(j.items.map(x => [x.vid, svNorm(x)]));
  SV.mode = 'server';
}
/* 토큰으로 서버 저장을 켠다. 이 브라우저에 담아 둔 것은 서버로 옮기고(서버에 이미 있는 쇼츠는 서버 쪽 메모를 둠),
   옮긴 목록은 radar.saved.moved에 한 벌 남긴 뒤 비운다. → 옮긴 수 */
async function useServer() {
  await loadServerSaved();
  const local = store.get('saved').filter(x => x && x.id);
  let moved = 0;
  if (local.length) {
    // Small batches fit both the 500-item import cap and 64KiB body cap,
    // including 2,000-character Korean notes. Keep ALL local originals until
    // every batch is acknowledged; retries preserve existing server notes.
    for (let i = 0; i < local.length; i += 10) {
      const r = await savedApi('POST', '/import', { items: local.slice(i, i + 10).map(x => ({ id: x.id, t: x.t, note: x.note || '' })) });
      moved += r.added;
      if (r.skipped) { await loadServerSaved(); SV.err = '서버 용량 제한으로 일부 메모를 옮기지 못했습니다. 브라우저 원본은 유지됩니다.'; return moved; }
    }
    try { localStorage.setItem('radar.saved.moved', JSON.stringify(local)); } catch { /* 백업은 더 못 남겨도 서버에는 들어감 */ }
    store.set('saved', []);
    await loadServerSaved();
  }
  SV.err = '';
  return moved;
}
function useLocal(err = '') { SV.mode = 'local'; SV.items = null; SV.err = err; }
/* 서버 요청 실패: 토큰이 틀렸으면 지우고 이 브라우저 저장으로 돌아간다 */
function savedFail(e) {
  if (e.code === 'token') { setToken(''); useLocal('토큰이 맞지 않아 서버 저장을 껐습니다. 다시 등록해 주세요.'); refreshSaveUi(); toast('토큰이 맞지 않아 서버 저장을 껐습니다'); return; }
  toast(e.message || '저장하지 못했습니다');
}
async function initSaved() {
  // 등록 링크(…#token=값): 토큰을 이 브라우저에 넣고 주소·방문 기록에서 바로 지운다
  const m = location.hash.match(/^#token=([\w-]{16,200})$/);
  if (m) { setToken(m[1]); history.replaceState(history.state, '', location.pathname + location.search); }
  await metaReady;
  if (!S.meta?.notes || !getToken()) return;
  try {
    const moved = await useServer();
    if (m) toast(moved ? `서버 저장을 켰습니다 · 이 브라우저의 ${moved}개를 옮겼습니다` : '서버 저장을 켰습니다');
  } catch (e) {
    if (e.code === 'token') { setToken(''); useLocal('토큰이 맞지 않아 서버 저장을 껐습니다. 다시 등록해 주세요.'); }
    else useLocal(e.code === 'limit' ? e.message : '서버에 연결하지 못해 잠시 이 브라우저에 담습니다. 새로 고침하면 다시 연결하고, 그사이 담은 것도 서버로 옮깁니다.');
  }
}
/* 담기·빼기 → 담겼으면 true, 뺐으면 false, 실패하면 null */
async function toggleSaved(id) {
  const on = !isSaved(id);
  if (SV.mode === 'server') {
    try {
      if (on) SV.items.set(id, svNorm((await savedApi('POST', '', { vid: id, t: Date.now() })).item));
      else { await savedApi('DELETE', '/' + encodeURIComponent(id)); SV.items.delete(id); }
    } catch (e) { savedFail(e); return null; }
    navCounts();
    return on;
  }
  const list = store.get('saved').filter(x => x && x.id);
  if (on && list.length >= LOCAL_MAX) { toast(`이 브라우저에는 ${LOCAL_MAX}개까지 담을 수 있습니다`); return null; }
  store.set('saved', on ? [{ id, t: Date.now(), note: '' }, ...list] : list.filter(x => x.id !== id));
  return on;
}
async function setNote(id, note) {
  if (note.length > NOTE_MAX) { toast('메모는 2,000자 이하로 입력해 주세요. 기존 메모는 유지됩니다.'); return false; }
  note = note.trim();
  if (SV.mode === 'server') {
    try { SV.items.set(id, svNorm((await savedApi('POST', '', { vid: id, note })).item)); } catch (e) { savedFail(e); return false; }
    return true;
  }
  const list = store.get('saved');
  const it = list.find(x => x && x.id === id);
  if (!it) return false;
  it.note = note;
  store.set('saved', list);
  return true;
}
function isWatched(cid) { return store.get('watch').includes(cid); }
function toggleWatch(cid) {
  const list = store.get('watch');
  const on = list.includes(cid);
  store.set('watch', on ? list.filter(x => x !== cid) : [cid, ...list].slice(0, 100));
  return !on;
}
/* 숨긴 채널도 이 브라우저(localStorage radar.hide)에 채널 ID만 둔다. 쇼츠 목록·브리핑 쇼츠 줄·대본 모음·채널 순위 요청에
   xch=로 붙여 서버가 뺀다(쪽 나눔·전체 수가 맞게). 채널 화면·찜한 채널·참고함·집계(해시태그·키워드·소재)는 그대로 */
const HIDE_MAX = 100; // 서버 XCH_MAX와 같게
const HIDE_VIEWS = ['map', 'similar', 'hot', 'rising', 'fresh', 'small', 'all', 'topic', 'brief', 'scripts', 'channels'];
const hiddenChs = () => store.get('hide');
const isHidden = cid => hiddenChs().includes(cid);
function toggleHide(cid) {
  const list = hiddenChs(), on = !list.includes(cid);
  if (on && list.length >= HIDE_MAX) { toast(`채널은 ${HIDE_MAX}곳까지 숨길 수 있습니다`); return null; }
  store.set('hide', on ? [cid, ...list] : list.filter(x => x !== cid));
  return on;
}
function withHide(path) { const h = hiddenChs(); return h.length ? path + (path.includes('?') ? '&' : '?') + 'xch=' + h.join(',') : path; }
/* 결과 줄의 「숨긴 채널 N곳 빠짐」: 눌러서 찜한 채널 화면의 숨긴 채널 칸으로 */
function hidNote() { const n = hiddenChs().length; return n && HIDE_VIEWS.includes(S.view) ? `<a class="rl-hid" href="/watch#hidden" data-link>숨긴 채널 ${n}곳 빠짐</a>` : ''; }
function setHidNote() {
  const rl = $('#result-line');
  rl.querySelector('.rl-hid')?.remove();
  const h = hidNote();
  if (!h) return;
  const ft = rl.querySelector('.ftoggle');
  if (ft) ft.insertAdjacentHTML('beforebegin', h); else rl.insertAdjacentHTML('beforeend', h);
}
function hideBtn(cid) {
  const on = isHidden(cid);
  return `<button type="button" class="btn hide-btn${on ? ' on' : ''}" data-hide="${esc(cid)}" title="${on ? '다시 목록·브리핑에 보이기' : '이 채널 쇼츠를 목록·브리핑·대본 모음·채널 순위에서 빼기'}">${on ? '숨김 풀기' : '채널 숨기기'}</button>`;
}

/* ================= 상태 ================= */
const S = {
  view: 'brief', f: {}, items: [], total: null, offset: 0, loading: false, done: false,
  key: '', meta: null, detail: null, arg: null, ctrl: null,
  cur: null, curIdx: null, // j/k가 지금 가리키는 칸(숨겨서 사라지면 그 자리 번호로 앞뒤를 잇는다)
};
let metaReady;
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];

/* ================= 포맷 ================= */
function esc(s) { return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])); }
function fmt(n) {
  if (n === null || n === undefined) return '-';
  n = Number(n);
  const a = Math.abs(n);
  if (a < 10000) return n.toLocaleString('ko-KR');
  if (a < 1e8) { const x = n / 1e4; return (x < 10 ? x.toFixed(1).replace(/\.0$/, '') : Math.round(x).toLocaleString('ko-KR')) + '만'; }
  const x = n / 1e8; return (x < 10 ? x.toFixed(1).replace(/\.0$/, '') : Math.round(x).toLocaleString('ko-KR')) + '억';
}
function fmtFull(n) { return n === null || n === undefined ? '-' : Number(n).toLocaleString('ko-KR'); }
function fmtMult(m) {
  if (m === null || m === undefined) return '-';
  if (m < 1) return m.toFixed(2);
  if (m < 100) return m.toFixed(1).replace(/\.0$/, '');
  return Math.round(m).toLocaleString('ko-KR');
}
function multCls(m) { return m >= 100 ? 'm3' : m >= 10 ? 'm2' : m >= 3 ? 'm1' : ''; }
/* 카드 배지는 지금 정렬 기준이 배수(평소 대비·구독자 대비)일 때만 그 배수를 보인다. 값이 없으면 다른 쪽으로 대신한다.
   조회수·증가·최신순에서는 배수 배지 없이 카드의 조회수·게시 시각·증가 줄이 그 기준을 보여 준다. */
function badgeKey(sort = S.f.sort) { return sort === 'mult' ? 'mult' : sort === 'rel' ? 'rel' : null; }
function badge(v, key = badgeKey(), floor = 0, inl = false) {
  if (!key) return '';
  let k = key;
  if (v[k] == null) k = k === 'rel' ? 'mult' : 'rel';
  const val = v[k];
  if (val == null || val < floor) return '';
  return `<span class="t-mult ${multCls(val)}${inl ? ' inl' : ''}" data-k="${k}" title="${METRIC[k].name}: ${METRIC[k].how}"><small aria-hidden="true">${METRIC[k].short}</small><b aria-hidden="true">×${fmtMult(val)}</b><span class="sr">${METRIC[k].name} ${fmtMult(val)}배</span></span>`;
}
/* 썸네일 위 숫자: 화면낭독기가 무슨 숫자인지 알게 낭독 문구를 붙인다 */
const viewsTag = n => `<span class="t-views">${ICON.eye}<span class="sr">조회수 </span>${fmt(n)}</span>`;
const durTag = s => `<span class="t-dur">${s ? `<span class="sr">길이 </span>${dur(s)}` : ''}</span>`;
function age(ts, now = Date.now() / 1000) {
  if (!ts) return '';
  const d = now - ts;
  if (d < 3600) return Math.max(1, Math.floor(d / 60)) + '분 전';
  if (d < 86400) return Math.floor(d / 3600) + '시간 전';
  if (d < 86400 * 14) return Math.floor(d / 86400) + '일 전';
  if (d < 86400 * 60) return Math.floor(d / 86400 / 7) + '주 전';
  if (d < 86400 * 365) return Math.floor(d / 86400 / 30) + '개월 전';
  return (d / 86400 / 365).toFixed(1).replace(/\.0$/, '') + '년 전';
}
function dur(s) { if (!s) return ''; return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); }
function dt(ts) {
  const d = new Date(ts * 1000);
  return `${d.getMonth() + 1}.${d.getDate()} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}
function thumb(id) { return `https://i.ytimg.com/vi/${id}/oar2.jpg`; }
function thumbFb(id) { return `https://i.ytimg.com/vi/${id}/hqdefault.jpg`; }
const ICON = {
  play: '<svg viewBox="0 0 24 24"><path d="M8 5.5v13l11-6.5z" fill="currentColor"/></svg>',
  eye: '<svg viewBox="0 0 24 24"><path d="M7 4.5v15l12.5-7.5z" fill="currentColor"/></svg>',
  close: '<svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
  ext: '<svg viewBox="0 0 24 24"><path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  copy: '<svg viewBox="0 0 24 24"><rect x="8" y="8" width="12" height="12" rx="2" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3" fill="none" stroke="currentColor" stroke-width="1.7"/></svg>',
  user: '<svg viewBox="0 0 24 24"><circle cx="12" cy="9" r="3.5" fill="none" stroke="currentColor" stroke-width="1.7"/><path d="M5 19.5c1.2-3 3.9-4.5 7-4.5s5.8 1.5 7 4.5" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
  link: '<svg viewBox="0 0 24 24"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/></svg>',
  star: '<svg viewBox="0 0 24 24"><path d="m12 4 2.4 4.9 5.4.8-3.9 3.8.9 5.4L12 16.3l-4.8 2.6.9-5.4-3.9-3.8 5.4-.8z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>',
  starOn: '<svg viewBox="0 0 24 24"><path d="m12 4 2.4 4.9 5.4.8-3.9 3.8.9 5.4L12 16.3l-4.8 2.6.9-5.4-3.9-3.8 5.4-.8z" fill="currentColor" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>',
  mark: '<svg viewBox="0 0 24 24"><path d="M7 4h10a1 1 0 0 1 1 1v15l-6-4-6 4V5a1 1 0 0 1 1-1Z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>',
  markOn: '<svg viewBox="0 0 24 24"><path d="M7 4h10a1 1 0 0 1 1 1v15l-6-4-6 4V5a1 1 0 0 1 1-1Z" fill="currentColor" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>',
};
for (const k in ICON) ICON[k] = ICON[k].replace('<svg ', '<svg aria-hidden="true" '); // 글자 옆 장식 아이콘은 낭독하지 않음

/* ================= 네트워크 ================= */
/* 실패하면 e.status: 서버가 답한 HTTP 코드, 연결 자체가 안 됐으면 0. 화면 문구는 errBox가 status로 고르고 서버 원문은 쓰지 않는다 */
async function api(path, signal) {
  let r;
  try { r = await fetch('/api/' + path, { signal }); }
  catch (e) { if (e.name === 'AbortError') throw e; const x = new Error('연결 실패: ' + e.message); x.status = 0; throw x; }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(j.error || ('HTTP ' + r.status)); e.status = r.status; throw e; }
  return j;
}
function toast(msg) {
  const t = $('#toast'); t.textContent = msg; t.classList.add('on');
  clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove('on'), 1600);
}
async function copy(text, msg) {
  try { await navigator.clipboard.writeText(text); toast(msg || '복사했습니다'); }
  catch { toast('복사하지 못했습니다'); }
}

/* ================= 소재 확장 탐색 ================= */
function overseasLanguages() {
  const map = new Map(OVERSEAS_LANGUAGES);
  for (const x of S.overseasFilters?.languages || []) if (x.code) map.set(x.code, x.name || x.code);
  if (S.view === 'overseas' && S.f.lang && !map.has(S.f.lang)) map.set(S.f.lang, S.f.lang);
  return [...map];
}
function overseasTopics() {
  return S.overseasFilters?.topics?.map(x => [x.slug, esc(x.name || x.slug)]) || topics().map(x => [x[0], esc(x[1])]);
}
function similarUrl(id, f = {}) { return buildUrl('similar', { ...VIEWS_META.similar.defaults, ...f, seed: id }); }
function youtubeId(raw) {
  const value = String(raw || '').trim();
  if (/^[\w-]{11}$/.test(value)) return value;
  try {
    const u = new URL(/^https?:\/\//i.test(value) ? value : 'https://' + value);
    if (!['youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be', 'www.youtu.be'].includes(u.hostname.toLowerCase())) return null;
    const id = u.hostname.endsWith('youtu.be') ? u.pathname.split('/')[1] : u.searchParams.get('v') || u.pathname.match(/^\/(?:shorts|embed)\/([\w-]{11})(?:\/|$)/)?.[1];
    return /^[\w-]{11}$/.test(id || '') ? id : null;
  } catch { return null; }
}
function sourceSeed(raw) {
  const value = String(raw || '').trim();
  if (/^(ig:[\w-]{5,30}|tt:\d{10,30})$/.test(value)) return value;
  const yt = youtubeId(value); if (yt) return yt;
  try {
    const u = new URL(/^https?:\/\//i.test(value) ? value : 'https://' + value);
    if (!['https:', 'http:'].includes(u.protocol) || u.username || u.password) return null;
    if (['instagram.com', 'www.instagram.com'].includes(u.hostname)) { const m = u.pathname.match(/^\/(?:reel|reels|p)\/([\w-]{5,30})(?:\/|$)/); return m ? 'ig:' + m[1] : null; }
    if (['tiktok.com', 'www.tiktok.com', 'm.tiktok.com'].includes(u.hostname)) { const m = u.pathname.match(/^\/@[^/]+\/video\/(\d{10,30})(?:\/|$)/); return m ? 'tt:' + m[1] : null; }
  } catch { /* 잘못된 링크 */ }
  return null;
}
function socialPlatform(v) { return v.platform === 'instagram' || String(v.id).startsWith('ig:') ? 'instagram' : 'tiktok'; }
function socialName(platform) { return platform === 'instagram' ? '인스타 릴스' : '틱톡'; }
function socialMetric(v) { return v.metric_name || (socialPlatform(v) === 'instagram' ? (v.metric_source === 'videoPlayCount' ? '제공 재생수' : '인스타 재생수') : '틱톡 조회수'); }
function sourceLink(v) {
  if (!String(v.id).match(/^(ig:|tt:)/) && v.source !== 'social') return 'https://www.youtube.com/shorts/' + encodeURIComponent(v.id);
  if (String(v.id).startsWith('ig:')) return 'https://www.instagram.com/reel/' + encodeURIComponent(v.id.slice(3)) + '/';
  try { const u = new URL(v.url); if (u.protocol === 'https:' && !u.username && !u.password && ['www.tiktok.com', 'tiktok.com'].includes(u.hostname) && sourceSeed(u.href) === v.id) return u.href; } catch { /* 무효 원본 */ }
  return '';
}
function socialImage(v) {
  try { const u = new URL(v.thumbnail_url, location.origin); if ((u.origin === location.origin || u.protocol === 'https:') && !u.username && !u.password) return u.href; } catch { /* 미제공 */ }
  return '';
}
function socialThumbnail(v) {
  const src = v.thumbnail_url ? socialImage(v) : '';
  return `<span class="social-thumb-fallback">${ICON.play}<span>미리보기 미제공</span></span>${src ? `<img loading="lazy" decoding="async" referrerpolicy="no-referrer" src="${esc(src)}" data-social-image alt="">` : ''}`;
}
function socialNumber(n) { return n == null || n === '' || !Number.isFinite(Number(n)) ? '미제공' : fmt(Number(n)); }
function socialWhen(n) { return n ? age(n) : '시각 미제공'; }
function seedForm(seed) {
  return `<form class="seed-form" id="seed-form"><div><label for="seed-input">기준 영상 링크 또는 ID</label><input id="seed-input" name="seed" value="${esc(seed || '')}" placeholder="쇼츠·릴스·틱톡 원본 링크" maxlength="300" required aria-describedby="seed-help seed-error" autocomplete="off"><p id="seed-help">수집된 쇼츠·릴스·틱톡을 기준으로 국내 사례를 찾습니다. 영상 상세의 ‘비슷한 소재 찾기’에서도 시작할 수 있습니다.</p></div><button type="submit" class="btn primary">비슷한 소재 찾기</button><p id="seed-error" role="alert"></p></form>`;
}
function sourceContext(v) {
  const social = v.source === 'social' || /^(ig:|tt:)/.test(v.id);
  const overseas = v.source === 'overseas' || v.origin === 'overseas' || v.is_overseas || v.foreign || v.title_ko;
  const image = social ? `<div class="social-source-thumb">${socialThumbnail(v)}</div>` : `<img loading="lazy" src="${thumb(v.id)}" data-fb="${thumbFb(v.id)}" alt="">`;
  const link = sourceLink(v);
  return `<section class="similar-source" aria-label="기준 영상">${image}<div><span class="eyebrow">${social ? socialName(socialPlatform(v)) + ' 기준 영상 · 국내 사례 비교' : overseas ? '해외 기준 쇼츠 · 국내 사례 비교' : '기준 쇼츠'}</span><h2>${esc(v.title_ko || v.title)}</h2>${v.title_ko && v.title_ko !== v.title ? `<p class="original-title">${esc(v.title)}</p>` : ''}<p>${esc(v.ch_title || v.channel_title || v.author || '')} · ${social ? esc(socialMetric(v)) + ' ' + socialNumber(v.views) : '조회 ' + fmt(v.views) + '회'} · ${socialWhen(v.pub)}</p>${social && v.metric_note ? `<p class="research-provenance">${esc(v.metric_note)}</p>` : ''}${link ? `<a class="btn" href="${esc(link)}" target="_blank" rel="noopener noreferrer">기준 영상 보기 ${ICON.ext}</a>` : ''}</div></section>`;
}
function similarCard(v) {
  const reasons = Array.isArray(v.reasons) ? v.reasons : [];
  return `<article class="similar-item">${card(v)}<div class="similar-evidence"><strong>연관 점수 ${fmtFull(v.score)}</strong><ul>${reasons.map(x => `<li>${esc(typeof x === 'string' ? x : x.label || x.reason || '')}</li>`).join('')}</ul><a class="btn" href="${esc(similarUrl(v.id, S.f))}" data-link>이 영상으로 다시 찾기</a></div></article>`;
}
async function renderSimilar() {
  const view = $('#view'), key = S.key, f = { ...S.f }, ctrl = new AbortController();
  S.ctrl = ctrl;
  view.innerHTML = seedForm(f.seed) + '<div id="similar-results"></div>';
  $('#result-line').innerHTML = filterToggle();
  if (!f.seed) { $('#similar-results').innerHTML = emptyBox('어떤 쇼츠에서 시작할까요?', '좋았던 쇼츠의 링크를 넣으면 공통 소재와 추천 근거를 비교할 수 있습니다.') + '<div class="research-start"><a class="btn" href="/hot" data-link>국내 떡상 쇼츠 보기</a><a class="btn" href="/overseas" data-link>해외 쇼츠에서 찾기</a></div>'; return; }
  const seed = sourceSeed(f.seed);
  if (!seed) { $('#seed-error').textContent = '수집된 쇼츠·릴스·틱톡의 원본 영상 링크 또는 ID를 입력해 주세요.'; return; }
  $('#similar-results').innerHTML = skel('card', 6);
  try {
    const qs = new URLSearchParams({ seed, period: f.period || '0', exclude_channel: f.exclude_channel ?? '1', limit: '24' });
    if (f.topic) qs.set('topic', f.topic);
    const j = await api(withHide('similar?' + qs), ctrl.signal);
    if (!stillHere('similar', key) || ctrl !== S.ctrl) return;
    if (['source_not_found', 'invalid_seed'].includes(j.empty_reason)) { $('#similar-results').innerHTML = emptyBox('아직 수집되지 않았거나 확인할 수 없는 영상입니다', '국내·해외·릴스·틱톡 목록에서 영상을 골라 다시 시도해 주세요. 링크 입력만으로 새 영상을 수집하지는 않습니다.'); return; }
    const items = j.items || [];
    S.items = items;
    $('#result-line').innerHTML = `<h2 class="rl-h"><b>${fmtFull(j.total ?? items.length)}</b>개 연관 후보${j.total > items.length ? ' · 상위 ' + items.length + '개 표시' : ''}</h2>${hidNote()}${filterToggle()}`;
    const transcriptNote = j.source_transcript?.available ? '기준 영상의 수집 대본도 비교에 사용했습니다.' : '기준 영상 대본이 없어 제목·태그 중심으로 비교했습니다.';
    const explanation = `<p class="research-note">${transcriptNote}</p>` + (j.truncated ? '<p class="research-note">검색 가능한 후보 표본에서 비교했습니다. 전체 수집 영상의 모든 일치 항목을 보장하지 않습니다.</p>' : '') + '<p class="research-note">점수는 제목·해시태그 등 공통 단서의 검색 순위용 점수이며, 유사 확률이나 성공 가능성이 아닙니다. 수집된 국내 쇼츠 안에서 비교하며, 영상 장면을 분석하지 않으며, 수집된 대본이 있으면 공통 낱말 비교에 사용합니다.</p>';
    $('#similar-results').innerHTML = (j.source ? sourceContext(j.source) : '') + explanation + (items.length ? `<div class="grid similar-grid" id="grid">${items.map(similarCard).join('')}</div>` : emptyBox(j.empty_reason === 'insufficient_terms' ? '비교할 제목·태그 단서가 부족합니다' : '뚜렷하게 겹치는 국내 사례가 없습니다', '수집 범위와 제목·태그·확보된 대본의 낱말 기준 결과입니다. 국내 경쟁이 없다는 뜻은 아닙니다. 기간·소재·같은 채널 조건을 넓히거나 다른 기준 영상을 골라보세요.') + '<div class="research-start"><button type="button" class="btn" data-research-reset>기준 영상 유지하고 조건 풀기</button></div>');
    markSelected();
  } catch(e) {
    if (e.name === 'AbortError' || !stillHere('similar', key) || ctrl !== S.ctrl) return;
    $('#similar-results').innerHTML = e.status === 404 ? emptyBox('아직 수집되지 않은 영상입니다', '국내·해외·릴스·틱톡 목록에서 영상을 골라 다시 시도해 주세요. 링크를 넣는 것만으로 새 영상을 수집하지는 않습니다.') : errBox(e, '비슷한 소재');
  }
}
function overseasCard(v) {
  const regions = (v.regions || []).map(x => OVERSEAS_COUNTRIES.find(c => c[0] === x)?.[1] || x).join(' · ');
  const language = overseasLanguages().find(x => x[0] === v.language)?.[1] || v.language || '미확인';
  const languageSource = {api_audio: 'YouTube 오디오 언어', api_default: 'YouTube 기본 언어', translation_detected: '제목 자동 감지', unknown: '언어 미확인'}[v.language_source] || '언어 미확인';
  const translated = v.translation_status === 'translated' && v.title_ko;
  return `<article class="overseas-card"><a class="overseas-thumb" href="https://www.youtube.com/shorts/${encodeURIComponent(v.id)}" target="_blank" rel="noopener" aria-label="${esc(v.title_ko || v.title)} · YouTube에서 열기"><img loading="lazy" src="${thumb(v.id)}" data-fb="${thumbFb(v.id)}" alt=""><span class="t-age">${age(v.pub)}</span>${durTag(v.dur)}</a><div class="overseas-body"><div class="overseas-meta"><span>${esc(regions || '시장 미확인')}에서 발견</span><span title="${esc(languageSource)}">${esc(language)} · ${esc(languageSource)}</span></div><h2>${esc(translated ? v.title_ko : v.title)}</h2>${translated ? `<p class="original-title" lang="${esc(/^[a-z]{2}$/.test(v.language) ? v.language : 'und')}">${esc(v.title)}</p>` : '<p class="translation-status">한국어 번역 준비 중 · 원문을 표시합니다</p>'}<p class="overseas-channel">${esc(v.channel_title || v.author || '')}${v.channel_country ? ` · 채널 설정 국가 ${esc(v.channel_country)}` : ''}</p><dl class="overseas-metrics"><div><dt>조회수</dt><dd>${fmt(v.views)}</dd></div><div><dt>좋아요</dt><dd>${fmt(v.likes)}</dd></div><div><dt>게시 후 시간당 평균</dt><dd>${v.vph == null ? '-' : fmt(Math.round(v.vph))}</dd></div></dl>${v.summary_ko ? `<p class="overseas-summary">${esc(v.summary_ko)}</p>` : '<p class="overseas-summary missing">번역할 설명이 없거나 번역이 준비되지 않았습니다.</p>'}<p class="research-provenance">${translated ? esc(v.translation_source || '자동 번역') : '번역 미제공'}${v.summary_ko ? ' · ' + esc(v.summary_source || '설명 발췌 번역 · 영상 내용 분석 아님') : ''}<br>지표 확인 ${age(v.updated_at || v.upd) || '미확인'} · 발견 ${age(v.discovered_at) || '미확인'}</p><div class="overseas-actions"><a class="btn primary" href="${esc(similarUrl(v.id))}" data-link>국내 유사 사례 비교</a><a class="btn" href="https://www.youtube.com/shorts/${encodeURIComponent(v.id)}" target="_blank" rel="noopener">원본 보기 ${ICON.ext}</a></div></div></article>`;
}
async function renderOverseas() {
  const view = $('#view'), key = S.key, f = { ...S.f }, ctrl = new AbortController();
  S.ctrl = ctrl; view.innerHTML = skel('script', 4);
  $('#result-line').innerHTML = filterToggle();
  try {
    const qs = new URLSearchParams({ limit: '24' });
    for (const k of ['country', 'lang', 'period', 'views', 'sort', 'page', 'q', 'topic']) if (f[k]) qs.set(k, f[k]);
    const j = await api('overseas?' + qs, ctrl.signal);
    if (!stillHere('overseas', key) || ctrl !== S.ctrl) return;
    const items = j.items || [], meta = j.meta || {};
    S.overseasMeta = meta; S.overseasFilters = j.filters || {}; renderStatusStrip();
    const activeFilter = document.activeElement?.closest('#filters select')?.id;
    renderFilters();
    if (activeFilter) document.getElementById(activeFilter)?.focus({ preventScroll: true });
    $('#result-line').innerHTML = `<h2 class="rl-h"><b>${fmtFull(j.total || 0)}</b>개 해외 쇼츠</h2>${f.q ? `<button type="button" class="chip-x" data-clear="q">${esc(f.q)} 검색 해제</button>` : ''}${filterToggle()}`;
    const collection = `<div class="overseas-notice"><p><strong>발견 시장과 영상 언어는 다릅니다.</strong> 시장은 검색·발견 지역이며 제작자의 국적이 아닙니다. 언어는 제공된 메타데이터 또는 제목 감지 기준입니다.</p><p>${esc(meta.coverage_note || '선택한 해외 시장의 수집 표본이며 전체 인기 순위가 아닙니다.')} ${meta.last_success ? '마지막 수집 ' + age(meta.last_success) + '.' : '아직 완료된 수집 기록이 없습니다.'}</p></div>`;
    const status = meta.stale ? '<p class="research-note" role="status">마지막 해외 수집이 24시간 이상 지났습니다. 조회수와 목록은 마지막 수집 시점 기준입니다.</p>' : meta.status && !['ok', 'success', 'ready'].includes(meta.status) ? `<p class="research-note" role="status">수집 상태: ${esc(meta.message || meta.status)} · 이미 수집된 자료는 계속 볼 수 있습니다.</p>` : '';
    const pagination = j.pages > 1 ? `<nav class="research-pagination" aria-label="해외 쇼츠 페이지">${j.page > 1 ? `<a class="btn" href="${esc(buildUrl('overseas', { ...f, page: String(j.page - 1) }))}" data-link>이전 페이지</a>` : '<span></span>'}<span>${fmtFull(j.page)} / ${fmtFull(j.pages)} 페이지</span>${j.page < j.pages ? `<a class="btn" href="${esc(buildUrl('overseas', { ...f, page: String(j.page + 1) }))}" data-link>다음 페이지</a>` : '<span></span>'}</nav>` : '';
    view.innerHTML = collection + status + (items.length ? `<div class="overseas-grid">${items.map(overseasCard).join('')}</div>${pagination}` : emptyBox('이 조건에 맞는 해외 쇼츠가 없습니다', meta.total ? '발견 시장·영상 언어·업로드 기간·조회수 조건을 넓혀보세요.' : '아직 해외 쇼츠 수집이 완료되지 않았습니다. 완료된 자료만 표시하며 임의의 예시 영상은 넣지 않습니다.') + '<div class="research-start"><button class="btn" type="button" data-research-reset>전체 조건으로 보기</button></div>');
  } catch(e) { if (e.name !== 'AbortError' && stillHere('overseas', key) && ctrl === S.ctrl) view.innerHTML = errBox(e, '해외 쇼츠'); }
}
document.addEventListener('submit', e => {
  if (e.target.id !== 'seed-form') return;
  e.preventDefault();
  const id = sourceSeed($('#seed-input').value);
  if (!id) { $('#seed-error').textContent = '쇼츠·릴스·틱톡 원본 영상 링크를 입력해 주세요. 단축 링크는 원본 링크로 바꿔 주세요.'; $('#seed-input').focus(); return; }
  go('similar', { ...S.f, seed: id });
});
document.addEventListener('click', e => {
  if (!e.target.closest('[data-research-reset]')) return;
  if (S.view === 'similar') go('similar', { ...VIEWS_META.similar.defaults, seed: S.f.seed || '' });
  else if (['reels', 'tiktok', 'overseas'].includes(S.view)) go(S.view, { ...VIEWS_META[S.view].defaults, period: '0' });
});

/* ================= 릴스 · 틱톡 =================
   외부 플랫폼 표본과 메모는 YouTube 참고함과 분리한다. API 토큰/수집 실행은 브라우저에 두지 않는다. */
function socialBookmarks(platform) {
  return store.get('socialBookmarks').filter(x => x && sourceSeed(x.id) === x.id && sourceLink(x) && (!platform || socialPlatform(x) === platform)).slice(0, 200);
}
function socialCard(v) {
  const platform = socialPlatform(v), label = socialName(platform), title = v.title_ko || v.title || v.caption || '제목 미제공';
  const link = sourceLink(v), saved = socialBookmarks(platform).find(x => x.id === v.id);
  const lang = OVERSEAS_LANGUAGES.find(x => x[0] === v.language)?.[1] || ({ ko: '한국어', es: '스페인어' }[v.language]) || v.language || '언어 미확인';
  const tags = (Array.isArray(v.tags) ? v.tags : []).slice(0, 5);
  return `<article class="overseas-card social-card" data-social-id="${esc(v.id)}"><a class="overseas-thumb social-thumb" ${link ? `href="${esc(link)}" target="_blank" rel="noopener noreferrer"` : ''} aria-label="${esc(title)} · ${label} 원본 보기">${socialThumbnail(v)}${v.dur ? durTag(Math.round(v.dur)) : ''}</a><div class="overseas-body"><div class="overseas-meta"><span>${label}</span><span>${esc(lang)}${['translation_detected', 'machine_detected_caption'].includes(v.language_source) ? ' · 캡션 자동 감지' : v.language_source === 'provider_caption_language' ? ' · 제공된 캡션 언어' : ''}</span></div><h2>${esc(title)}</h2>${v.title_ko && v.title_ko !== v.title ? `<p class="original-title">${esc(v.title || '')}</p>` : ''}<p class="translation-status">${v.title_ko ? '한국어 기계 번역' : v.language === 'ko' ? '한국어 원문' : '한국어 번역 미제공 · 원문 표시'}</p><p class="overseas-channel">${esc(v.ch_title || v.author || '작성자 미제공')} · 게시 ${socialWhen(v.pub)}</p><dl class="overseas-metrics"><div><dt>${esc(socialMetric(v))}</dt><dd>${socialNumber(v.views)}</dd></div><div><dt>좋아요</dt><dd>${socialNumber(v.likes)}</dd></div><div><dt>댓글</dt><dd>${socialNumber(v.comments)}</dd></div></dl>${v.summary_ko ? `<p class="overseas-summary">${esc(v.summary_ko)}</p><p class="research-provenance">캡션 발췌 번역 · 영상 내용 분석 아님</p>` : ''}${tags.length ? `<div class="social-tags">${tags.map(t => `<a href="${esc(buildUrl(S.view, { ...VIEWS_META[S.view].defaults, q: '#' + String(t).replace(/^#/, '') }))}" data-link>#${esc(String(t).replace(/^#/, ''))}</a>`).join('')}</div>` : ''}${v.caption ? `<details class="social-caption"><summary>원문 캡션 펼치기</summary><p>${esc(v.caption)}</p></details>` : ''}<p class="research-provenance">지표 확인 ${socialWhen(v.updated_at)} · 발견 ${socialWhen(v.discovered_at)}${v.metric_note || v.metric_scope ? '<br>' + esc(v.metric_note || v.metric_scope) : ''}</p>${saved?.note ? `<p class="social-memo"><strong>내 메모</strong> ${esc(saved.note)}</p>` : ''}<div class="overseas-actions"><a class="btn primary" href="${esc(similarUrl(v.id))}" data-link>국내 유사 사례 비교</a>${link ? `<a class="btn" href="${esc(link)}" target="_blank" rel="noopener noreferrer">원본 보기 ${ICON.ext}</a>` : ''}<button type="button" class="btn" data-social-save="${esc(v.id)}">${saved ? '저장됨 · 메모 수정' : '링크·메모 저장'}</button></div></div></article>`;
}
async function renderSocial() {
  const view = $('#view'), name = S.view, key = S.key, f = { ...S.f }, ctrl = new AbortController();
  const platform = name === 'reels' ? 'instagram' : 'tiktok', label = socialName(platform), shelf = f.saved === '1';
  S.ctrl = ctrl; view.innerHTML = skel('script', 4);
  try {
    let j;
    if (shelf) {
      let rows = socialBookmarks(platform);
      if (f.q) rows = rows.filter(x => [x.title, x.title_ko, x.caption, x.author, x.note, ...(x.tags || [])].join(' ').toLowerCase().includes(f.q.replace(/^#/, '').toLowerCase()));
      if (f.topic) rows = rows.filter(x => x.topic === f.topic);
      if (+f.views > 0) rows = rows.filter(x => x.views != null && +x.views >= +f.views);
      if (+f.period > 0) rows = rows.filter(x => x.pub && x.pub >= Date.now() / 1000 - +f.period * 86400);
      rows.sort((a, b) => f.sort === 'views' ? (b.views ?? -1) - (a.views ?? -1) : f.sort === 'recent' ? (b.pub || 0) - (a.pub || 0) : (b.saved_at || 0) - (a.saved_at || 0));
      const pages = Math.max(1, Math.ceil(rows.length / 24)), page = Math.max(1, Math.min(pages, +f.page || 1));
      j = { items: rows.slice((page - 1) * 24, page * 24), total: rows.length, pages, page, meta: S.socialMeta?.[name] || {} };
    } else {
      const qs = new URLSearchParams({ platform, limit: '24' });
      for (const k of ['q', 'period', 'topic', 'sort', 'views', 'page']) if (f[k]) qs.set(k, f[k]);
      j = await api('social?' + qs, ctrl.signal);
    }
    if (!stillHere(name, key) || ctrl !== S.ctrl) return;
    const items = j.items || [], meta = j.meta?.platforms?.[platform] ? { ...j.meta, ...j.meta.platforms[platform] } : j.meta || {};
    if (!shelf) { S.socialMeta ||= {}; S.socialMeta[name] = meta; }
    S.socialItems = items; renderStatusStrip();
    $('#result-line').innerHTML = `<h2 class="rl-h"><b>${fmtFull(j.total || 0)}</b>개 ${shelf ? '저장한 링크' : label}</h2>${f.q ? `<button type="button" class="chip-x" data-clear="q">${esc(f.q)} 검색 해제</button>` : ''}${filterToggle()}`;
    const nav = `<nav class="social-tabs" aria-label="${label} 보기"><a class="btn ${!shelf ? 'primary' : ''}" href="${esc(buildUrl(name, { ...VIEWS_META[name].defaults }))}" data-link ${!shelf ? 'aria-current="page"' : ''}>수집한 영상</a><a class="btn ${shelf ? 'primary' : ''}" href="${esc(buildUrl(name, { ...VIEWS_META[name].defaults, saved: '1' }))}" data-link ${shelf ? 'aria-current="page"' : ''}>저장한 링크 ${socialBookmarks(platform).length}</a><span class="note">링크·메모는 이 브라우저에만 저장</span></nav>`;
    const notice = `<div class="overseas-notice social-notice"><p><strong>무료 시험 수집 표본 · 전체 인기 순위가 아닙니다.</strong></p><details><summary>수집 범위·지표 읽는 법</summary><p>${esc(meta.coverage_note || '선택한 공개 계정·검색어에서 수집한 소규모 자료입니다.')} 미제공 지표는 0이 아닙니다.</p><p>${shelf ? '내용과 지표는 저장 시점 기준입니다. YouTube 참고함의 서버 저장과는 별개입니다.' : '새로고침은 저장된 자료만 다시 읽습니다. 자동 수집이나 유료 실행을 시작하지 않습니다.'}</p></details></div>`;
    const status = meta.stale ? '<p class="research-note" role="status">마지막 수집 후 시간이 지났습니다. 지표는 마지막 확인 시점의 값입니다.</p>' : meta.message && !['ok', 'success', 'ready'].includes(meta.status) ? `<p class="research-note" role="status">${esc(meta.message)}</p>` : '';

    const pagination = j.pages > 1 ? `<nav class="research-pagination" aria-label="${label} 페이지">${j.page > 1 ? `<a class="btn" href="${esc(buildUrl(name, { ...f, page: String(j.page - 1) }))}" data-link>이전 페이지</a>` : ''}<span>${fmtFull(j.page)} / ${fmtFull(j.pages)} 페이지</span>${j.page < j.pages ? `<a class="btn" href="${esc(buildUrl(name, { ...f, page: String(j.page + 1) }))}" data-link>다음 페이지</a>` : ''}</nav>` : '';
    view.innerHTML = nav + notice + status + (items.length ? `<div class="overseas-grid social-grid">${items.map(socialCard).join('')}</div>${pagination}` : emptyBox(shelf ? '이 조건에 맞는 저장한 링크가 없습니다' : '이 조건에 맞는 영상이 없습니다', shelf ? '수집한 영상에서 링크·메모 저장을 누르거나 검색 조건을 넓혀보세요.' : '수집 표본이 적거나 아직 수집이 완료되지 않았을 수 있습니다. 기간·소재·조회수 조건을 넓혀보세요.') + '<div class="research-start"><button class="btn" type="button" data-research-reset>전체 조건으로 보기</button></div>');
  } catch (e) { if (e.name !== 'AbortError' && stillHere(name, key) && ctrl === S.ctrl) view.innerHTML = errBox(e, label); }
}
function openSocialBookmark(id) {
  const item = S.socialItems?.find(x => x.id === id), old = socialBookmarks().find(x => x.id === id);
  if (!item) return;
  const d = $('#social-bookmark-dialog'); d._item = item;
  $('#social-bookmark-title').textContent = item.title_ko || item.title || '제목 미제공';
  $('#social-note').value = old?.note || ''; $('#social-bookmark-error').textContent = '';
  $('#social-bookmark-remove').hidden = !old;
  d.showModal(); $('#social-note').focus();
}
function storeSocialBookmark(remove = false) {
  const d = $('#social-bookmark-dialog'), item = d._item, rows = socialBookmarks().filter(x => x.id !== item.id);
  if (!remove && rows.length >= 200) { $('#social-bookmark-error').textContent = '링크는 200개까지 저장할 수 있습니다. 기존 링크를 지운 뒤 다시 시도해 주세요.'; return; }
  if (!remove) rows.unshift({ ...item, caption: String(item.caption || '').slice(0, 8000), note: $('#social-note').value.trim().slice(0, 500), saved_at: Date.now() });
  try { localStorage.setItem('radar.socialBookmarks', JSON.stringify(rows)); } catch { $('#social-bookmark-error').textContent = '저장 공간이 부족하거나 저장 권한이 없습니다. 메모를 복사한 뒤 다시 시도해 주세요.'; return; }
  d.close(); renderSocial().then(() => { [...document.querySelectorAll('[data-social-save]')].find(b => b.dataset.socialSave === item.id)?.focus({ preventScroll: true }); });
  toast(remove ? '이 브라우저에서 링크를 삭제했습니다' : '이 브라우저에 링크와 메모를 저장했습니다');
}
document.addEventListener('click', e => {
  const b = e.target.closest('[data-social-save]'); if (b) openSocialBookmark(b.dataset.socialSave);
  if (e.target.closest('[data-close-social]')) $('#social-bookmark-dialog').close();
  if (e.target.closest('#social-bookmark-remove')) storeSocialBookmark(true);
});
document.addEventListener('submit', e => { if (e.target.id === 'social-bookmark-form') { e.preventDefault(); storeSocialBookmark(); } });

/* ================= 라우팅 ================= */
function parseLocation() {
  const p = location.pathname.replace(/\/+$/, '') || '/';
  const qs = new URLSearchParams(location.search);
  let view = 'brief', arg = null;
  if (p === '/') view = 'brief';
  else if (p.startsWith('/c/')) { view = 'channel'; arg = decodeURIComponent(p.slice(3)); }
  else if (p.startsWith('/topic/')) { view = 'topic'; arg = decodeURIComponent(p.slice(7)); }
  else if (VIEWS_META[p.slice(1)] && !['channel', 'topic', 'brief'].includes(p.slice(1))) view = p.slice(1);
  const f = { ...VIEWS_META[view].defaults };
  for (const [k, v] of qs) if (k !== 'v') f[k] = v;
  return { view, arg, f, v: qs.get('v') };
}
function buildUrl(view, f, v, arg) {
  const base = view === 'brief' ? '/' : view === 'channel' ? '/c/' + encodeURIComponent(arg)
    : view === 'topic' ? '/topic/' + encodeURIComponent(arg) : '/' + view;
  const d = VIEWS_META[view].defaults;
  const qs = new URLSearchParams();
  for (const [k, val] of Object.entries(f)) {
    const dv = d[k] ?? (k === 'views' ? '0' : undefined);
    if (val !== '' && val !== undefined && val !== null && dv !== val) qs.set(k, val);
  }
  if (v) qs.set('v', v);
  const s = qs.toString();
  return base + (s ? '?' + s : '');
}
/* 해시태그·키워드 칸이 여는 주소(전체 쇼츠·기간 전체). 진짜 링크라 Tab·Enter·새 탭이 된다 */
const allUrl = extra => buildUrl('all', { ...VIEWS_META.all.defaults, period: '0', ...extra });
const tagUrl = t => allUrl({ tag: t });
const wordUrl = w => allUrl({ q: w });
const chUrl = id => '/c/' + encodeURIComponent(id);
function go(view, f = null, opts = {}) {
  const nf = f ?? { ...VIEWS_META[view].defaults };
  history.pushState({}, '', buildUrl(view, nf, opts.keepDetail ? S.detail : null, opts.arg));
  if (render() && !opts.keepFocus) focusTitle();
  if (!opts.keepScroll) window.scrollTo({ top: 0 });
}
/* 화면을 바꾸면 커서를 새 화면 제목(h1 tabindex=-1)으로: 화면낭독기가 바뀐 화면 이름을 읽고, 다음 Tab은 검색창부터 */
function focusTitle() { $('#page-title').focus({ preventScroll: true }); }
/* 「결과로 건너뛰기」: 필터 단추를 건너 첫 쇼츠(목록 칸 없는 화면은 본문 첫 링크·단추)로. 없으면 제목 */
function focusFirstResult() {
  const first = navItems()[0];
  const el = first ? (first.matches('a[href]') ? first : first.querySelector('a[href]'))
    : $$('#view a[href], #view button:not([disabled])').find(x => x.getClientRects().length);
  if (!el) { focusTitle(); return; }
  if (first) setCur(first);
  el.focus({ preventScroll: true });
  el.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}
function setFilter(k, v) {
  const f = { ...S.f, [k]: v };
  if (['overseas', 'reels', 'tiktok'].includes(S.view) && k !== 'page') f.page = '1';
  history.replaceState({}, '', buildUrl(S.view, f, S.detail, S.arg));
  render();
}
function navKey() { return S.view === 'topic' ? 'topic:' + S.arg : S.view; }
function viewTitle() {
  if (S.view === 'topic') return topicName(S.arg) || '소재';
  return VIEWS_META[S.view].title;
}
function viewDesc() {
  if (S.view === 'topic') return `${topicName(S.arg) || '이'} 소재로 묶인 쇼츠. 제목·해시태그·채널명을 보고 자동으로 나눕니다.`;
  return VIEWS_META[S.view].desc;
}

/* ================= 렌더 ================= */
/* 돌려주는 값: 화면(view·소재·채널)이 바뀌었는지. 첫 화면은 false(처음 열 때 커서를 옮기지 않음) */
function render() {
  const L = parseLocation();
  const key = L.view + '|' + (L.arg || '') + '|' + JSON.stringify(L.f);
  const vk = L.view + '|' + (L.arg || ''), moved = S.vk != null && S.vk !== vk;
  S.vk = vk;
  S.view = L.view; S.f = L.f; S.arg = L.arg;
  markNav();
  renderStatusStrip();
  renderToolbar();
  $('#main').dataset.view = S.view;
  $('#q').placeholder = S.view === 'map' ? '키워드로 주변 소재 찾기' : S.view === 'overseas' ? '해외 제목·한국어 번역·채널 검색' : '제목·채널·해시태그 검색';
  $('#page-title').textContent = viewTitle();
  $('#page-desc').textContent = viewDesc();
  $('#q').value = (S.view === 'map' ? L.f.focus : L.f.q) || '';
  document.title = (L.view === 'brief' ? '' : viewTitle() + ' · ') + '떡상레이더';
  closeNav();
  if (key !== S.key) {
    S.key = key;
    S.cur = null; S.curIdx = null;
    renderFilters();
    if (LIST_VIEWS.includes(L.view)) loadList(true);
    else {
      $('#result-line').innerHTML = ['status', 'brief', 'saved', 'discover', 'explore', 'focus'].includes(L.view) ? '' : filterToggle();
      if (S.ctrl) S.ctrl.abort();
      S.done = true;
      ({ brief: renderBrief, channels: renderChannels, tags: renderTags, keywords: renderKeywords, scripts: renderScripts,
        saved: renderSaved, watch: renderWatch, status: renderStatus, channel: renderChannel, discover: renderDiscover, focus: renderFocus, timing: renderTiming, map: renderMaterialMap, explore: renderExplore, similar: renderSimilar, overseas: renderOverseas, reels: renderSocial, tiktok: renderSocial })[L.view]();
    }
  }
  if (L.v !== S.detail) { if (L.v) openDetail(L.v, false, S.booted); else closeDetail(false); }
  S.booted = true;
  return moved;
}

/* 단추 묶음: 고른 단추는 aria-pressed, 묶음 이름은 role=group+aria-labelledby. 선택 상자는 label for로 이름을 붙인다 */
function seg(key, opts, cur) {
  return `<div class="seg" data-key="${key}">${opts.map(([v, l]) => { const on = String(cur ?? '') === v; return `<button type="button" data-v="${esc(v)}" class="${on ? 'on' : ''}" aria-pressed="${on}">${l}</button>`; }).join('')}</div>`;
}
function segGroup(key, label, opts, cur) {
  return `<div class="fgroup" role="group" aria-labelledby="lb-${key}"><span class="flabel" id="lb-${key}">${label}</span>${seg(key, opts, cur)}</div>`;
}
function selGroup(key, label, opts, cur) {
  return `<div class="fgroup"><label for="f-${key}">${label}</label><select class="sel" id="f-${key}" data-key="${key}">${opts.map(([v, l]) => `<option value="${esc(v)}" ${cur === v ? 'selected' : ''}>${l}</option>`).join('')}</select></div>`;
}
function topicSelect(cur) {
  const opts = [...topics()].sort((a, b) => b[2] - a[2]).map(([slug, name, n]) => [slug, `${esc(name)} (${fmt(n)})`]);
  return selGroup('topic', '소재', [['', '전체'], ...opts], cur);
}
function renderFilters() {
  const f = S.f, el = $('#filters'), v = S.view;
  if (LIST_VIEWS.includes(v)) {
    el.innerHTML = `
      ${v === 'fresh' ? '' : segGroup('period', '업로드', PERIODS, f.period || '0')}
      ${v === 'small' ? '' : segGroup('subs', '구독자', SUBS, f.subs || '')}
      ${v === 'hot' ? segGroup('hot_min', '구독자 대비', HOT_MIN, f.hot_min || '3')
        : v === 'small' ? '' : segGroup('mult', '구독자 대비', MULTS, f.mult || '')}
      ${segGroup('views', '조회수', VIEWS, f.views || '0')}
      ${segGroup('dur', '길이', DURS, f.dur || '')}
      ${v === 'topic' ? '' : topicSelect(f.topic || '')}
      ${selGroup('license', '라이선스', LICENSES, f.license || '')}
      ${selGroup('sort', '정렬', SORTS, f.sort)}`;
  } else if (['reels', 'tiktok'].includes(v)) {
    el.innerHTML = `${selGroup('period', '업로드', PERIODS, f.period || '0')}${selGroup('views', v === 'reels' ? '재생수' : '조회수', VIEWS, f.views || '0')}${selGroup('topic', '소재', [['', '전체'], ...topics().map(x => [x[0], esc(x[1])])], f.topic || '')}${selGroup('sort', '정렬', [['found', '새로 발견순'], ['recent', '최신 업로드순'], ['views', v === 'reels' ? '재생수순' : '조회수순']], f.sort || 'found')}`;
  } else if (v === 'similar') {
    el.innerHTML = `${selGroup('period', '국내 업로드', PERIODS, f.period || '0')}${selGroup('exclude_channel', '채널 범위', [['1', '같은 채널 제외'], ['0', '같은 채널 포함']], f.exclude_channel ?? '1')}${topicSelect(f.topic || '')}`;
  } else if (v === 'overseas') {
    el.innerHTML = `${selGroup('country', '발견 시장', [['', '전체 시장'], ...OVERSEAS_COUNTRIES], f.country || '')}${selGroup('lang', '영상 언어', [['', '전체 언어'], ...overseasLanguages().map(([code, name]) => [code, esc(name)])], f.lang || '')}${selGroup('period', '업로드', PERIODS.filter(x => x[0] !== '3'), f.period || '30')}${selGroup('views', '조회수', VIEWS, f.views || '0')}${selGroup('topic', '소재', [['', '전체 소재'], ...overseasTopics()], f.topic || '')}${selGroup('sort', '정렬', [['views', '조회수순'], ['recent', '최신 업로드순'], ['found', '새로 발견순'], ['vph', '게시 후 시간당 평균']], f.sort || 'views')}`;
  } else if (v === 'discover' || v === 'map') {
    el.innerHTML = `${segGroup('kind', '분석 대상', [['word', '키워드'], ['tag', '해시태그']], f.kind || 'word')}${segGroup('period', '비교 기간', [['1', '24시간'], ['2', '48시간'], ['7', '7일']], f.period || '7')}${topicSelect(f.topic || '')}`;
  } else if (v === 'timing') {
    el.innerHTML = `${segGroup('period', '업로드', [['14', '14일'], ['30', '30일'], ['90', '90일']], f.period || '30')}${topicSelect(f.topic || '')}`;
  } else if (v === 'keywords') {
    el.innerHTML = `
      ${segGroup('period', '업로드', [['7', '7일'], ['30', '30일'], ['90', '90일'], ['0', '전체']], f.period ?? '7')}
      ${segGroup('mult', '구독자 대비', [['1', '×1+'], ['3', '×3+'], ['10', '×10+']], f.mult || '3')}`;
  } else if (v === 'scripts') {
    el.innerHTML = `
      ${segGroup('sort', '정렬', [['rel', '평소 대비순'], ['mult', '구독자 대비순'], ['views', '조회수순'], ['recent', '최신순']], f.sort || 'rel')}
      ${topicSelect(f.topic || '')}`;
  } else if (v === 'watch') {
    el.innerHTML = segGroup('sort', '정렬', [['recent', '최신순'], ['rel', '평소 대비순'], ['mult', '구독자 대비순'], ['views', '조회수순']], f.sort || 'recent');
  } else if (v === 'channels') {
    el.innerHTML = `
      ${segGroup('period', '업로드', [['7', '7일'], ['30', '30일'], ['90', '90일'], ['365', '1년'], ['0', '전체']], f.period || '0')}
      ${segGroup('mult', '구독자 대비', [['1', '×1+'], ['3', '×3+'], ['10', '×10+']], f.mult || '3')}
      ${segGroup('subs', '구독자', SUBS, f.subs || '')}
      ${selGroup('sort', '정렬', [['hits', '떡상 개수'], ['best', '최고 구독자 대비'], ['views', '떡상 조회수 합'], ['subs', '구독자']], f.sort)}`;
  } else if (S.view === 'tags') {
    el.innerHTML = `
      ${segGroup('period', '업로드', [['1', '24시간'], ['7', '7일'], ['30', '30일'], ['90', '90일'], ['0', '전체']], f.period || '0')}
      ${segGroup('mult', '구독자 대비', [['0', '전체'], ['1', '×1+'], ['3', '×3+'], ['10', '×10+']], f.mult || '3')}`;
  } else if (S.view === 'channel') {
    el.innerHTML = segGroup('sort', '정렬', [['views', '조회수순'], ['recent', '최신순'], ['g24', '24시간 증가순']], f.sort || 'views');
  } else el.innerHTML = '';
}

/* ---------- 목록 ---------- */
function listQuery(offset, limit = PAGE) {
  const f = S.f, qs = new URLSearchParams({ tab: S.view === 'topic' ? 'all' : S.view, limit, offset });
  if (hiddenChs().length) qs.set('xch', hiddenChs().join(','));
  for (const k of ['period', 'subs', 'mult', 'hot_min', 'views', 'dur', 'topic', 'sort', 'q', 'tag', 'license']) if (f[k]) qs.set(k, f[k]);
  if (S.view === 'topic') qs.set('topic', S.arg);
  if (S.view === 'fresh') qs.delete('period');
  return 'videos?' + qs;
}
function skeleton(n = 12) {
  return Array.from({ length: n }, () => '<div class="card sk"><div class="thumb"></div><div class="bar"></div><div class="bar s"></div></div>').join('');
}
/* 불러오는 동안 자리표시: 화면마다 실제 모양(카드·순위 줄·칸·숫자 상자·대본 줄)을 따른다. 화면낭독기에는 「불러오는 중」 한 줄 */
const SK_SR = '<p class="sr">불러오는 중</p>';
const skRep = (n, h) => Array.from({ length: n }, () => h).join('');
function skel(kind, n) {
  if (kind === 'rank') return SK_SR + `<div class="rank">${skRep(n, '<div class="rank-row sk-row"><span class="sk bar"></span><span class="sk av"></span><span class="sk bar"></span></div>')}</div>`;
  if (kind === 'cell') return SK_SR + `<div class="tagcloud">${skRep(n, '<div class="tagcell sk-cell"><div class="sk bar m"></div><div class="sk bar"></div><div class="sk bar s"></div></div>')}</div>`;
  if (kind === 'stat') return SK_SR + `<div class="statgrid">${skRep(n, '<div class="stat sk-cell"><div class="sk bar s"></div><div class="sk bar m"></div></div>')}</div>`;
  if (kind === 'script') return SK_SR + `<div class="scripts">${skRep(n, '<div class="script sk-cell"><div class="card sk"><div class="thumb"></div></div><div><div class="sk bar m"></div><div class="sk bar"></div><div class="sk bar"></div><div class="sk bar s"></div></div></div>')}</div>`;
  if (kind === 'brief') return SK_SR + `<div class="statgrid brief-stats">${skRep(6, '<div class="stat sk-cell"><div class="sk bar s"></div><div class="sk bar m"></div></div>')}</div><div class="hrow">${skeleton(8)}</div>`;
  return SK_SR + `<div class="grid">${skeleton(n)}</div>`;
}
async function loadList(reset) {
  if (reset) {
    if (S.ctrl) S.ctrl.abort();
    S.items = []; S.offset = 0; S.done = false; S.total = null;
    $('#view').innerHTML = skel('card', 12);
    $('#result-line').innerHTML = '';
  }
  if (S.loading && !reset) return;
  S.loading = true;
  const ctrl = new AbortController(); S.ctrl = ctrl;
  try {
    const j = await api(listQuery(S.offset), ctrl.signal);
    if (ctrl !== S.ctrl) return;
    if (reset) { S.total = j.total; $('#view').innerHTML = `<div class="grid${layoutMode() === 'list' ? ' list-mode' : ''}" id="grid"></div>`; }
    S.items.push(...j.items);
    S.offset += j.items.length;
    S.done = j.items.length < PAGE;
    $('#grid').insertAdjacentHTML('beforeend', j.items.map(v => card(v)).join(''));
    resultLine();
    if (!S.items.length) emptyList();
    markSelected();
  } catch (e) {
    if (e.name === 'AbortError' || ctrl !== S.ctrl) return;
    if (reset || !S.items.length) $('#view').innerHTML = errBox(e, '쇼츠 목록');
    else { // 더 불러오기만 실패: 이미 본 카드는 두고 아래에 다시 시도 단추(자동 재시도는 멈춤)
      S.done = true;
      $('#view').insertAdjacentHTML('beforeend', errBox(e, '다음 쇼츠', 'data-retry-more', 'more-err'));
    }
  } finally {
    if (ctrl === S.ctrl) S.loading = false;
  }
}
function resultLine() {
  const f = S.f, chips = [];
  if (f.tag) chips.push(`<button class="chip-x" data-clear="tag">#${esc(f.tag)} ✕</button>`);
  if (f.q) chips.push(`<button class="chip-x" data-clear="q">"${esc(f.q)}" ✕</button>`);
  if (f.license) chips.push(`<button class="chip-x" data-clear="license">${esc(LICENSES.find(x=>x[0]===f.license)?.[1] || '라이선스')} ✕</button>`);
  if (f.ch) chips.push(`<button class="chip-x" data-clear="ch">채널 한정 ✕</button>`);
  if (f.views && f.views !== '0') chips.push(`<button class="chip-x" data-clear="views" title="눌러서 조회수 조건 해제">조회수 ${(VIEWS.find(x => x[0] === f.views) || [, fmt(f.views) + '+'])[1]} ✕</button>`);
  $('#result-line').innerHTML = `<h2 class="rl-h"><b>${fmtFull(S.total ?? S.items.length)}</b>개 쇼츠</h2>${chips.join('')}${f.q || f.tag ? focusBtn(f.q || f.tag) : ''}${hidNote()}${filterToggle()}${f.license === 'creativeCommon' ? '<p class="license-filter-note">공식 정보로 확인된 CC BY 영상만 표시합니다. 미확인 영상은 제외됩니다.</p>' : ''}`;
}
/* 필터 칸: 좁은 화면은 접힌 채 시작(.open이면 펼침). 넓은 화면은 펼친 채 시작하고, 쇼츠 목록 화면에서는 접어 둘 수 있다(.closed, 이 브라우저에 기억) */
function filtersOpen() { const el = $('#filters'); return navMq.matches ? el.classList.contains('open') : !(el.classList.contains('closed') && LIST_VIEWS.includes(S.view)); }
function filterLabel(open) { return navMq.matches ? (open ? '필터 닫기' : '필터') : (open ? '필터 접기' : '필터 펼치기'); }
function filterToggle() {
  const open = filtersOpen();
  return `<button type="button" class="btn ftoggle" data-ftoggle aria-controls="filters" aria-expanded="${open}">${filterLabel(open)}</button>`;
}
/* 0건 안내: 검색·해시태그로 좁혔으면 그걸 풀 단추를, 기간이 막혀 있으면 「기간 전체」 링크를 먼저 */
function emptyList() {
  const f = S.f;
  const wide = f.period && f.period !== '0' && S.view !== 'fresh'
    ? `<a class="btn" href="${esc(buildUrl(S.view, { ...f, period: '0' }, null, S.arg))}" data-link>기간 전체에서 ${f.q || f.tag ? '찾기' : '보기'}</a>` : '';
  let h, p, acts;
  if (f.license === 'creativeCommon') {
    h = '이 조건에서 확인된 CC BY 영상이 없습니다';
    p = '아직 라이선스를 확인하지 않은 영상은 제외됩니다. 기간이나 다른 조건을 넓혀보세요.';
    acts = wide + '<button type="button" class="btn" data-clear="license">라이선스 조건 해제</button>';
  } else if (f.q) {
    h = `「${esc(f.q)}」 검색 결과가 없습니다`;
    p = '제목·해시태그·채널명에서 찾습니다. 다른 낱말로 찾거나 업로드 기간을 넓혀 보세요.';
    acts = `<button type="button" class="btn" data-clear="q">검색어 지우기</button>${wide}`;
  } else if (f.tag) {
    h = `#${esc(f.tag)} 쇼츠가 없습니다`;
    p = '이 조건에서는 이 해시태그를 단 쇼츠가 없습니다. 업로드 기간을 넓히거나 해시태그를 풀어 보세요.';
    acts = `<button type="button" class="btn" data-clear="tag">해시태그 풀기</button>${wide}`;
  } else {
    h = '조건에 맞는 쇼츠가 없습니다';
    p = '업로드 기간을 넓히거나 구독자 대비·조회수 조건을 낮춰 보세요.';
    acts = `${wide}<button type="button" class="btn" data-reset>필터 초기화</button>`;
  }
  $('#view').innerHTML = `<div class="empty"><h2>${h}</h2><p>${p}</p><div class="acts">${acts}</div></div>`;
}
function videoLicense(v) {
  const checked = Number(v.license_checked_at), now = Date.now()/1000;
  return v.license_source === 'youtube-api' && checked > 0 && checked <= now && now-checked <= 30*86400 && ['creativeCommon','youtube'].includes(v.license) ? v.license : null;
}
function licenseBadge(v) {
  return videoLicense(v) === 'creativeCommon' ? '<span class="license-badge" title="YouTube 공식 정보로 확인한 크리에이티브 커먼즈 저작자표시 라이선스">CC BY<span class="sr"> · 크리에이티브 커먼즈 저작자표시</span></span>' : '';
}
function licenseDetail(v) {
  const license = videoLicense(v), checked = Number(v.license_checked_at);
  const title = license === 'creativeCommon' ? 'CC BY · 크리에이티브 커먼즈' : license === 'youtube' ? '표준 YouTube 라이선스' : '라이선스 미확인';
  const note = license === 'creativeCommon' ? '재사용 시 저작자·원본 출처 표시 등 라이선스 조건을 확인하세요.' : license === 'youtube' ? 'CC BY로 지정된 영상이 아닙니다.' : checked > 0 ? '현재 유효한 라이선스 정보가 없어 재확인이 필요합니다.' : '아직 공식 라이선스 정보를 확인하지 못했습니다.';
  return `<section class="video-license" aria-label="영상 라이선스"><h3>${esc(title)}</h3><p>${note}</p>${license ? `<p class="license-source">YouTube 공식 정보 · ${esc(age(checked))} 확인</p>` : ''}${license === 'creativeCommon' ? '<a href="https://support.google.com/youtube/answer/2797468?hl=ko" target="_blank" rel="noopener noreferrer">CC BY 이용 조건 안내</a>' : ''}</section>`;
}
function card(v, key, floor) {
  return `<a class="card" href="${esc(buildUrl(S.view, S.f, v.id, S.arg))}" data-id="${v.id}" data-ch="${esc(v.ch || '')}">
    <div class="thumb">
      <img loading="lazy" decoding="async" src="${thumb(v.id)}" data-fb="${thumbFb(v.id)}" alt="">
      <span class="t-age">${age(v.pub)}</span>
      ${badge(v, key, floor)}
      ${viewsTag(v.views)}
      ${durTag(v.dur)}
    </div>
    <h3 class="c-title">${licenseBadge(v)}${esc(v.title)}</h3>
    <div class="c-ch">${v.ch_avatar ? `<img loading="lazy" src="${esc(v.ch_avatar)}" alt="">` : ''}<span>${esc(v.ch_title || '')}</span><span class="subs">${v.subs != null ? '· ' + fmt(v.subs) : ''}</span></div>
    <div class="c-stats"><span class="list-primary">조회 ${fmt(v.views)}회${v.rel != null ? ` · 평소 ×${fmtMult(v.rel)}` : ''}</span>${statLine(v)}</div>
  </a>`;
}
/* 카드 아래 증가 줄: 7일·시간당 정렬이면 그 값, 아니면 24시간 증가(없으면 시간당) */
function statLine(v, sort = S.f.sort) {
  const up = (n, label) => `<span class="up">+${fmt(n)}</span><span>${label}</span>`;
  if (sort === 'g7' && v.g7 != null) return up(v.g7, '7일');
  if (sort === 'vph' && v.vph != null) return up(Math.round(v.vph), '시간당');
  if (v.g24 != null) return up(v.g24, '24시간');
  if (v.vph != null) return up(Math.round(v.vph), '시간당');
  return '';
}
function markSelected() { $$('.card').forEach(c => c.classList.toggle('sel', c.dataset.id === S.detail)); }

/* ---------- 상세 ---------- */
/* 상세를 열면 커서를 닫기 단추로(좁은 화면에서는 덮개라 뒤에 남으면 안 보임), 닫으면 연 카드로 되돌린다.
   focus=false는 주소에 v=가 있는 채로 처음 열 때(커서를 옮기지 않음) */
async function openDetail(id, push = true, focus = true) {
  const ae = document.activeElement;
  if (focus && ae && ae !== document.body && !$('#detail').contains(ae)) S.opener = ae; // 상세 안 「다른 쇼츠」·j/k로 넘길 땐 처음 연 칸을 그대로 둔다
  S.detail = id;
  if (push) history.pushState({}, '', buildUrl(S.view, S.f, id, S.arg));
  $('#app').classList.add('has-detail');
  $('#detail').setAttribute('aria-hidden', 'false');
  syncDetail();
  markSelected();
  const box = $('#detail-inner');
  const fill = html => { // 내용을 갈아 끼우면 안에 있던 커서가 사라지므로 새 닫기 단추로 다시 잡는다
    const had = focus || box.contains(document.activeElement);
    box.innerHTML = html;
    if (had) box.querySelector('[data-close]')?.focus({ preventScroll: true });
    focus = false;
  };
  fill(`<div class="d-head"><span class="label">쇼츠 분석</span><button type="button" class="close-btn" data-close aria-label="상세 닫기">${ICON.close}</button></div>
    <div class="card sk"><div class="thumb" style="max-height:62vh"></div><div class="bar"></div><div class="bar s"></div></div>`);
  try {
    const v = await api('video/' + encodeURIComponent(id));
    if (S.detail !== id) return;
    fill(detailHtml(v));
    box.scrollTop = 0; $('#detail').scrollTop = 0;
    drawChart(v.snaps, '168');
    box._v = v;
  } catch (e) {
    if (S.detail !== id) return;
    const head = `<div class="d-head"><span class="label">쇼츠 분석</span><button type="button" class="close-btn" data-close aria-label="상세 닫기">${ICON.close}</button></div>`;
    fill(head + (e.status === 404 || e.status === 400 // 400 = ID 모양이 틀린 주소(다시 해도 같음)
      ? `<div class="empty" role="alert"><h2>이 쇼츠는 수집 목록에 없습니다</h2><p>한국 쇼츠가 아니라고 판정돼 빠졌거나 주소가 잘못됐을 수 있습니다.</p>${/^[\w-]{11}$/.test(id)
        ? `<div class="acts"><a class="btn" href="https://www.youtube.com/shorts/${esc(id)}" target="_blank" rel="noopener">${ICON.ext}유튜브에서 보기</a></div>` : ''}</div>`
      : errBox(e, '쇼츠 분석', 'data-retry-detail')));
  }
}
function closeDetail(push = true) {
  const id = S.detail, ae = document.activeElement;
  const lost = !ae || ae === document.body || $('#detail').contains(ae); // 커서가 상세 안(또는 어디에도 없음)일 때만 되돌린다
  S.detail = null;
  if (push) history.pushState({}, '', buildUrl(S.view, S.f, null, S.arg));
  $('#app').classList.remove('has-detail');
  $('#detail').setAttribute('aria-hidden', 'true');
  syncDetail();
  $('#detail-inner').innerHTML = '';
  markSelected();
  if (lost && id) focusItem(id);
}
/* 닫은 쇼츠의 칸으로 커서 복귀: 처음 연 칸이 같은 쇼츠면 그 칸(브리핑은 같은 쇼츠가 여러 줄에 있음), 아니면 목록의 그 쇼츠, 없으면 처음 연 칸 */
function focusItem(id) {
  const op = S.opener?.isConnected && !$('#detail').contains(S.opener) ? S.opener : null;
  const row = op?.closest('[data-id]')?.dataset.id === id ? op.closest('[data-id]') : $(`#view [data-id="${CSS.escape(id)}"]`);
  const target = row ? (row.matches('a[href]') ? row : row.querySelector('a[href]')) : op;
  target?.focus();
}
function detailHtml(v) {
  const c = v.channel || {};
  const tags = (v.tags || '').split(' ').filter(Boolean);
  const ex = v.extra;
  return `
  <div class="d-head"><span class="label">쇼츠 분석${v.topic ? ` · <a href="/topic/${esc(v.topic)}" data-link>${esc(topicName(v.topic))}</a>` : ''}</span><button type="button" class="close-btn" data-close aria-label="상세 닫기">${ICON.close}</button></div>
  <div class="player" id="player">
    <img src="${thumb(v.id)}" data-fb="${thumbFb(v.id)}" alt="">
    <button type="button" class="play" data-play="${v.id}" aria-label="쇼츠 재생">${ICON.play}</button>
  </div>
  <h2 class="d-title">${esc(v.title)}</h2>
  <div class="d-chrow">
    <a class="d-ch" href="${esc(chUrl(v.ch))}" data-link>
      ${c.avatar ? `<img src="${esc(c.avatar)}" alt="">` : ''}
      <div><div class="nm">${esc(c.title || '')}</div><div class="sb">구독자 ${fmt(c.subs)}${c.handle ? ' · ' + esc(c.handle) : ''}</div></div>
      <span class="go">채널 분석 ›</span>
    </a>
    ${v.ch ? hideBtn(v.ch) : ''}
  </div>
  ${licenseDetail(v)}
  ${detailTiles(v, c, ex)}
  <div class="actions">
    <a class="btn primary" href="https://www.youtube.com/shorts/${v.id}" target="_blank" rel="noopener">${ICON.ext}유튜브에서 보기</a>
    ${saveBtn(v.id)}
    <a class="btn" href="/similar?seed=${encodeURIComponent(v.id)}" data-link>비슷한 소재 찾기</a>
    <button class="btn" data-copy-title>${ICON.copy}제목 복사</button>
    <button class="btn" data-copy-link="${v.id}">${ICON.link}링크 복사</button>
  </div>
  <div class="save-box" id="save-box" data-id="${esc(v.id)}">${noteBox(v.id, v.line)}</div>
  <div class="sec">
    <div class="sec-h"><h3>조회수 추이</h3><span class="seg" id="chart-range" role="group" aria-label="그래프 기간">${[['24', '24시간'], ['168', '7일'], ['672', '28일'], ['0', '전체']].map(([k, l]) => `<button type="button" data-range="${k}" class="${k === '168' ? 'on' : ''}" aria-pressed="${k === '168'}">${l}</button>`).join('')}</span></div>
    <div class="chart" id="chart"></div>
  </div>
  ${tags.length ? `<div class="sec"><h3>해시태그 <small>눌러서 같은 태그 쇼츠 보기</small></h3><div class="tags">${tags.map(t => `<a class="tag" href="${esc(tagUrl(t))}" data-link>#${esc(t)}</a>`).join('')}</div></div>` : ''}
  <div class="sec">
    <h3>대본 ${ex && ex.transcript ? `<button class="btn" style="padding:3px 9px;font-size:.75rem" data-copy-transcript>${ICON.copy}복사</button>` : ''}</h3>
    ${ex && ex.transcript ? `<div class="transcript">${esc(ex.transcript)}</div>`
      : `<p class="desc-note" id="x-note">${ex ? subNote(v.xq) : extraNote(v.xq)}</p>`}
  </div>
  ${ex && ex.comments && ex.comments.length ? `<div class="sec"><h3>인기 댓글 <small>${ex.ccount != null ? '전체 ' + fmtFull(ex.ccount) + '개' : ''}</small></h3>
    <div class="comments">${ex.comments.map(cm => `<div class="cm"><div class="a">${esc(cm.a || '')}${cm.l ? ' · 좋아요 ' + fmt(cm.l) : ''}</div>${esc(cm.t)}</div>`).join('')}</div></div>` : ''}
  ${v.more && v.more.length ? `<div class="sec"><h3>이 채널의 다른 쇼츠 <small>조회수순</small></h3><div class="minis">${v.more.map(m => `
    <a class="mini" href="${esc(buildUrl(S.view, S.f, m.id, S.arg))}" data-id="${m.id}"><div class="thumb"><img loading="lazy" src="${thumb(m.id)}" data-fb="${thumbFb(m.id)}" alt="${esc(m.title || '')}">
      ${badge(m, 'rel', 1)}<span class="t-views"><span class="sr">조회수 </span>${fmt(m.views)}</span></div></a>`).join('')}</div></div>` : ''}`;
}
/* 대본이 아직 없는 쇼츠: 수집 대기 순번·재시도 시각·대상이 아닌 이유(serve.db xq, export.extras_plan) */
const X_RULE = '대본·댓글은 게시 60일 안 쇼츠 중 평소 대비나 구독자 대비가 ×3 이상(조회수 1만+)이거나 조회수 30만 이상인 것에서 모읍니다.';
const xWhen = ts => new Date(ts * 1000).toLocaleString('ko-KR', { month: 'long', day: 'numeric', hour: 'numeric', minute: '2-digit' });
function xEta(q) {
  const per = q.per_run || 30, every = q.every_h || 2, runs = Math.ceil(q.pos / per), h = runs * every;
  return runs === 1 ? `다음 수집(${every}시간 안)에 들어옵니다` : `지금 순서라면 약 ${h < 24 ? h + '시간' : Math.round(h / 24) + '일'} 뒤 들어옵니다`;
}
function extraNote(q) {
  if (!q) return X_RULE;
  if (q.pos) {
    const per = q.per_run || 30, every = q.every_h || 2;
    return `${q.why === 'err' ? '지난번엔 유튜브에서 가져오지 못해 다시 시도합니다. ' : ''}대본·댓글 수집 대기 <b>${fmtFull(q.pos)}번째</b>입니다. 평소 대비가 높은 쇼츠부터 ${every}시간마다 ${per}개씩 모으니, ${xEta(q)}.`;
  }
  if (q.why === 'err') return `지난번 시도에서 유튜브가 대본을 내주지 않았습니다(요청 제한 등).${q.retry ? ` ${xWhen(q.retry)} 이후 다시 시도합니다.` : ''}`;
  if (q.why === 'old') return '게시 60일이 지난 쇼츠라 대본·댓글을 모으지 않습니다.';
  if (q.why === 'views') return '조회수 1만 회 미만 쇼츠라 대본·댓글을 모으지 않습니다. 1만 회를 넘기면 수집 대기열에 들어갑니다.';
  if (q.why === 'score') return '평소 대비·구독자 대비가 모두 ×3 미만이고 조회수 30만 미만이라 대본·댓글을 모으지 않습니다.';
  return X_RULE;
}
/* 댓글은 모았는데 대본이 없는 쇼츠: 「자막 없음」(유튜브가 한국어 자막을 안 줌)과 「못 가져옴」(xq why='sub', 대본만 다시 받음)을 구분 */
function subNote(q) {
  if (!q || q.why !== 'sub') return '이 쇼츠는 유튜브에 한국어 자막(자동 자막 포함)이 없습니다.';
  const base = '한국어 자막은 있는데 유튜브 요청 제한으로 대본을 아직 못 받았습니다. 댓글·좋아요는 모았습니다.';
  if (q.pos) return `${base} 대본만 다시 받는 순서 <b>${fmtFull(q.pos)}번째</b>, ${xEta(q)}.`;
  if (q.retry) return `${base} ${xWhen(q.retry)} 이후 다시 받습니다.`;
  return base;
}
/* 상세 지표 타일: 값이 있는 것만 우선순위대로 최대 6칸. 빈 칸("-")은 만들지 않는다.
   조회수·게시·게시 후 시간당은 늘 계산되므로 최소 3칸. */
function detailTiles(v, c, ex) {
  const T = [];
  const tile = (k, val, sub = '', { cls = '', title = '' } = {}) =>
    T.push(`<div class="tile"${title ? ` title="${esc(title)}"` : ''}><div class="k">${k}</div><div class="v num${cls ? ' ' + cls : ''}">${val}</div>${sub ? `<div class="s num">${sub}</div>` : ''}</div>`);
  const rank = v.ch_rank != null && v.ch_n > 1 ? `${fmtFull(v.ch_n)}개 중 ${fmtFull(v.ch_rank)}위` : '';
  tile('조회수', fmt(v.views), fmtFull(v.views));
  const nw = t => `<span class="nw">${t}</span>`;
  if (v.rel != null) tile('평소 대비', '×' + fmtMult(v.rel), nw(`평소 ${fmt(c.med_views)}회`) + (rank ? ' ' + nw(rank) : ''), { cls: v.rel >= 1 ? 'acc' : '', title: METRIC.rel.how });
  else if (rank) tile('채널 안 순위', fmtFull(v.ch_rank) + '위', `수집 쇼츠 ${fmtFull(v.ch_n)}개 중 · 조회수`, { title: '이 채널에서 모은 쇼츠 사이 조회수 순위' });
  if (v.mult != null) tile('구독자 대비', '×' + fmtMult(v.mult), `구독자 ${fmt(c.subs)}명`, { cls: v.rel == null && v.mult >= 1 ? 'acc' : '', title: METRIC.mult.how });
  T.push(`<div class="tile"><div class="k">게시</div><div class="v" style="font-size:.9375rem">${age(v.pub)}</div><div class="s num">${dur(v.dur)} · ${new Date(v.pub * 1000).toLocaleDateString('ko-KR')}</div></div>`);
  if (v.g24 != null) tile('24시간 증가', '+' + fmt(v.g24));
  if (v.g7 != null) tile('7일 증가', '+' + fmt(v.g7));
  if (v.vph != null) tile('최근 시간당', '+' + fmt(Math.round(v.vph)), '마지막 두 측정 사이');
  const hrs = Math.max(1, ((v.upd || Date.now() / 1000) - v.pub) / 3600);
  if (v.views != null && v.pub) tile('게시 후 시간당', fmt(Math.round(v.views / hrs)), `${hrs < 48 ? Math.round(hrs) + '시간' : Math.round(hrs / 24) + '일'} 평균`);
  if (ex && ex.likes != null) tile('좋아요', fmt(ex.likes), ex.ccount != null ? `댓글 ${fmt(ex.ccount)}` : '');
  const shown = T.slice(0, 6);
  return `<div class="tiles n${shown.length}">${shown.join('')}</div>`;
}
function saveBtn(id) {
  const on = isSaved(id);
  return `<button class="btn${on ? ' on' : ''}" data-save="${esc(id)}" aria-pressed="${on}">${on ? ICON.starOn + '참고함에 담김' : ICON.star + '참고함 담기'}</button>`;
}
/* 참고함 메모 입력(상세 패널·참고함 화면 공용). 담긴 쇼츠에만 보인다 */
function noteForm(id, note, { cancel = false, line = '' } = {}) {
  const fid = 'note-' + id;
  return `<form class="note-form" data-note-form="${esc(id)}">
    <label for="${fid}">왜 담았나요 <small>메모</small></label>
    <div class="note-row"><input id="${fid}" name="note" maxlength="${NOTE_MAX}" value="${esc(note)}" placeholder="예: 첫 문장이 질문형, 3초에 반전" autocomplete="off" enterkeyhint="done">
      <button class="btn">메모 저장</button>${cancel ? '<button type="button" class="btn" data-note-cancel>취소</button>' : ''}</div>
    ${line ? `<p class="note-line">대본 첫 줄: <q>${esc(line)}</q></p>` : ''}
  </form>`;
}
function noteBox(id, line = '') {
  const it = savedGet(id);
  return it ? noteForm(id, it.note, { line: it.line || line }) : '';
}
/* 참고함 상태가 바뀌면(서버 연결·토큰 오류) 메뉴 수·열려 있는 상세의 담기 단추·메모를 다시 그린다 */
function refreshSaveUi() {
  navCounts();
  const b = $('#detail-inner [data-save]');
  if (b) b.outerHTML = saveBtn(b.dataset.save);
  const sb = $('#save-box');
  if (sb) sb.innerHTML = noteBox(sb.dataset.id, $('#detail-inner')._v?.line);
}
function watchBtn(cid) {
  const on = isWatched(cid);
  return `<button class="btn${on ? ' on' : ''}" data-watch="${esc(cid)}" aria-pressed="${on}">${on ? ICON.markOn + '찜한 채널' : ICON.mark + '채널 찜'}</button>`;
}
function niceStep(raw) {
  if (!(raw > 0)) return 1;
  const p = 10 ** Math.floor(Math.log10(raw)), f = raw / p;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p;
}
function drawChart(snaps, range) {
  const el = $('#chart'); if (!el) return;
  let pts = (snaps || []).map(([t, v]) => [t, v]);
  if (range !== '0' && pts.length) { const cut = pts[pts.length - 1][0] - Number(range) * 3600; pts = pts.filter(p => p[0] >= cut); }
  if (pts.length < 2) {
    el.innerHTML = `<div class="chart-empty">측정 ${pts.length}회 — 두 번 이상 측정되면 그래프가 그려집니다</div>`;
    return;
  }
  /* 뷰박스 너비를 실제 너비로 맞춰 글자가 가로로 늘어나지 않게 한다 */
  const W = Math.max(240, Math.round(el.clientWidth || 380)), H = 150, P = { l: 4, r: 4, t: 14, b: 20 };
  const t0 = pts[0][0], t1 = pts[pts.length - 1][0];
  let v0 = Math.min(...pts.map(p => p[1])), v1 = Math.max(...pts.map(p => p[1]));
  if (v1 === v0) { v1 += 1; v0 = Math.max(0, v0 - 1); }
  /* y축 눈금: 딱 떨어지는 간격(1·2·5×10ⁿ)으로 3~5칸, 위아래를 눈금에 맞춰 넓힌다 */
  const step = Math.max(1, niceStep((v1 - v0) / 3));
  v0 = Math.max(0, Math.floor(v0 / step) * step); v1 = Math.ceil(v1 / step) * step;
  const ticks = []; for (let t = v0; t <= v1 + step / 2; t += step) ticks.push(t);
  const X = t => P.l + (t - t0) / Math.max(1, t1 - t0) * (W - P.l - P.r);
  const Y = v => P.t + (1 - (v - v0) / (v1 - v0)) * (H - P.t - P.b);
  const line = pts.map((p, i) => (i ? 'L' : 'M') + X(p[0]).toFixed(1) + ' ' + Y(p[1]).toFixed(1)).join(' ');
  const area = line + ` L${X(t1).toFixed(1)} ${H - P.b} L${X(t0).toFixed(1)} ${H - P.b} Z`;
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
      <defs><linearGradient id="cg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--accent)" stop-opacity=".22"/><stop offset="1" stop-color="var(--accent)" stop-opacity="0"/></linearGradient></defs>
      ${ticks.slice(1).map(t => `<line x1="${P.l}" x2="${W - P.r}" y1="${Y(t).toFixed(1)}" y2="${Y(t).toFixed(1)}" stroke="var(--line)" stroke-dasharray="2 3"/>`).join('')}
      <line x1="${P.l}" x2="${W - P.r}" y1="${H - P.b}" y2="${H - P.b}" stroke="var(--line)"/>
      <path d="${area}" fill="url(#cg)"/>
      <path d="${line}" fill="none" stroke="var(--accent)" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/>
      <circle id="cdot" r="3.5" fill="var(--accent)" stroke="var(--panel)" stroke-width="2" opacity="0"/>
      <text class="ax" x="${P.l}" y="${H - 5}">${dt(t0)}</text>
      <text class="ax" x="${W - P.r}" y="${H - 5}" text-anchor="end">${dt(t1)}</text>
      ${ticks.map(t => `<text class="ax ay" x="${P.l}" y="${(Y(t) - 3).toFixed(1)}">${fmt(t)}</text>`).join('')}
    </svg><div class="tip" id="ctip"></div>`;
  const svg = el.querySelector('svg'), dot = el.querySelector('#cdot'), tip = el.querySelector('#ctip');
  svg.addEventListener('pointermove', e => {
    const r = svg.getBoundingClientRect();
    const tx = t0 + (e.clientX - r.left) / r.width * (t1 - t0);
    let best = pts[0]; for (const p of pts) if (Math.abs(p[0] - tx) < Math.abs(best[0] - tx)) best = p;
    dot.setAttribute('cx', X(best[0])); dot.setAttribute('cy', Y(best[1])); dot.setAttribute('opacity', 1);
    tip.style.left = (X(best[0]) / W * r.width) + 'px'; tip.style.top = (Y(best[1]) / H * r.height) + 'px';
    tip.textContent = `${dt(best[0])} · ${fmtFull(best[1])}회`; tip.style.opacity = 1;
  });
  svg.addEventListener('pointerleave', () => { dot.setAttribute('opacity', 0); tip.style.opacity = 0; });
}

/* ---------- 채널 ---------- */
async function renderChannel() {
  const view = $('#view'), key = S.key, id = S.arg;
  view.innerHTML = skel('card', 8);
  try {
    const sort = S.f.sort || 'mult';
    const c = await api('channel/' + encodeURIComponent(id) + '?sort=' + sort);
    if (!stillHere('channel', key)) return;
    $('#page-title').textContent = c.title || '채널';
    $('#page-desc').textContent = `수집된 쇼츠 ${fmtFull(c.n)}개 · 떡상(구독자 대비 ×3 이상) ${fmtFull(c.hits)}개`;
    const hits = c.videos.filter(v => v.mult >= 3).length;
    view.innerHTML = `
      <div class="ch-head">
        ${c.avatar ? `<img src="${esc(c.avatar)}" alt="">` : ''}
        <div><h2>${esc(c.title)}</h2><div class="meta">${c.handle ? esc(c.handle) + ' · ' : ''}구독자 ${fmtFull(c.subs)}명${c.subs_g7 != null ? ` · 7일 ${c.subs_g7 >= 0 ? '+' : ''}${fmt(c.subs_g7)}` : ''}</div>
          <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap">${watchBtn(c.id)}${hideBtn(c.id)}<a class="btn" href="https://www.youtube.com/channel/${esc(c.id)}/shorts" target="_blank" rel="noopener">${ICON.ext}유튜브 채널</a></div>
          <p class="ch-hid" id="ch-hid"${isHidden(c.id) ? '' : ' hidden'}>숨긴 채널입니다. 떡상 쇼츠·브리핑·대본 모음·채널 순위에서 빠져 있고, 이 화면에서만 봅니다.</p></div>
        <div class="ch-stats">
          <div><div class="k">수집 쇼츠</div><div class="v num">${fmtFull(c.n)}</div></div>
          <div><div class="k">구독자 대비 ×3+</div><div class="v num">${fmtFull(hits)}</div></div>
          <div><div class="k">최고 구독자 대비</div><div class="v num" style="color:var(--accent-text)">×${fmtMult(c.best)}</div></div>
          <div><div class="k">평소 조회수(중간값)</div><div class="v num">${fmt(c.med_views)}</div></div>
        </div>
      </div>
      <div class="grid" id="grid">${c.videos.map(v => card({ ...v, ch_title: c.title, ch_avatar: c.avatar }, 'rel', 1)).join('')}</div>`;
    S.items = c.videos;
    markSelected();
  } catch (e) {
    if (!stillHere('channel', key)) return;
    if (e.status !== 404 && e.status !== 400) { view.innerHTML = errBox(e, '채널'); return; }
    // 없는 채널: 막다른 길 대신 떡상 채널 순위로, 유튜브 채널 ID 모양이면 유튜브에서도 열 수 있게. 정렬 필터는 쓸 데가 없어 숨김
    $('#filters').innerHTML = ''; $('#result-line').innerHTML = '';
    view.innerHTML = `<div class="empty" role="alert"><h2>이 채널은 수집 목록에 없습니다</h2><p>한국 쇼츠 채널이 아니라고 판정돼 빠졌거나 주소가 잘못됐을 수 있습니다.</p>
      <div class="acts"><a class="btn" href="/channels" data-link>떡상 채널 보기</a>${/^UC[\w-]{22}$/.test(id) ? `<a class="btn" href="https://www.youtube.com/channel/${esc(id)}/shorts" target="_blank" rel="noopener">${ICON.ext}유튜브에서 보기</a>` : ''}</div></div>`;
  }
}

/* ---------- 채널 랭킹 ---------- */
async function renderChannels() {
  const view = $('#view'), key = S.key;
  view.innerHTML = skel('rank', 10);
  const f = S.f, qs = new URLSearchParams({ period: f.period ?? '30', mult: f.mult || '3', sort: f.sort || 'hits' });
  if (f.subs) qs.set('subs', f.subs);
  try {
    const j = await api(withHide('channels?' + qs));
    if (!stillHere('channels', key)) return;
    setHidNote();
    if (!j.items.length) { view.innerHTML = '<div class="empty"><h2>해당 조건의 채널이 없습니다</h2><p>기간을 넓히거나 떡상 기준을 낮춰 보세요.</p></div>'; return; }
    view.innerHTML = `<div class="rank">
      <div class="rank-row rank-head"><span class="no">#</span><span></span><span>채널</span><span class="c hide-m">구독자</span><span class="c">떡상</span><span class="c hide-m">최고 구독자 대비</span><span></span></div>
      ${j.items.map((c, i) => `<a class="rank-row" href="${esc(chUrl(c.id))}" data-link data-ch="${esc(c.id)}">
        <span class="no">${i + 1}</span>
        ${c.avatar ? `<img class="av" loading="lazy" src="${esc(c.avatar)}" alt="">` : '<span></span>'}
        <div style="min-width:0"><div class="nm">${esc(c.title)}</div><div class="hd"><span class="hd-h">${c.handle ? esc(c.handle) + ' · ' : ''}</span><span class="hd-s"><span class="nw">구독자 ${fmt(c.subs)}</span> · </span><span class="nw">수집 ${fmtFull(c.total)}개</span></div></div>
        <div class="c num hide-m">${fmt(c.subs)}</div>
        <div class="c num"><b>${fmtFull(c.hits)}</b><small class="u">개</small></div>
        <div class="c num hide-m" style="color:var(--accent-text);font-weight:700">×${fmtMult(c.best)}</div>
        ${c.top_vid ? `<img class="tv" loading="lazy" src="${thumb(c.top_vid)}" data-fb="${thumbFb(c.top_vid)}" alt="">` : '<span></span>'}
      </a>`).join('')}</div>`;
  } catch (e) { if (stillHere('channels', key)) view.innerHTML = errBox(e, '채널 순위'); }
}

/* ---------- 해시태그 ---------- */
async function renderTags() {
  const view = $('#view'), key = S.key;
  view.innerHTML = skel('cell', 12);
  const qs = new URLSearchParams({ period: S.f.period ?? '7', mult: S.f.mult ?? '3' });
  try {
    const j = await api('tags?' + qs);
    if (!stillHere('tags', key)) return;
    if (!j.items.length) { view.innerHTML = '<div class="empty"><h2>모인 해시태그가 아직 적습니다</h2><p>기간을 넓히거나 떡상 기준을 낮춰 보세요.</p></div>'; return; }
    view.innerHTML = `<div class="tagcloud">${j.items.map(t => `<a class="tagcell" href="${esc(tagUrl(t.tag))}" data-link>
      <div class="tg">#${esc(t.tag)}</div>
      <div class="st num">쇼츠 ${fmtFull(t.n)}개 · 구독자 대비 평균 ×${fmtMult(t.avg_mult)} · 최고 ×${fmtMult(t.best)}</div>
      <div class="st num">조회수 합 ${fmt(t.views)}</div></a>`).join('')}</div>`;
  } catch (e) { if (stillHere('tags', key)) view.innerHTML = errBox(e, '해시태그'); }
}

/* ---------- 공통 ---------- */
/* 오류 화면: 서버 원문(e.message)은 보이지 않고 무엇이 안 됐는지·할 일만. 원문은 개발자 도구 콘솔에 남긴다.
   retry: data-retry(지금 화면 다시) | data-retry-more(목록 다음 쪽) | data-retry-detail(상세) */
const josa = (w, a, b) => { const c = w.charCodeAt(w.length - 1) - 0xAC00; return w + (c >= 0 && c < 11172 && c % 28 ? a : b); };
function errBox(e, what = '이 화면', retry = 'data-retry', cls = '') {
  console.warn('[떡상레이더]', what, e?.status, e?.message);
  const net = e?.status === 0;
  const h = net ? '서버에 연결하지 못했습니다' : josa(what, '을', '를') + ' 불러오지 못했습니다';
  const p = net ? '인터넷 연결을 확인한 뒤 다시 시도해 주세요.'
    : e?.status >= 500 ? '서버가 잠시 응답하지 못했습니다. 잠시 뒤 다시 시도해 주세요.' : '잠시 뒤 다시 시도해 주세요.';
  return `<div class="empty err ${cls}" role="alert"><h2>${h}</h2><p>${p}</p><div class="acts"><button type="button" class="btn" ${retry}>다시 시도</button></div></div>`;
}
function emptyBox(h, p) { return `<div class="empty"><h2>${h}</h2><p>${p}</p></div>`; }
function stillHere(view, key) { return S.view === view && S.key === key; }

/* ---------- 오늘의 브리핑 ---------- */
async function renderBrief() {
  const view = $('#view'), key = S.key;
  view.innerHTML = skel('brief');
  try {
    const [j] = await Promise.all([api(withHide('briefing')), metaReady]);
    if (!stillHere('brief', key)) return;
    setHidNote();
    const st = j.stats;
    const stat = (k, v, s, href) => { const tg = href ? 'a' : 'div'; return `<${tg} class="stat"${href ? ` href="${href}" data-link` : ''}><div class="k">${k}</div><div class="v num">${fmtFull(v)}</div>${s ? `<div class="s">${s}</div>` : ''}</${tg}>`; };
    // 「더 보기」가 여러 개라 화면낭독기 링크 목록에서도 구분되게 대상 이름을 붙인다(보이는 글자는 그대로)
    const more = (href, what) => `<a class="more" href="${href}" data-link>더 보기<span class="sr">: ${what}</span></a>`;
    const row = (title, sub, href, items, key) => items.length ? `
      <section class="bsec">
        <div class="bsec-h"><h2>${title}</h2><span>${sub}</span>${more(href, title)}</div>
        <div class="hrow">${items.map(v => card(v, key)).join('')}</div>
      </section>` : '';
    const maxHits = Math.max(1, ...j.topics.map(t => t.hits || 0));
    const mv = j.min_views ? ` · 조회 ${fmt(j.min_views)}+` : '';
    // 수집 첫날에는 「24시간 새로 발견」이 수집한 쇼츠 수와 같아 버그처럼 보인다(수집 현황과 같은 규칙) → 하루 동안은 채널 수
    const firstDay = S.meta?.since && S.meta.channels != null && j.now - S.meta.since < 86400;
    view.innerHTML = `
      <div class="statgrid brief-stats">
        ${stat('이번 주 떡상', st.hits_7d, '7일 · 구독자 대비 ×3+' + mv, '/hot?period=7')}
        ${stat('이번 주 대박', st.mega_7d, '7일 · 구독자 대비 ×10+' + mv, '/hot?period=7&hot_min=10')}
        ${stat('작은 채널 대박', st.small_30d, '30일 · 구독 1만 미만 · ×10+' + mv, '/small')}
        ${stat('24시간 안 업로드', st.pub_24h, '갓 올라온 쇼츠', '/fresh')}
        ${firstDay ? stat('수집한 채널', S.meta.channels, '한국 쇼츠를 올린 채널', '/channels') : stat('24시간 새로 발견', st.new_24h, '수집기가 처음 잡은 쇼츠')}
        ${stat('수집한 쇼츠', st.videos, j.built_at ? '데이터 갱신 ' + age(j.built_at, j.now) : '', '/all?period=0')}
      </div>
      ${j.built_at ? `<p class="brief-fresh" aria-hidden="true">데이터 갱신 ${age(j.built_at, j.now)}</p>` : ''}
      ${row(j.top_days === 7 ? '이번 주 떡상 TOP' : '최근 30일 떡상 TOP', j.top_sort === 'rel' ? '평소 대비순' : '구독자 대비순', '/hot?period=' + j.top_days + (j.top_sort === 'rel' ? '' : '&sort=mult'), j.top, j.top_sort === 'rel' ? 'rel' : 'mult')}
      ${row('지금 빠르게 크는 쇼츠', j.fast_mode === 'g24' ? '24시간 증가순' : '올라온 뒤 시간당 조회수순', j.fast_mode === 'g24' ? '/rising' : '/fresh?sort=views', j.fast, null)}
      ${row('작은 채널 대박', '구독 1만 미만' + mv + ' · 구독자 대비순', '/small', j.small, 'mult')}
      <div class="brief-cols" id="brief-focus" hidden></div>
      <div class="brief-cols">
        <section class="panel">
          <h2>소재별 떡상 <small>최근 30일 · 구독자 대비 ×3+ 개수</small></h2>
          <div class="tbars">${j.topics.map(t => `
            <a class="tbar" href="/topic/${esc(t.topic)}" data-link>
              <span class="nm">${esc(topicName(t.topic) || t.topic)}</span>
              <span class="track"><i style="width:${((t.hits || 0) / maxHits * 100).toFixed(1)}%"></i></span>
              <span class="ct num">${fmtFull(t.hits || 0)}<small>/${fmtFull(t.n)}</small></span>
            </a>`).join('')}</div>
        </section>
        <section class="panel">
          <h2>떡상 채널 ${more('/channels', '떡상 채널')}</h2>
          <div class="mini-rank">${j.channels.map((c, i) => `
            <a class="mr" href="${esc(chUrl(c.id))}" data-link data-ch="${esc(c.id)}">
              <span class="no">${i + 1}</span>
              ${c.avatar ? `<img loading="lazy" src="${esc(c.avatar)}" alt="">` : '<span class="av"></span>'}
              <span class="nm">${esc(c.title)}<small>구독자 ${fmt(c.subs)}</small></span>
              <span class="ct num">${fmtFull(c.hits)}<small>개</small></span>
            </a>`).join('') || '<p class="note">아직 모인 채널이 없습니다.</p>'}</div>
        </section>
      </div>
      <div class="brief-cols">
        <section class="panel">
          <h2>뜨는 해시태그 ${more('/tags?period=' + j.tags_days, '뜨는 해시태그')}</h2>
          <div class="chips">${j.tags.map(t => `<a class="chip" href="${esc(tagUrl(t.tag))}" data-link>#${esc(t.tag)}<small>${t.n}</small></a>`).join('') || '<p class="note">아직 모인 해시태그가 없습니다.</p>'}</div>
        </section>
        <section class="panel">
          <h2>뜨는 키워드 ${more('/keywords?period=' + j.words_days, '뜨는 키워드')}</h2>
          <div class="chips">${j.words.map(w => `<a class="chip" href="${esc(wordUrl(w.word))}" data-link>${esc(w.word)}<small>${w.n}</small></a>`).join('') || '<p class="note">아직 모인 키워드가 없습니다.</p>'}</div>
        </section>
      </div>`;
    S.items = [...j.top, ...j.fast, ...j.small];
    markSelected();
    fillBriefFocus(key);
  } catch (e) { if (stillHere('brief', key)) view.innerHTML = errBox(e, '브리핑'); }
}

/* ---------- 뜨는 키워드 ---------- */
const KW_MIN_N = 5; // 이 낱말을 쓴 쇼츠가 이만큼은 돼야 떡상 비율을 보인다
async function renderKeywords() {
  const view = $('#view'), key = S.key;
  view.innerHTML = skel('cell', 12);
  const qs = new URLSearchParams({ period: S.f.period ?? '7', mult: S.f.mult ?? '3' });
  try {
    const j = await api('keywords?' + qs);
    if (!stillHere('keywords', key)) return;
    if (!j.items.length) { view.innerHTML = emptyBox('이 기간에는 모인 키워드가 적습니다', '기간을 넓히거나 떡상 기준을 낮춰 보세요.'); return; }
    // 비율은 이 낱말을 쓴 쇼츠가 KW_MIN_N개 이상일 때만 굵게 보인다(2개 중 2개=100%가 26개 중 18개와 같은 무게로 보이지 않게)
    view.innerHTML = `<div class="tagcloud">${j.items.map(w => {
      const few = w.n_all < KW_MIN_N, all = w.n >= w.n_all;
      const share = few ? `쓴 쇼츠 ${fmtFull(w.n_all)}개뿐(비율은 ${KW_MIN_N}개부터)`
        : all ? `쓴 쇼츠 ${fmtFull(w.n_all)}개 <b>모두</b> 떡상` : `쓴 쇼츠 ${fmtFull(w.n_all)}개 중 <b>${Math.round(w.n / w.n_all * 100)}%</b> 떡상`;
      return `<a class="tagcell${few ? ' few' : ''}" href="${esc(wordUrl(w.word))}" data-link>
      <div class="tg">${esc(w.word)}</div>
      <div class="st num">떡상 ${fmtFull(w.n)}개 · 채널 ${fmtFull(w.chs)}곳 · 구독자 대비 평균 ×${fmtMult(w.avg_mult)}</div>
      <div class="st num kw-share">${share}</div></a>`;
    }).join('')}</div>`;
  } catch (e) { if (stillHere('keywords', key)) view.innerHTML = errBox(e, '키워드'); }
}

/* ---------- 대본 모음 ---------- */
async function renderScripts() {
  const view = $('#view'), key = S.key;
  view.innerHTML = skel('script', 5);
  const qs = new URLSearchParams({ sort: S.f.sort || 'mult' });
  if (S.f.topic) qs.set('topic', S.f.topic);
  try {
    const j = await api(withHide('scripts?' + qs));
    if (!stillHere('scripts', key)) return;
    S.items = j.items;
    $('#result-line').innerHTML = `<h2 class="rl-h"><b>${fmtFull(j.items.length)}</b>개 대본 · 대본·댓글을 모은 쇼츠 ${fmtFull(j.n_all)}개</h2>${hidNote()}${filterToggle()}`;
    if (!j.items.length) { view.innerHTML = emptyBox('모인 대본이 없습니다', X_RULE + ' 평소 대비가 높은 쇼츠부터 2시간마다 30개씩 모읍니다.'); return; }
    view.innerHTML = `<div class="scripts">${j.items.map(v => `
      <article class="script" data-id="${v.id}" data-ch="${esc(v.ch || '')}">
        <div class="thumb"><img loading="lazy" src="${thumb(v.id)}" data-fb="${thumbFb(v.id)}" alt=""></div>
        <div class="sc-body">
          <h3>${licenseBadge(v)}<a class="sc-open" href="${esc(buildUrl(S.view, S.f, v.id, S.arg))}">${esc(v.title)}</a></h3>
          <div class="sc-meta num">${badge(v, undefined, 0, true)}조회수 ${fmt(v.views)} · ${esc(v.ch_title || '')} · ${age(v.pub)}${v.topic ? ' · ' + esc(topicName(v.topic)) : ''}</div>
          <p class="sc-tx">${esc(v.tx)}</p>
        </div>
        <button class="btn sc-copy" data-copy-script="${v.id}">${ICON.copy}복사</button>
      </article>`).join('')}</div>`;
    markSelected();
  } catch (e) { if (stillHere('scripts', key)) view.innerHTML = errBox(e, '대본 모음'); }
}

/* ---------- 참고함 ---------- */
/* 대본 모음처럼 한 줄에 하나: 제목·지표, 대본 첫 줄, 왜 담았나(메모). 수집 목록에서 빠진 쇼츠도 담을 때 제목으로 남긴다 */
function savedDesc() {
  return SV.mode === 'server' ? '담아 둔 쇼츠와 담은 이유. 서버에 저장돼 어느 기기에서나 같은 목록을 봅니다.'
    : '담아 둔 쇼츠와 담은 이유. 지금은 이 브라우저에만 저장됩니다.';
}
function storeBox(n) {
  if (SV.mode === 'server') {
    return `<div class="sv-store on"><p>서버에 저장 중입니다. 다른 기기에서도 같은 토큰을 등록하면 이 목록을 봅니다.</p>
      <button type="button" class="btn" data-token-off>이 기기에서 연결 끊기</button></div>`;
  }
  if (!S.meta?.notes) return '';
  return `<form class="sv-store" id="token-form">
    <p>${SV.err ? `<b class="warn">${esc(SV.err)}</b> ` : ''}서버 저장 토큰을 등록하면 어느 기기에서나 같은 참고함을 봅니다.${n ? ` 이 브라우저에 담은 ${fmtFull(n)}개도 서버로 옮깁니다.` : ''}</p>
    <div class="note-row"><label class="sr" for="token-in">서버 저장 토큰</label><input id="token-in" type="password" autocomplete="off" spellcheck="false" placeholder="서버 저장 토큰" aria-describedby="token-err">
      <button class="btn">등록</button></div>
    <p class="token-err" id="token-err" role="alert"></p>
  </form>`;
}
function savedRow(it, v) {
  const id = it.id, title = v?.title || it.title, ch = v?.ch_title || it.ch_title, line = it.line || v?.line || '';
  const meta = v ? `조회수 ${fmt(v.views)} · ${esc(ch || '')} · ${age(v.pub)} 게시` : `${esc(ch || '')}${ch ? ' · ' : ''}수집 목록에서 빠진 쇼츠`;
  return `<article class="script sv"${v ? ` data-id="${esc(id)}"` : ''} data-sv="${esc(id)}">
    <div class="thumb"><img loading="lazy" src="${thumb(id)}" data-fb="${thumbFb(id)}" alt=""></div>
    <div class="sc-body">
      <h3>${v ? licenseBadge(v) : ''}${v ? `<a class="sc-open" href="${esc(buildUrl(S.view, S.f, id, S.arg))}">${esc(title || '제목 없음')}</a>` : esc(title || '제목 없음')}</h3>
      <div class="sc-meta num">${v ? badge(v, 'rel', 0, true) : ''}${meta} · ${age(Math.floor(it.t / 1000))} 담음</div>
      <dl class="sv-kv">
        <dt>첫 줄</dt><dd class="sv-line">${line ? esc(line) : '<span class="none">대본이 아직 없습니다</span>'}</dd>
        <dt>메모</dt><dd class="sv-note" data-note-wrap="${esc(id)}">${noteView(it.note)}</dd>
      </dl>
      <div class="sv-acts">
        <button type="button" class="btn" data-note-edit="${esc(id)}">${it.note ? '메모 고치기' : '메모 쓰기'}</button>
        <a class="btn" href="https://www.youtube.com/shorts/${esc(id)}" target="_blank" rel="noopener">${ICON.ext}유튜브</a>
        <button type="button" class="btn" data-unsave="${esc(id)}">참고함에서 빼기</button>
      </div>
    </div>
  </article>`;
}
const noteView = note => note ? `<span class="txt">${esc(note)}</span>` : '<span class="none">없음</span>';
/* 전체 복사: 담은 순서대로 제목·대본 첫 줄·메모·링크 */
function savedText(rows) {
  return `떡상레이더 참고함 ${rows.length}개\n\n` + rows.map(([it, v], i) => [
    `${i + 1}. ${v?.title || it.title || it.id}${v || it.ch_title ? ` (${v?.ch_title || it.ch_title}${v ? ` · 조회수 ${fmt(v.views)}` : ''})` : ''}`,
    (it.line || v?.line) ? `   첫 줄: ${it.line || v.line}` : '',
    it.note ? `   메모: ${it.note}` : '',
    `   https://www.youtube.com/shorts/${it.id}`,
  ].filter(Boolean).join('\n')).join('\n\n');
}
async function renderSaved() {
  const view = $('#view'), key = S.key;
  await SV.ready;
  if (!stillHere('saved', key)) return;
  $('#page-desc').textContent = savedDesc();
  const list = savedList();
  const localN = SV.mode === 'local' ? list.length : 0;
  if (!list.length) {
    $('#result-line').innerHTML = '';
    view.innerHTML = storeBox(0) + emptyBox('참고함이 비어 있습니다', '쇼츠를 열고 「참고함 담기」를 누르면 여기에 모입니다. 담은 이유를 메모로 남길 수 있습니다.');
    return;
  }
  view.innerHTML = skel('card', Math.min(list.length, 8));
  try {
    const ids = list.map(x => x.id), parts = [];
    for (let i = 0; i < ids.length; i += 120) parts.push(ids.slice(i, i + 120));
    const got = await Promise.all(parts.map(p => api('videos?tab=all&period=0&views=0&limit=120&ids=' + p.join(','))));
    if (!stillHere('saved', key)) return;
    const by = Object.fromEntries(got.flatMap(j => j.items).map(v => [v.id, v]));
    const rows = list.map(it => [it, by[it.id] || null]);
    S.items = rows.map(r => r[1]).filter(Boolean);
    S.saved = rows;
    $('#result-line').innerHTML = `<h2 class="rl-h"><b>${fmtFull(rows.length)}</b>개 담음 · 담은 순서 · ${SV.mode === 'server' ? '서버 저장' : '이 브라우저 저장'}</h2>
      <button type="button" class="btn sv-copyall" data-copy-saved>${ICON.copy}전체 복사</button>`;
    view.innerHTML = storeBox(localN) + `<div class="scripts" id="svlist">${rows.map(([it, v]) => savedRow(it, v)).join('')}</div>`;
    markSelected();
  } catch (e) { if (stillHere('saved', key)) view.innerHTML = errBox(e, '참고함'); }
}

/* ---------- 찜한 채널 ---------- */
async function renderWatch() {
  const view = $('#view'), key = S.key;
  const ids = store.get('watch'), hid = hiddenChs();
  const noWatch = emptyBox('찜한 채널이 없습니다', '채널 화면에서 「채널 찜」을 누르면 여기서 그 채널들의 쇼츠를 한데 봅니다.');
  if (!ids.length && !hid.length) { view.innerHTML = noWatch; $('#result-line').innerHTML = ''; return; }
  view.innerHTML = skel('card', 8);
  try {
    const sort = S.f.sort || 'recent', none = { items: [] };
    const [cj, vj, hj] = await Promise.all([ids.length ? api('chs?ids=' + ids.join(',')) : none,
      ids.length ? api(`videos?tab=all&period=0&limit=120&sort=${sort}&chs=` + ids.join(',')) : none,
      hid.length ? api('chs?ids=' + hid.join(',')) : none]);
    if (!stillHere('watch', key)) return;
    const by = Object.fromEntries(cj.items.map(c => [c.id, c])), hby = Object.fromEntries(hj.items.map(c => [c.id, c]));
    S.items = vj.items;
    // 숨긴 채널 관리: 접힌 칸(결과 줄 「숨긴 채널 N곳 빠짐」으로 오면 펼친 채). 수집 목록에서 빠진 채널도 ID로 남겨 풀 수 있게
    const hidBox = hid.length ? `<details class="hid-box" id="hidden"${location.hash === '#hidden' ? ' open' : ''}>
      <summary>숨긴 채널 <b class="num">${fmtFull(hid.length)}</b>곳 <small>떡상 쇼츠·브리핑·대본 모음·채널 순위에서 빠집니다</small></summary>
      <div class="wchs">${hid.map(id => { const c = hby[id] || { id, title: '수집 목록에 없는 채널' }; return `
        <div class="wch" data-hid="${esc(id)}">
          ${c.avatar ? `<img loading="lazy" src="${esc(c.avatar)}" alt="">` : '<span class="av"></span>'}
          <a class="nm" href="${esc(chUrl(id))}" data-link>${esc(c.title)}${c.subs != null ? `<small>구독자 ${fmt(c.subs)}</small>` : ''}</a>
          <button type="button" class="btn unhide" data-unhide="${esc(id)}" aria-label="${esc(c.title)} 숨김 풀기">숨김 풀기</button>
        </div>`; }).join('')}</div>
    </details>` : '';
    const done = () => { // 결과 줄의 「숨긴 채널 N곳 빠짐」에서 왔으면 그 칸 제목으로 커서
      const d = $('#hidden');
      if (d && location.hash === '#hidden') { d.scrollIntoView({ block: 'start' }); d.querySelector('summary').focus({ preventScroll: true }); }
    };
    if (!ids.length) { $('#result-line').innerHTML = ''; view.innerHTML = noWatch + hidBox; done(); return; }
    $('#result-line').innerHTML = `<h2 class="rl-h">채널 <b>${fmtFull(ids.length)}</b>곳 · 쇼츠 <b>${fmtFull(vj.total ?? vj.items.length)}</b>개</h2>${filterToggle()}`;
    view.innerHTML = `
      <div class="wchs">${ids.map(id => by[id]).filter(Boolean).map(c => `
        <div class="wch">
          ${c.avatar ? `<img loading="lazy" src="${esc(c.avatar)}" alt="">` : '<span class="av"></span>'}
          <a class="nm" href="${esc(chUrl(c.id))}" data-link>${esc(c.title)}<small>구독자 ${fmt(c.subs)} · 떡상 ${fmtFull(c.hits)}개</small></a>
          <button class="wx" data-unwatch="${esc(c.id)}" aria-label="${esc(c.title)} 찜 해제">${ICON.close}</button>
        </div>`).join('')}</div>
      ${hidBox}
      ${vj.items.length ? `<div class="grid" id="grid">${vj.items.map(v => card(v)).join('')}</div>` : emptyBox('수집된 쇼츠가 없습니다', '')}`;
    markSelected();
    done();
  } catch (e) { if (stillHere('watch', key)) view.innerHTML = errBox(e, '찜한 채널 쇼츠'); }
}

/* ---------- 수집 현황 ---------- */
async function renderStatus() {
  const view = $('#view'), key = S.key;
  view.innerHTML = skel('stat', 6);
  try {
    const j = await api('status');
    if (!stillHere('status', key)) return;
    const m = j.meta;
    const bandName = Object.fromEntries(SUBS);
    const maxN = Math.max(1, ...j.by_day.map(d => d.n));
    const bw = 100 / Math.max(1, j.by_day.length);
    // 수집 첫날에는 「24시간 새로 발견」이 전체 수와 같아 버그처럼 보인다 → 하루가 지나야 보인다
    const since = m.since ? new Date(m.since * 1000) : null;
    const days = since ? Math.floor((j.now - m.since) / 86400) + 1 : null;
    // 1% 아래는 반올림하면 0%가 돼 「하나도 없다」로 읽히므로 소수 한 자리
    const pct = (n, all) => { if (!all) return ''; const p = n / all * 100; return (p > 0 && p < 1 ? p.toFixed(1) : Math.round(p)) + '%'; };
    const stats = [
      ['한국 쇼츠', fmtFull(m.videos), `채널 ${fmtFull(m.channels)}개`],
      ['24시간 내 업로드', fmtFull(m.pub_24h), `전체의 ${pct(m.pub_24h, m.videos)}`],
      since && j.now - m.since >= 86400 ? ['최근 24시간 새로 발견', fmtFull(m.new_24h), '수집기가 처음 본 쇼츠'] : null,
      m.remeasured != null
        ? ['두 번 이상 재측정', fmtFull(m.remeasured), `전체의 ${pct(m.remeasured, m.videos)} · 증가량 계산 가능`]
        : ['조회수 측정 기록', fmtFull(m.snaps), ''],
      since ? ['수집 시작', `${since.getMonth() + 1}월 ${since.getDate()}일`, `${days}일째`] : null,
      ['데이터 갱신', m.built_at ? age(m.built_at, j.now) : '-', m.last_cycle ? `마지막 수집 ${age(m.last_cycle, j.now)}` : ''],
    ].filter(Boolean);
    view.innerHTML = `
      <div class="statgrid">${stats.map(([k, v, s]) => `<div class="stat"><div class="k">${k}</div><div class="v num">${v}</div>${s ? `<div class="s">${s}</div>` : ''}</div>`).join('')}</div>
      <div class="panel"><h2>업로드 날짜별 수집 쇼츠 (최근 30일) · 진한 막대 = 떡상 ×3+</h2>
        <div class="bar-chart"><svg viewBox="0 0 100 50" preserveAspectRatio="none">
          ${j.by_day.map((d, i) => `<rect x="${i * bw + bw * 0.12}" y="${50 - d.n / maxN * 46}" width="${bw * 0.76}" height="${d.n / maxN * 46}" fill="var(--line-2)"><title>${d.d} · ${d.n}개</title></rect>
            <rect x="${i * bw + bw * 0.12}" y="${50 - (d.hits || 0) / maxN * 46}" width="${bw * 0.76}" height="${(d.hits || 0) / maxN * 46}" fill="var(--accent)"><title>${d.d} · 떡상 ${d.hits}개</title></rect>`).join('')}
        </svg></div>
        <div class="note num">${j.by_day.length ? j.by_day[0].d + ' ~ ' + j.by_day[j.by_day.length - 1].d : ''}</div>
      </div>
      <div class="panel"><h2>구독자 구간별 쇼츠 수</h2>
        <div class="statgrid" style="margin:0">${j.bands.map(([k, n]) => `<div class="stat"><div class="k">${bandName[k]}</div><div class="v num">${fmtFull(n)}</div></div>`).join('')}</div>
      </div>
      <div class="panel"><h2>읽는 법</h2>
        <p class="note"><b>평소 대비</b>는 조회수 ÷ 그 채널에서 모은 쇼츠 조회수의 중간값입니다. ×5면 그 채널 평소의 5배가 나왔다는 뜻으로, 채널 힘이 아니라 그 쇼츠가 따로 터졌다는 신호입니다. 쇼츠가 5개 이상 모인 채널에만 계산합니다.<br>
        <b>구독자 대비</b>는 조회수 ÷ 채널 구독자 수입니다. ×10이면 구독자의 10배가 봤다는 뜻으로, 구독자가 아니라 쇼츠 피드 추천으로 퍼졌다는 신호입니다. 구독자가 아주 적은 채널은 이 값이 크게 부풀려 보입니다.<br>
        <b>24시간 증가</b>는 하루 사이 늘어난 조회수입니다. 수집기가 같은 쇼츠를 여러 번 재측정해 계산합니다(새 쇼츠는 3시간, 1주 이내는 8시간, 한 달 이내 떡상 쇼츠는 하루 간격).<br>
        수집은 키워드·해시태그 검색, 쇼츠 피드 연쇄, 발견된 채널의 최신·인기 쇼츠를 돌아가며 모읍니다.</p>
      </div>`;
  } catch (e) { if (stillHere('status', key)) view.innerHTML = errBox(e, '수집 현황'); }
}

/* ================= 메타 ================= */
async function loadMeta() {
  try {
    S.meta = await api('meta');
    const m = S.meta;
    const setN = (id, n) => { const el = $(id); if (el) el.textContent = n ? fmt(n) : ''; };
    setN('#nav-all', m.videos); setN('#nav-hot', m.n_hot); setN('#nav-fresh', m.n_fresh); setN('#nav-small', m.n_small); setN('#nav-scripts', m.n_extra);
    $('#side-foot').innerHTML = `쇼츠 <b class="num">${fmtFull(m.videos)}</b> · 채널 <b class="num">${fmtFull(m.channels)}</b><br>데이터 갱신 ${m.built_at ? age(m.built_at, m.now) : '-'}
      <button type="button" class="kbd-btn" data-keys>단축키 <kbd>?</kbd></button>`;
    renderStatusStrip();
    renderNavTopics();
    if (S.view === 'topic') { $('#page-title').textContent = viewTitle(); $('#page-desc').textContent = viewDesc(); document.title = viewTitle() + ' · 떡상레이더'; }
    if (LIST_VIEWS.includes(S.view) || ['scripts', 'discover', 'map', 'reels', 'tiktok', 'timing'].includes(S.view)) renderFilters();
    return true;
  } catch { $('#side-foot').textContent = '데이터를 불러오지 못했습니다'; $('#status-strip').textContent = '데이터 상태 확인 실패 · 새로고침으로 다시 시도해 주세요'; return false; }
}
function renderNavTopics() {
  const all = [...topics()].sort((a, b) => b[2] - a[2]).filter(t => t[2] > 0);
  const open = localStorage.getItem('radar.topicsOpen') === '1';
  const cur = S.view === 'topic' ? S.arg : null;
  const shown = open ? all : all.filter((t, i) => i < TOPIC_SHOW || t[0] === cur);
  $('#nav-topics').innerHTML = shown.map(([slug, name, n]) =>
    `<a href="/topic/${esc(slug)}" data-link data-nav="topic:${esc(slug)}"><span class="tdot"></span><span>${esc(name)}</span><em>${fmt(n)}</em></a>`).join('');
  const more = $('#nav-more');
  more.hidden = all.length <= TOPIC_SHOW;
  more.textContent = open ? '접기' : `모두 보기 ${all.length}`;
  more.setAttribute('aria-expanded', String(!!open)); // 소재 목록을 펼치고 접는 단추
  markNav();
}
function markNav() {
  const k = navKey();
  $$('#nav a').forEach(a => { const on = a.dataset.nav === k; a.classList.toggle('on', on); if (on) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
}
function navCounts() {
  const s = savedList().length, w = store.get('watch').length;
  $('#nav-saved').textContent = s ? s : '';
  $('#nav-watch').textContent = w ? w : '';
  $('#nav-explore').textContent = savedSearches().length || '';
  const nf = $('#nav-focus'); if (nf) nf.textContent = FOCUS.terms?.size || '';
}

/* ================= 탐색 작업실 ================= */
function localPref(key, fallback) { try { return localStorage.getItem('radar.' + key) || fallback; } catch { return fallback; } }
function putPref(key, value) { try { localStorage.setItem('radar.' + key, value); return true; } catch { toast('설정을 저장할 수 없습니다. 브라우저 저장 권한을 확인해 주세요.'); return false; } }
function layoutMode() { return localPref('layout', 'card') === 'list' ? 'list' : 'card'; }
function syncThemeButton() {
  const dark = document.documentElement.dataset.theme === 'dark', b = $('#theme-toggle');
  b.textContent = dark ? '라이트 모드' : '차콜 모드';
  b.setAttribute('aria-pressed', String(dark));
  b.setAttribute('aria-label', dark ? '라이트 모드로 전환' : '차콜 모드로 전환');
}
function renderStatusStrip() {
  if (['reels', 'tiktok'].includes(S.view)) {
    const m = S.socialMeta?.[S.view];
    $('#status-strip').innerHTML = `<span class="status-main">${socialName(S.view === 'reels' ? 'instagram' : 'tiktok')} · 무료 시험 수집</span><span class="status-meta">${m ? '수집 ' + fmtFull(m.total || 0) + '개 · 마지막 수집 ' + esc(socialWhen(m.last_success || m.updated_at)) : '수집 현황 확인 중'}</span>`; return;
  }
  if (S.view === 'overseas') {
    const m = S.overseasMeta;
    $('#status-strip').innerHTML = m ? `<span class="status-main">해외 수집 <b>${m.last_success ? age(m.last_success) : '첫 수집 대기'}</b></span><span class="status-meta">해외 쇼츠 <b>${fmt(m.total)}</b> · 한국어 번역 <b>${fmt(m.translated)}</b></span>` : '<span class="status-main">해외 수집 현황 확인 중</span>';
    return;
  }
  const m = S.meta; if (!m) return;
  const when = m.built_at ? age(m.built_at) : '시각 미확인';
  $('#status-strip').innerHTML = `<span class="status-main">데이터 갱신 <b>${esc(when)}</b></span><span class="status-meta">쇼츠 <b>${fmt(m.videos)}</b> · 채널 <b>${fmt(m.channels)}</b></span><a href="/status" data-link>수집 현황 보기</a>`;
}
function renderToolbar() {
  const el = $('#view-toolbar'), list = LIST_VIEWS.includes(S.view), research = ['similar', 'overseas', 'reels', 'tiktok'].includes(S.view);
  el.hidden = !list && !research;
  if (research) { el.innerHTML = '<div class="explore-actions"><button type="button" class="btn" data-research-reset>조건 초기화</button><button type="button" class="btn" data-save-search>이 조건 저장</button></div>'; return; }
  el.innerHTML = list ? `<div class="view-switch" role="group" aria-label="목록 보기 방식"><button type="button" data-layout="card" aria-pressed="${layoutMode() === 'card'}">카드</button><button type="button" data-layout="list" aria-pressed="${layoutMode() === 'list'}">목록</button></div><div class="explore-actions"><button type="button" class="btn" data-export-csv title="지금 조건·정렬 그대로 위에서 ${fmtFull(CSV_MAX)}개까지 엑셀용 CSV로 받습니다">CSV 받기</button><button type="button" class="btn" data-reset>조건 초기화</button><button type="button" class="btn" data-save-search>이 조건 저장</button></div>` : '';
}
const SEARCH_FILTER_KEYS = ['period', 'subs', 'mult', 'hot_min', 'views', 'dur', 'topic', 'sort', 'q', 'tag', 'seed', 'exclude_channel', 'country', 'lang', 'saved', 'kind', 'focus', 'term', 'other', 'license'];
function safeSearchUrl(raw) {
  try {
    if (typeof raw !== 'string' || !raw.startsWith('/') || raw.startsWith('//')) return null;
    const u = new URL(raw, location.origin);
    if (u.origin !== location.origin || !/^\/(hot|rising|fresh|small|all|similar|overseas|reels|tiktok|map|topic\/[a-z]{2,12})$/.test(u.pathname)) return null;
    const clean = new URLSearchParams();
    for (const k of SEARCH_FILTER_KEYS) { const v = u.searchParams.get(k); if (v != null) clean.set(k, v.slice(0, 200)); }
    return u.pathname + (clean.size ? '?' + clean : '');
  } catch { return null; }
}
function savedSearches() {
  return store.get('searches').filter(x => x && typeof x.id === 'string' && typeof x.name === 'string' && safeSearchUrl(x.url)).slice(0, 40);
}
function saveSearches(items) {
  try { localStorage.setItem('radar.searches', JSON.stringify(items)); navCounts(); return true; }
  catch { toast('탐색을 저장하지 못했습니다. 브라우저 저장 공간을 확인해 주세요.'); return false; }
}
function searchSummary(raw) {
  const u = new URL(raw, location.origin), f = Object.fromEntries(u.searchParams), v = u.pathname.split('/')[1];
  const meta = VIEWS_META[v] || VIEWS_META.all, merged = { ...meta.defaults, ...f };
  const parts = [v === 'topic' ? topicName(u.pathname.split('/')[2]) || '소재' : meta.title];
  if (merged.license) parts.push('라이선스: ' + (LICENSES.find(x=>x[0]===merged.license)?.[1] || '전체'));
  if (merged.term) parts.push('소재: ' + merged.term + (merged.other ? ' + ' + merged.other : ''));
  if (merged.focus) parts.push('주변: ' + merged.focus);
  if (merged.kind === 'tag') parts.push('해시태그');
  if (merged.seed) parts.push('기준: ' + merged.seed);
  if (merged.country) parts.push('발견 시장: ' + (OVERSEAS_COUNTRIES.find(x => x[0] === merged.country)?.[1] || merged.country));
  if (merged.lang) parts.push('언어: ' + (OVERSEAS_LANGUAGES.find(x => x[0] === merged.lang)?.[1] || merged.lang));
  if (merged.q) parts.push('검색: ' + merged.q);
  if (merged.tag) parts.push('#' + merged.tag);
  if (merged.period) parts.push((PERIODS.find(x => x[0] === merged.period) || [, merged.period + '일'])[1]);
  if (merged.views && merged.views !== '0') parts.push('조회 ' + fmt(merged.views) + '+');
  if (merged.subs) parts.push('구독 ' + (SUBS.find(x => x[0] === merged.subs) || [, merged.subs])[1]);
  if (merged.topic) parts.push(topicName(merged.topic) || merged.topic);
  return parts.join(' · ');
}
function openSearchDialog(item = null) {
  const dlg = $('#saved-search-dialog');
  const raw = item ? item.url : buildUrl(S.view, S.f, null, S.arg), url = safeSearchUrl(raw);
  if (!url) { toast('쇼츠 목록에서 탐색 조건을 저장할 수 있습니다'); return; }
  dlg.dataset.url = url; dlg.dataset.editId = item?.id || '';
  $('#saved-search-heading').textContent = item ? '탐색 이름 바꾸기' : '탐색 조건 저장';
  $('#saved-search-summary').textContent = searchSummary(url);
  $('#saved-search-name').value = item ? item.name : (S.f.q || (S.f.tag ? '#' + S.f.tag : viewTitle()));
  $('#saved-search-error').textContent = '';
  dlg.showModal(); $('#saved-search-name').select();
}
function renderExplore() {
  const rows = savedSearches();
  $('#result-line').innerHTML = '';
  $('#view').innerHTML = `<section class="explore-intro"><div><h2>찾아둔 조건, 다시 찾지 않도록</h2><p>관심 키워드나 해시태그를 등록하세요. 쇼츠 목록의 ‘이 조건 저장’으로 구독자·조회수·소재 필터도 함께 담을 수 있습니다.</p></div><span class="note">이 브라우저에 저장 · ${rows.length}/40개</span></section>
    <form class="explore-form" id="explore-form">
      <div><label for="explore-name">탐색 이름</label><input id="explore-name" name="name" maxlength="50" required placeholder="예: 다음 요리 소재"></div>
      <div><label for="explore-kind">찾는 방식</label><select id="explore-kind" name="kind"><option value="q">키워드</option><option value="tag">해시태그</option></select></div>
      <div><label for="explore-query">검색할 말</label><input id="explore-query" name="query" maxlength="100" required placeholder="예: 초간단요리"></div>
      <div><label for="explore-period">업로드 기간</label><select id="explore-period" name="period"><option value="7">최근 7일</option><option value="30">최근 30일</option><option value="0">전체 기간</option></select></div>
      <button class="btn primary" type="submit">탐색 추가</button><p id="explore-error" role="alert"></p>
    </form>
    <div class="explore-list">${rows.length ? rows.map(it => `<article class="explore-item"><div><h3><a href="${esc(safeSearchUrl(it.url))}" data-link>${esc(it.name)}</a></h3><p>${esc(searchSummary(it.url))}</p></div><div class="explore-actions"><a class="btn" href="${esc(safeSearchUrl(it.url))}" data-link>쇼츠 보기<span class="sr">: ${esc(it.name)}</span></a><button type="button" class="btn" data-edit-search="${esc(it.id)}" aria-label="${esc(it.name)} 이름 바꾸기">이름 수정</button><button type="button" class="btn" data-delete-search="${esc(it.id)}" aria-label="${esc(it.name)} 삭제">삭제</button></div></article>`).join('') : emptyBox('아직 저장한 탐색이 없습니다', '위에서 관심 소재를 등록하거나, 쇼츠 목록에서 원하는 필터를 고른 뒤 이 조건 저장을 눌러보세요.')}</div>`;
  S.items = [];
}
function discoverLink(item, kind, period, topic) {
  return buildUrl('all', { ...VIEWS_META.all.defaults, period: String(period), topic: topic || '', [kind === 'tag' ? 'tag' : 'q']: item.term });
}
function trendRow(t, i, j, mode) {
  const newly = t.previous_n === 0, change = Number(t.change_pct || 0);
  const growth = newly ? '새로 관측' : (change > 0 ? '+' : '') + change.toLocaleString('ko-KR', { maximumFractionDigits: 1 }) + '%';
  const metric = mode === 'growth' ? growth : fmt(t.views) + '회';
  const series = t.series || [], max = Math.max(1, ...series.map(x => x.n));
  const desc = series.map(x => `${x.day}: ${x.n}개`).join(', ');
  return `<a class="trend-row" href="${esc(discoverLink(t, j.kind, j.period, j.topic))}" data-link><span class="trend-rank">${i + 1}</span><div class="trend-info"><h3 class="trend-name">${j.kind === 'tag' ? '#' : ''}${esc(t.term)}</h3><div class="trend-metric${mode === 'growth' && !newly && change > 0 ? ' up' : ''}">${metric}<small>${mode === 'growth' ? '게시량' : '조회수 합'}</small></div><p class="trend-meta">게시 ${fmtFull(t.n)}개 · 직전 ${fmtFull(t.previous_n)}개 · 채널 ${fmtFull(t.chs)}곳</p></div><div class="trend-spark" role="img" aria-label="게시일별 쇼츠 수: ${esc(desc)}">${series.map(x => `<span style="height:${Math.max(x.n ? 4 : 0, x.n / max * 100).toFixed(1)}%" title="${esc(x.day)} · ${fmtFull(x.n)}개"></span>`).join('')}</div><span class="trend-open">보기<span aria-hidden="true"> ↗</span></span></a>`;
}
async function renderDiscover() {
  const view = $('#view'), key = S.key;
  $('#result-line').innerHTML = filterToggle();
  view.innerHTML = skel('rank', 8); S.items = [];
  const qs = new URLSearchParams({ kind: S.f.kind || 'word', period: S.f.period || '7', topic: S.f.topic || '' });
  try {
    const j = await api(withHide('discover?' + qs));
    if (!stillHere('discover', key)) return;
    const note = `<p class="discovery-note">최근 ${j.period === 1 ? '24시간' : j.period === 2 ? '48시간' : j.period + '일'} 게시 쇼츠 ${fmtFull(j.current_videos)}개 · 직전 같은 기간 ${fmtFull(j.previous_videos)}개. 수집된 한국 쇼츠 기준이며 전체 유튜브 통계는 아닙니다.</p>`;
    if (!j.items.length) { view.innerHTML = note + emptyBox(j.unavailable ? '소재 분석 데이터가 아직 준비되지 않았습니다' : '비교할 소재가 아직 적습니다', '두 채널 이상에서 두 편 이상 게시한 소재를 보여줍니다. 비교 기간을 7일로 넓히거나 소재 필터를 풀어보세요.'); return; }
    const growth = [...j.items].filter(x => x.previous_n > 0 && x.change_pct > 0).sort((a, b) => b.change_pct - a.change_pct || b.n - a.n).slice(0, 15);
    const views = [...j.items].sort((a, b) => b.views - a.views || b.n - a.n).slice(0, 15);
    const newTerms = j.items.filter(x => x.previous_n === 0).sort((a,b) => b.n - a.n).slice(0, 12);
    view.innerHTML = `${note}<div class="discovery-columns"><section class="discovery-panel"><div class="discovery-heading"><h2>게시량이 늘어난 소재</h2><p>직전 같은 기간 대비 게시 수 증가율</p></div>${growth.map((t,i) => trendRow(t,i,j,'growth')).join('') || emptyBox('증가한 소재가 없습니다','같은 기간에 비교 가능한 소재 중 게시 수가 증가한 항목이 아직 없습니다.')}</section><section class="discovery-panel"><div class="discovery-heading"><h2>조회수가 모인 소재</h2><p>선택한 기간에 게시된 쇼츠의 누적 조회수 합</p></div>${views.map((t,i) => trendRow(t,i,j,'views')).join('')}</section></div>${newTerms.length ? `<section class="panel discovery-new"><h2>이번 기간에 새로 관측</h2><p class="note">직전 기간에 수집된 게시물이 없는 소재입니다. 새 유행으로 확정한 것은 아닙니다.</p><div class="chips">${newTerms.map(t => `<a class="chip" href="${esc(discoverLink(t,j.kind,j.period,j.topic))}" data-link>${j.kind === 'tag' ? '#' : ''}${esc(t.term)}<small>${fmtFull(t.n)}개</small></a>`).join('')}</div></section>` : ''}<p class="discovery-note">누적 조회수·게시량 증가·신규 소재 후보 ${j.items.length}개를 비교합니다. 막대는 게시일별 쇼츠 수(KST, 양끝 날짜는 일부 시간)이며 조회수 증가 그래프가 아닙니다.</p>`;
  } catch(e) { if (stillHere('discover', key)) view.innerHTML = errBox(e, '소재 흐름'); }
}
let refreshPending = false;
document.addEventListener('click', async e => {
  const t = e.target;
  if (t.closest('#theme-toggle')) {
    const theme = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = theme; putPref('theme', theme); syncThemeButton(); return;
  }
  if (t.closest('#refresh-btn')) {
    if (refreshPending) return;
    if (S.view === 'map') MATERIAL_CACHE.clear();
    refreshPending = true; const b = $('#refresh-btn'); b.disabled = true; b.textContent = '확인 중…';
    try { const ok = await loadMeta(); S.key = ''; render(); toast(ok ? '현재 데이터로 화면을 다시 불러옵니다' : '데이터 갱신을 확인하지 못했습니다'); }
    finally { refreshPending = false; b.disabled = false; b.textContent = '새로고침'; }
    return;
  }
  const layout = t.closest('[data-layout]');
  if (layout) { putPref('layout', layout.dataset.layout); $('#grid')?.classList.toggle('list-mode', layoutMode() === 'list'); renderToolbar(); $(`[data-layout="${layoutMode()}"]`)?.focus(); return; }
  if (t.closest('[data-save-search]')) { openSearchDialog(); return; }
  if (t.closest('[data-close-search]')) { $('#saved-search-dialog').close(); return; }
  const edit = t.closest('[data-edit-search]');
  if (edit) { const it = savedSearches().find(x => x.id === edit.dataset.editSearch); if (it) openSearchDialog(it); return; }
  const del = t.closest('[data-delete-search]');
  if (del) { const items = savedSearches().filter(x => x.id !== del.dataset.deleteSearch); if (saveSearches(items)) { renderExplore(); $('#explore-name').focus(); toast('저장한 탐색을 삭제했습니다'); } }
});
document.addEventListener('submit', e => {
  if (e.target.id === 'saved-search-form') {
    e.preventDefault(); const dlg = $('#saved-search-dialog'), name = $('#saved-search-name').value.trim(), items = savedSearches();
    if (!name) { $('#saved-search-error').textContent = '이름을 입력해 주세요.'; return; }
    const id = dlg.dataset.editId, old = items.find(x => x.id === id), url = safeSearchUrl(dlg.dataset.url);
    if (!url) { $('#saved-search-error').textContent = '저장할 조건을 다시 선택해 주세요.'; return; }
    if (!old && items.length >= 40) { $('#saved-search-error').textContent = '탐색은 40개까지 저장할 수 있습니다. 나의 탐색에서 필요 없는 항목을 지워주세요.'; return; }
    if (old) old.name = name.slice(0,50); else items.unshift({ id: crypto.randomUUID(), name: name.slice(0,50), url });
    if (saveSearches(items)) { dlg.close(); if (S.view === 'explore') renderExplore(); toast('나의 탐색에 저장했습니다'); }
  }
  if (e.target.id === 'explore-form') {
    e.preventDefault(); const f = new FormData(e.target), items = savedSearches(), name = String(f.get('name') || '').trim(), query = String(f.get('query') || '').trim().replace(/^#+/, '');
    if (!name || !query) { $('#explore-error').textContent = '탐색 이름과 검색할 말을 입력해 주세요.'; return; }
    if (items.length >= 40) { $('#explore-error').textContent = '탐색은 40개까지 저장할 수 있습니다.'; return; }
    const url = buildUrl('all', { ...VIEWS_META.all.defaults, period: String(f.get('period')), [f.get('kind') === 'tag' ? 'tag' : 'q']: query.slice(0,100) });
    items.unshift({ id: crypto.randomUUID(), name: name.slice(0,50), url });
    if (saveSearches(items)) { renderExplore(); $('#explore-name').focus(); toast('나의 탐색에 추가했습니다'); }
  }
});

/* ================= 키워드 추적 =================
   고른 키워드는 서버 focus.db에 두고(어느 기기에서나 같음) 수집기가 읽어 2시간마다 다시 검색한다.
   FOCUS.terms가 null이면 서버가 이 기능을 주지 않는 것(옛 서버·공식 모드)이라 단추를 그리지 않는다. */
const FOCUS = { terms: null, max: 30, ready: null };
function focusTerm(raw) {
  const t = String(raw ?? '').normalize('NFC').replace(/#/g, ' ').trim().replace(/\s+/g, ' ').toLowerCase();
  return /^[\p{L}\p{N} .&'+-]{2,30}$/u.test(t) && /[\p{L}\p{N}]/u.test(t) ? t : null;
}
async function focusApi(method, path = '', body) {
  const headers = { 'X-Radar-Focus': '1' };
  if (body) headers['Content-Type'] = 'application/json';
  let r;
  try { r = await fetch('/api/focus' + path, { method, headers, body: body ? JSON.stringify(body) : undefined, cache: 'no-store' }); }
  catch { const e = new Error('서버에 연결하지 못했습니다. 잠시 뒤 다시 시도해 주세요.'); e.code = 'net'; throw e; }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(j.code && j.error ? j.error : '키워드를 저장하지 못했습니다. 잠시 뒤 다시 시도해 주세요.'); e.code = j.code || 'http'; throw e; }
  return j;
}
async function loadFocus() {
  try { const j = await api('focus?brief=1'); FOCUS.terms = new Set(j.items.map(x => x.term)); FOCUS.max = j.max || 30; }
  catch { FOCUS.terms = null; }
  navCounts();
}
const isFocused = term => !!FOCUS.terms?.has(term);
function focusBtn(raw) {
  const t = focusTerm(raw);
  if (!t || !FOCUS.terms) return '';
  return isFocused(t) ? `<a class="btn on" href="/focus" data-link title="키워드 추적 화면에서 수집 상태 보기">추적 중</a>`
    : `<button type="button" class="btn" data-focus-add="${esc(t)}" title="수집기가 이 키워드를 2시간마다 다시 검색합니다">키워드 추적</button>`;
}
async function focusAdd(term, btn) {
  if (btn) btn.disabled = true;
  try {
    const j = await focusApi('POST', '', { term });
    FOCUS.terms ??= new Set(); FOCUS.terms.add(j.term); navCounts();
    toast(j.added ? `「${j.term}」 추적을 시작했습니다 · 다음 수집부터 찾습니다` : `「${j.term}」 이미 추적 중입니다`);
    return j.term;
  } catch (e) {
    if (btn) btn.disabled = false;
    const err = $('#focus-error');
    if (err && S.view === 'focus') err.textContent = e.message; else toast(e.message);
    return null;
  }
}
const sparkBars = (series, unit = '개') => {
  const max = Math.max(1, ...series.map(x => x.n));
  return `<div class="trend-spark" role="img" aria-label="게시일별 쇼츠 수: ${esc(series.map(x => `${x.day}: ${x.n}${unit}`).join(', '))}">${series.map(x => `<span style="height:${Math.max(x.n ? 4 : 0, x.n / max * 100).toFixed(1)}%" title="${esc(x.day)} · ${fmtFull(x.n)}${unit}"></span>`).join('')}</div>`;
};
function trackedItem(x, now) {
  const href = allUrl({ q: x.term });
  const status = x.runs
    ? `마지막 검색 ${age(x.last_run, now)} · 검색 ${fmtFull(x.runs)}회 · 처음 찾은 쇼츠 ${fmtFull(x.fresh)}개`
    : '첫 검색 대기 · 다음 수집(20분 안)에 시작합니다';
  const num = (k, v) => `<div><dt>${k}</dt><dd class="num">${fmtFull(v)}${x.capped && k === '수집한 쇼츠' ? '+' : ''}</dd></div>`;
  return `<article class="focus-item" data-focus="${esc(x.term)}">
    <div class="focus-head">
      <div class="focus-name"><h3><a href="${esc(href)}" data-link>${esc(x.term)}</a></h3><p class="focus-status">${status}</p></div>
      <dl class="focus-nums">${num('수집한 쇼츠', x.n)}${num('최근 7일 게시', x.n7)}${num('7일 떡상', x.hits7)}${num('24시간 새로 발견', x.new_24h)}</dl>
      ${sparkBars(x.series || [])}
      <div class="explore-actions"><a class="btn" href="${esc(href)}" data-link>쇼츠 보기<span class="sr">: ${esc(x.term)}</span></a><button type="button" class="btn" data-focus-remove="${esc(x.term)}" aria-label="${esc(x.term)} 추적 중지">추적 중지</button></div>
    </div>
    ${(x.top || []).length ? `<div class="hrow">${x.top.map(v => card(v, 'rel')).join('')}</div>` : `<p class="note focus-empty">${x.runs ? '최근 14일에 올라온 쇼츠가 아직 없습니다.' : '아직 모인 쇼츠가 없습니다. 첫 검색 뒤 매시 데이터 갱신 때 채워집니다.'}</p>`}
  </article>`;
}
function pickRow(t, i) {
  const href = t.kind === 'tag' ? tagUrl(t.term) : wordUrl(t.term);
  return `<div class="pick-row" data-pick="${esc(t.term)}">
    <span class="trend-rank">${i + 1}</span>
    <div class="trend-info">
      <h3 class="trend-name"><a href="${esc(href)}" data-link>${t.kind === 'tag' ? '#' : ''}${esc(t.term)}</a></h3>
      <p class="trend-meta">최근 ${t._days}일 게시 ${fmtFull(t.n)}개 · 그 앞 ${t._base}일 ${fmtFull(t.prev)}개 · 채널 ${fmtFull(t.chs)}곳 · 떡상 ${fmtFull(t.hits)}개</p>
      ${t.related?.length ? `<p class="trend-meta pick-related">함께 뜨는 말: ${t.related.map(esc).join(' · ')}</p>` : ''}
    </div>
    <div class="pick-lift num" title="최근 ${t._days}일 하루 평균 게시 수 ÷ 그 앞 ${t._base}일 하루 평균"><b>×${fmtMult(t.lift)}</b><small>게시량</small></div>
    ${focusBtn(t.term) || '<span></span>'}
  </div>`;
}
/* 키워드를 넣고 빼면 화면을 다시 그린다: 그동안 지금 내용을 그대로 두고(자리표시로 깜빡이지 않게), 다 그린 뒤 커서를 focusNext로 */
let focusNext = null;
async function renderFocus() {
  const view = $('#view'), key = S.key;
  $('#result-line').innerHTML = '';
  if (!view.querySelector('.focus-list')) { view.innerHTML = skel('rank', 6); S.items = []; }
  try {
    const [j, p] = await Promise.all([api('focus'), api('focus/picks').catch(() => null)]);
    if (!stillHere('focus', key)) return;
    FOCUS.terms = new Set(j.items.map(x => x.term)); FOCUS.max = j.max || 30; navCounts();
    S.items = j.items.flatMap(x => x.top || []);
    const picks = (p?.items || []).map(t => ({ ...t, _days: p.days, _base: p.base_days }));
    view.innerHTML = `
      <form class="focus-form" id="focus-form">
        <div><label for="focus-term">추적할 키워드</label>
          <div class="note-row"><input id="focus-term" name="term" maxlength="30" autocomplete="off" enterkeyhint="done" placeholder="예: 두바이 초콜릿" aria-describedby="focus-help focus-error">
            <button class="btn primary">추적 시작</button></div>
          <p class="note" id="focus-help">수집기가 이 키워드로 오늘 올라온 쇼츠를 2시간마다 다시 찾습니다(보통 검색어는 하루 한 번). 화면 숫자는 매시 데이터 갱신 때 바뀝니다.</p>
          <p id="focus-error" role="alert"></p></div>
        <span class="note num">${fmtFull(j.items.length)}/${fmtFull(FOCUS.max)}개 추적 중</span>
      </form>
      <section class="focus-list" aria-label="추적 중인 키워드">
        ${j.items.length ? j.items.map(x => trackedItem(x, j.now)).join('') : emptyBox('추적 중인 키워드가 없습니다', '아래 추천에서 고르거나, 위 칸에 직접 적어 추가하세요. 쇼츠 목록을 검색한 뒤 「키워드 추적」을 눌러도 됩니다.')}
      </section>
      <section class="panel focus-picks">
        <h2>추천 키워드 <small>최근 ${p?.days || 3}일 게시량이 평소보다 크게 는 낱말·해시태그</small></h2>
        ${picks.length ? `<div class="pick-list">${picks.map(pickRow).join('')}</div>` : '<p class="note">지금은 뚜렷하게 늘어난 키워드가 없습니다.</p>'}
        <p class="note focus-foot">수집한 한국 쇼츠 표본에서 여러 채널이 함께 쓰기 시작한 말을 고릅니다. 전체 유튜브 순위는 아닙니다.</p>
      </section>`;
    markSelected();
    if (focusNext) { $(focusNext)?.focus({ preventScroll: true }); focusNext = null; }
  } catch (e) { focusNext = null; if (stillHere('focus', key)) view.innerHTML = errBox(e, '키워드 추적'); }
}
/* 브리핑의 급상승·추적 키워드 칸: 브리핑 본문을 먼저 그리고 나중에 채운다(없으면 칸을 만들지 않음) */
async function fillBriefFocus(key) {
  await FOCUS.ready;
  if (!FOCUS.terms) return;
  const [p, j] = await Promise.all([api('focus/picks').catch(() => null), FOCUS.terms.size ? api('focus').catch(() => null) : null]);
  const box = $('#brief-focus');
  if (!box || !stillHere('brief', key)) return;
  const picks = (p?.items || []).slice(0, 12), mine = j?.items || [];
  if (!picks.length && !mine.length) return;
  const more = what => `<a class="more" href="/focus" data-link>더 보기<span class="sr">: ${what}</span></a>`;
  box.innerHTML = `
    <section class="panel"><h2>급상승 키워드 <small>최근 ${p?.days || 3}일 게시량 · 평소의 몇 배</small>${more('급상승 키워드')}</h2>
      <div class="chips">${picks.map(t => `<a class="chip" href="${esc(t.kind === 'tag' ? tagUrl(t.term) : wordUrl(t.term))}" data-link>${t.kind === 'tag' ? '#' : ''}${esc(t.term)}<small>×${fmtMult(t.lift)}</small></a>`).join('') || '<p class="note">지금은 뚜렷하게 늘어난 키워드가 없습니다.</p>'}</div>
    </section>
    <section class="panel"><h2>추적 키워드 <small>24시간 새로 발견</small>${more('추적 키워드')}</h2>
      <div class="chips">${mine.map(x => `<a class="chip" href="${esc(allUrl({ q: x.term }))}" data-link>${esc(x.term)}<small>+${fmtFull(x.new_24h)}</small></a>`).join('') || '<p class="note">급상승 키워드를 눌러 쇼츠를 본 뒤 「키워드 추적」을 누르면 수집기가 그 키워드를 더 자주 찾습니다.</p>'}</div>
    </section>`;
  box.hidden = false;
}
document.addEventListener('click', async e => {
  const add = e.target.closest('[data-focus-add]');
  if (add) {
    const term = await focusAdd(add.dataset.focusAdd, add);
    if (!term) return;
    if (S.view === 'focus') { // 추천에서 골랐으면 그 줄의 「추적 중」으로, 되돌리기였으면 돌아온 키워드의 「추적 중지」로
      const t = CSS.escape(term);
      focusNext = add.closest('.pick-row') ? `.pick-row[data-pick="${t}"] a.btn.on` : `.focus-item[data-focus="${t}"] [data-focus-remove]`;
      S.key = ''; render(); return;
    }
    const box = add.parentElement; // 눌린 단추는 「추적 중」 링크로 바뀐다: 커서를 그 링크로
    if (add.isConnected) { add.outerHTML = focusBtn(term); box?.querySelector('a.btn.on[href="/focus"]')?.focus(); }
    return;
  }
  const rm = e.target.closest('[data-focus-remove]');
  if (rm) {
    const term = rm.dataset.focusRemove, item = rm.closest('.focus-item');
    rm.disabled = true;
    try { await focusApi('DELETE', '/' + encodeURIComponent(term)); }
    catch (err) { rm.disabled = false; toast(err.message); return; }
    FOCUS.terms?.delete(term); navCounts();
    // 지운 자리에 되돌리기를 남긴다(모은 쇼츠는 그대로이고, 되돌리면 검색 기록만 새로 시작)
    if (item) {
      item.outerHTML = `<div class="focus-gone" role="status"><span>「${esc(term)}」 추적을 멈췄습니다. 모은 쇼츠는 그대로 있습니다.</span><button type="button" class="btn" data-focus-add="${esc(term)}">되돌리기</button></div>`;
      $(`.focus-gone [data-focus-add="${CSS.escape(term)}"]`)?.focus();
      S.items = $$('#view .card[data-id]').map(c => S.items.find(v => v.id === c.dataset.id)).filter(Boolean);
      $$('#view .pick-row').forEach(r => { if (r.dataset.pick === term) { const b = r.lastElementChild; if (b) b.outerHTML = focusBtn(term) || '<span></span>'; } });
    }
    return;
  }
  const csv = e.target.closest('[data-export-csv]');
  if (csv) exportCsv(csv);
});
document.addEventListener('submit', async e => {
  if (e.target.id !== 'focus-form') return;
  e.preventDefault();
  const input = $('#focus-term'), err = $('#focus-error'), term = focusTerm(input.value);
  err.textContent = '';
  if (!term) { err.textContent = '키워드는 한글·영문·숫자 2~30자로 적어 주세요.'; input.focus(); return; }
  if (isFocused(term)) { err.textContent = `「${term}」 이미 추적 중입니다.`; input.select(); return; }
  if (await focusAdd(term, e.target.querySelector('button'))) { focusNext = '#focus-term'; S.key = ''; render(); }
});

/* ================= 업로드 패턴 ================= */
const WEEK = [[1, '월'], [2, '화'], [3, '수'], [4, '목'], [5, '금'], [6, '토'], [0, '일']];
async function renderTiming() {
  const view = $('#view'), key = S.key;
  view.innerHTML = skel('stat', 6); S.items = [];
  const qs = new URLSearchParams({ period: S.f.period || '30' });
  if (S.f.topic) qs.set('topic', S.f.topic);
  try {
    const j = await api('timing?' + qs);
    if (!stillHere('timing', key)) return;
    const scope = `${j.topic ? esc(topicName(j.topic) || j.topic) + ' · ' : ''}최근 ${j.period}일`;
    const note = `<p class="discovery-note">${scope}에 올라온 수집 쇼츠 ${fmtFull(j.total)}개 중 떡상(구독자 대비 ×3+ · 조회 ${fmt(j.min_views)}+) ${fmtFull(j.hits)}개. 올린 지 이틀이 안 된 쇼츠는 아직 크는 중이라 뺐습니다.</p>`;
    if (!j.hits) { view.innerHTML = note + emptyBox('이 조건에는 떡상 쇼츠가 아직 없습니다', '기간을 넓히거나 소재 조건을 풀어 보세요.'); return; }
    const cells = WEEK.flatMap(([d, name]) => j.grid[d].map((c, h) => ({ d, name, h, ...c })));
    const max = Math.max(1, ...cells.map(c => c.hits));
    const pct = (a, b) => b ? Math.round(a / b * 100) + '%' : '-';
    const best = [...cells].sort((a, b) => b.hits - a.hits).slice(0, 5);
    const heat = `<table class="heat"><caption class="sr">요일·시각별 떡상 쇼츠 수(한국 시각)</caption>
      <thead><tr><th scope="col"><span class="sr">요일</span></th>${Array.from({ length: 24 }, (_, h) => `<th scope="col"><span${h % 3 ? ' class="sr"' : ''}>${h}<span class="sr">시</span></span></th>`).join('')}</tr></thead>
      <tbody>${WEEK.map(([d, name]) => `<tr><th scope="row">${name}</th>${j.grid[d].map((c, h) => `<td style="--heat:${(c.hits / max * 100).toFixed(1)}%" title="${name}요일 ${h}시대 · 떡상 ${fmtFull(c.hits)}개 · 수집 ${fmtFull(c.n)}개"><span class="sr">${fmtFull(c.hits)}</span></td>`).join('')}</tr>`).join('')}</tbody></table>`;
    const dmax = Math.max(1, ...j.durs.map(d => d.hits));
    view.innerHTML = `${note}
      <section class="panel"><h2>떡상 쇼츠가 올라온 요일·시각 <small>한국 시각 · 진할수록 많음</small></h2>
        <div class="heat-wrap">${heat}</div>
        <div class="heat-legend" aria-hidden="true"><span>적음</span><i style="--heat:8%"></i><i style="--heat:35%"></i><i style="--heat:65%"></i><i style="--heat:100%"></i><span>많음</span></div>
        <h3 class="heat-h">가장 많이 올라온 때</h3>
        <ol class="heat-top">${best.map(c => `<li><b>${c.name}요일 ${c.h}시대</b><span class="num">떡상 ${fmtFull(c.hits)}개 · 그 시간 수집 쇼츠의 ${pct(c.hits, c.n)}</span></li>`).join('')}</ol>
      </section>
      <section class="panel"><h2>길이별 떡상 쇼츠 <small>${scope}</small></h2>
        <div class="tbars dur-bars">${j.durs.map(d => `<div class="tbar"><span class="nm">${esc(d.label)}</span><span class="track"><i style="width:${(d.hits / dmax * 100).toFixed(1)}%"></i></span><span class="ct num">${fmtFull(d.hits)}<small>/${fmtFull(d.n)} · ${pct(d.hits, d.n)}</small></span></div>`).join('')}</div>
      </section>
      <p class="discovery-note">수집기가 찾은 쇼츠만 센 값입니다. 조회수가 낮은 쇼츠는 덜 모으므로 비율은 실제보다 높게 나오고, 이 시각에 올리면 잘 된다는 뜻은 아닙니다. 다른 채널들이 언제·어떤 길이로 올렸는지 참고하는 용도입니다.</p>`;
  } catch (e) { if (stillHere('timing', key)) view.innerHTML = errBox(e, '업로드 패턴'); }
}

/* ================= CSV 받기 =================
   지금 목록의 조건·정렬 그대로 위에서 CSV_MAX개까지. 엑셀이 한글을 읽게 BOM을 붙이고, 수식으로 읽힐 글자는 '를 앞에 둔다 */
const CSV_MAX = 1000;
const csvText = x => { let t = String(x ?? '').replace(/\r?\n/g, ' '); if (/^[=+\-@\t]/.test(t)) t = "'" + t; return /[",]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t; };
const csvNum = x => (x == null || !Number.isFinite(Number(x)) ? '' : String(x));
const kst = ts => (ts ? new Date(ts * 1000).toLocaleString('sv-SE', { timeZone: 'Asia/Seoul' }).slice(0, 16) : '');
function csvOf(rows) {
  const head = ['순위', '제목', '채널', '구독자', '조회수', '평소 대비', '구독자 대비', '24시간 증가', '7일 증가', '시간당 조회수', '길이(초)', '게시(KST)', '소재', '해시태그', '링크'];
  const lines = rows.map((v, i) => [i + 1, csvText(v.title), csvText(v.ch_title), csvNum(v.subs), csvNum(v.views), csvNum(v.rel), csvNum(v.mult), csvNum(v.g24), csvNum(v.g7),
    csvNum(v.vph == null ? null : Math.round(v.vph)), csvNum(v.dur), kst(v.pub), csvText(topicName(v.topic)), csvText(v.tags), 'https://www.youtube.com/shorts/' + v.id].join(','));
  return '\ufeff' + [head.join(','), ...lines].join('\r\n') + '\r\n';
}
async function exportCsv(btn) {
  if (!LIST_VIEWS.includes(S.view) || btn.disabled) return;
  const label = btn.textContent, key = S.key, rows = [];
  btn.disabled = true;
  try {
    for (let off = 0; off < CSV_MAX; off += 120) {
      btn.textContent = `받는 중 ${fmtFull(rows.length)}개`;
      const j = await api(listQuery(off, Math.min(120, CSV_MAX - off)));
      rows.push(...j.items);
      if (j.items.length < 120) break;
    }
    if (!rows.length) { toast('받을 쇼츠가 없습니다'); return; }
    const d = new Date(), day = `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}${String(d.getDate()).padStart(2, '0')}`;
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([csvOf(rows)], { type: 'text/csv;charset=utf-8' }));
    a.download = `떡상레이더-${viewTitle().replace(/[\\/:*?"<>|\s]+/g, '-')}-${day}.csv`;
    document.body.append(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 10000);
    toast(`쇼츠 ${fmtFull(rows.length)}개를 CSV로 받았습니다`);
  } catch (e) { toast(e.status === 0 ? '서버에 연결하지 못해 CSV를 받지 못했습니다' : 'CSV를 받지 못했습니다. 잠시 뒤 다시 시도해 주세요'); }
  finally { if (btn.isConnected) { btn.disabled = false; btn.textContent = S.key === key ? label : 'CSV 받기'; } }
}

/* ================= 이벤트 ================= */
/* 좁은 화면(1180px 이하)에서 상세는 화면을 덮는 창이다: 열려 있는 동안 뒤 화면(본문·사이드바)을 inert로 막아
   Tab·화면낭독기가 가려진 카드로 가지 않게 하고 대화상자로 알린다. 넓은 화면에서는 옆 칸이라 뒤 화면을 그대로 쓴다 */
const detailMq = matchMedia('(max-width: 1180px)');
function syncDetail() {
  const modal = detailMq.matches && $('#app').classList.contains('has-detail');
  const d = $('#detail');
  $('#main').inert = modal;
  $$('.skip-link').forEach(a => { a.inert = modal; }); // 본문 건너뛰기 링크도 막아 커서가 상세 안에서만 돈다
  if (modal) { d.setAttribute('role', 'dialog'); d.setAttribute('aria-modal', 'true'); }
  else { d.removeAttribute('role'); d.removeAttribute('aria-modal'); }
  syncNav();
}
detailMq.addEventListener('change', syncDetail);
/* 모바일 사이드바: 닫혀 있으면 inert(화면 밖 링크로 Tab·낭독이 가지 않게), 메뉴 단추 aria-expanded. 넓은 화면은 늘 열린 사이드바 */
const navMq = matchMedia('(max-width: 820px)');
function syncNav() {
  const m = navMq.matches, open = m && $('#app').classList.contains('nav-open');
  const modal = detailMq.matches && $('#app').classList.contains('has-detail');
  $('#side').inert = (m && !open) || modal;
  $('#menu-btn').setAttribute('aria-expanded', String(open));
}
function openNav() {
  $('#app').classList.add('nav-open'); syncNav();
  ($('#nav a.on') || $('#nav a'))?.focus({ preventScroll: true });
}
function closeNav() {
  const app = $('#app');
  if (!app.classList.contains('nav-open')) return;
  const inside = $('#side').contains(document.activeElement);
  app.classList.remove('nav-open'); syncNav();
  if (inside) $('#menu-btn').focus({ preventScroll: true }); // inert가 된 사이드바에 포커스가 갇혀 사라지지 않게
}
navMq.addEventListener('change', () => {
  if (!navMq.matches) $('#app').classList.remove('nav-open');
  syncNav();
  const ft = $('[data-ftoggle]'); // 폭이 바뀌면 필터 단추 글자·상태를 그 폭 기준으로
  if (ft) { const o = filtersOpen(); ft.textContent = filterLabel(o); ft.setAttribute('aria-expanded', String(o)); }
});
if (localPref('filtersClosed', '0') === '1') $('#filters').classList.add('closed');
syncNav();
document.addEventListener('click', e => {
  const t = e.target;
  const mod = e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0; // 새 탭·새 창은 브라우저에 맡김
  const link = t.closest('a[data-link]');
  if (link && mod) return;
  if (link) {
    e.preventDefault();
    history.pushState({}, '', link.getAttribute('href')); render(); focusTitle(); window.scrollTo({ top: 0 }); return;
  }
  if (t.closest('#skip-list')) { e.preventDefault(); focusFirstResult(); return; }
  if (t.closest('.skip-link')) { e.preventDefault(); focusTitle(); return; }
  if (t.closest('a[target="_blank"]')) return; // 유튜브 링크는 새 탭만 열고 줄(상세 열기)은 건드리지 않음
  const segBtn = t.closest('.filters .seg button');
  if (segBtn) { const k = segBtn.parentElement.dataset.key, v = segBtn.dataset.v; setFilter(k, v); $(`.filters .seg[data-key="${k}"] button[data-v="${CSS.escape(v)}"]`)?.focus(); return; }
  if (t.closest('[data-close]')) { closeDetail(); return; }
  if (t.closest('#nav-more')) {
    localStorage.setItem('radar.topicsOpen', localStorage.getItem('radar.topicsOpen') === '1' ? '0' : '1');
    renderNavTopics(); return;
  }
  const sv = t.closest('[data-save]');
  if (sv) { saveClick(sv); return; }
  const nc = t.closest('[data-note-cancel]');
  if (nc) { const w = nc.closest('[data-note-wrap]'); if (w) w.innerHTML = noteView(savedGet(w.dataset.noteWrap)?.note); return; }
  if (t.closest('.note-form, #token-form')) return; // 입력칸·단추 누름이 줄(상세 열기)까지 가지 않게
  const ne = t.closest('[data-note-edit]');
  if (ne) {
    const id = ne.dataset.noteEdit, w = $(`[data-note-wrap="${CSS.escape(id)}"]`);
    if (w) { w.innerHTML = noteForm(id, savedGet(id)?.note || '', { cancel: true }); w.querySelector('input').focus(); }
    return;
  }
  const us = t.closest('[data-unsave]');
  if (us) {
    us.disabled = true;
    toggleSaved(us.dataset.unsave).then(on => {
      us.disabled = false;
      if (on !== false) return;
      if (S.detail === us.dataset.unsave) refreshSaveUi();
      S.key = ''; render();
      toast('참고함에서 뺐습니다');
    });
    return;
  }
  if (t.closest('[data-copy-saved]')) { copy(savedText(S.saved || []), `참고함 ${fmtFull((S.saved || []).length)}개를 복사했습니다`); return; }
  if (t.closest('[data-token-off]')) { setToken(''); useLocal(); refreshSaveUi(); S.key = ''; render(); toast('이 기기에서 서버 저장 연결을 끊었습니다. 서버 목록은 그대로 있습니다'); return; }
  const wt = t.closest('[data-watch]');
  if (wt) {
    const on = toggleWatch(wt.dataset.watch);
    wt.outerHTML = watchBtn(wt.dataset.watch);
    toast(on ? '채널을 찜했습니다' : '찜을 풀었습니다');
    return;
  }
  const uw = t.closest('[data-unwatch]');
  if (uw) { toggleWatch(uw.dataset.unwatch); S.key = ''; render(); toast('찜을 풀었습니다'); return; }
  const cs = t.closest('[data-copy-script]');
  if (cs) { const v = S.items.find(x => x.id === cs.dataset.copyScript); copy(v?.tx || '', '대본을 복사했습니다'); return; }
  const play = t.closest('[data-play]');
  if (play) {
    const id = play.dataset.play;
    $('#player').insertAdjacentHTML('beforeend', `<iframe src="https://www.youtube-nocookie.com/embed/${id}?autoplay=1&playsinline=1&loop=1&playlist=${id}&rel=0" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen title="쇼츠 재생"></iframe>`);
    play.remove(); return;
  }
  const rng = t.closest('#chart-range button');
  if (rng) { $$('#chart-range button').forEach(b => { b.classList.toggle('on', b === rng); b.setAttribute('aria-pressed', String(b === rng)); }); drawChart($('#detail-inner')._v?.snaps, rng.dataset.range); return; }
  if (t.closest('[data-copy-title]')) { copy($('#detail-inner')._v?.title || '', '제목을 복사했습니다'); return; }
  if (t.closest('[data-copy-transcript]')) { copy($('#detail-inner')._v?.extra?.transcript || '', '대본을 복사했습니다'); return; }
  const cl = t.closest('[data-copy-link]');
  if (cl) { copy('https://www.youtube.com/shorts/' + cl.dataset.copyLink, '링크를 복사했습니다'); return; }
  const clr = t.closest('[data-clear]');
  if (clr) { // 누른 칩·단추는 다시 그리며 사라지므로 커서를 검색창(검색어 지우기) 또는 화면 제목으로
    const k = clr.dataset.clear;
    setFilter(k, k === 'views' ? '0' : '');
    if (k === 'q') $('#q').focus(); else focusTitle();
    return;
  }
  if (t.closest('[data-retry]')) { focusTitle(); S.key = ''; render(); return; }
  if (t.closest('[data-retry-more]')) { // 새로 붙은 첫 카드로 커서(또 실패하면 새 다시 시도 단추로)
    const n = $$('#grid .card').length;
    t.closest('.more-err')?.remove(); S.done = false;
    loadList(false).then(() => ($$('#grid .card')[n] || $('.more-err [data-retry-more]'))?.focus({ preventScroll: true }));
    return;
  }
  if (t.closest('[data-retry-detail]')) { if (S.detail) openDetail(S.detail, false); return; }
  if (t.closest('[data-reset]')) { go(S.view); focusTitle(); return; }
  const hd = t.closest('[data-hide]');
  if (hd) { hideClick(hd); return; }
  const uh = t.closest('[data-unhide]');
  if (uh) { unhideChip(uh); return; }
  if (t.closest('[data-keys]')) { $('#keys').showModal(); return; }
  const c = t.closest('.card[data-id], .mini[data-id], .script[data-id]');
  if (c && !c.classList.contains('sk')) {
    if (mod && t.closest('a[href]')) return;
    e.preventDefault();
    if ($('#view').contains(c)) setCur(c); // 상세 안 「다른 쇼츠」는 목록 위치를 그대로 둔다
    openDetail(c.dataset.id); return;
  }
  if (t.closest('#menu-btn')) { if ($('#app').classList.contains('nav-open')) closeNav(); else openNav(); return; }
  const ft = t.closest('[data-ftoggle]');
  if (ft) {
    const el = $('#filters');
    let o;
    if (navMq.matches) o = el.classList.toggle('open');
    else { o = !el.classList.toggle('closed'); putPref('filtersClosed', o ? '0' : '1'); }
    ft.textContent = filterLabel(o); ft.setAttribute('aria-expanded', String(o)); return;
  }
  if (t.closest('#scrim')) { if ($('#app').classList.contains('nav-open')) closeNav(); else closeDetail(); }
});
/* 채널 숨기기·풀기(상세 채널 줄·채널 화면). 숨기면 지금 화면에서 그 채널 칸을 바로 빼고(다시 불러오지 않아 스크롤·커서 유지),
   풀면 목록을 다시 불러온다. 눌린 단추는 글자만 바뀜 새 단추로 커서를 옮긴다 */
function hideClick(btn) {
  const cid = btn.dataset.hide, inDetail = $('#detail').contains(btn), on = toggleHide(cid);
  if (on === null) return;
  $$(`[data-hide="${CSS.escape(cid)}"]`).forEach(b => { b.outerHTML = hideBtn(cid); });
  $(`${inDetail ? '#detail' : '#view'} [data-hide="${CSS.escape(cid)}"]`)?.focus();
  const note = $('#ch-hid');
  if (note && S.view === 'channel' && S.arg === cid) note.hidden = !on;
  if (on) dropChannel(cid);
  else if (HIDE_VIEWS.includes(S.view)) { S.key = ''; render(); }
  toast(on ? '채널을 숨겼습니다 · 찜한 채널 화면에서 풀 수 있습니다' : '채널 숨김을 풀었습니다');
}
/* 방금 숨긴 채널의 칸(카드·대본 줄·채널 줄)을 지금 화면에서 뺀다. 목록은 다음 쪽 위치·전체 수를 맞춘다 */
function dropChannel(cid) {
  if (!HIDE_VIEWS.includes(S.view)) return;
  const gone = $$(`#view [data-ch="${CSS.escape(cid)}"]`);
  if (S.cur && gone.includes(S.cur)) { const items = navItems(); S.curIdx = items.slice(0, items.indexOf(S.cur)).filter(el => !gone.includes(el)).length; }
  gone.forEach(el => el.remove());
  $$('#view .bsec').forEach(sec => { if (!sec.querySelector('.hrow [data-id]')) sec.remove(); });
  $$('#view .rank, #view .mini-rank').forEach(r => $$('a .no', r).forEach((n, i) => { n.textContent = i + 1; }));
  const k = S.items.filter(v => v && v.ch === cid).length;
  S.items = S.items.filter(v => !v || v.ch !== cid);
  if (LIST_VIEWS.includes(S.view)) {
    S.offset = Math.max(0, S.offset - k);
    const key = S.key;
    api(listQuery(0, 1)).then(j => { if (S.key !== key) return; S.total = j.total; resultLine(); if (!S.items.length && S.done) emptyList(); }).catch(() => {});
  } else if (S.view === 'scripts') {
    const b = $('#result-line .rl-h b'); if (b) b.textContent = fmtFull(S.items.length);
  }
  setHidNote();
}
/* 찜한 채널 화면의 숨긴 채널 칸에서 풀기: 그 칩만 빼고 커서는 옆 칩(없으면 화면 제목)으로 */
function unhideChip(btn) {
  const cid = btn.dataset.unhide, chip = btn.closest('.wch'), box = btn.closest('.hid-box');
  if (toggleHide(cid) !== false) return;
  const next = chip.nextElementSibling || chip.previousElementSibling;
  chip.remove();
  const n = hiddenChs().length;
  if (n) { box.querySelector('summary b').textContent = fmtFull(n); next?.querySelector('[data-unhide]')?.focus(); }
  else { box.remove(); focusTitle(); }
  toast('채널 숨김을 풀었습니다');
}

/* ---------- 키보드: j/k·←→·Esc·s·/·? ----------
   모든 목록(카드 목록·브리핑 가로 줄·대본 모음·채널·찜·참고함)의 쇼츠 칸을 화면 순서대로 잇는다(브리핑은 떡상 TOP → 빠르게 크는 → 작은 채널).
   상세가 열려 있으면 다음·이전 쇼츠 상세를 열고, 닫혀 있으면 커서만 옮긴다(Enter로 열기). 한글 자판이어도 되게 내리는 자리(e.code)로 본다 */
function navItems() { return $$('#view [data-id]').filter(el => !el.classList.contains('sk')); }
function setCur(el) { S.cur = el; S.curIdx = navItems().indexOf(el); }
function navPos(items) {
  const fe = document.activeElement?.closest?.('#view [data-id]');
  if (fe) return items.indexOf(fe);
  if (S.cur?.isConnected) { const i = items.indexOf(S.cur); if (i >= 0) return i; }
  if (S.detail) { const i = items.findIndex(el => el.dataset.id === S.detail); if (i >= 0) return i; }
  return S.curIdx != null ? S.curIdx - 0.5 : -1; // 숨겨서 사라진 칸: 그 자리의 앞뒤
}
function navMove(dir) {
  const items = navItems(), p = navPos(items);
  const n = p === -1 ? 0 : dir > 0 ? Math.floor(p) + 1 : Math.ceil(p) - 1;
  if (n < 0) return;
  if (n >= items.length) { // 목록 끝: 더 불러올 것이 있으면 불러온 뒤 한 칸 더
    if (LIST_VIEWS.includes(S.view) && !S.done && !S.loading && items.length) loadList(false).then(() => { if (navItems().length > items.length) navMove(dir); });
    return;
  }
  const el = items[n], link = el.matches('a[href]') ? el : el.querySelector('a[href]');
  setCur(el);
  el.scrollIntoView({ block: 'nearest', inline: 'nearest', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  const inDetail = $('#detail').contains(document.activeElement);
  if (S.detail) {
    history.replaceState({}, '', buildUrl(S.view, S.f, el.dataset.id, S.arg));
    openDetail(el.dataset.id, false, inDetail); // 커서가 상세 안이면 새 닫기 단추로, 목록이면 목록의 새 칸으로
    S.opener = link; // 닫으면 이 칸으로 돌아온다
  }
  if (!inDetail) link?.focus({ preventScroll: true });
}

/* 담기 단추: 담으면 메모 칸을 열고 커서를 거기로 */
async function saveClick(btn) {
  const id = btn.dataset.save;
  btn.disabled = true;
  const on = await toggleSaved(id);
  const now = $(`#detail-inner [data-save="${CSS.escape(id)}"]`);
  if (now) now.outerHTML = saveBtn(id);
  if (on === null) return;
  const sb = $('#save-box');
  if (sb && sb.dataset.id === id) sb.innerHTML = noteBox(id, $('#detail-inner')._v?.line);
  if (on) sb?.querySelector('input')?.focus({ preventScroll: true });
  toast(on ? '참고함에 담았습니다' : '참고함에서 뺐습니다');
}
document.addEventListener('submit', async e => {
  const nf = e.target.closest('[data-note-form]');
  if (nf) {
    e.preventDefault();
    const id = nf.dataset.noteForm, input = nf.querySelector('input'), btn = nf.querySelector('button:not([type])');
    btn.disabled = true;
    const ok = await setNote(id, input.value);
    btn.disabled = false;
    if (!ok) return;
    const w = nf.closest('[data-note-wrap]');
    if (w) {
      w.innerHTML = noteView(savedGet(id)?.note);
      const ed = w.closest('[data-sv]')?.querySelector('[data-note-edit]');
      if (ed) { ed.textContent = savedGet(id)?.note ? '메모 고치기' : '메모 쓰기'; ed.focus(); }
    }
    toast('메모를 저장했습니다');
    return;
  }
  const tf = e.target.closest('#token-form');
  if (tf) {
    e.preventDefault();
    const val = $('#token-in').value.trim(), err = $('#token-err'), btn = tf.querySelector('button');
    if (!/^[\w-]{16,200}$/.test(val)) { err.textContent = '토큰 형식이 맞지 않습니다(영문·숫자·-·_ 16자 이상).'; return; }
    btn.disabled = true; err.textContent = '';
    setToken(val);
    try {
      const moved = await useServer();
      refreshSaveUi(); S.key = ''; render();
      toast(moved ? `서버 저장을 켰습니다 · 이 브라우저의 ${moved}개를 옮겼습니다` : '서버 저장을 켰습니다');
    } catch (ex) {
      setToken(''); useLocal(); btn.disabled = false;
      err.textContent = ex.code === 'token' ? '토큰이 맞지 않습니다. 다시 확인해 주세요.' : ex.message;
    }
  }
});
document.addEventListener('change', e => {
  const sel = e.target.closest('select.sel');
  if (sel) { const k = sel.dataset.key; setFilter(k, sel.value); $(`#f-${k}`)?.focus(); } // 필터 줄을 다시 그려도 커서는 같은 칸에
});
document.addEventListener('error', e => {
  const img = e.target;
  if (img.tagName === 'IMG' && img.hasAttribute('data-social-image')) { img.remove(); return; }
  if (img.tagName === 'IMG' && img.dataset.fb && img.src !== img.dataset.fb) img.src = img.dataset.fb;
}, true);
document.addEventListener('keydown', e => {
  /* 메모 칸에서 Esc: 참고함 화면에서는 고치기 취소, 상세에서는 저장된 그대로면 상세 닫기(고치던 중이면 칸에서만 빠짐) */
  const nf = e.key === 'Escape' && e.target.closest('.note-form[data-note-form]');
  if (nf) {
    const id = nf.dataset.noteForm, w = nf.closest('[data-note-wrap]');
    if (w) { w.innerHTML = noteView(savedGet(id)?.note); w.closest('[data-sv]')?.querySelector('[data-note-edit]')?.focus(); }
    else if (S.detail === id && e.target.value.trim() === (savedGet(id)?.note || '')) closeDetail();
    else e.target.blur();
    return;
  }
  if (document.querySelector('dialog[open]')) return; // 단축키 안내 창: Esc는 브라우저가 닫는다(뒤의 상세까지 닫지 않게)
  if (e.key === 'Escape' && $('#app').classList.contains('nav-open')) { closeNav(); $('#menu-btn').focus({ preventScroll: true }); return; }
  if (e.target.matches('input, select, textarea, [contenteditable]')) return;
  if (e.key === 'Escape' && S.detail) { closeDetail(); return; }
  if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return;
  const code = e.code, plain = !e.shiftKey;
  const next = (plain && code === 'KeyJ') || (S.detail && e.key === 'ArrowRight');
  const prev = (plain && code === 'KeyK') || (S.detail && e.key === 'ArrowLeft');
  if (next || prev) { e.preventDefault(); navMove(next ? 1 : -1); return; }
  if (plain && code === 'KeyS' && S.detail) { const b = $('#detail-inner [data-save]'); if (b && !b.disabled) { e.preventDefault(); saveClick(b); } return; }
  if (plain && code === 'Slash') { e.preventDefault(); if ($('#app').classList.contains('has-detail') && matchMedia('(max-width: 1180px)').matches) closeDetail(); $('#q').focus(); $('#q').select(); return; }
  if (e.key === '?' || (e.shiftKey && code === 'Slash')) { e.preventDefault(); $('#keys').showModal(); }
});
$('#search-form').addEventListener('submit', e => {
  e.preventDefault();
  const q = $('#q').value.trim();
  if (S.view === 'map') go('map', { ...S.f, focus: q.replace(/^#/, ''), term: q.replace(/^#/, ''), other: '' });
  else if (LIST_VIEWS.includes(S.view) || ['overseas', 'reels', 'tiktok'].includes(S.view)) setFilter('q', q);
  else go('all', { ...VIEWS_META.all.defaults, period: '0', q }, { keepFocus: true });
});
window.addEventListener('popstate', () => { if (render()) focusTitle(); });
new IntersectionObserver(es => {
  if (es.some(x => x.isIntersecting) && LIST_VIEWS.includes(S.view) && !S.done && !S.loading && S.items.length) loadList(false);
}, { rootMargin: '900px' }).observe($('#sentinel'));

/* 자리표시가 깔린 동안 결과 칸은 aria-busy(화면낭독기가 반쯤 그린 목록을 읽지 않게), 내용이 들어오면 푼다 */
new MutationObserver(() => {
  const v = $('#view');
  if (v.querySelector('.sk')) v.setAttribute('aria-busy', 'true'); else v.removeAttribute('aria-busy');
}).observe($('#view'), { childList: true });
metaReady = loadMeta();
FOCUS.ready = loadFocus();
SV.ready = initSaved().catch(() => useLocal()).then(refreshSaveUi);
navCounts();
syncThemeButton();
render();
