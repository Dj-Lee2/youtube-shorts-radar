// New UI checks. Isolated browser storage; no fixture IDs or server writes.
// node tests/verify_refresh.cjs <base-url> <output-dir>
const fs = require('fs');
const { chromium } = require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const base = (process.argv[2] || 'http://127.0.0.1:8792').replace(/\/$/, '');
const out = process.argv[3] || '/tmp/shortradar-refresh-review';
fs.mkdirSync(out, { recursive: true });
const results = [], errors = [];
function check(name, ok, info = '') { results.push({ name, ok: !!ok, info }); console.log(`${ok ? 'PASS' : 'FAIL'} ${name} ${JSON.stringify(info)}`); }
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, args: ['--no-sandbox'] });
  const context = await browser.newContext({httpCredentials:process.env.RADAR_BROWSER_AUTH_FILE?JSON.parse(fs.readFileSync(process.env.RADAR_BROWSER_AUTH_FILE,'utf8')):undefined, viewport: { width: 1440, height: 950 }, colorScheme: 'dark' });
  const page = await context.newPage();
  page.on('pageerror', e => errors.push(e.message));
  await page.route(/https:\/\/(www\.)?youtube(-nocookie)?\.com\/(embed|iframe_api)/, route => route.abort());
  const ready = async () => { await page.waitForFunction(() => !document.querySelector('#view .sk')); await page.waitForTimeout(120); };
  const go = async path => { await page.goto(base + path, { waitUntil: 'domcontentloaded' }); await ready(); };
  try {
    await go('/all?period=0');
    check('OS dark still starts in light', await page.getAttribute('html', 'data-theme') === 'light');
    await page.click('#theme-toggle'); await page.reload({ waitUntil: 'domcontentloaded' }); await ready();
    check('Explicit charcoal persists', await page.getAttribute('html', 'data-theme') === 'dark' && await page.getAttribute('#theme-toggle', 'aria-pressed') === 'true');
    await page.click('#theme-toggle');
    await page.click('[data-layout="list"]'); await page.reload({ waitUntil: 'domcontentloaded' }); await ready();
    check('List mode persists', await page.locator('#grid').evaluate(el => el.classList.contains('list-mode')));
    await page.click('[data-layout="card"]'); await page.reload({ waitUntil: 'domcontentloaded' }); await ready();
    check('Card mode persists', !(await page.locator('#grid').evaluate(el => el.classList.contains('list-mode'))));
    await go('/hot?period=0&views=0&subs=0&sort=recent&q=' + encodeURIComponent('한글 " & <'));
    await page.click('[data-save-search]');
    await page.fill('#saved-search-name', '조건 "<img src=x onerror=alert(1)>');
    await page.locator('[data-close-search]').focus();
    await page.keyboard.press('/'); await page.keyboard.press('?'); await page.keyboard.press('j');
    check('Save dialog blocks global shortcuts', await page.locator('#saved-search-dialog').evaluate(el => el.open) && !(await page.locator('#keys').evaluate(el => el.open)) && await page.locator('[data-close-search]').evaluate(el => el === document.activeElement));
    await page.click('#saved-search-form button[type=submit]');
    let searches = await page.evaluate(() => JSON.parse(localStorage.getItem('radar.searches')));
    const savedUrl = new URL(searches[0].url, base);
    check('Save all filters including views=0 and subs=0', savedUrl.searchParams.get('views') === '0' && savedUrl.searchParams.get('subs') === '0' && savedUrl.searchParams.get('period') === '0' && savedUrl.searchParams.get('sort') === 'recent' && savedUrl.searchParams.get('q') === '한글 " & <', searches[0].url);
    await go('/explore');
    check('Names are escaped text, not HTML', await page.locator('.explore-item h3').innerText() === searches[0].name && await page.locator('.explore-item img').count() === 0);
    await page.click('[data-edit-search]'); await page.fill('#saved-search-name', '수정한 조건'); await page.click('#saved-search-form button[type=submit]');
    await page.reload({ waitUntil: 'domcontentloaded' }); await ready();
    check('Saved name edit persists', await page.locator('.explore-item h3').innerText() === '수정한 조건');
    await page.click('.explore-item h3 a'); await ready();
    check('Saved filters reopen intact', new URL(page.url()).searchParams.get('views') === '0' && new URL(page.url()).searchParams.get('q') === '한글 " & <');
    await page.goBack({ waitUntil: 'domcontentloaded' }); await ready();
    check('Back returns to named searches', await page.locator('#explore-form').count() === 1);
    for (const [kind, name, query] of [['q', '요리 검색', '초간단 요리'], ['tag', '나의 해시태그', '#요리']]) {
      await page.fill('#explore-name', name); await page.selectOption('#explore-kind', kind); await page.fill('#explore-query', query); await page.selectOption('#explore-period', '0'); await page.click('#explore-form button[type=submit]');
      const row = page.locator('.explore-item').first(); const href = await row.locator('h3 a').getAttribute('href');
      check(`${kind} search create`, new URL(href, base).searchParams.get(kind) === query.replace(/^#/, '') && new URL(href, base).searchParams.get('period') === '0', href);
    }
    await page.reload({ waitUntil: 'domcontentloaded' }); await ready(); check('Named searches reload', await page.locator('.explore-item').count() === 3);
    await page.click('.explore-item:first-child [data-delete-search]'); await page.reload({ waitUntil: 'domcontentloaded' }); await ready();
    check('Delete persists', await page.locator('.explore-item').count() === 2 && !(await page.locator('.explore-list').innerText()).includes('나의 해시태그'));
    await page.evaluate(() => { const entries = JSON.parse(localStorage.getItem('radar.searches')); entries.push({id:'invalid', name:'UNSAFE TEST', url:'javascript:alert(1)'}, {id:'external',name:'UNSAFE TEST',url:'//example.com/all'}); localStorage.setItem('radar.searches', JSON.stringify(entries)); });
    await page.reload({ waitUntil: 'domcontentloaded' }); await ready();
    check('Unsafe saved URLs rejected', !(await page.locator('.explore-list').innerText()).includes('UNSAFE TEST'));
    await go('/discover');
    const d = await (await context.request.get(base + '/api/discover?period=7&kind=word')).json();
    check('Discovery data exists', d.items.length > 0, {items:d.items.length, current:d.current_videos, previous:d.previous_videos});
    if (d.items.length) {
      const body = await page.locator('#view').innerText();
      check('Metric meanings explicit', body.includes('조회수 증가 그래프가 아닙니다') && body.includes('게시 수 증가율') && body.includes('누적 조회수 합'));
      const rows = await page.locator('.discovery-panel').nth(1).locator('.trend-name').allTextContents();
      const expected = [...d.items].sort((a,b) => b.views-a.views || b.n-a.n).slice(0,15).map(x=>x.term);
      check('View ranking uses real API totals', JSON.stringify(rows) === JSON.stringify(expected));
      const spark = await page.locator('.trend-spark').first().getAttribute('aria-label');
      check('Spark explains actual daily count', spark.includes('게시일별 쇼츠 수:') && spark.includes('개'));
      await page.click('.trend-row >> nth=0'); await ready();
      check('Keyword trend opens matching filtered list', new URL(page.url()).pathname === '/all' && !!new URL(page.url()).searchParams.get('q'));
      await page.goBack({ waitUntil: 'domcontentloaded' }); await ready();
    }
    await page.click('.seg[data-key=kind] button[data-v=tag]'); await ready();
    check('Hashtag analysis URL and rows', new URL(page.url()).searchParams.get('kind') === 'tag' && (await page.locator('.trend-name').allTextContents()).every(x => x.startsWith('#')));
    const firstTag = page.locator('.trend-row').first();
    if (await firstTag.count()) { await firstTag.click(); await ready(); check('Hashtag trend opens tag filter', !!new URL(page.url()).searchParams.get('tag')); await page.goBack({ waitUntil: 'domcontentloaded' }); await ready(); }
    const opts = await page.locator('#f-topic option').evaluateAll(xs => xs.map(x=>x.value).filter(Boolean));
    if (opts.length) { await page.selectOption('#f-topic', opts[0]); await ready(); check('Topic filter updates URL', new URL(page.url()).searchParams.get('topic') === opts[0]); }
    await page.click('.seg[data-key=period] button[data-v="1"]'); await ready();
    check('24-hour filter valid incl empty results', new URL(page.url()).searchParams.get('period') === '1' && (await page.locator('#view').innerText()).includes('24시간') && !(await page.locator('#view').innerText()).includes('불러오지 못'));
    // Delay API return to verify asynchronous response cannot replace a later route.
    await page.route('**/api/discover?**', async route => { await new Promise(r=>setTimeout(r,600)); await route.continue(); });
    await page.click('#nav a[data-nav=discover]');
    await page.click('#nav a[data-nav=explore]'); await page.waitForTimeout(1000);
    check('Late discovery response does not overwrite navigation', await page.locator('#explore-form').count() === 1 && new URL(page.url()).pathname === '/explore');
    await page.unroute('**/api/discover?**');
    await go('/'); await page.evaluate(() => document.fonts.ready);
    const cdp = await context.newCDPSession(page); await cdp.send('DOM.enable'); await cdp.send('CSS.enable');
    const root = await cdp.send('DOM.getDocument'); const node = await cdp.send('DOM.querySelector',{nodeId:root.root.nodeId,selector:'#page-title'});
    const fonts = await cdp.send('CSS.getPlatformFontsForNode', {nodeId:node.nodeId});
    check('Korean title actually renders hosted Pretendard', fonts.fonts.some(x => /Pretendard/i.test(x.familyName) && x.isCustomFont && x.glyphCount > 0), fonts.fonts);
    // Badge hierarchy follows the chosen palette, not historic hard-coded red RGB values.
    for (const theme of ['light', 'dark']) {
      const badge = await page.evaluate(theme => {
        document.documentElement.dataset.theme = theme;
        const box = document.createElement('div'); box.className = 'thumb';
        box.innerHTML = ['', 'm1', 'm2', 'm3'].map(c => `<span class="t-mult ${c}">×12</span>`).join(''); document.body.append(box);
        const tiers = [...box.children].map(e => { const st = getComputedStyle(e); return {bg:st.backgroundColor, weight:+st.fontWeight, outline:st.outlineStyle === 'solid' ? parseFloat(st.outlineWidth) : 0}; });
        const p = document.createElement('span'); box.append(p);
        p.style.color = 'var(--accent-solid)'; const solid = getComputedStyle(p).color;
        p.style.color = 'var(--accent-deep)'; const deep = getComputedStyle(p).color;
        box.remove(); return {tiers,solid,deep};
      }, theme);
      const t = badge.tiers;
      check(`Palette badge hierarchy ${theme}`, t[0].bg.startsWith('rgba(0, 0, 0') && t[1].bg !== badge.solid && !t[1].bg.startsWith('rgba') && t[2].bg === badge.solid && t[2].outline === 0 && t[3].bg === badge.solid && t[3].outline >= 2 && t[3].weight > t[2].weight, badge);
      check(`Deep badge uses palette token ${theme}`, t[1].bg === badge.deep, badge.deep);
    }
    await page.evaluate(() => document.documentElement.dataset.theme = 'light');
    for (const width of [1440, 1024, 390, 320]) {
      await page.setViewportSize({width, height:950});
      for (const path of ['/', '/discover', '/explore', '/all?period=0']) {
        await go(path);
        const dim = await page.evaluate(() => ({inner:innerWidth, html:document.documentElement.scrollWidth, body:document.body.scrollWidth}));
        check(`No overflow ${width} ${path}`, dim.html <= width + 1 && dim.body <= width + 1, dim);
        if (['/', '/discover', '/explore'].includes(path)) await page.screenshot({path:`${out}/light-${width}-${path.slice(1)||'brief'}.png`, fullPage: true});
      }
      await page.click('#theme-toggle'); await go('/discover');
      const darkDim = await page.evaluate(() => ({inner:innerWidth, html:document.documentElement.scrollWidth, body:document.body.scrollWidth}));
      check(`No charcoal overflow ${width}`, darkDim.html <= width+1 && darkDim.body <= width+1, darkDim);
      await page.screenshot({path:`${out}/charcoal-${width}-discover.png`, fullPage:true}); await page.click('#theme-toggle');
      if (width <= 390) {
        check(`Closed mobile navigation inert ${width}`, await page.locator('#side').evaluate(el=>el.inert));
        await page.click('#menu-btn');
        check(`Mobile menu opens focused ${width}`, await page.locator('#menu-btn').getAttribute('aria-expanded') === 'true' && await page.locator('#side').evaluate(el=>el.contains(document.activeElement)));
        await page.keyboard.press('Escape');
        check(`Mobile menu Escape restores focus ${width}`, await page.locator('#menu-btn').getAttribute('aria-expanded') === 'false' && await page.locator('#menu-btn').evaluate(el=>el === document.activeElement));
        await page.click('#menu-btn'); await page.click('#nav a[data-nav=explore]'); await ready();
        check(`Mobile navigation closes on route ${width}`, await page.locator('#menu-btn').getAttribute('aria-expanded') === 'false' && await page.locator('#side').evaluate(el=>el.inert));
        await go('/all?period=0');
        const card = page.locator('.card[data-id]').first();
        if (await card.count()) {
          await card.click(); await page.waitForSelector('#detail [data-close]'); await page.waitForFunction(() => !document.querySelector('#detail .sk'));
          check(`Mobile detail modal focus ${width}`, await page.locator('#detail').getAttribute('aria-modal') === 'true' && await page.locator('#main').evaluate(el=>el.inert) && await page.locator('#detail').evaluate(el=>el.contains(document.activeElement)));
          await page.keyboard.press('Tab');
          check(`Mobile detail keyboard stays within drawer ${width}`, await page.locator('#detail').evaluate(el=>el.contains(document.activeElement)));
          await page.keyboard.press('Escape');
          check(`Mobile detail Escape unlocks page ${width}`, !(await page.locator('#main').evaluate(el=>el.inert)) && !(await page.locator('#app').evaluate(el=>el.classList.contains('has-detail'))));
        }
      }
    }
    check('No JavaScript errors', errors.length === 0, errors);
  } catch(e) { check('Test execution', false, e.stack); }
  finally { await browser.close(); fs.writeFileSync(`${out}/results.json`,JSON.stringify(results,null,2)); }
  const fails = results.filter(x=>!x.ok); console.log(`\n${results.length-fails.length}/${results.length} checks passed`); process.exitCode = fails.length ? 1 : 0;
})();
