// Isolated UI contract checks. Mock data verifies edge states; no collection or server writes.
// node tests/verify_social.cjs BASE OUTPUT [live] -- live uses imported records for primary browse.
const fs=require('fs');
const {chromium}=require(process.env.PLAYWRIGHT_CORE||'playwright-core');
const base=process.argv[2]||'http://127.0.0.1:8791',out=process.argv[3]||'/tmp/social-ui-review',live=process.argv[4]==='live';
fs.mkdirSync(out,{recursive:true});
const checks=[],errors=[];
function check(name,ok,detail){checks.push({name,ok:!!ok,detail});console.log(`${ok?'PASS':'FAIL'} ${name}${detail?' '+JSON.stringify(detail):''}`);}
(async()=>{
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
const ctx=await browser.newContext({httpCredentials:process.env.RADAR_BROWSER_AUTH_FILE?JSON.parse(fs.readFileSync(process.env.RADAR_BROWSER_AUTH_FILE,'utf8')):undefined,viewport:{width:1440,height:950},colorScheme:'dark'}),p=await ctx.newPage();
p.on('pageerror',e=>errors.push(e.message));
const fixture={id:'ig:TEST_12345',platform:'instagram',source:'social',url:'https://www.instagram.com/reel/TEST_12345/',title:'복원 <소재> & 비교',caption:'공개 캡션 테스트\n#복원 #reuse',tags:['복원','reuse'],topic:'life',title_ko:'',language:'ko',pub:Math.floor(Date.now()/1000)-2000,views:null,likes:0,comments:null,author:'test_creator',ch_title:'검증용 수집 표본',thumbnail_url:'https://cdninstagram.com/not-real-test.jpg',discovered_at:Math.floor(Date.now()/1000),updated_at:Math.floor(Date.now()/1000),metric_source:'unknown',metric_note:'재생·조회 수 미제공'};
if(!live){
 await p.route(/\/(reels|tiktok|explore|similar)(\?.*)?$/,r=>r.fulfill({contentType:'text/html',body:fs.readFileSync(require('path').join(__dirname,'../server/static/index.html'),'utf8')}));
 await p.route('**/api/social?*',async r=>{const u=new URL(r.request().url()),tt=u.searchParams.get('platform')==='tiktok';const item=tt?{...fixture,id:'tt:7123456789012345678',platform:'tiktok',url:'https://www.tiktok.com/@test_creator/video/7123456789012345678'}:fixture;await r.fulfill({json:{items:u.searchParams.get('q')==='no-match'?[]:[item],total:u.searchParams.get('q')==='no-match'?0:1,page:1,pages:1,meta:{platforms:{[item.platform]:{total:1,last_success:item.updated_at,status:'ok'}}}}})});
 await p.route('**/api/similar?*',r=>r.fulfill({json:{items:[],total:0,source:fixture,source_transcript:{available:false}}}));
}
await p.route('https://cdninstagram.com/not-real-test.jpg',r=>r.abort());
const ready=async()=>{await p.waitForFunction(()=>document.querySelector('#view').children.length&&!document.querySelector('#view .sk'));};
const go=async path=>{await p.goto(base+path,{waitUntil:'domcontentloaded'});await ready()};
try{
 await go('/reels');await p.waitForSelector('.social-card');
 check('Default is light despite OS dark',await p.getAttribute('html','data-theme')==='light');
 check('Sample scope and local storage disclosed',(await p.locator('#view').innerText()).includes('수집 표본')&&(await p.locator('#view').innerText()).includes('브라우저에만 저장'));
 if(!live){check('Unknown metrics are not zero',await p.locator('.social-card dd').allTextContents().then(v=>v[0]==='미제공'&&v[1]==='0'&&v[2]==='미제공'));check('Caption HTML is escaped',await p.locator('.social-card h2').innerText()==='복원 <소재> & 비교');await p.waitForTimeout(100);check('Broken thumbnail removed',await p.locator('[data-social-image]').count()===0)}
 await p.locator('[data-social-save]').first().click();await p.fill('#social-note','첫 장면 <반전> & 비교');await p.click('#social-bookmark-form button[type=submit]');await ready();
 await p.getByRole('link',{name:/저장한 링크 1/}).click();await ready();
 check('Local bookmark tab',new URL(p.url()).searchParams.get('saved')==='1'&&await p.locator('.social-memo').innerText().then(t=>t.includes('첫 장면 <반전> & 비교')));
 await p.reload({waitUntil:'domcontentloaded'});await ready();check('Bookmark persists reload',await p.locator('.social-card').count()===1);
 await p.locator('[data-social-save]').first().click();await p.locator('[data-close-social]').focus();await p.keyboard.press('/');check('Global shortcut disabled in modal',await p.locator('[data-close-social]').evaluate(e=>e===document.activeElement));await p.keyboard.press('Escape');check('Escape closes memo dialog',await p.locator('#social-bookmark-dialog').evaluate(e=>!e.open));
 await p.locator('.social-card a[href^="/similar?"]').first().click();await ready();
 check('Social source appears in domestic comparison',await p.locator('.similar-source').count()===1&&(await p.locator('.similar-source a').getAttribute('href')).includes('instagram.com'));
 await go('/reels');await p.selectOption('#f-views','10000');await ready();await p.click('[data-save-search]');await p.fill('#saved-search-name','릴스 탐색 <조건>');await p.click('#saved-search-form button[type=submit]');await go('/explore');await p.locator('.explore-item h3 a').first().click();await ready();check('Saved social filter reopens route',new URL(p.url()).pathname==='/reels'&&new URL(p.url()).searchParams.get('views')==='10000');
 await go('/reels');await p.fill('#q','no-match');await p.press('#q','Enter');await ready();check('Global search stays in reels',new URL(p.url()).pathname==='/reels');if(!live)check('Empty results',await p.locator('.social-card').count()===0);await p.click('[data-research-reset]');await ready();
 for(const width of [1440,1024,390,320])for(const theme of ['light','dark'])for(const route of ['reels','tiktok']){
  await p.setViewportSize({width,height:950});await go('/'+route);if(await p.getAttribute('html','data-theme')!==theme)await p.click('#theme-toggle');await p.waitForTimeout(160);
  const sz=await p.evaluate(()=>({doc:document.documentElement.scrollWidth,body:document.body.scrollWidth,width:innerWidth}));check(`${route} ${width} ${theme} overflow`,sz.doc<=width&&sz.body<=width,sz);
  const small=await p.locator('.filters select,.social-tabs .btn,.social-card .btn,.social-tags a,.social-caption summary').evaluateAll(es=>es.filter(e=>e.getClientRects().length&&e.getBoundingClientRect().height<44).map(e=>({text:e.textContent,height:e.getBoundingClientRect().height})));check(`${route} ${width} ${theme} touch`,small.length===0,small);
  await p.screenshot({path:out+`/${route}-${width}-${theme}.png`});
 }
 if(live){await go('/tiktok');await p.waitForFunction(()=>[...document.querySelectorAll('.social-thumb img')].some(i=>i.complete&&i.naturalWidth>0));check('Actual cached TikTok thumbnail renders',await p.locator('.social-thumb img').first().evaluate(i=>i.complete&&i.naturalWidth>0));await p.locator('.social-card a[href^="/similar?"]').first().click();await ready();check('TikTok domestic comparison source',await p.locator('.similar-source').innerText().then(t=>t.includes('틱톡 기준 영상')));await go('/reels');await p.waitForFunction(()=>[...document.querySelectorAll('.social-thumb img')].some(i=>i.complete&&i.naturalWidth>0));check('Actual cached Reels thumbnail renders',await p.locator('.social-thumb img').first().evaluate(i=>i.complete&&i.naturalWidth>0));}
 await p.setViewportSize({width:390,height:950});await go('/reels');await p.click('#menu-btn');check('Mobile platform navigation',await p.locator('[data-nav=tiktok]').isVisible());await p.keyboard.press('Escape');check('Mobile nav focus returns',await p.locator('#menu-btn').evaluate(e=>e===document.activeElement));
 await p.evaluate(()=>document.fonts.ready);const cdp=await ctx.newCDPSession(p);await cdp.send('DOM.enable');await cdp.send('CSS.enable');const doc=await cdp.send('DOM.getDocument');const n=await cdp.send('DOM.querySelector',{nodeId:doc.root.nodeId,selector:'#page-title'});const fonts=await cdp.send('CSS.getPlatformFontsForNode',{nodeId:n.nodeId});check('Actual custom Korean font',fonts.fonts.some(f=>f.isCustomFont&&f.glyphCount>0&&/Pretendard/.test(f.familyName)),fonts.fonts);
 await go('/reels?saved=1');await p.locator('[data-social-save]').first().click();await p.click('#social-bookmark-remove');await ready();check('Delete local bookmark',await p.locator('.social-card').count()===0);
 // Error and delayed-response navigation use explicit mocks even in live mode.
 await p.route('**/api/social?*',r=>r.fulfill({status:503,json:{error:'test'}}));await go('/tiktok');check('Social API error visible',!await p.locator('.social-card').count()&&await p.locator('#view').innerText().then(t=>t.length>10));
 await p.unroute('**/api/social?*');
 await p.route('**/api/social?*',async r=>{await new Promise(ok=>setTimeout(ok,650));try{await r.fulfill({json:{items:[fixture],total:1,page:1,pages:1,meta:{}}})}catch{}});
 await p.goto(base+'/reels',{waitUntil:'domcontentloaded'});await p.evaluate(()=>{history.pushState({},'','/explore');window.dispatchEvent(new PopStateEvent('popstate'))});await p.waitForSelector('#explore-form');await p.waitForTimeout(900);check('Stale social response cannot overwrite route',await p.locator('#explore-form').count()===1&&await p.locator('.social-card').count()===0);
 check('No uncaught JavaScript errors',errors.length===0,errors);
}catch(e){check('Test execution',false,e.stack)}finally{fs.writeFileSync(out+'/results.json',JSON.stringify({mode:live?'real-data plus mocked edge states':'mocked UI contract',checks,errors},null,2));await browser.close();console.log(`${checks.filter(c=>c.ok).length}/${checks.length} passed`);process.exitCode=checks.some(c=>!c.ok)?1:0;}
})();
