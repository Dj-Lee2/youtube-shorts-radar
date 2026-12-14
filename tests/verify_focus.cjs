// 키워드 추적·업로드 패턴·CSV 받기·필터 접기 점검: node tests/verify_focus.cjs <base-url> <shot-dir>
// PLAYWRIGHT_CORE=<playwright-core 경로> CHROMIUM_PATH=<chrome 경로>
// 키워드를 넣고 빼므로 운영 주소가 아니라 RADAR_FOCUS_DB를 따로 둔 미리보기 서버에 돌린다(끝나면 넣은 것은 뺀다).
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const fs = require('fs');
const { unreach, lowContrast } = require('./verify_helpers.cjs');
const base = process.argv[2] || 'http://127.0.0.1:8792';
const shots = process.argv[3] || '/tmp';
const results = [];
const check = (name, ok, info = '') => { results.push({ name, ok, info }); console.log(`${ok ? 'PASS' : 'FAIL'} ${name} ${info}`); };
const TERM = '점검용키워드', TERM2 = '점검용 둘째';
const api = async (pg, method, path, body) => pg.evaluate(async ([method, path, body]) => {
  const r = await fetch('/api/focus' + path, { method, headers: { 'X-Radar-Focus': '1', ...(body ? { 'Content-Type': 'application/json' } : {}) }, body: body ? JSON.stringify(body) : undefined });
  return { status: r.status, json: await r.json().catch(() => ({})) };
}, [method, path, body]);
const overflow = pg => pg.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
const tapCheck = (pg, root, min = 43.5) => pg.evaluate(([root, min]) => { const bad = []; let n = 0; const half = min / 2;
  const els = [...document.querySelectorAll(['a[href]', 'button', 'select', 'input:not([type=hidden])'].map(t => `${root} ${t}`).join(','))];
  for (const el of new Set(els)) {
    if (el.closest('[inert]') || getComputedStyle(el).visibility === 'hidden' || !el.getClientRects().length) continue;
    const small = el.matches('.filters .seg button');
    el.scrollIntoView({ block: 'center', inline: 'center' });
    const r = el.getBoundingClientRect(); if (!r.width || !r.height) continue;
    n++;
    const need = small ? 24 : min, hf = small ? 12 : half, cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    const hits = (x, y) => { const h = document.elementFromPoint(x, y); return !!h && (h === el || el.contains(h)); };
    const okH = r.height >= need || (hits(cx, cy - hf) && hits(cx, cy + hf)), okW = r.width >= need || (hits(cx - hf, cy) && hits(cx + hf, cy));
    if (!okH || !okW) bad.push(`${(el.className || el.tagName).toString().split(' ')[0]}「${(el.textContent || el.getAttribute('aria-label') || '').trim().slice(0, 8)}」${Math.round(r.width)}×${Math.round(r.height)}`);
  }
  scrollTo(0, 0);
  return { n, bad };
}, [root, min]);

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, args: ['--no-sandbox'] });
  const errors = [];
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 950 }, acceptDownloads: true });
  const page = await ctx.newPage();
  page.on('pageerror', e => errors.push('pageerror: ' + e.message));
  page.on('response', r => { if (r.status() >= 400 && !/i\.ytimg|yt3\.|ggpht|youtube/.test(r.url())) errors.push(`http ${r.status()} ${r.request().method()} ${r.url()}`); });
  const ready = (pg, sel) => pg.waitForFunction(sel => !document.querySelector('#view .sk') && !!document.querySelector(sel), sel, { timeout: 60000 });

  // ---- 키워드 추적 화면
  await page.goto(base + '/focus');
  await ready(page, '.focus-picks');
  for (const t of [TERM, TERM2]) await api(page, 'DELETE', '/' + encodeURIComponent(t)); // 지난 점검이 남긴 것
  check('키워드 추적 화면', (await page.textContent('#page-title')) === '키워드 추적' && (await page.$eval('#nav a.on', a => a.dataset.nav)) === 'focus', '');
  const picks = await page.$$eval('.pick-row', rs => rs.map(r => ({ term: r.dataset.pick, lift: parseFloat(r.querySelector('.pick-lift b').textContent.replace(/[×,]/g, '')), btn: !!r.querySelector('[data-focus-add], a.btn.on') })));
  check('추천 키워드 목록', picks.length >= 5 && picks.every(p => p.term && p.lift >= 2 && p.btn), `${picks.length}개 · 첫째 ${picks[0]?.term} ×${picks[0]?.lift}`);
  // 직접 넣기: 형식이 틀리면 안내, 맞으면 목록 맨 위에 생기고 메뉴 숫자가 는다
  const before = await page.$$eval('.focus-item', x => x.length);
  await page.fill('#focus-term', '%');
  await page.press('#focus-term', 'Enter');
  check('키워드 형식 안내', (await page.textContent('#focus-error')).includes('2~30자') && (await page.$$eval('.focus-item', x => x.length)) === before, await page.textContent('#focus-error'));
  await page.fill('#focus-term', '  #' + TERM + ' ');
  await page.press('#focus-term', 'Enter');
  await page.waitForSelector(`.focus-item[data-focus="${TERM}"]`);
  const st1 = await page.evaluate(t => ({ n: document.querySelectorAll('.focus-item').length, nav: document.querySelector('#nav-focus').textContent,
    status: document.querySelector(`.focus-item[data-focus="${t}"] .focus-status`).textContent, focus: document.activeElement?.id }), TERM);
  check('키워드 넣기', st1.n === before + 1 && +st1.nav === before + 1 && st1.status.includes('첫 검색 대기') && st1.focus === 'focus-term', JSON.stringify(st1));
  await page.fill('#focus-term', TERM);
  await page.press('#focus-term', 'Enter');
  check('같은 키워드 다시 넣기 안내', (await page.textContent('#focus-error')).includes('이미 추적 중'), '');
  // 빼기 → 되돌리기 → 다시 빼기
  await page.click(`[data-focus-remove="${TERM}"]`);
  await page.waitForSelector('.focus-gone');
  const gone = await page.evaluate(() => ({ text: document.querySelector('.focus-gone').textContent, focus: document.activeElement?.textContent, nav: document.querySelector('#nav-focus').textContent }));
  check('추적 중지 뒤 되돌리기 안내', gone.text.includes('멈췄습니다') && gone.focus === '되돌리기' && +gone.nav === before, JSON.stringify(gone));
  await page.click('.focus-gone [data-focus-add]');
  await page.waitForSelector(`.focus-item[data-focus="${TERM}"]`);
  check('되돌리기', (await api(page, 'GET', '?brief=1')).json.items.some(x => x.term === TERM), '');
  // 화면 밖에서 온 쓰기 요청은 막힌다
  const csrf = await page.evaluate(async () => (await fetch('/api/focus', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{"term":"막아야함"}' })).status);
  check('머리글 없는 쓰기 요청 거절', csrf === 403, String(csrf));
  check('키워드 추적 가로 넘침 없음(1440)', (await overflow(page)) === 0, '');
  const low = await lowContrast(page);
  check('키워드 추적 글자 대비', !low.length, low.slice(0, 4).join(' | ') || '미달 0');
  const un = await unreach(page);
  check('키워드 추적 키보드로 못 여는 칸 없음', !un.length, un.join(' ') || '0');
  await page.screenshot({ path: shots + '/focus-desktop.png' });
  // 추천에서 고르기: 단추가 「추적 중」으로 바뀐다
  const pick = picks.find(p => p.term) && await page.$eval('.pick-row [data-focus-add]', b => b.dataset.focusAdd).catch(() => null);
  if (pick) {
    await page.click(`.pick-row [data-focus-add="${pick}"]`);
    await page.waitForSelector(`.focus-item[data-focus="${pick}"]`);
    const on = await page.$eval(`.pick-row[data-pick="${pick}"] a.btn.on`, a => a.textContent).catch(() => '');
    check('추천 키워드 고르기', on === '추적 중', `${pick} → ${on}`);
    await api(page, 'DELETE', '/' + encodeURIComponent(pick));
  } else check('추천 키워드 고르기', false, '고를 추천이 없음');

  // ---- 쇼츠 목록에서 검색어를 바로 추적
  await page.goto(base + '/all?period=0&q=' + encodeURIComponent(TERM2));
  await page.waitForSelector('#result-line [data-focus-add]');
  await page.click('#result-line [data-focus-add]');
  await page.waitForSelector('#result-line a.btn.on[href="/focus"]');
  const rl = await page.evaluate(() => ({ text: document.querySelector('#result-line a.btn.on').textContent, focus: document.activeElement?.textContent, nav: document.querySelector('#nav-focus').textContent }));
  check('검색 결과 줄에서 키워드 추적', rl.text === '추적 중' && rl.focus === '추적 중', JSON.stringify(rl));
  await api(page, 'DELETE', '/' + encodeURIComponent(TERM2));

  // ---- 필터 접기(넓은 화면, 쇼츠 목록): 접으면 기억하고 다른 화면의 필터는 그대로
  await page.goto(base + '/hot');
  await page.waitForSelector('#grid .card');
  const y0 = await page.$eval('#grid', g => Math.round(g.getBoundingClientRect().top));
  await page.click('[data-ftoggle]');
  const fold = await page.evaluate(() => ({ shown: getComputedStyle(document.querySelector('#filters')).display !== 'none', exp: document.querySelector('[data-ftoggle]').getAttribute('aria-expanded'),
    text: document.querySelector('[data-ftoggle]').textContent, y: Math.round(document.querySelector('#grid').getBoundingClientRect().top) }));
  check('필터 접기(넓은 화면)', !fold.shown && fold.exp === 'false' && fold.text === '필터 펼치기' && fold.y < y0 - 80, `목록 시작 ${y0}px → ${fold.y}px · ${fold.text}`);
  await page.reload();
  await page.waitForSelector('#grid .card');
  check('필터 접힘 기억', await page.$eval('#filters', f => getComputedStyle(f).display === 'none'), '');
  await page.goto(base + '/keywords');
  await ready(page, '.tagcell');
  check('목록 밖 화면의 필터는 접히지 않음', await page.$eval('#filters', f => getComputedStyle(f).display !== 'none'), '');
  await page.goto(base + '/hot');
  await page.waitForSelector('#grid .card');
  await page.click('[data-ftoggle]');
  check('필터 펼치기', await page.$eval('#filters', f => getComputedStyle(f).display !== 'none') && (await page.$eval('[data-ftoggle]', b => b.textContent)) === '필터 접기', '');

  // ---- CSV 받기: 지금 조건 그대로, 머리 줄 + 쇼츠 줄
  await page.goto(base + '/hot?period=7&hot_min=30');
  await page.waitForSelector('#grid .card');
  const total = +(await page.$eval('#result-line .rl-h b', b => b.textContent.replace(/,/g, '')));
  const [dl] = await Promise.all([page.waitForEvent('download', { timeout: 120000 }), page.click('[data-export-csv]')]);
  const csvPath = shots + '/export.csv';
  await dl.saveAs(csvPath);
  const csv = fs.readFileSync(csvPath, 'utf8');
  const lines = csv.trim().split('\r\n');
  const firstId = await page.$eval('#grid .card', c => c.dataset.id);
  check('CSV 받기', csv.charCodeAt(0) === 0xFEFF && lines[0].includes('제목,채널,구독자,조회수') && lines.length - 1 === Math.min(total, 1000) && lines[1].endsWith('/shorts/' + firstId) && /\.csv$/.test(dl.suggestedFilename()),
    `${dl.suggestedFilename()} · ${lines.length - 1}줄(목록 ${total}개) · 첫 줄 ${lines[1].slice(0, 40)}`);

  // ---- 업로드 패턴
  await page.goto(base + '/timing');
  await ready(page, '.heat');
  const heat = await page.evaluate(() => ({ rows: document.querySelectorAll('.heat tbody tr').length, cells: document.querySelectorAll('.heat td').length,
    hot: [...document.querySelectorAll('.heat td')].filter(td => parseFloat(td.style.getPropertyValue('--heat')) >= 99.9).length,
    top: document.querySelectorAll('.heat-top li').length, durs: document.querySelectorAll('.dur-bars .tbar').length, cap: !!document.querySelector('.heat caption') }));
  check('업로드 패턴 요일·시각 칸', heat.rows === 7 && heat.cells === 168 && heat.hot >= 1 && heat.top === 5 && heat.durs === 6 && heat.cap, JSON.stringify(heat));
  check('업로드 패턴 글자 대비·넘침', !(await lowContrast(page)).length && (await overflow(page)) === 0, (await lowContrast(page)).slice(0, 3).join(' | ') || '미달 0');
  await page.click('.filters .seg[data-key="period"] button[data-v="90"]');
  await page.waitForFunction(() => document.querySelector('.discovery-note')?.textContent.includes('최근 90일'));
  check('업로드 패턴 기간 바꾸기', page.url().includes('period=90'), page.url());
  await page.screenshot({ path: shots + '/timing-desktop.png' });

  // ---- 브리핑의 급상승·추적 키워드 칸
  await page.goto(base + '/');
  await page.waitForFunction(() => document.querySelector('#brief-focus') && !document.querySelector('#brief-focus').hidden, null, { timeout: 60000 });
  const bf = await page.evaluate(() => ({ panels: document.querySelectorAll('#brief-focus .panel').length, chips: document.querySelectorAll('#brief-focus .chip').length,
    links: [...document.querySelectorAll('#brief-focus .chip')].every(a => a.getAttribute('href').startsWith('/all?')),
    more: [...document.querySelectorAll('#brief-focus a.more')].map(a => a.textContent) }));
  check('브리핑 급상승·추적 키워드 칸', bf.panels === 2 && bf.chips >= 5 && bf.links && new Set(bf.more).size === 2, JSON.stringify(bf));

  // ---- 차콜 모드 대비
  await page.evaluate(() => localStorage.setItem('radar.theme', 'dark'));
  for (const [path, sel, name] of [['/focus', '.focus-picks', '키워드 추적'], ['/timing', '.heat', '업로드 패턴']]) {
    await page.goto(base + path);
    await ready(page, sel);
    const d = await lowContrast(page);
    check(`${name} 글자 대비(차콜)`, !d.length, d.slice(0, 4).join(' | ') || '미달 0');
  }
  await page.evaluate(() => localStorage.removeItem('radar.theme'));

  // ---- 모바일(390·320): 넘침 없음, 누르는 칸 44px
  const mctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 });
  const m = await mctx.newPage();
  m.on('pageerror', e => errors.push('pageerror(모바일): ' + e.message));
  for (const [path, sel, name] of [['/focus', '.focus-picks', '키워드 추적'], ['/timing', '.heat', '업로드 패턴']]) {
    await m.goto(base + path);
    await ready(m, sel);
    const tap = await tapCheck(m, '#view');
    check(`모바일 누르는 칸 44px(${name})`, !tap.bad.length, `${tap.n}칸 · 모자람 ${tap.bad.slice(0, 5).join(' ') || 0}`);
    const ov = [await overflow(m)];
    await m.setViewportSize({ width: 320, height: 700 });
    ov.push(await overflow(m));
    await m.setViewportSize({ width: 390, height: 844 });
    check(`모바일 가로 넘침 없음(${name} 390·320)`, ov.every(x => x === 0), ov.join('/'));
    await m.screenshot({ path: `${shots}/${path.slice(1)}-mobile.png`, fullPage: false });
  }
  await m.goto(base + '/hot');
  await m.waitForSelector('#grid .card');
  check('모바일 필터는 접힌 채 시작', await m.$eval('#filters', f => getComputedStyle(f).display === 'none') && (await m.$eval('[data-ftoggle]', b => b.textContent)) === '필터', '');

  await api(page, 'DELETE', '/' + encodeURIComponent(TERM));
  check('점검용 키워드 정리', !(await api(page, 'GET', '?brief=1')).json.items.some(x => [TERM, TERM2].includes(x.term)), '');
  check('콘솔·요청 오류 없음', !errors.filter(e => !e.includes('/api/focus')).length, errors.slice(0, 3).join(' | ') || '0');
  await browser.close();
  const fail = results.filter(r => !r.ok).length;
  console.log(`\n${results.length - fail}/${results.length} PASS`);
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error('ERROR', e); process.exit(2); });
