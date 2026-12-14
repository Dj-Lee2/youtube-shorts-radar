// Fixture UI and actual HTTPS acceptance. No provider calls or server note writes.
const fs=require('fs');
const {chromium}=require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const base=(process.argv[2]||'http://127.0.0.1:8795').replace(/\/$/,''),out=process.argv[3]||'/tmp/radar-licenses';fs.mkdirSync(out,{recursive:true});
const checks=[],errors=[];const check=(name,ok,info)=>{checks.push({name,ok:!!ok,info});console.log(`${ok?'PASS':'FAIL'} ${name}`)};
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
 const ctx=await browser.newContext({httpCredentials:process.env.RADAR_BROWSER_AUTH_FILE?JSON.parse(fs.readFileSync(process.env.RADAR_BROWSER_AUTH_FILE,'utf8')):undefined,viewport:{width:1440,height:1000}}),p=await ctx.newPage();p.on('pageerror',e=>errors.push(e.message));
 const api=async route=>{const r=await ctx.request.get(base+'/api/'+route);if(!r.ok())throw Error(route+': '+r.status());return r.json()};
 const ready=async()=>{await p.waitForFunction(()=>document.querySelector('#view')?.children.length&&!document.querySelector('#view .sk'));};
 const go=async route=>{await p.goto(base+route,{waitUntil:'domcontentloaded'});await ready()};
 try{
  const cc=await api('videos?tab=all&period=0&license=creativeCommon&limit=24');check('Positive CC data exists',cc.items.length>0,{total:cc.total});if(!cc.items.length)throw Error('Positive CC data required for acceptance');
  check('CC results have fresh official evidence',cc.items.every(v=>v.license==='creativeCommon'&&v.license_source==='youtube-api'&&Date.now()/1000-v.license_checked_at<=30*86400));
  const standard=await api('videos?tab=all&period=0&license=youtube&limit=24');check('Standard filter',standard.items.length>0&&standard.items.every(v=>v.license==='youtube'));
  const unknown=await api('videos?tab=all&period=0&license=unknown&limit=24');check('Unknown filter not mislabeled',unknown.items.length>0&&unknown.items.every(v=>v.license===null));
  await go('/all?period=0&license=creativeCommon');await p.waitForSelector('#grid .license-badge');
  check('CC badge on every displayed card',await p.locator('#grid .card').count()===await p.locator('#grid .license-badge').count());
  check('CC filter selection and explanation',await p.inputValue('#f-license')==='creativeCommon'&&(await p.locator('#result-line').innerText()).includes('미확인 영상은 제외'));
  await p.evaluate(id=>openDetail(id),cc.items[0].id);await p.waitForSelector('.video-license');check('Detail attribution and conditions',await p.locator('.video-license').innerText().then(x=>x.includes('CC BY')&&x.includes('저작자·원본 출처')));await p.keyboard.press('Escape');
  await p.click('[data-save-search]');await p.fill('#saved-search-name','CC 조건 " & <');await p.click('#saved-search-form button[type=submit]');
  const saved=await p.evaluate(()=>JSON.parse(localStorage.getItem('radar.searches'))[0]);check('License saved with exact zero period',new URL(saved.url,base).searchParams.get('license')==='creativeCommon'&&new URL(saved.url,base).searchParams.get('period')==='0');
  await go('/explore');await p.reload({waitUntil:'domcontentloaded'});await ready();await p.click('.explore-item h3 a');await ready();check('Saved license reopens',await p.inputValue('#f-license')==='creativeCommon');
  await p.goBack({waitUntil:'domcontentloaded'});await ready();check('Back to saved search',!!(await p.locator('#explore-form').count()));
  await go('/all?period=0&license=creativeCommon');await p.selectOption('#f-license','youtube');await p.waitForFunction(()=>document.querySelector('#f-license')?.value==='youtube'&&!document.querySelector('#view .sk'));check('Change filter removes CC badges',await p.locator('#grid .card').count()>0&&await p.locator('#grid .license-badge').count()===0);
  await p.locator('[data-clear=license]').click();await ready();check('License chip clears URL',!new URL(p.url()).searchParams.has('license'));
  // UI-only expiration guard; no catalog mutation.
  check('Expired or untrusted metadata never displays badge',await p.evaluate(()=>!licenseBadge({license:'creativeCommon',license_source:'youtube-api',license_checked_at:1})&&!licenseBadge({license:'creativeCommon',license_checked_at:Date.now()/1000})));
  for(const width of [1440,1024,390,320])for(const theme of ['light','dark']){
   await p.setViewportSize({width,height:1000});await go('/all?period=0&license=creativeCommon');await p.waitForSelector('#grid .license-badge');if(await p.getAttribute('html','data-theme')!==theme)await p.click('#theme-toggle');
   check(`Portrait and no overflow ${width} ${theme}`,await p.locator('#grid .thumb').first().evaluate(e=>{const r=e.getBoundingClientRect();return Math.abs(r.width/r.height-9/16)<.01&&document.documentElement.scrollWidth<=innerWidth}));
   if(!await p.locator('#f-license').isVisible())await p.click('[data-ftoggle]');
   if(await p.locator('#f-license').isVisible())check(`License touch target ${width} ${theme}`,await p.locator('#f-license').evaluate(e=>e.getBoundingClientRect().height>=44));
   if(width===1440||width===390)await p.screenshot({path:out+`/licenses-${width}-${theme}.png`});
  }
  await p.evaluate(()=>document.fonts.ready);const cdp=await ctx.newCDPSession(p);await cdp.send('DOM.enable');await cdp.send('CSS.enable');const root=await cdp.send('DOM.getDocument'),node=await cdp.send('DOM.querySelector',{nodeId:root.root.nodeId,selector:'#page-title'}),fonts=await cdp.send('CSS.getPlatformFontsForNode',{nodeId:node.nodeId});check('Real Korean font',fonts.fonts.some(x=>/Pretendard/.test(x.familyName)&&x.isCustomFont&&x.glyphCount>0));
  check('No JavaScript errors',!errors.length,errors);
 }catch(e){check('Acceptance completed',false,e.stack)}finally{fs.writeFileSync(out+'/results.json',JSON.stringify({base,checks,errors},null,2));await browser.close();process.exitCode=checks.some(x=>!x.ok)?1:0;}
})();
