// Real-data feature acceptance; isolated storage and no private server writes.
// node tests/verify_materials.cjs BASE OUTPUT
const fs=require('fs');
const {chromium}=require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const base=(process.argv[2]||'http://127.0.0.1:8793').replace(/\/$/,''), out=process.argv[3]||'/tmp/materials-review';
fs.mkdirSync(out,{recursive:true});
const checks=[],errors=[];
function check(name,ok,detail){checks.push({name,ok:!!ok,detail}); console.log(`${ok?'PASS':'FAIL'} ${name}${detail?' '+JSON.stringify(detail):''}`)}
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
 const context=await browser.newContext({httpCredentials:process.env.RADAR_BROWSER_AUTH_FILE?JSON.parse(fs.readFileSync(process.env.RADAR_BROWSER_AUTH_FILE,'utf8')):undefined,viewport:{width:1440,height:950},colorScheme:'dark'}),p=await context.newPage();
 p.on('pageerror',e=>errors.push(e.message));
 await p.route(/https:\/\/(www\.)?youtube(-nocookie)?\.com\/(embed|iframe_api)/,r=>r.abort());
 const ready=async()=>{await p.waitForFunction(()=>document.querySelector('#view').children.length>0&&!document.querySelector('#view .sk'));await p.waitForTimeout(120)};
 const go=async(path)=>{await p.goto(base+path,{waitUntil:'domcontentloaded'});await ready()};
 const api=async(path)=>{const r=await context.request.get(base+'/api/'+path);if(!r.ok())throw new Error(`${path}: ${r.status()}`);return r.json()};
 try{
  let seed,sim;
  for(const q of ['고양이','복원','요리']){const list=await api('videos?tab=all&period=0&limit=4&q='+encodeURIComponent(q));for(const v of list.items){const d=await api('similar?seed='+v.id);if(d.items.length){seed=v.id;sim=d;break}}if(seed)break}
  check('Real domestic source and related results',!!seed,{seed,total:sim?.total});if(!seed)throw new Error('No usable source');
  check('Self and source channel excluded',sim.items.every(v=>v.id!==seed&&v.ch!==sim.source.ch));
  check('Reasons and descending ranking, not probability',sim.items.every((v,i)=>v.reasons.length&&Number.isFinite(v.score)&&(!i||v.score<=sim.items[i-1].score))&&!sim.score_label.includes('%'));
  const filtered=await api('similar?seed='+seed+'&period=1&topic=animal');
  check('Period and topic honored',filtered.items.every(v=>v.pub>=Date.now()/1000-86500&&v.topic==='animal'));
  for(const [id,code] of [['invalid',400],['___________',404]]){const r=await context.request.get(base+'/api/similar?seed='+id);check('Invalid/missing seed HTTP '+code,r.status()===code)}
  await go('/similar');
  check('Initial empty state has entry form',await p.locator('#seed-form').count()===1&&await p.locator('.research-start a').count()===2);
  check('OS dark does not override light default',await p.getAttribute('html','data-theme')==='light');
  await p.fill('#seed-input','https://youtube.com.evil.invalid/shorts/'+seed);await p.click('#seed-form button');
  check('Foreign-host URL rejected',!!(await p.locator('#seed-error').innerText()));
  await p.fill('#seed-input','https://www.youtube.com/shorts/'+seed+'?si=example');await p.click('#seed-form button');await p.waitForSelector('.similar-item');await ready();
  check('YouTube URL accepted and normalized',new URL(p.url()).searchParams.get('seed')===seed);
  check('Related reasons visible',await p.locator('.similar-evidence li').count()>0);
  const detail=p.locator('.similar-item .card').first();await detail.click();await p.waitForSelector('.d-title');
  check('Related item opens original detail',await p.locator('.d-title').count()===1);
  check('Detail has similar-material CTA',await p.locator('#detail .actions a[href^="/similar?"]').count()===1);
  await p.click('[data-close]');
  await p.selectOption('#f-exclude_channel','0');await ready();
  check('Same-channel option persisted in URL',new URL(p.url()).searchParams.get('exclude_channel')==='0');
  await p.locator('.similar-evidence a').first().click();await ready();
  check('Continue searching from result',new URL(p.url()).searchParams.get('seed')!==seed&&new URL(p.url()).searchParams.get('exclude_channel')==='0');
  await p.goBack();await ready();check('Back restores source',new URL(p.url()).searchParams.get('seed')===seed);
  await p.click('[data-save-search]');await p.fill('#saved-search-name','유사 소재 검증');await p.click('#saved-search-form button[type=submit]');
  await go('/explore');await p.locator('.explore-item h3 a').first().click();await ready();check('Saved similar search reopens',new URL(p.url()).pathname==='/similar'&&new URL(p.url()).searchParams.get('seed')===seed);
  const foreign=await api('overseas?period=0&limit=50');
  check('Actual overseas dataset available',foreign.items.length>0,{total:foreign.total,meta:foreign.meta});
  check('Original and translated title provenance',foreign.items.some(v=>v.title_ko&&v.title_ko!==v.title)&&foreign.items.every(v=>v.regions.length&&v.shorts_verified===1));
  const marketCounts=await Promise.all(['US','JP','BR','IN'].map(async m=>[m,(await api('overseas?period=0&limit=1&country='+m)).total]));
  check('Four discovery markets have real samples',marketCounts.every(x=>x[1]>0),marketCounts);
  await go('/overseas?period=0');await p.waitForSelector('.overseas-card');
  check('Overseas card does not open domestic detail',await p.locator('.overseas-card [data-id]').count()===0);
  check('Discovery and translation caveats visible',(await p.locator('#view').innerText()).includes('국적')&&(await p.locator('#view').innerText()).includes('번역'));
  const market=foreign.items[0].regions[0],lang=foreign.items[0].language;
  await p.selectOption('#f-country',market);await ready();
  check('Market filter reflected in API',(await api('overseas?period=0&country='+market)).items.every(v=>v.regions.includes(market)));
  await p.selectOption('#f-sort','recent');await ready();
  const sorted=await api('overseas?period=0&sort=recent');check('Latest sort descending',sorted.items.every((v,i)=>!i||v.pub<=sorted.items[i-1].pub));
  await p.fill('#q','no-match-fixture-xyz-348949');await p.locator('#q').press('Enter');await ready();
  check('Global search stays in overseas and shows empty state',new URL(p.url()).pathname==='/overseas'&&await p.locator('.overseas-card').count()===0);
  await p.click('#view [data-research-reset]');await ready();
  check('Empty-state reset restores foreign results',await p.locator('.overseas-card').count()>0);
  if(foreign.total>24){const first=await p.locator('.overseas-thumb').first().getAttribute('href');await p.getByText('다음 페이지',{exact:true}).click();await ready();check('Pagination changes results',new URL(p.url()).searchParams.get('page')==='2'&&await p.locator('.overseas-thumb').first().getAttribute('href')!==first);await p.selectOption('#f-country',market);await ready();check('Filter resets pagination',!new URL(p.url()).searchParams.has('page'))}
  await go('/overseas?period=0');await p.locator('.overseas-actions a[data-link]').first().click();await ready();
  check('Foreign-to-domestic comparison source shown',(await p.locator('.similar-source').innerText()).includes('해외 기준 쇼츠'));
  check('No domestic-first assertion',(await p.locator('#view').innerText()).includes('수집된 국내 쇼츠'));
  await go('/overseas?period=0&country='+market);await p.click('[data-save-search]');await p.fill('#saved-search-name','해외 탐색 검증');await p.click('#saved-search-form button[type=submit]');await go('/explore');await p.locator('.explore-item h3 a').first().click();await ready();check('Saved overseas filters reopen',new URL(p.url()).pathname==='/overseas'&&new URL(p.url()).searchParams.get('country')===market);
  for(const width of [1440,1024,390,320])for(const theme of ['light','dark'])for(const route of ['similar?seed='+seed,'overseas?period=0']){
   await p.setViewportSize({width,height:950});await go('/'+route);if(await p.getAttribute('html','data-theme')!==theme)await p.click('#theme-toggle');
   const overflow=await p.evaluate(()=>({doc:document.documentElement.scrollWidth,body:document.body.scrollWidth,width:innerWidth}));
   check(`${route.split('?')[0]} ${width} ${theme} overflow`,overflow.doc<=width&&overflow.body<=width,overflow);
   const targets=await p.locator('.filters select,#seed-form button,.overseas-actions .btn,.similar-evidence .btn').evaluateAll(es=>es.filter(e=>e.getClientRects().length).map(e=>({text:e.textContent.slice(0,30),height:e.getBoundingClientRect().height})));
   check(`${route.split('?')[0]} ${width} ${theme} touch targets`,targets.every(x=>x.height>=44),targets.filter(x=>x.height<44));
   await p.screenshot({path:out+'/'+route.split('?')[0]+'-'+width+'-'+theme+'.png'});
  }
  await p.setViewportSize({width:390,height:950});await go('/overseas');await p.click('#menu-btn');check('Mobile menu new navigation accessible',await p.locator('#nav [data-nav=similar]').isVisible());await p.keyboard.press('Escape');check('Escape restores menu focus',await p.locator('#menu-btn').evaluate(e=>e===document.activeElement));
  await go('/similar?seed='+seed);await p.locator('.similar-item .card').first().click();await p.waitForSelector('.d-title');check('Mobile detail modal isolates background',await p.locator('#main').evaluate(e=>e.inert)&&await p.getAttribute('#detail','aria-modal')==='true');await p.keyboard.press('Escape');check('Escape closes mobile detail',!(await p.locator('#main').evaluate(e=>e.inert)));
  // A delayed successful response cannot repaint a different SPA route.
  let release;const gate=new Promise(r=>release=r);let intercepted;const entered=new Promise(r=>intercepted=r);
  await p.route('**/api/similar?**',async route=>{intercepted();await gate;await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(sim)}).catch(()=>{})});
  await p.evaluate(id=>{history.pushState({},'','/similar?seed='+id+'&period=90');render()},seed);await entered;
  await p.evaluate(()=>{history.pushState({},'','/overseas');render()});release();await ready();await p.waitForTimeout(200);check('Late similar response cannot replace overseas',await p.locator('.overseas-notice').count()===1&&await p.locator('.similar-source').count()===0);await p.unroute('**/api/similar?**');
  const cdp=await context.newCDPSession(p);await cdp.send('DOM.enable');await cdp.send('CSS.enable');await p.evaluate(()=>document.fonts.ready);const doc=await cdp.send('DOM.getDocument');const n=await cdp.send('DOM.querySelector',{nodeId:doc.root.nodeId,selector:'#page-title'});const fonts=await cdp.send('CSS.getPlatformFontsForNode',{nodeId:n.nodeId});check('Actual Korean webfont',fonts.fonts.some(f=>f.isCustomFont&&f.glyphCount>0&&/Pretendard/i.test(f.familyName)),fonts.fonts);
  check('No browser JavaScript errors',errors.length===0,errors);
 }catch(e){check('Acceptance completed',false,e.stack)}finally{fs.writeFileSync(out+'/result.json',JSON.stringify({base,checks,errors},null,2));await browser.close();process.exitCode=checks.some(x=>!x.ok)?1:0}
})();
