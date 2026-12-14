// 실제 사이트 점검: node tests/verify_site.cjs <base-url> <shot-dir>
// PLAYWRIGHT_CORE=<playwright-core 경로> CHROMIUM_PATH=<chrome 경로>
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const base = process.argv[2] || 'http://127.0.0.1:8791';
const shots = process.argv[3] || '/tmp';
const results = [];
const check = (name, ok, info = '') => { results.push({ name, ok, info }); console.log(`${ok ? 'PASS' : 'FAIL'} ${name} ${info}`); };
const { unreach, lowContrast } = require('./verify_helpers.cjs');
const unreachAll = [];

(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, args: ['--no-sandbox'] });
  const errors = [];
  // 데스크톱
  const page = await browser.newPage({ viewport: { width: 1440, height: 950 } });
  page.on('pageerror', e => errors.push('pageerror: ' + e.message));
  // 유튜브 썸네일(oar2.jpg)은 없으면 404 뒤 hqdefault로 바꾸므로 제외. Chrome 문구에는 주소가 없어 location으로 가른다
  const external = m => /i\.ytimg|yt3\.|ggpht|youtube/.test(m.text() + ' ' + ((m.location() || {}).url || ''));
  // 「Failed to load resource」는 주소가 안 붙고 위치가 app.js로 잡히기도 해(채널 아바타 404 등) 아래 response 감시로 대신 잡는다
  page.on('console', m => { if (m.type() === 'error' && !external(m) && !m.text().startsWith('Failed to load resource')) errors.push(`console(${results.at(-1)?.name || '시작'} 뒤): ` + m.text() + ' ' + ((m.location() || {}).url || '') + ':' + ((m.location() || {}).lineNumber ?? '')); });
  // 404 등 실패한 요청 주소(콘솔 문구에는 주소가 없어 어느 요청인지 따로 남긴다)
  page.on('response', r => { if (r.status() >= 400 && !/i\.ytimg|yt3\.|ggpht|youtube/.test(r.url())) errors.push(`http ${r.status()} ${r.request().method()} ${r.url()}`); });
  // 오늘의 브리핑(첫 화면)
  await page.goto(base + '/', { waitUntil: 'networkidle' });
  const briefOk = await page.waitForSelector('.bsec .card', { timeout: 15000 }).then(() => true).catch(() => false);
  check('브리핑 첫 화면', briefOk && (await page.$eval('#page-title', el => el.textContent)) === '오늘의 브리핑', '');
  check('브리핑 숫자 카드 6개', (await page.$$eval('.brief-stats .stat', els => els.length)) === 6, '');
  // 수집 첫날에 「24시간 새로 발견」이 수집한 쇼츠 수와 같은 값으로 나란히 보이면 안 됨(첫날은 수집한 채널 칸)
  const bst = await page.$$eval('.brief-stats .stat', els => Object.fromEntries(els.map(e => [e.querySelector('.k').textContent, e.querySelector('.v').textContent])));
  check('브리핑 새로 발견 ≠ 수집한 쇼츠', bst['수집한 쇼츠'] && (bst['24시간 새로 발견'] ? bst['24시간 새로 발견'] !== bst['수집한 쇼츠'] : !!bst['수집한 채널']), JSON.stringify(bst));
  const rows = await page.$$eval('.bsec', els => els.length);
  check('브리핑 가로 줄', rows >= 2, `${rows}줄`);
  check('브리핑 소재 막대', (await page.$$eval('.tbar', els => els.length)) > 0, '');
  const navTopics = await page.$$eval('#nav-topics a', els => els.map(a => a.textContent.trim()));
  check('사이드바 소재 탭', navTopics.length > 0, navTopics.slice(0, 4).join(', '));
  check('사이드바 묶음', (await page.$$eval('.nav-label', els => els.length)) >= 5, '');
  // 소재 「모두 보기」는 펼침 단추: aria-controls·aria-expanded가 펼침과 같이 바뀜(두 번 눌러 원래대로)
  const navMore = await page.evaluate(() => { const b = document.querySelector('#nav-more'); return { hidden: b.hidden, ctl: b.getAttribute('aria-controls'), exp: b.getAttribute('aria-expanded') }; });
  let navMoreSt = [navMore.exp];
  if (!navMore.hidden) {
    // 스크립트 click()은 포커스를 옮기지 않아 뒤의 「첫 Tab=건너뛰기 링크」 검사가 그대로 성립
    for (let i = 0; i < 2; i++) { await page.evaluate(() => document.querySelector('#nav-more').click()); navMoreSt.push(await page.evaluate(() => document.querySelector('#nav-more').getAttribute('aria-expanded') + ':' + document.querySelectorAll('#nav-topics a').length)); }
  }
  check('소재 모두 보기 aria-expanded', navMore.ctl === 'nav-topics' && navMore.exp === 'false'
    && (navMore.hidden || (navMoreSt[1].startsWith('true:') && navMoreSt[2].startsWith('false:') && +navMoreSt[1].split(':')[1] > +navMoreSt[2].split(':')[1])), `${navMore.hidden ? '숨김 ' : ''}${navMoreSt.join(' → ')}`);
  // 소재 「모두 보기」: 보이는 글자는 작아도 누르는 범위 높이 24px 이상(가운데 ±11.5px 지점이 같은 단추)
  const moreHit = await page.evaluate(() => {
    const b = document.querySelector('#nav-more'); if (b.hidden) return null;
    // 메뉴가 늘면 사이드바 스크롤 아래에 있을 수 있으므로 먼저 실제로 노출한다.
    b.scrollIntoView({ block: 'center' });
    const r = b.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    return { h: Math.round(r.height), ok: [-11.5, 11.5].every(d => document.elementFromPoint(x, y + d)?.closest('#nav-more') === b) };
  });
  check('소재 모두 보기 누르는 범위 24px', !moreHit || moreHit.ok, moreHit ? `보이는 높이 ${moreHit.h}px · ±11.5px ${moreHit.ok ? '같은 단추' : '벗어남'}` : '숨김');
  check('브리핑 탭 강조', (await page.$eval('#nav a.on', el => el.dataset.nav)) === 'brief', '');
  const topSub = await page.$eval('.bsec .bsec-h span', el => el.textContent).catch(() => '');
  const topBadge = await page.$eval('.bsec .card .t-mult', el => el.dataset.k).catch(() => '');
  check('브리핑 떡상 TOP 평소 대비순', topSub === '평소 대비순' && topBadge === 'rel', `${topSub} · 배지 ${topBadge}`);
  // 정렬 기준이 배수가 아닌 줄(24시간 증가순)에는 배수 배지를 안 붙인다(×0.01 같은 배지 제거)
  const fastBadges = await page.evaluate(() => { const s = [...document.querySelectorAll('.bsec')].find(x => x.querySelector('h2').textContent.includes('빠르게')); return s ? s.querySelectorAll('.t-mult').length : -1; });
  check('브리핑 빠르게 크는 줄 배수 배지 없음', fastBadges <= 0, fastBadges < 0 ? '줄 없음' : `${fastBadges}개`);
  const statSub = await page.$eval('.brief-stats .stat .s', el => el.textContent).catch(() => '');
  check('브리핑 숫자 카드 조회 1만+ 하한', statSub.includes('조회 1만+'), statSub);
  unreachAll.push(...(await unreach(page)).map(x => '/:' + x));
  // 이동하는 칸은 진짜 링크: 카드(?v=)·떡상 채널 줄(/c/)·해시태그·키워드 칩(전체 쇼츠)
  const briefLinks = await page.evaluate(() => ({
    card: [...document.querySelectorAll('.bsec .card')].every(a => a.tagName === 'A' && /[?&]v=/.test(a.getAttribute('href'))),
    mr: [...document.querySelectorAll('.mr')].every(a => a.tagName === 'A' && a.getAttribute('href').startsWith('/c/')),
    chip: [...document.querySelectorAll('.chips .chip')].every(a => a.tagName === 'A' && a.getAttribute('href').startsWith('/all?')),
    n: document.querySelectorAll('.bsec .card, .mr, .chips .chip').length }));
  check('브리핑 카드·채널 줄·칩이 링크', briefLinks.card && briefLinks.mr && briefLinks.chip && briefLinks.n > 10, JSON.stringify(briefLinks));
  // 같은 이름 링크는 같은 곳으로(2.4.4): 「더 보기」 6개는 화면낭독기 이름에 대상이 붙어 서로 다르고, 이름이 같은데 주소가 다른 링크 0개
  const linkNames = await page.evaluate(() => {
    const nm = a => (a.getAttribute('aria-label') || a.textContent).replace(/\s+/g, ' ').trim();
    const by = new Map();
    for (const a of document.querySelectorAll('#view a[href]')) { const k = nm(a); if (!by.has(k)) by.set(k, new Set()); by.get(k).add(a.getAttribute('href')); }
    const more = [...document.querySelectorAll('#view a.more')].map(nm);
    return { more, moreVisible: [...document.querySelectorAll('#view a.more')].every(a => { const c = a.cloneNode(true); c.querySelectorAll('.sr').forEach(e => e.remove()); return c.textContent.trim() === '더 보기'; }),
      clash: [...by].filter(([, hs]) => hs.size > 1).map(([k]) => k.slice(0, 30)) };
  });
  check('브리핑 「더 보기」 링크 이름 구분', linkNames.more.length >= 4 && new Set(linkNames.more).size === linkNames.more.length
    && linkNames.more.every(n => n.startsWith('더 보기: ')) && linkNames.moreVisible && !linkNames.clash.length,
    `${linkNames.more.join(' / ')} · 같은 이름 다른 주소 ${linkNames.clash.join(', ') || 0}`);
  // 본문 건너뛰기: 첫 Tab은 건너뛰기 링크(화면 안에 보임) → Enter로 제목 → 다음 Tab은 검색창
  await page.evaluate(() => document.activeElement?.blur());
  await page.keyboard.press('Tab');
  const skip = await page.evaluate(() => { const a = document.activeElement, r = a.getBoundingClientRect(); return { cls: a.className, txt: a.textContent, vis: r.top >= 0 && r.bottom <= innerHeight }; });
  await page.keyboard.press('Enter');
  const skipTo = await page.evaluate(() => document.activeElement?.id);
  await page.keyboard.press('Tab');
  const skipNext = await page.evaluate(() => document.activeElement?.id);
  check('본문 건너뛰기 링크', skip.cls === 'skip-link' && skip.vis && skipTo === 'page-title' && skipNext === 'q', `${skip.cls}(${skip.vis ? '보임' : '안 보임'}) → ${skipTo} → ${skipNext}`);
  // 결과로 건너뛰기: 본문 건너뛰기 다음 Tab이 「결과로 건너뛰기」(보임) → Enter로 첫 쇼츠 카드
  const skipList = async (pg) => {
    // blur()는 Tab 시작점을 지우지 못하므로 첫 건너뛰기 링크에 포커스를 둔 뒤 Tab 한 번 = 두 번째 칸
    await pg.evaluate(() => document.querySelector('.skip-link').focus());
    await pg.keyboard.press('Tab');
    const a = await pg.evaluate(() => { const e = document.activeElement, r = e.getBoundingClientRect(); return { id: e.id, vis: r.top >= 0 && r.bottom <= innerHeight && getComputedStyle(e).transform === 'none' }; });
    await pg.keyboard.press('Enter');
    const to = await pg.evaluate(() => { const e = document.activeElement, first = document.querySelector('#view [data-id]:not(.sk)'); const fl = first && (first.matches('a[href]') ? first : first.querySelector('a[href]')); return { same: !!fl && e === fl, tag: e.tagName + '.' + (e.className || '').split(' ')[0] }; });
    return { ...a, ...to };
  };
  const slBrief = await skipList(page);
  check('결과로 건너뛰기(브리핑)', slBrief.id === 'skip-list' && slBrief.vis && slBrief.same, `${slBrief.id}(${slBrief.vis ? '보임' : '안 보임'}) → ${slBrief.tag}`);
  // 키보드: 첫 카드에 포커스 → Enter로 상세(링크 기본 동작) → 커서는 닫기 단추, Esc로 닫으면 그 카드로
  await page.focus('.bsec .card');
  const kbId = await page.$eval('.bsec .card', el => el.dataset.id);
  await page.keyboard.press('Enter');
  const kbDetail = await page.waitForSelector('.d-title', { timeout: 30000 }).then(() => true).catch(() => false);
  check('키보드 Enter로 카드 상세 열기', kbDetail && page.url().includes('v='), '');
  const dFocus = await page.evaluate(() => { const a = document.activeElement; return a?.matches('#detail [data-close]') ? 'close' : (a?.tagName + '.' + a?.className); });
  check('상세 열면 커서가 닫기 단추로', dFocus === 'close', dFocus);
  const dLinks = await page.evaluate(() => ({ dch: document.querySelector('.d-ch')?.tagName, minis: [...document.querySelectorAll('.mini')].map(a => a.tagName === 'A' && !!a.querySelector('img').alt) }));
  check('상세 채널 줄·다른 쇼츠가 링크(썸네일 대체 문구)', dLinks.dch === 'A' && dLinks.minis.every(Boolean), `${dLinks.dch} · 다른 쇼츠 ${dLinks.minis.length}`);
  unreachAll.push(...(await unreach(page)).map(x => '상세:' + x));
  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);
  const back = await page.evaluate(() => { const a = document.activeElement; return { id: a?.dataset?.id, first: a === document.querySelector('.bsec .card') }; });
  check('상세 닫으면 연 카드로 커서 복귀', back.id === kbId && back.first, JSON.stringify(back));
  // 화면 전환(메뉴 링크·뒤로 가기)이면 커서가 새 화면 제목으로
  await page.focus('#nav a[data-nav="hot"]');
  await page.keyboard.press('Enter');
  await page.waitForSelector('#grid .card', { timeout: 15000 });
  const navTo = await page.evaluate(() => [document.activeElement?.id, document.querySelector('#page-title').textContent]);
  await page.goBack();
  await page.waitForSelector('.bsec .card', { timeout: 15000 });
  const backTo = await page.evaluate(() => [document.activeElement?.id, document.querySelector('#page-title').textContent]);
  check('화면 전환 때 커서가 제목으로', navTo[0] === 'page-title' && navTo[1] === '떡상 쇼츠' && backTo[0] === 'page-title' && backTo[1] === '오늘의 브리핑', `${navTo.join(':')} · 뒤로 ${backTo.join(':')}`);
  await page.screenshot({ path: `${shots}/v-brief.png` });

  await page.goto(base + '/hot', { waitUntil: 'networkidle' });
  await page.waitForSelector('#grid .card', { timeout: 15000 });
  const n = await page.$$eval('#grid .card', els => els.length);
  check('떡상 목록 카드', n > 0, `${n}개`);
  const badge = await page.$eval('#grid .card .t-mult', el => [el.dataset.k, el.querySelector('small').textContent + el.querySelector('b').textContent, el.querySelector('.sr')?.textContent || '']).catch(() => null);
  check('평소 대비 배지', !!badge && badge[0] === 'rel' && /^평소×[\d.,]+$/.test(badge[1]), badge ? badge.join(' ') : '');
  // 썸네일 위 숫자에 낭독 문구(배지 「평소 대비 N배」·조회수·길이). 썸네일은 같은 링크 안에 제목 글자가 있어 alt=""(중복 낭독 방지)
  const cardSr = await page.$eval('#grid .card', el => ({ b: el.querySelector('.t-mult .sr')?.textContent || '', v: el.querySelector('.t-views .sr')?.textContent || '', alt: el.querySelector('.thumb img').getAttribute('alt'), hid: [...el.querySelectorAll('svg')].every(x => x.getAttribute('aria-hidden') === 'true') }));
  check('카드 낭독 문구', /^평소 대비 [\d.,]+배$/.test(cardSr.b) && cardSr.v === '조회수 ' && cardSr.alt === '' && cardSr.hid, JSON.stringify(cardSr));
  check('떡상 쇼츠 기본 정렬 평소 대비', (await page.$eval('select[data-key="sort"]', el => el.value)) === 'rel'
    && (await page.$eval('select[data-key="sort"] option', el => el.textContent)) === '평소 대비순', '');
  // 필터 이름·선택 상태(화면낭독기): 선택 상자는 label for, 단추 묶음은 role=group 이름, 고른 단추는 aria-pressed, 검색창 aria-label
  const a11y = {
    sort: await page.getByRole('combobox', { name: '정렬', exact: true }).count(),
    topic: await page.getByRole('combobox', { name: '소재', exact: true }).count(),
    views: await page.getByRole('group', { name: '조회수', exact: true }).count(),
    search: await page.getByRole('searchbox', { name: '쇼츠 검색', exact: true }).count(),
    pressed: await page.getByRole('group', { name: '조회수', exact: true }).getByRole('button', { pressed: true }).allTextContents(),
  };
  check('필터 이름(선택 상자·단추 묶음·검색창)', a11y.sort === 1 && a11y.topic === 1 && a11y.views === 1 && a11y.search === 1, JSON.stringify(a11y));
  const segSt = await page.$$eval('.filters .seg', segs => segs.map(sg => { const b = [...sg.querySelectorAll('button')];
    return b.every(x => x.getAttribute('aria-pressed') === String(x.classList.contains('on'))) && b.filter(x => x.getAttribute('aria-pressed') === 'true').length === 1; }));
  check('필터 단추 aria-pressed', segSt.length >= 4 && segSt.every(Boolean) && a11y.pressed.join() === '1만+', `${segSt.filter(Boolean).length}/${segSt.length} · 조회수 ${a11y.pressed.join()}`);
  // 키보드로 단추를 고르면 필터 줄을 다시 그려도 커서가 같은 단추에 남는다(선택 상자도 같은 칸에)
  await page.focus('.seg[data-key="dur"] button[data-v="s"]');
  await page.keyboard.press('Enter');
  await page.waitForTimeout(300);
  const kf = await page.evaluate(() => { const a = document.activeElement; return { k: a?.parentElement?.dataset?.key, v: a?.dataset?.v, p: a?.getAttribute('aria-pressed') }; });
  await page.selectOption('#f-sort', 'views');
  await page.waitForTimeout(300);
  const sf = await page.evaluate(() => document.activeElement?.id);
  check('키보드로 필터 고른 뒤 커서 유지', kf.k === 'dur' && kf.v === 's' && kf.p === 'true' && sf === 'f-sort' && page.url().includes('dur=s'), `${JSON.stringify(kf)} · 선택 상자 ${sf}`);
  await page.selectOption('#f-sort', 'rel');
  await page.click('.seg[data-key="dur"] button[data-v=""]');
  await page.waitForSelector('#grid .card', { timeout: 15000 });
  await page.waitForTimeout(500);
  // 평소 대비(조회수 ÷ 채널 중앙값) 정렬 API
  const relApi = await page.evaluate(async () => {
    const j = await (await fetch('/api/videos?tab=all&period=0&sort=rel&limit=30')).json();
    const r = j.items.map(v => v.rel);
    const known = r.filter(x => x != null);
    return { n: r.length, known: known.length, sorted: known.every((x, i) => i === 0 || known[i - 1] >= x), nullsLast: r.indexOf(null) === -1 || r.slice(r.indexOf(null)).every(x => x == null), top: known[0] };
  });
  check('평소 대비 정렬 API', relApi.known > 0 && relApi.sorted && relApi.nullsLast, `${relApi.known}/${relApi.n} 최고 ×${relApi.top}`);
  const total = await page.$eval('#result-line b', el => el.textContent).catch(() => '');
  check('결과 개수 표시', /\d/.test(total), total);
  const floor = await page.evaluate(() => ({ on: document.querySelector('.seg[data-key="views"] button.on')?.dataset.v,
    chip: document.querySelector('[data-clear="views"]')?.textContent || '', min: Math.min(...S.items.map(v => v.views)) }));
  check('떡상 쇼츠 조회수 1만+ 기본', floor.on === '10000' && floor.chip.includes('1만+') && floor.min >= 10000, `${floor.on} · ${floor.chip} · 최소 ${floor.min}`);
  await page.screenshot({ path: `${shots}/v-home.png` });

  // 필터: 구독자 대비 ×10+ (구독자 대비순으로 바꾸면 배지도 구독자 대비)
  await page.click('.seg[data-key="hot_min"] button[data-v="10"]');
  await page.waitForTimeout(1200);
  await page.selectOption('select[data-key="sort"]', 'mult');
  await page.waitForTimeout(1200);
  const mults = await page.$$eval('#grid .card .t-mult', els => els.map(e => [e.dataset.k, parseFloat(e.querySelector('b').textContent.replace(/[×,]/g, ''))]));
  check('×10+ 필터 적용', mults.length === 0 || mults.every(([k, m]) => k === 'mult' && m >= 10), `${mults.length}개 최소 ${Math.min(...mults.map(x => x[1]))}`);
  check('필터가 주소에 반영', page.url().includes('hot_min=10') && page.url().includes('sort=mult'), page.url());
  await page.selectOption('select[data-key="sort"]', 'rel');
  await page.waitForSelector('#result-line b');
  // 조회수 하한 칩 해제 → 주소에 views=0, 개수는 같거나 늘어남
  const nBefore = await page.$eval('#result-line b', el => +el.textContent.replace(/,/g, ''));
  await page.click('[data-clear="views"]');
  await page.waitForSelector('#result-line b');
  const nAfter = await page.$eval('#result-line b', el => +el.textContent.replace(/,/g, ''));
  const segOn = await page.$eval('.seg[data-key="views"] button.on', el => el.dataset.v).catch(() => '');
  check('조회수 하한 해제', page.url().includes('views=0') && segOn === '0' && nAfter >= nBefore && !(await page.$('[data-clear="views"]')), `${nBefore} → ${nAfter}`);

  // 상세
  await page.click('.seg[data-key="hot_min"] button[data-v="3"]');
  await page.waitForTimeout(1200);
  await page.click('#grid .card');
  await page.waitForSelector('.d-title', { timeout: 30000 });
  const title = await page.$eval('.d-title', el => el.textContent);
  check('상세 패널 열림', title.length > 0, title.slice(0, 30));
  check('상세 주소 v=', page.url().includes('v='), '');
  // 화면 설명: 상세를 열어 본문이 좁아져도 말줄임 없이 줄바꿈, 고정 머리줄 밖(머리줄 높이는 scroll-padding 84px 안)
  const descSt = await page.evaluate(() => { const d = document.querySelector('#page-desc'), cs = getComputedStyle(d);
    return { out: !d.closest('.top'), ws: cs.whiteSpace, ov: cs.overflowX, clip: d.scrollWidth > d.clientWidth + 1 || d.scrollHeight > d.clientHeight + 1,
      n: d.textContent.length, top: Math.round(document.querySelector('.top').getBoundingClientRect().height) }; });
  check('상세 열어도 화면 설명 안 잘림', descSt.out && descSt.ws === 'normal' && descSt.ov === 'visible' && !descSt.clip && descSt.n > 10 && descSt.top <= 84, JSON.stringify(descSt));
  const tiles = await page.$$eval('.tile .k', els => els.map(e => e.textContent));
  check('지표 타일 3~6개·평소 대비 먼저', tiles.length >= 3 && tiles.length <= 6 && tiles[0] === '조회수' && tiles[1] === '평소 대비' && tiles.includes('게시'), tiles.join('·'));
  const tileVals = await page.$$eval('.tile .v', els => els.map(e => e.textContent.trim()));
  check('빈 타일("-") 없음', tileVals.every(t => t && t !== '-' && !t.includes('×-')), tileVals.join('·'));
  const relSub = await page.$eval('.tile[title] .s', el => el.textContent).catch(() => '');
  check('평소 대비에 채널 안 순위', /개 중 [\d,]+위/.test(relSub), relSub);
  const nwLines = await page.$$eval('.tile .s .nw', els => els.map(e => e.getClientRects().length));
  check('타일 보조줄 마디 안 끊김', nwLines.length >= 1 && nwLines.every(n => n === 1), nwLines.join(','));
  const chartState = await page.$eval('#chart', el => ({ ay: el.querySelectorAll('.ay').length, empty: !!el.querySelector('.chart-empty'), w: el.querySelector('svg') ? el.querySelector('svg').viewBox.baseVal.width : 0, cw: el.clientWidth }));
  check('그래프 y축 눈금(또는 측정 1회 안내)', chartState.empty || (chartState.ay >= 2 && Math.abs(chartState.w - chartState.cw) <= 2), JSON.stringify(chartState));
  const savedId = await page.$eval('[data-save]', el => el.dataset.save);
  await page.click('[data-save]');
  await page.waitForTimeout(300);
  check('참고함 담기', (await page.$eval('#nav-saved', el => el.textContent)) === '1' && !!(await page.$('[data-save].on')), '');
  // 담으면 메모 칸이 열리고 커서가 거기로 간다 → Enter로 저장(이 브라우저 저장)
  const noteFocus = await page.evaluate(() => !!document.querySelector('#save-box .note-form input') && document.activeElement?.id === 'note-' + document.querySelector('[data-save]').dataset.save);
  check('담기 후 메모 칸·커서', noteFocus, '');
  const memo1 = '첫 문장 질문형 후킹 점검';
  await page.fill('#save-box .note-form input', memo1);
  await page.press('#save-box .note-form input', 'Enter');
  await page.waitForTimeout(400);
  const localNote = await page.evaluate(() => (JSON.parse(localStorage.getItem('radar.saved') || '[]')[0] || {}).note);
  check('메모 저장(이 브라우저)', localNote === memo1 && (await page.$eval('#toast', el => el.textContent)) === '메모를 저장했습니다', String(localNote));
  await page.screenshot({ path: `${shots}/v-detail.png` });
  await page.keyboard.press('Escape');
  await page.waitForTimeout(300);
  check('Esc로 닫힘', !(await page.$eval('#app', el => el.classList.contains('has-detail'))), '');

  // 여러 번 측정된 쇼츠(최근 시간당 값이 있으면 측정 2회 이상): y축 눈금이 그려지고, 증가 타일이 채워진다
  const multiId = await page.evaluate(async () => {
    const r = await (await fetch('/api/videos?tab=all&sort=vph&views=0&limit=1')).json();
    return r.items && r.items[0] ? r.items[0].id : null;
  });
  if (multiId) {
    await page.goto(base + '/all?v=' + multiId, { waitUntil: 'networkidle' });
    await page.waitForSelector('#chart', { timeout: 30000 });
    await page.click('#chart-range button[data-range="0"]');
    await page.waitForTimeout(300);
    const cr = await page.evaluate(() => { const g = document.querySelector('#chart-range');
      return { role: g.getAttribute('role'), name: g.getAttribute('aria-label'), on: [...g.querySelectorAll('button[aria-pressed="true"]')].map(b => b.dataset.range).join(), h: g.closest('.sec').querySelector('h3').textContent }; });
    check('그래프 기간 단추 묶음(aria-pressed·제목과 분리)', cr.role === 'group' && cr.name === '그래프 기간' && cr.on === '0' && cr.h === '조회수 추이', JSON.stringify(cr));
    const cs = await page.$eval('#chart', el => ({ ay: [...el.querySelectorAll('.ay')].map(t => t.textContent), grid: el.querySelectorAll('line[stroke-dasharray]').length, empty: !!el.querySelector('.chart-empty') }));
    const mk = await page.$$eval('.tile .k', els => els.map(e => e.textContent));
    check('여러 번 측정: y축 눈금·격자', !cs.empty && cs.ay.length >= 2 && cs.grid >= 1 && cs.ay.every(t => t && t !== '-'), cs.ay.join('·'));
    check('여러 번 측정: 증가·속도 타일', mk.length >= 3 && mk.length <= 6 && (mk.includes('최근 시간당') || mk.length === 6), mk.join('·'));
    await page.screenshot({ path: `${shots}/v-detail-multi.png` });
    await page.goto(base + '/hot', { waitUntil: 'networkidle' });
    await page.waitForSelector('#grid .card', { timeout: 30000 });
  } else check('여러 번 측정 쇼츠 있음', false, '시간당 값 있는 쇼츠 없음');

  // 대본이 아직 없는 평소 대비 상위 쇼츠: 상세에 실제 수집 대기 순번(또는 재시도 안내)이 나온다
  const xv = await page.evaluate(async () => {
    const r = await (await fetch('/api/videos?tab=hot&sort=rel&period=30&views=10000&limit=60')).json();
    const it = (r.items || []).find(x => !x.extra);
    if (!it) return null;
    const d = await (await fetch('/api/video/' + it.id)).json();
    return { id: it.id, xq: d.xq || null };
  });
  if (xv) {
    await page.goto(base + '/hot?v=' + xv.id, { waitUntil: 'networkidle' });
    await page.waitForSelector('#x-note', { timeout: 30000 });
    const note = await page.$eval('#x-note', el => el.textContent);
    const okNote = xv.xq && (xv.xq.pos ? new RegExp(`수집 대기 ${xv.xq.pos.toLocaleString('ko-KR')}번째`).test(note) : /다시 시도|모으지 않습니다/.test(note));
    check('대본 수집 대기 순번 안내', !!okNote, `${xv.xq ? `${xv.xq.why} ${xv.xq.pos ?? ''}` : 'xq 없음'} · ${note.slice(0, 40)}`);
    await page.goto(base + '/hot', { waitUntil: 'networkidle' });
    await page.waitForSelector('#grid .card', { timeout: 30000 });
  } else check('대본 없는 떡상 쇼츠 있음', false, '');

  // 댓글은 모았는데 대본이 없는 쇼츠: 「자막 없음」과 「요청 제한으로 못 받음(다시 시도)」을 구분해 안내
  const nv = await page.evaluate(async () => {
    const r = await (await fetch('/api/videos?tab=hot&sort=rel&period=60&views=0&limit=200')).json();
    for (const it of (r.items || []).filter(x => x.extra).slice(0, 60)) {
      const d = await (await fetch('/api/video/' + it.id)).json();
      if (d.extra && !d.extra.transcript) return { id: it.id, why: d.xq ? d.xq.why : null };
    }
    return null;
  });
  if (nv) {
    await page.goto(base + '/hot?v=' + nv.id, { waitUntil: 'networkidle' });
    await page.waitForSelector('#x-note', { timeout: 30000 });
    const note = await page.$eval('#x-note', el => el.textContent);
    const want = nv.why === 'sub' ? /요청 제한.*댓글·좋아요는 모았/ : /한국어 자막\(자동 자막 포함\)이 없습니다/;
    check('대본 없는 사유(자막 없음/못 받음) 구분', want.test(note), `${nv.why || '자막 없음'} · ${note.slice(0, 40)}`);
    await page.goto(base + '/hot', { waitUntil: 'networkidle' });
    await page.waitForSelector('#grid .card', { timeout: 30000 });
  } else console.log('  (참고) 댓글만 있고 대본 없는 쇼츠가 목록 앞쪽에 없어 안내 문구 검사는 건너뜀');

  // 채널 이동
  await page.click('#grid .card');
  await page.waitForSelector('.d-ch', { timeout: 30000 });
  await page.click('.d-ch');
  await page.waitForSelector('.ch-head h2', { timeout: 30000 });
  const chName = await page.$eval('.ch-head h2', el => el.textContent);
  check('채널 화면', chName.length > 0, chName);
  await page.click('[data-watch]');
  await page.waitForTimeout(300);
  check('채널 찜', (await page.$eval('#nav-watch', el => el.textContent)) === '1', '');
  await page.screenshot({ path: `${shots}/v-channel.png` });

  await page.click('#nav a[data-nav="saved"]');
  await page.waitForSelector('#svlist .sv', { timeout: 30000 });
  const svRow = await page.evaluate(() => ({ ids: [...document.querySelectorAll('#svlist .sv[data-id]')].map(e => e.dataset.id).join(),
    note: document.querySelector('#svlist .sv-note .txt')?.textContent || '', kv: [...document.querySelectorAll('#svlist .sv-kv dt')].map(e => e.textContent).join(','),
    line: document.querySelector('#svlist .sv-line')?.textContent || '', where: document.querySelector('#result-line')?.textContent || '', copyAll: !!document.querySelector('[data-copy-saved]') }));
  check('참고함 화면: 줄 목록·메모·첫 줄', svRow.ids === savedId && svRow.note === memo1 && svRow.kv === '첫 줄,메모' && svRow.line.length > 0 && svRow.where.includes('이 브라우저 저장') && svRow.copyAll, `${svRow.ids} · ${svRow.note} · ${svRow.line.slice(0, 30)}`);
  const allText = await page.evaluate(() => savedText(S.saved));
  check('참고함 전체 복사 내용', allText.includes(memo1) && allText.includes('https://www.youtube.com/shorts/' + savedId) && allText.startsWith('떡상레이더 참고함 1개'), allText.split('\n').slice(0, 3).join(' / '));
  // 참고함 화면에서 메모 고치기: 줄(상세)은 안 열리고 메모만 바뀐다
  await page.click('[data-note-edit]');
  const memo2 = '3초 반전 타이밍 참고';
  await page.fill('#svlist .sv-note input', memo2);
  await page.press('#svlist .sv-note input', 'Enter');
  await page.waitForTimeout(400);
  const edited = await page.evaluate(() => ({ txt: document.querySelector('#svlist .sv-note .txt')?.textContent, ls: (JSON.parse(localStorage.getItem('radar.saved') || '[]')[0] || {}).note, detail: document.querySelector('#app').classList.contains('has-detail'), btn: document.querySelector('[data-note-edit]').textContent }));
  check('참고함 메모 고치기', edited.txt === memo2 && edited.ls === memo2 && !edited.detail && edited.btn === '메모 고치기', JSON.stringify(edited));
  const metaNotes = await page.evaluate(() => S.meta?.notes);
  if (metaNotes) {
    check('서버 저장 토큰 칸(이 브라우저 저장일 때)', !!(await page.$('#token-form #token-in[type="password"]')), '');
    await page.fill('#token-in', 'short');
    await page.click('#token-form button');
    await page.waitForTimeout(200);
    check('토큰 형식 오류 안내(서버 요청 없이)', (await page.$eval('#token-err', el => el.textContent)).includes('형식'), '');
  }
  await page.screenshot({ path: `${shots}/v-saved.png` });
  const TOK = process.env.RADAR_TEST_TOKEN;
  if (TOK && metaNotes) {
    const sget = async () => (await (await fetch(base + '/api/saved', { headers: { Authorization: 'Bearer ' + TOK } })).json()).items || [];
    // 토큰 등록 → 이 브라우저 참고함(메모 포함)이 서버로 옮겨지고 localStorage는 비워진다
    await page.fill('#token-in', TOK);
    await page.click('#token-form button');
    await page.waitForFunction(() => (document.querySelector('#result-line')?.textContent || '').includes('서버 저장'), null, { timeout: 30000 });
    let srv = await sget();
    const ls = await page.evaluate(() => [JSON.parse(localStorage.getItem('radar.saved') || '[]').length, JSON.parse(localStorage.getItem('radar.saved.moved') || '[]').length]);
    check('토큰 등록 → 서버로 옮기기', srv.length === 1 && srv[0].vid === savedId && srv[0].note === memo2 && ls[0] === 0 && ls[1] === 1
      && (await page.$eval('#nav-saved', el => el.textContent)) === '1' && !!(await page.$('[data-token-off]')), `서버 ${srv.length}개 · 메모 ${srv[0]?.note} · 로컬 ${ls}`);
    await page.click('[data-note-edit]');
    await page.fill('#svlist .sv-note input', '서버 메모');
    await page.press('#svlist .sv-note input', 'Enter');
    await page.waitForTimeout(500);
    srv = await sget();
    check('서버 저장: 메모 고치기', srv[0]?.note === '서버 메모', srv[0]?.note || '');
    // 다른 기기: 등록 링크(#token=)로 열면 토큰은 주소에서 바로 지워지고 서버 참고함이 보인다
    const p2 = await browser.newPage({ viewport: { width: 1280, height: 900 } });
    p2.on('pageerror', e => errors.push('p2 pageerror: ' + e.message));
    await p2.goto(base + '/saved#token=' + TOK, { waitUntil: 'networkidle' });
    await p2.waitForSelector('#svlist .sv[data-id]', { timeout: 30000 });
    const p2s = await p2.evaluate(() => ({ url: location.href, ids: [...document.querySelectorAll('#svlist .sv[data-id]')].map(e => e.dataset.id).join(), note: document.querySelector('.sv-note .txt')?.textContent, tok: !!localStorage.getItem('radar.token') }));
    check('등록 링크로 다른 기기 연결', !p2s.url.includes('token') && p2s.ids === savedId && p2s.note === '서버 메모' && p2s.tok, `${p2s.url.includes('token') ? '토큰이 주소에 남음' : p2s.url.replace(base, '')} · ${p2s.ids}`);
    // 상세에서 빼기 → 서버에서도 빠짐, 다른 기기 메뉴 수도 0
    await p2.goto(base + '/saved?v=' + savedId, { waitUntil: 'networkidle' });
    await p2.waitForSelector('#detail-inner [data-save].on', { timeout: 30000 });
    check('상세에 담긴 메모 보임', (await p2.$eval('#save-box input', el => el.value)) === '서버 메모', '');
    await p2.click('#detail-inner [data-save]');
    await p2.waitForTimeout(600);
    srv = await sget();
    check('서버 저장: 빼기', srv.length === 0 && (await p2.$eval('#nav-saved', el => el.textContent)) === '' && !(await p2.$('#save-box .note-form')), `서버 ${srv.length}개`);
    await p2.close();
    await page.click('[data-token-off]');
    await page.waitForTimeout(300);
    check('연결 끊기 → 이 브라우저 저장', !(await page.evaluate(() => localStorage.getItem('radar.token'))) && !!(await page.$('#token-form')), '');
  } else console.log('  (참고) RADAR_TEST_TOKEN 없음: 서버 저장 화면 검사는 건너뜀');
  await page.click('#nav a[data-nav="watch"]');
  const wOk = await page.waitForSelector('.wch', { timeout: 30000 }).then(() => true).catch(() => false);
  check('찜한 채널 화면', wOk && (await page.$$eval('#grid .card', els => els.length)) > 0, '');
  check('찜 채널 칩 이름이 채널 링크', await page.$$eval('.wch', els => els.every(e => e.querySelector('a.nm[href^="/c/"]'))), '');
  unreachAll.push(...(await unreach(page)).map(x => '/watch:' + x));
  await page.screenshot({ path: `${shots}/v-watch.png` });
  await page.click('[data-unwatch]');
  await page.waitForTimeout(500);
  check('찜 해제', (await page.$eval('#nav-watch', el => el.textContent)) === '', '');

  const firstTopic = await page.$eval('#nav-topics a', a => [a.getAttribute('href'), a.querySelector('span:nth-child(2)').textContent]);

  const leaks = [], kbLinks = {};
  let rising = null, smallMin = null, statusCards = [], kwInfo = [];
  for (const [path, sel, label] of [['/rising', '#view', '지금 도는 중'], ['/fresh', '#view', '갓 올라온 쇼츠'], ['/small', '#grid .card', '작은 채널 대박'],
    [firstTopic[0], '#grid .card', firstTopic[1]], ['/all', '#grid .card', '전체 쇼츠'], ['/channels', '.rank-row', '떡상 채널'], ['/tags', '#view', '뜨는 해시태그'],
    ['/keywords', '.tagcell', '뜨는 키워드'], ['/scripts', '.script', '대본 모음'], ['/status', '.stat', '수집 현황']]) {
    await page.goto(base + path + (path === '/channels' || path === '/tags' ? '?period=0&mult=1' : ''), { waitUntil: 'networkidle' });
    const ok = await page.waitForSelector(sel, { timeout: 30000 }).then(() => true).catch(() => false);
    const h = await page.$eval('#page-title', el => el.textContent);
    const on = await page.$eval('#nav a.on', el => el.getAttribute('href')).catch(() => '');
    check(label + ' 화면', ok && h === label && on === path, `${h} · 강조 ${on}`);
    unreachAll.push(...(await unreach(page)).map(x => path + ':' + x));
    if (path === '/channels') kbLinks.ch = await page.$$eval('.rank-row:not(.rank-head)', els => els.every(a => a.tagName === 'A' && a.getAttribute('href').startsWith('/c/')) && els.length);
    if (path === '/keywords') kbLinks.kw = await page.$$eval('.tagcell', els => els.every(a => a.tagName === 'A' && /[?&]q=/.test(a.getAttribute('href'))) && els.length);
    if (path === '/keywords') kwInfo = await page.$$eval('.tagcell', els => els.map(a => ({ w: a.querySelector('.tg').textContent,
      few: a.classList.contains('few'), n: +(/쓴 쇼츠 ([\d,]+)개/.exec(a.querySelector('.kw-share').textContent) || [0, 0])[1].replace(/,/g, ''),
      pct: a.querySelector('.kw-share').textContent.includes('%'), bold: !!a.querySelector('.kw-share b') })));
    if (path === '/tags') kbLinks.tag = await page.$$eval('.tagcell', els => els.every(a => a.tagName === 'A' && /[?&]tag=/.test(a.getAttribute('href'))) && els.length);
    if (path === '/scripts') kbLinks.sc = await page.$$eval('.script', els => els.every(e => e.querySelector('a.sc-open[href*="v="]')) && els.length);
    if (path === '/rising') rising = await page.evaluate(() => ({ badges: document.querySelectorAll('#grid .t-mult').length,
      cards: document.querySelectorAll('#grid .card').length, g24: [...document.querySelectorAll('#grid .c-stats')].filter(e => e.textContent.includes('24시간')).length }));
    if (path === '/small') smallMin = await page.evaluate(() => Math.min(...S.items.map(v => v.views)));
    if (path === '/status') statusCards = await page.$$eval('#view > .statgrid > .stat', els => els.map(e => [e.querySelector('.k').textContent, e.querySelector('.v').textContent]));
    if (await page.evaluate(() => /배율/.test(document.body.innerText + [...document.querySelectorAll('option')].map(o => o.textContent).join()))) leaks.push(path);
    await page.screenshot({ path: `${shots}/v${path.replace(/\//g, '-')}.png` });
  }

  check('채널 줄·해시태그·키워드 칸·대본 제목이 링크', kbLinks.ch > 0 && kbLinks.tag > 0 && kbLinks.kw > 0 && kbLinks.sc > 0, JSON.stringify(kbLinks));
  // 키워드: 제목 틀 낱말·동사 조각·한 글자+조사는 빠지고, 쓴 쇼츠 5개 미만은 비율(%)·굵은 글씨 없이 개수만
  const KW_STOP = ['이유', '방법', '하루', '순간', '돈이', '받은', '만든', '생기', '앞에서', '집에서', 'top5', '아빠가', '엄마가'];
  const kwBad = kwInfo.filter(k => KW_STOP.includes(k.w)).map(k => k.w);
  const kwFewBad = kwInfo.filter(k => (k.n < 5) !== k.few || (k.few && (k.pct || k.bold)) || !k.n).map(k => `${k.w}(${k.n})`);
  check('키워드 불용어·작은 표본 비율', kwInfo.length > 0 && !kwBad.length && !kwFewBad.length,
    `칸 ${kwInfo.length} · 표본 적음 ${kwInfo.filter(k => k.few).length} · 불용어 ${kwBad.join('/') || 0} · 표시 틀림 ${kwFewBad.slice(0, 5).join('/') || 0}`);
  check('누르는 칸 전부 키보드로 닿음', unreachAll.length === 0, unreachAll.slice(0, 6).join(' '));
  // 키보드로 채널 순위 줄 → 채널 화면
  await page.goto(base + '/channels?period=0&mult=1', { waitUntil: 'networkidle' });
  await page.waitForSelector('.rank-row[href]', { timeout: 30000 });
  await page.focus('.rank-row[href]');
  await page.keyboard.press('Enter');
  check('키보드 Enter로 채널 줄 열기', await page.waitForSelector('.ch-head h2', { timeout: 30000 }).then(() => true).catch(() => false) && page.url().includes('/c/'), '');
  check('지표 이름 통일(배율 낱말 없음)', leaks.length === 0, leaks.join(' '));
  check('지금 도는 중: 배수 배지 없이 24시간 증가', !!rising && rising.badges === 0 && rising.g24 === rising.cards, rising ? `배지 ${rising.badges} · 24시간 ${rising.g24}/${rising.cards}` : '');
  check('작은 채널 대박 조회수 1만+ 기본', smallMin >= 10000, `최소 ${smallMin}`);
  // 수집 첫날 「한국 쇼츠·새로 발견·측정 기록」이 같은 숫자로 보이던 문제: 숫자 카드끼리 값이 겹치지 않는다
  const sv = statusCards.map(x => x[1]);
  check('수집 현황 숫자 서로 다름', sv.length >= 4 && new Set(sv).size === sv.length && statusCards.some(x => x[0] === '수집 시작'), statusCards.map(x => x.join(' ')).join(' · '));
  // 한국 판정: 조회수 상위 쇼츠 제목에 다른 문자권(벵골·태국·키릴 등) 글자나 한국 해시태그 도배만 있는 제목이 없다
  const leak = await page.evaluate(async () => {
    const j = await (await fetch('/api/videos?tab=all&period=0&views=0&sort=views&limit=200')).json();
    const foreign = /[\u0400-\u04ff\u0600-\u06ff\u0900-\u0dff\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff]/g;
    const bad = j.items.filter(v => (v.title.match(foreign) || []).length >= 2 || /^(\s*#\S+)+\s*$/.test(v.title) && /#한국여행#서울여행/.test(v.title.replace(/\s/g, '')));
    return { n: j.items.length, bad: bad.map(v => v.title.slice(0, 30)) };
  });
  check('한국 판정 누수 없음(조회수 상위 쇼츠)', leak.n > 0 && leak.bad.length === 0, `${leak.bad.length}/${leak.n} ${leak.bad.slice(0, 2).join(' | ')}`);

  // 검색
  await page.goto(base + '/hot', { waitUntil: 'networkidle' });
  check('데스크톱 사이드바는 inert 아님', !(await page.$eval('#side', el => el.inert)), '');
  await page.focus('#q');
  const ring = await page.$eval('.search', el => { const s = getComputedStyle(el); return { st: s.outlineStyle, w: parseFloat(s.outlineWidth) }; });
  check('검색창 포커스 링', ring.st === 'solid' && ring.w >= 2, `${ring.st} ${ring.w}px`);
  await page.waitForSelector('#grid .card:not(.sk) .c-title', { timeout: 30000 });
  const firstTitle = await page.$eval('#grid .card .c-title', el => el.textContent);
  const word = firstTitle.split(/\s+/).find(w => w.length >= 2) || firstTitle.slice(0, 2);
  await page.fill('#q', word);
  await page.press('#q', 'Enter');
  await page.waitForSelector('#grid .card:not(.sk)', { timeout: 15000 }).catch(() => {}); // 검색은 데이터가 많으면 몇 초 걸림(고정 1.5초 대기는 빈 결과로 오판)
  const sres = await page.$$eval('#grid .card', els => els.length).catch(() => 0);
  check('검색', sres > 0 && page.url().includes('q='), `"${word}" ${sres}개`);

  // 키보드 j/k·Esc·s·/·? (새 컨텍스트: 참고함·숨긴 채널이 위 검사와 섞이지 않게)
  const kp = await browser.newPage({ viewport: { width: 1440, height: 950 } });
  kp.on('pageerror', e => errors.push('kp pageerror: ' + e.message));
  const act = () => kp.evaluate(() => { const a = document.activeElement, r = a?.closest('[data-id]'); return { id: r?.dataset.id || '', ch: r?.dataset.ch || '', tag: a?.tagName, idx: [...document.querySelectorAll('#view [data-id]')].indexOf(r), vis: r ? (() => { const b = r.getBoundingClientRect(); return b.left >= 0 && b.right <= innerWidth + 1 && b.top >= 0 && b.bottom <= innerHeight + 1; })() : false }; });
  await kp.goto(base + '/', { waitUntil: 'networkidle' });
  await kp.waitForSelector('.bsec .card', { timeout: 15000 });
  await kp.keyboard.press('j');
  const j1 = await act();
  await kp.keyboard.press('j');
  const j2 = await act();
  await kp.keyboard.press('k');
  const k1 = await act();
  check('브리핑 j/k로 쇼츠 칸 이동', j1.idx === 0 && j2.idx === 1 && k1.idx === 0 && j1.tag === 'A', `${j1.idx}→${j2.idx}→${k1.idx}`);
  // 첫 줄 끝에서 j → 다음 줄 첫 칸(가로 줄이 화면 안으로 끌려 옴)
  const rowEnd = await kp.evaluate(() => { const c = [...document.querySelectorAll('.bsec')][0].querySelectorAll('.card'); c[c.length - 1].focus(); return [...document.querySelectorAll('#view [data-id]')].indexOf(c[c.length - 1]); });
  await kp.keyboard.press('j');
  await kp.waitForTimeout(700);
  const j3 = await act();
  const row2 = await kp.evaluate(() => [...document.querySelectorAll('.bsec')][1]?.querySelector('.card')?.dataset.id);
  check('브리핑 가로 줄 끝에서 다음 줄로', j3.idx === rowEnd + 1 && j3.id === row2 && j3.vis, `${rowEnd}→${j3.idx} 화면 안 ${j3.vis}`);
  // 상세 열고 j/k·→: 다음 쇼츠 상세, 주소 v= 따라감, Esc로 닫으면 그 칸으로
  await kp.keyboard.press('Enter');
  await kp.waitForSelector('#detail-inner .d-title', { timeout: 30000 });
  const ids3 = await kp.$$eval('#view [data-id]', els => els.map(e => e.dataset.id));
  await kp.keyboard.press('j');
  await kp.waitForFunction(id => document.querySelector('#detail-inner')._v?.id === id, ids3[rowEnd + 2], { timeout: 30000 }).catch(() => {});
  const dj = await kp.evaluate(() => ({ d: S.detail, url: location.search, focus: !!document.activeElement.closest('#detail') }));
  await kp.keyboard.press('ArrowLeft');
  await kp.waitForTimeout(400);
  const dl = await kp.evaluate(() => S.detail);
  await kp.keyboard.press('Escape');
  await kp.waitForTimeout(200);
  const de = await act();
  check('상세 열고 j·←로 다음·이전 쇼츠, Esc로 그 칸 복귀', dj.d === ids3[rowEnd + 2] && dj.url.includes('v=' + dj.d) && dj.focus && dl === ids3[rowEnd + 1] && de.idx === rowEnd + 1,
    `${dj.d === ids3[rowEnd + 2]} · ← ${dl === ids3[rowEnd + 1]} · Esc 뒤 ${de.idx}`);
  // 단축키 안내(?)·검색(/)·담기(s)
  await kp.keyboard.press('Shift+Slash');
  const dlg = await kp.evaluate(() => ({ open: document.querySelector('#keys').open, n: document.querySelectorAll('#keys dt').length, btn: !!document.querySelector('#side-foot [data-keys]') }));
  await kp.keyboard.press('Escape');
  const dlgClosed = await kp.evaluate(() => !document.querySelector('#keys').open);
  await kp.keyboard.press('Slash');
  const slash = await kp.evaluate(() => document.activeElement?.id);
  check('단축키 안내 창(?)·검색창(/)', dlg.open && dlg.n >= 6 && dlg.btn && dlgClosed && slash === 'q', `${JSON.stringify(dlg)} · 닫힘 ${dlgClosed} · / → ${slash}`);
  await kp.click('#page-title');
  await kp.goto(base + '/scripts', { waitUntil: 'networkidle' });
  await kp.waitForSelector('.script[data-id]', { timeout: 30000 });
  await kp.keyboard.press('j');
  await kp.keyboard.press('j');
  const sj = await act();
  await kp.keyboard.press('Enter');
  await kp.waitForSelector('#detail-inner .d-title', { timeout: 30000 });
  await kp.keyboard.press('j');
  await kp.waitForTimeout(500);
  const sIds = await kp.$$eval('.script[data-id]', els => els.map(e => e.dataset.id));
  const sDet = await kp.evaluate(() => S.detail);
  await kp.keyboard.press('s');
  await kp.waitForTimeout(400);
  const ksv = await kp.evaluate(() => ({ on: !!document.querySelector('#detail-inner [data-save].on'), n: document.querySelector('#nav-saved').textContent, note: document.activeElement?.closest('.note-form') ? 1 : 0 }));
  check('대본 모음 j/k·상세 넘기기·s로 담기', sj.idx === 1 && sj.tag === 'A' && sDet === sIds[2] && ksv.on && ksv.n === '1' && ksv.note === 1, `${sj.idx} · ${sDet === sIds[2]} · ${JSON.stringify(ksv)}`);

  // 채널 숨기기: 상세에서 숨기면 목록에서 바로 빠지고(스크롤 유지) 전체 수·브리핑·대본 모음·채널 순위에서도 빠진다
  await kp.goto(base + '/hot', { waitUntil: 'networkidle' });
  await kp.waitForSelector('#grid .card', { timeout: 30000 });
  const h0 = await kp.evaluate(() => ({ total: S.total, n: document.querySelectorAll('#grid .card').length }));
  // 앞에 같은 채널 카드가 없는 두 번째 이후 칸(숨긴 뒤 그 자리 번호 = i)
  const hc = await kp.evaluate(() => { const cs = [...document.querySelectorAll('#grid .card')];
    const i = cs.findIndex((c, k) => k >= 1 && !cs.slice(0, k).some(x => x.dataset.ch === c.dataset.ch)); cs[i].focus(); return { id: cs[i].dataset.id, ch: cs[i].dataset.ch, i }; });
  const hcN = await kp.$$eval(`#grid .card[data-ch="${hc.ch}"]`, els => els.length);
  await kp.keyboard.press('Enter');
  await kp.waitForSelector('#detail-inner [data-hide]', { timeout: 30000 });
  await kp.click('#detail-inner [data-hide]');
  await kp.waitForFunction(t => S.total !== t, h0.total, { timeout: 30000 }).catch(() => {});
  const hid1 = await kp.evaluate(ch => ({ total: S.total, left: document.querySelectorAll(`#grid .card[data-ch="${ch}"]`).length, n: document.querySelectorAll('#grid .card').length,
    ls: JSON.parse(localStorage.getItem('radar.hide') || '[]'), note: document.querySelector('#result-line .rl-hid')?.textContent || '', btn: document.querySelector('#detail-inner [data-hide]')?.textContent, f: document.activeElement?.dataset.hide }), hc.ch);
  const apiT = await kp.evaluate(async ch => (await (await fetch(`/api/videos?tab=hot&period=30&hot_min=3&views=10000&sort=rel&limit=1&xch=${ch}`)).json()).total, hc.ch);
  check('상세에서 채널 숨기기 → 목록에서 빠짐', hid1.left === 0 && hid1.n === h0.n - hcN && hid1.total === apiT && hid1.total < h0.total && hid1.ls[0] === hc.ch && hid1.note === '숨긴 채널 1곳 빠짐' && hid1.btn === '숨김 풀기' && hid1.f === hc.ch,
    `카드 ${h0.n}→${hid1.n}(그 채널 ${hcN}) · 전체 ${h0.total}→${hid1.total}(API ${apiT}) · ${hid1.note} · ${hid1.btn}`);
  // 숨긴 칸 자리에서 j → 그 다음 칸(사라진 칸의 자리를 잇는다)
  const hAfter = await kp.evaluate(i => document.querySelectorAll('#grid .card')[i]?.dataset.id, hc.i);
  await kp.keyboard.press('j');
  await kp.waitForTimeout(400);
  check('숨긴 뒤 j는 그 자리의 다음 쇼츠', (await kp.evaluate(() => S.detail)) === hAfter, '');
  await kp.keyboard.press('Escape');
  const leak2 = {};
  for (const [path, sel] of [['/', '.bsec .card'], ['/scripts', '.script'], ['/channels?period=0&mult=1', '.rank-row[href]']]) {
    await kp.goto(base + path, { waitUntil: 'networkidle' });
    await kp.waitForSelector(sel, { timeout: 30000 }).catch(() => {});
    leak2[path] = await kp.evaluate(ch => [document.querySelectorAll(`#view [data-ch="${ch}"]`).length, document.querySelector('#result-line .rl-hid')?.textContent || ''], hc.ch);
  }
  check('숨긴 채널이 브리핑·대본 모음·채널 순위에서 빠짐', Object.values(leak2).every(([n, t]) => n === 0 && t === '숨긴 채널 1곳 빠짐'), JSON.stringify(leak2));
  await kp.goto(base + '/c/' + hc.ch, { waitUntil: 'networkidle' });
  await kp.waitForSelector('.ch-head h2', { timeout: 30000 });
  check('숨긴 채널 화면: 안내·숨김 풀기 단추', await kp.evaluate(() => !document.querySelector('#ch-hid').hidden && document.querySelector('.ch-head [data-hide]').textContent === '숨김 풀기' && document.querySelectorAll('#grid .card').length > 0), '');
  // 관리: 결과 줄 「숨긴 채널 N곳 빠짐」 → 찜한 채널 화면의 펼친 숨긴 채널 칸 → 숨김 풀기
  await kp.goto(base + '/hot', { waitUntil: 'networkidle' });
  await kp.waitForSelector('#result-line .rl-hid', { timeout: 30000 });
  await kp.click('#result-line .rl-hid');
  await kp.waitForSelector('#hidden .wch', { timeout: 30000 });
  const hb = await kp.evaluate(() => ({ open: document.querySelector('#hidden').open, focus: document.activeElement?.tagName, n: document.querySelectorAll('#hidden .wch').length, nm: document.querySelector('#hidden .wch a.nm')?.getAttribute('href') }));
  unreachAll.push(...(await unreach(kp)).map(x => '/watch#hidden:' + x));
  await kp.screenshot({ path: `${shots}/v-hidden.png` });
  await kp.click('#hidden [data-unhide]');
  await kp.waitForTimeout(300);
  const hu = await kp.evaluate(() => ({ box: !!document.querySelector('#hidden'), ls: JSON.parse(localStorage.getItem('radar.hide') || '[]').length, focus: document.activeElement?.id }));
  check('숨긴 채널 관리·풀기', hb.open && hb.focus === 'SUMMARY' && hb.n === 1 && hb.nm === '/c/' + hc.ch && !hu.box && hu.ls === 0 && hu.focus === 'page-title', `${JSON.stringify(hb)} · ${JSON.stringify(hu)}`);
  await kp.close();

  // 모바일
  const m = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  m.on('pageerror', e => errors.push('m pageerror: ' + e.message));
  await m.goto(base + '/', { waitUntil: 'networkidle' });
  await m.waitForSelector('.bsec .card', { timeout: 15000 });
  const bw = await m.evaluate(() => document.documentElement.scrollWidth);
  check('모바일 브리핑 가로 넘침 없음', bw <= 390, `scrollWidth ${bw}`);
  await m.screenshot({ path: `${shots}/m-brief-first.png` });
  await m.screenshot({ path: `${shots}/m-brief.png`, fullPage: true });
  // 모바일 브리핑: 숫자 6개는 3칸×2줄 요약(기준 설명은 화면낭독기에만), 첫 쇼츠 줄 썸네일이 첫 화면 안에 다 보임
  const mb = await m.evaluate(() => { const g = document.querySelector('.brief-stats'), st = [...g.querySelectorAll('.stat')], s = g.querySelector('.stat .s');
    const th = document.querySelector('.bsec .card .thumb').getBoundingClientRect(), fr = document.querySelector('.brief-fresh');
    return { rows: new Set(st.map(x => Math.round(x.getBoundingClientRect().top))).size, h: Math.round(g.getBoundingClientRect().height),
      srOnly: s.getBoundingClientRect().width <= 1 && s.textContent.includes('조회'), name: st[0].textContent.replace(/\s+/g, ' ').trim().slice(0, 40),
      thumbBottom: Math.round(th.bottom), fresh: fr ? getComputedStyle(fr).display !== 'none' && fr.textContent.includes('갱신') : null }; });
  check('모바일 브리핑 숫자 2줄 요약·첫 쇼츠 줄 첫 화면', mb.rows === 2 && mb.h <= 120 && mb.srOnly && mb.thumbBottom <= 844 && mb.fresh !== false,
    `${mb.rows}줄 ${mb.h}px · 첫 썸네일 아래 ${mb.thumbBottom}px · 낭독 "${mb.name}" · 갱신 ${mb.fresh}`);
  // 손가락으로 누르는 칸 44×44px: 실제 크기가 작으면 가운데에서 상하좌우 21.5px 지점을 눌러도 그 칸이 잡혀야 함(누르는 범위 넓힌 링크·칩)
  // 필터 묶음 단추(.filters .seg)는 접힌 패널 안 촘촘한 선택지라 24px(WCAG 2.5.8) 기준만 본다
  const tapCheck = (root, min = 43.5) => m.evaluate(([root, min]) => { const bad = []; let n = 0; const half = min / 2;
    const els = [...document.querySelectorAll(root.split(',').map(s => ['a[href]', 'button', 'select', 'input:not([type=hidden])'].map(t => `${s.trim()} ${t}`).join(',')).join(','))];
    for (const el of new Set(els)) {
      if (el.closest('[inert]') || el.matches('.skip-link') || getComputedStyle(el).visibility === 'hidden' || !el.getClientRects().length) continue;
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
  const tapBrief = await tapCheck('.main');
  check('모바일 누르는 칸 44px(브리핑)', tapBrief.n >= 30 && !tapBrief.bad.length, `${tapBrief.n}칸 · 모자람 ${tapBrief.bad.slice(0, 5).join(' ') || 0}`);
  // 닫힌 사이드바: inert·aria-expanded=false, Tab이 화면 밖 링크로 가지 않음
  const navSt = () => m.evaluate(() => ({ inert: document.querySelector('#side').inert, exp: document.querySelector('#menu-btn').getAttribute('aria-expanded'),
    act: document.activeElement?.id || document.activeElement?.tagName, inSide: document.querySelector('#side').contains(document.activeElement) }));
  const closed = await navSt();
  const tabs = [];
  for (let i = 0; i < 6; i++) {
    await m.keyboard.press('Tab');
    tabs.push(await m.evaluate(() => { const a = document.activeElement, r = a.getBoundingClientRect(); return { side: !!a.closest('#side'), off: r.right <= 0 || r.left >= innerWidth }; }));
  }
  check('모바일 닫힌 사이드바 inert', closed.inert && closed.exp === 'false' && !tabs.some(x => x.side || x.off), `inert ${closed.inert} · expanded ${closed.exp} · Tab 6번 중 화면 밖 ${tabs.filter(x => x.side || x.off).length}`);
  await m.click('#menu-btn');
  await m.waitForTimeout(400);
  const sideX = await m.$eval('#side', el => el.getBoundingClientRect().left);
  const opened = await navSt();
  check('모바일 사이드바 열림', sideX >= 0 && !opened.inert && opened.exp === 'true' && opened.inSide, `left ${sideX} · inert ${opened.inert} · expanded ${opened.exp} · 포커스 ${opened.inSide ? '메뉴 안' : opened.act}`);
  await m.screenshot({ path: `${shots}/m-nav.png` });
  const tapNav = await tapCheck('#side');
  check('모바일 누르는 칸 44px(메뉴)', tapNav.n >= 12 && !tapNav.bad.length, `${tapNav.n}칸 · 모자람 ${tapNav.bad.slice(0, 5).join(' ') || 0}`);
  await m.keyboard.press('Escape');
  await m.waitForTimeout(350);
  const esc = await navSt();
  check('모바일 사이드바 Esc로 닫고 메뉴 단추로', esc.inert && esc.exp === 'false' && esc.act === 'menu-btn', `inert ${esc.inert} · expanded ${esc.exp} · 포커스 ${esc.act}`);
  await m.click('#menu-btn');
  await m.waitForTimeout(400);
  await m.click('#nav a[data-nav="hot"]');
  await m.waitForSelector('#grid .card', { timeout: 15000 });
  const after = await navSt();
  check('모바일 메뉴로 이동 뒤 다시 닫힘', after.inert && after.exp === 'false' && !after.inSide, `inert ${after.inert} · expanded ${after.exp} · 포커스 ${after.act}`);
  const sw = await m.evaluate(() => document.documentElement.scrollWidth);
  check('모바일 가로 넘침 없음', sw <= 390, `scrollWidth ${sw}`);
  const mDesc = await m.evaluate(() => { const d = document.querySelector('#page-desc'), r = d.getBoundingClientRect();
    return { vis: getComputedStyle(d).display !== 'none' && r.height > 0, clip: d.scrollWidth > d.clientWidth + 1 || d.scrollHeight > d.clientHeight + 1,
      lines: Math.round(r.height / parseFloat(getComputedStyle(d).lineHeight)), top: Math.round(document.querySelector('.top').getBoundingClientRect().height) }; });
  check('모바일 화면 설명 보임(줄바꿈)', mDesc.vis && !mDesc.clip && mDesc.top <= 128, `${mDesc.lines}줄 · 머리줄 ${mDesc.top}px`);
  check('모바일 필터 접힘', !(await m.$eval('#filters', el => getComputedStyle(el).display !== 'none')), '');
  await m.screenshot({ path: `${shots}/m-home.png` });
  await m.click('[data-ftoggle]');
  const ftExp = await m.$eval('[data-ftoggle]', el => el.getAttribute('aria-expanded'));
  check('모바일 필터 펼침(aria-expanded)', await m.$eval('#filters', el => getComputedStyle(el).display !== 'none') && ftExp === 'true', `aria-expanded ${ftExp}`);
  const tapHot = await tapCheck('.main');
  check('모바일 누르는 칸 44px(떡상 목록·필터)', tapHot.n >= 30 && !tapHot.bad.length, `${tapHot.n}칸 · 모자람 ${tapHot.bad.slice(0, 5).join(' ') || 0}`);
  await m.screenshot({ path: `${shots}/m-filters.png` });
  // 필터 단추가 가로로 숨지 않고 줄바꿈: 모든 단추가 화면·묶음 안, 숨은 가로 스크롤 없음, 묶음 이름 한 줄(390·320)
  const segFit = () => m.evaluate(() => { const bad = [];
    for (const b of document.querySelectorAll('.filters .seg button')) { const r = b.getBoundingClientRect(), sr = b.parentElement.getBoundingClientRect();
      if (r.left < 0 || r.right > innerWidth + 0.5 || r.right > sr.right + 0.5 || r.bottom > sr.bottom + 0.5) bad.push(b.textContent); }
    return { n: document.querySelectorAll('.filters .seg button').length, bad, scroll: [...document.querySelectorAll('.filters .seg')].filter(sg => sg.scrollWidth > sg.clientWidth + 1).length,
      twoLine: [...document.querySelectorAll('.filters .flabel, .filters .fgroup > label')].filter(l => { const cs = getComputedStyle(l); return l.getBoundingClientRect().height - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom) > parseFloat(cs.fontSize) * 2; }).map(l => l.textContent) }; });
  for (const w of [390, 320]) {
    if (w !== 390) { await m.setViewportSize({ width: w, height: 700 }); await m.waitForTimeout(300); await m.screenshot({ path: `${shots}/m-filters-${w}.png` }); }
    const fit = await segFit();
    check(`모바일 필터 단추 줄바꿈(${w}px)`, fit.n >= 15 && !fit.bad.length && !fit.scroll && !fit.twoLine.length, `단추 ${fit.n} · 밖 ${fit.bad.join('/') || 0} · 가로 스크롤 ${fit.scroll} · 두 줄 이름 ${fit.twoLine.join('/') || 0}`);
  }
  await m.setViewportSize({ width: 390, height: 844 });
  await m.waitForTimeout(200);
  await m.click('[data-ftoggle]');
  await m.tap('#grid .card');
  await m.waitForSelector('.d-title', { timeout: 30000 });
  const dw = await m.$eval('#detail', el => el.getBoundingClientRect().width);
  check('모바일 상세 전체 폭', dw >= 380, String(dw));
  const mFocus = await m.evaluate(() => document.activeElement?.matches('#detail [data-close]'));
  check('모바일 상세 열면 커서가 덮개 안 닫기 단추로', mFocus, '');
  await m.screenshot({ path: `${shots}/m-detail.png` });
  await m.waitForTimeout(300);
  const tapDet = await tapCheck('#detail');
  const detTags = await m.$$eval('#detail .tag', els => els.length);
  check('모바일 누르는 칸 44px(상세: 닫기·태그·그래프 기간)', tapDet.n >= 5 && !tapDet.bad.length, `${tapDet.n}칸(태그 ${detTags}) · 모자람 ${tapDet.bad.slice(0, 5).join(' ') || 0}`);
  await m.screenshot({ path: `${shots}/m-detail-after.png` });

  // 글자 대비: 라이트·다크 두 테마에서 주요 화면+상세의 보이는 글자 전부 4.5:1(큰 글자 3:1) 이상
  for (const scheme of ['light', 'dark']) {
    const cp = await browser.newPage({ viewport: { width: 1440, height: 950 }, colorScheme: scheme });
    await cp.addInitScript(theme => localStorage.setItem('radar.theme', theme), scheme);
    cp.on('pageerror', e => errors.push(scheme + ' pageerror: ' + e.message));
    const low = [];
    for (const path of ['/', '/hot', '/hot?sort=mult', '/channels?period=0&mult=1', '/scripts', '/status']) {
      await cp.goto(base + path, { waitUntil: 'networkidle' });
      await cp.waitForTimeout(300);
      low.push(...(await lowContrast(cp)).map(x => path + ' ' + x));
    }
    await cp.goto(base + '/hot', { waitUntil: 'networkidle' });
    await cp.click('#grid .card');
    await cp.waitForSelector('#detail .tile', { timeout: 15000 });
    await cp.waitForTimeout(500);
    low.push(...(await lowContrast(cp)).map(x => '상세 ' + x));
    if (scheme === 'dark') await cp.screenshot({ path: `${shots}/v-dark-detail.png` });
    // 배지 위계: ×3 미만 회색 < ×3~9 검붉은 칠 < ×10~99 빨간 칠 < ×100+ 빨간 칠+흰 테·굵게. 칠은 두 테마 같은 --accent-solid
    const tier = await cp.evaluate(() => {
      const box = document.createElement('div'); box.className = 'thumb'; box.style.cssText = 'position:fixed;left:0;top:0;width:200px';
      box.innerHTML = ['', 'm1', 'm2', 'm3'].map(c => `<span class="t-mult ${c}"><small>평소</small><b>×12</b></span>`).join('');
      document.body.append(box);
      const r = [...box.children].map(e => { const s = getComputedStyle(e); return { bg: s.backgroundColor, w: +s.fontWeight, ol: s.outlineStyle === 'solid' ? parseFloat(s.outlineWidth) : 0 }; });
      box.remove(); return r;
    });
    const palette = await cp.evaluate(() => {
      const p = document.createElement('span'); document.body.append(p);
      const rgb = token => { p.style.color = `var(${token})`; return getComputedStyle(p).color; };
      const out = { solid: rgb('--accent-solid'), deep: rgb('--accent-deep') }; p.remove(); return out;
    });
    const red = palette.solid;
    const tierOk = tier[0].bg.startsWith('rgba(0, 0, 0') && tier[1].bg !== red && !tier[1].bg.startsWith('rgba') && tier[2].bg === red && tier[2].ol === 0
      && tier[3].bg === red && tier[3].ol >= 2 && tier[3].w > tier[2].w;
    check(`배지 위계(${scheme})`, tierOk, tier.map(t => `${t.bg} ${t.w}${t.ol ? ' 테' + t.ol : ''}`).join(' / '));
    // ×3~9 칠은 계산식(color-mix) 대신 토큰 값 그대로(탐지기·옛 브라우저가 같은 색을 읽음)
    check(`×3~9 배지 칠 --accent-deep(${scheme})`, tier[1].bg === palette.deep, tier[1].bg);
    check(`글자 대비 4.5:1 이상(${scheme})`, low.length === 0, `미달 ${low.length} ${low.slice(0, 4).join(' | ')}`);
    if (scheme === 'light') {
      // 카드 포커스 링(--accent)은 바탕 대비 3:1 이상(글자 아닌 표시)
      const ringR = await cp.evaluate(() => {
        const lin = c => { c /= 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
        const L = s => { const p = s.match(/\d+(\.\d+)?/g).map(Number); return 0.2126 * lin(p[0]) + 0.7152 * lin(p[1]) + 0.0722 * lin(p[2]); };
        const a = L(getComputedStyle(document.body).backgroundColor), b = L(getComputedStyle(document.documentElement).getPropertyValue('--accent').trim().replace(/^#(..)(..)(..)$/, (_, x, y, z) => `rgb(${parseInt(x, 16)},${parseInt(y, 16)},${parseInt(z, 16)})`));
        return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      });
      check('카드 포커스 링 대비 3:1 이상', ringR >= 3, ringR.toFixed(2));
      // 대본 모음: 좁은 썸네일 위가 아니라 정보 줄 앞에 배지, 한 줄
      await cp.goto(base + '/scripts', { waitUntil: 'networkidle' });
      const sb = await cp.evaluate(() => ({ inThumb: document.querySelectorAll('.script .thumb .t-mult').length,
        inl: [...document.querySelectorAll('.script .sc-meta .t-mult.inl')].map(e => e.getBoundingClientRect().height) }));
      check('대본 모음 배지는 정보 줄 앞 한 줄', sb.inThumb === 0 && sb.inl.length > 0 && Math.max(...sb.inl) <= 22, `썸네일 위 ${sb.inThumb} · 줄 앞 ${sb.inl.length}개 · 높이 최대 ${Math.max(...sb.inl)}px`);
      await cp.screenshot({ path: `${shots}/v-scripts-badge.png` });
    }
    await cp.close();
  }

  // 오류·빈 화면: 서버 원문 숨김, 다시 시도로 복구, 없는 채널·쇼츠 안내, 검색 0건. 일부러 실패시키므로 별도 페이지(요청 실패 감시 안 함)
  {
    const ep = await browser.newPage({ viewport: { width: 1440, height: 950 } });
    ep.on('pageerror', e => errors.push('ep pageerror: ' + e.message));
    const fail500 = r => r.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ error: 'database is locked' }) });
    const boxOf = sel => ep.$eval(sel, el => ({ h: el.querySelector('h2')?.textContent || '', all: el.textContent, role: el.getAttribute('role'),
      retry: [...el.querySelectorAll('button')].some(b => b.textContent.trim() === '다시 시도') })).catch(() => ({ h: '', all: '', role: null, retry: false }));
    // 브리핑 500 → 다시 시도
    await ep.route('**/api/briefing', fail500);
    await ep.goto(base + '/', { waitUntil: 'networkidle' });
    await ep.waitForSelector('#view .empty.err', { timeout: 30000 }).catch(() => {});
    let b = await boxOf('#view .empty.err');
    check('오류 화면: 원문 숨김·다시 시도 단추', b.h === '브리핑을 불러오지 못했습니다' && !/database|locked|HTTP/.test(b.all) && b.retry && b.role === 'alert', `${b.h} · ${b.all.slice(0, 60)}`);
    await ep.unroute('**/api/briefing');
    await ep.click('#view .empty.err button');
    const back = await ep.waitForSelector('.bsec .card', { timeout: 15000 }).then(() => true).catch(() => false);
    check('오류 화면: 다시 시도로 복구·커서 제목', back && await ep.evaluate(() => document.activeElement?.id) === 'page-title', '');
    // 목록 연결 실패(네트워크) → 연결 문구
    const isList = u => u.pathname === '/api/videos';
    await ep.route(isList, r => r.abort());
    await ep.goto(base + '/hot', { waitUntil: 'domcontentloaded' });
    await ep.waitForSelector('#view .empty.err', { timeout: 30000 }).catch(() => {});
    b = await boxOf('#view .empty.err');
    check('오류 화면: 연결 실패 문구', b.h === '서버에 연결하지 못했습니다' && b.retry && !/Failed to fetch|TypeError/.test(b.all), b.h);
    await ep.unroute(isList);
    await ep.click('#view .empty.err button');
    check('목록 다시 시도', await ep.waitForSelector('#grid .card', { timeout: 15000 }).then(() => true).catch(() => false), '');
    // 더 불러오기만 실패 → 본 카드는 두고 아래에 다시 시도, 누르면 이어서 붙고 커서는 새 첫 카드
    const more = u => isList(u) && +(u.searchParams.get('offset') || 0) > 0;
    await ep.route(more, fail500);
    const n0 = await ep.$$eval('#grid .card', els => els.length);
    await ep.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    await ep.waitForSelector('.more-err', { timeout: 30000 }).catch(() => {});
    b = await boxOf('.more-err');
    const kept = await ep.$$eval('#grid .card', els => els.length);
    check('더 불러오기 실패: 카드 유지·다시 시도', n0 >= 60 && kept === n0 && b.h === '다음 쇼츠를 불러오지 못했습니다' && b.retry, `카드 ${n0}→${kept} · ${b.h}`);
    await ep.unroute(more);
    await ep.focus('.more-err button');
    await ep.keyboard.press('Enter');
    await ep.waitForFunction(n => document.querySelectorAll('#grid .card').length > n, n0, { timeout: 15000 }).catch(() => {});
    const after = await ep.evaluate(n => ({ n: document.querySelectorAll('#grid .card').length, err: !!document.querySelector('.more-err'),
      focus: document.activeElement === document.querySelectorAll('#grid .card')[n] }), n0);
    check('더 불러오기 다시 시도', after.n > n0 && !after.err && after.focus, `카드 ${after.n} · 커서 ${after.focus ? '새 첫 카드' : '다른 곳'}`);
    // 상세 500 → 닫기 단추 있는 오류, 다시 시도로 복구
    await ep.goto(base + '/hot', { waitUntil: 'networkidle' });
    await ep.route('**/api/video/*', fail500);
    await ep.click('#grid .card');
    await ep.waitForSelector('#detail .empty.err', { timeout: 30000 }).catch(() => {});
    b = await boxOf('#detail .empty.err');
    check('상세 오류: 원문 숨김·다시 시도', b.h === '쇼츠 분석을 불러오지 못했습니다' && b.retry && !/locked/.test(b.all) && !!(await ep.$('#detail [data-close]')), b.h);
    await ep.unroute('**/api/video/*');
    await ep.click('#detail .empty.err button');
    const dOk = await ep.waitForSelector('#detail .tile', { timeout: 15000 }).then(() => true).catch(() => false);
    check('상세 다시 시도·커서 닫기 단추', dOk && await ep.evaluate(() => document.activeElement?.matches('#detail [data-close]')), '');
    // 없는 채널(404)·모양이 틀린 ID(400) → 안내 + 떡상 채널 링크
    await ep.goto(base + '/c/UC' + 'x'.repeat(22), { waitUntil: 'networkidle' });
    b = await boxOf('#view .empty');
    const chLinks = await ep.$$eval('#view .empty a', els => els.map(a => a.getAttribute('href')));
    check('없는 채널 안내·이동 링크', b.h === '이 채널은 수집 목록에 없습니다' && !/없는 채널|HTTP/.test(b.all) && chLinks.includes('/channels') && chLinks.some(h => /youtube\.com\/channel\//.test(h)) && !(await ep.$('#filters .seg')), chLinks.join(' '));
    await ep.click('#view .empty a[href="/channels"]');
    const toRank = await ep.waitForSelector('.rank-row:not(.rank-head)', { timeout: 15000 }).then(() => true).catch(() => false);
    check('없는 채널 → 떡상 채널', toRank && new URL(ep.url()).pathname === '/channels', ep.url());
    await ep.goto(base + '/c/nope', { waitUntil: 'networkidle' });
    b = await boxOf('#view .empty');
    check('틀린 채널 ID도 같은 안내', b.h === '이 채널은 수집 목록에 없습니다' && !b.retry && !(await ep.$('#view .empty a[target="_blank"]')), b.h);
    // 없는 쇼츠(주소 v=)
    await ep.goto(base + '/hot?v=zzzzzzzzzzz', { waitUntil: 'networkidle' });
    b = await boxOf('#detail .empty');
    check('없는 쇼츠 안내', b.h === '이 쇼츠는 수집 목록에 없습니다' && !/없는 영상/.test(b.all), b.h);
    // 검색 0건: 기간을 넓히라는 일반 문구 대신 검색어 지우기·기간 전체
    await ep.goto(base + '/hot?q=' + encodeURIComponent('쫓쫓없는말💙'), { waitUntil: 'networkidle' });
    b = await boxOf('#view .empty');
    const sActs = await ep.$$eval('#view .empty .acts > *', els => els.map(e => e.textContent.trim()));
    check('검색 0건 안내', /검색 결과가 없습니다/.test(b.h) && sActs.includes('검색어 지우기') && sActs.includes('기간 전체에서 찾기'), `${b.h} · ${sActs.join('/')}`);
    await ep.click('#view .empty [data-clear="q"]');
    const cleared = await ep.waitForSelector('#grid .card', { timeout: 15000 }).then(() => true).catch(() => false);
    check('검색어 지우기 → 목록·커서 검색창', cleared && !ep.url().includes('q=') && await ep.evaluate(() => document.activeElement?.id) === 'q', ep.url());
    await ep.screenshot({ path: `${shots}/v-empty-search.png` });
    await ep.close();
  }

  // 글자 크기·제목 단계: 화면마다 제목 단계 건너뜀 없음(h1→h3 등), 11px 미만 글자 없음, 루트 글자를 키우면 글자가 함께 커짐(rem),
  // 제목 계단(h1 ÷ 바로 아래 제목 1.25 이상), 모바일 입력칸 16px 이상(아이폰 사파리 확대 방지)
  {
    const tp = await browser.newPage({ viewport: { width: 1440, height: 950 } });
    tp.on('pageerror', e => errors.push('type pageerror: ' + e.message));
    const headSkip = () => tp.evaluate(() => {
      const hs = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6')].filter(h => h.getClientRects().length && !h.closest('[aria-hidden="true"]'));
      let prev = 0; const bad = [];
      for (const h of hs) { const l = +h.tagName[1]; if (l > prev + 1) bad.push(`h${prev}→h${l} ${h.textContent.trim().slice(0, 12)}`); prev = l; }
      return { bad, seq: hs.map(h => h.tagName[1]).join('').slice(0, 14) };
    });
    const tiny = () => tp.evaluate(() => [...document.querySelectorAll('body *')].filter(el => el.getClientRects().length
      && [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()) && !el.closest('.sr') && parseFloat(getComputedStyle(el).fontSize) < 11)
      .map(el => el.tagName.toLowerCase() + [...el.classList].map(c => '.' + c).join('') + ' ' + getComputedStyle(el).fontSize).filter((x, i, a) => a.indexOf(x) === i));
    await tp.goto(base + '/channels?period=0&mult=1', { waitUntil: 'networkidle' });
    const chHref = await tp.$eval('#view a[href^="/c/"]', a => a.getAttribute('href')).catch(() => '/channels');
    const skips = [], small = [];
    for (const path of ['/', '/hot', '/scripts', '/saved', '/watch', '/status', '/channels?period=0&mult=1', '/tags', '/keywords', chHref, '/hot?q=' + encodeURIComponent('쫓쫓없는말💙'), '/hot?v=zzzzzzzzzzz']) {
      await tp.goto(base + path, { waitUntil: 'networkidle' });
      await tp.waitForTimeout(300);
      const h = await headSkip(); if (h.bad.length) skips.push(path + ' ' + h.bad.join(','));
      small.push(...(await tiny()).map(x => path + ' ' + x));
    }
    await tp.goto(base + '/hot', { waitUntil: 'networkidle' });
    await tp.click('#grid .card');
    await tp.waitForSelector('#detail .tile', { timeout: 15000 });
    await tp.waitForTimeout(800);
    const hd = await headSkip(); if (hd.bad.length) skips.push('상세 ' + hd.bad.join(','));
    small.push(...(await tiny()).map(x => '상세 ' + x));
    check('제목 단계 건너뜀 없음(13화면)', skips.length === 0, skips.length ? skips.slice(0, 3).join(' | ') : `목록 ${hd.seq}`);
    check('11px 미만 글자 없음(13화면)', small.length === 0, small.slice(0, 4).join(' | '));
    // 루트 글자 16 → 32px: 본문·제목·배지·선택 상자·그래프 축 모두 2배
    const scale = await tp.evaluate(async () => {
      const sels = ['body', '#page-title', '.result-line', '.c-title', '.t-mult', '.page-desc', 'select.sel', '#q', '.tile .v', '.sec h3', '.chart .ax'];
      const get = () => sels.map(s => { const e = document.querySelector(s); return e ? parseFloat(getComputedStyle(e).fontSize) : 0; });
      const a = get(); document.documentElement.style.fontSize = '32px';
      await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      const b = get(); document.documentElement.style.fontSize = '';
      return sels.map((s, i) => ({ s, a: a[i], b: b[i] })).filter(x => x.a);
    });
    const notScaled = scale.filter(x => Math.abs(x.b / x.a - 2) > 0.02);
    check('루트 글자 키우면 글자도 커짐(rem)', scale.length >= 10 && notScaled.length === 0, notScaled.length ? notScaled.map(x => `${x.s} ${x.a}→${x.b}`).join(', ') : `${scale.length}곳 2배`);
    // 제목 계단: h1 ÷ 그 화면에서 가장 큰 h2·카드 제목
    const steps = [];
    for (const path of ['/', '/hot']) {
      await tp.goto(base + path, { waitUntil: 'networkidle' });
      steps.push(await tp.evaluate(p => { const fs = e => parseFloat(getComputedStyle(e).fontSize);
        const h1 = fs(document.querySelector('h1')), next = Math.max(...[...document.querySelectorAll('#main h2, #main h3')].filter(e => e.getClientRects().length).map(fs));
        return { p, r: h1 / next, h1, next }; }, path));
    }
    check('제목 계단 h1 ÷ 다음 제목 1.25 이상', steps.every(x => x.r >= 1.25), steps.map(x => `${x.p} ${x.h1}/${x.next}=${x.r.toFixed(2)}`).join(' · '));
    await tp.close();
    const mp = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
    await mp.goto(base + '/hot', { waitUntil: 'networkidle' });
    const inputs = await mp.evaluate(() => [...document.querySelectorAll('input:not([type=hidden]), select, textarea')].map(e => ({ id: e.id || e.className, px: parseFloat(getComputedStyle(e).fontSize) })));
    check('모바일 입력칸 16px 이상', inputs.length >= 3 && inputs.every(x => x.px >= 16), inputs.map(x => `${x.id} ${x.px}`).join(', '));
    await mp.close();
  }

  {
    const hp = await browser.newPage({ viewport: { width: 1440, height: 950 } });
    await hp.goto(base + '/hot', { waitUntil: 'networkidle' });
    await hp.waitForSelector('#grid .card', { timeout: 15000 });
    const slHot = await skipList(hp);
    check('결과로 건너뛰기(떡상 쇼츠, 필터 단추 건너뜀)', slHot.id === 'skip-list' && slHot.vis && slHot.same, `${slHot.id} → ${slHot.tag}`);
    await hp.click('#grid .card');
    await hp.waitForSelector('.d-title', { timeout: 30000 });
    const tw = await hp.evaluate(() => ['.d-title', '#page-title'].map(s => { const e = document.querySelector(s); return e ? s + ':' + getComputedStyle(e).textWrapStyle : s + ':없음'; }));
    check('긴 제목 줄 균형(상세·화면 제목)', tw.every(x => x.endsWith(':balance')), tw.join(', '));
    await hp.close();
  }

  // 참고함 서버 저장 API(틀린 토큰은 주소별 횟수 제한에 걸리므로 토큰 없이만 시험): 토큰 없이는 읽기·쓰기 모두 거부(켜져 있으면 401, 토큰 미설정이면 503), 캐시 금지. 브라우저 밖(node fetch)에서 확인
  const meta = await (await fetch(base + '/api/meta')).json();
  const sg = await fetch(base + '/api/saved');
  const sp = await fetch(base + '/api/saved', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ vid: 'aaaaaaaaaaa', note: 'x' }) });
  const sd = await fetch(base + '/api/saved/aaaaaaaaaaa', { method: 'DELETE' });
  const want = meta.notes ? 401 : 503;
  check('참고함 API 토큰 없이 거부', typeof meta.notes === 'boolean' && sg.status === want && sp.status === want && sd.status === want
    && sg.headers.get('cache-control') === 'no-store', `서버 저장 ${meta.notes ? '켜짐' : '꺼짐'} · GET ${sg.status} POST ${sp.status} DELETE ${sd.status}`);

  check('스크립트 오류 없음', errors.length === 0, errors.slice(0, 3).join(' | '));
  await browser.close();
  const fail = results.filter(r => !r.ok).length;
  console.log(`\n${results.length - fail}/${results.length} PASS`);
  process.exit(fail ? 1 : 0);
})().catch(e => { console.error('ERROR', e); process.exit(2); });
