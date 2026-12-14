// Live private-mode acceptance; isolated browser state, no production note writes.
const fs=require('fs');
const {chromium}=require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const base=(process.argv[2]||'http://127.0.0.1:8794').replace(/\/$/,''),out=process.argv[3]||'/tmp/radar-private';fs.mkdirSync(out,{recursive:true});
const checks=[],errors=[];const check=(name,ok,info)=>{checks.push({name,ok:!!ok,info});console.log(`${ok?'PASS':'FAIL'} ${name}`)};
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
 const ctx=await browser.newContext({httpCredentials:process.env.RADAR_BROWSER_AUTH_FILE?JSON.parse(fs.readFileSync(process.env.RADAR_BROWSER_AUTH_FILE,'utf8')):undefined,viewport:{width:1440,height:1000}}),p=await ctx.newPage();p.on('pageerror',e=>errors.push(e.message));
 const api=async route=>{const r=await ctx.request.get(base+'/api/'+route);if(!r.ok())throw Error(route+': '+r.status());return r.json()};
 const go=async route=>{await p.goto(base+route,{waitUntil:'domcontentloaded'});await p.waitForFunction(()=>document.querySelector('#view')?.children.length&&!document.querySelector('#view .sk'));};
 try{
  check('Private mode active',(await api('policy')).mode==='private');
  const meta=await api('meta');check('Original large catalog and transcripts restored',meta.videos>1000&&meta.n_extra>0,{videos:meta.videos,transcripts:meta.n_extra});
  const videos=await api('videos?tab=all&period=0&sort=rel&limit=24');check('Own performance scores present',videos.items.some(v=>v.rel>0));
  const scripts=await api('scripts?period=0');const seed=scripts.items.find(v=>v.tx?.length>20);check('Real transcript text present',!!seed);
  if(!seed)throw Error('No transcript source');
  const detail=await api('video/'+seed.id);check('Detail transcript matches catalog',detail.extra?.transcript===seed.tx);
  const similar=await api('similar?seed='+seed.id);check('Similarity endpoint available',Array.isArray(similar.items)&&!similar.disabled);
  await go('/all?period=0&sort=rel');await p.waitForSelector('#grid .card');
  check('Prior app loaded, not policy UI',await p.locator('script[src^="/app.js"]').count()===1&&await p.locator('script[src^="/policy-app.js"]').count()===0);
  const ratio=await p.locator('#grid .thumb').first().evaluate(e=>{const r=e.getBoundingClientRect();return r.width/r.height});check('Shorts card is portrait 9:16',Math.abs(ratio-9/16)<.01,ratio);
  const cards=await p.locator('#grid').innerText();check('Verbose timestamps removed from cards',!cards.includes('정보 확인')&&!/게시 \d{4}\. \d/.test(cards));
  await go('/scripts?period=0');await p.waitForSelector('.scripts');check('Transcript page displays real text',(await p.locator('#view').innerText()).includes(seed.tx.split('\n')[0]));
  await go('/all?period=0');await p.evaluate(id=>openDetail(id),seed.id);await p.waitForSelector('.transcript');check('Transcript visible in detail',await p.locator('.transcript').innerText()===seed.tx);
  await p.locator('#detail [data-save]').click();await p.waitForSelector('#save-box input[name=note]');
  const note='메모 보존 확인 '.repeat(60);await p.fill('#save-box input[name=note]',note);await p.locator('#save-box input[name=note]').press('Enter');
  check('Long existing-length notes are not truncated',await p.evaluate(id=>JSON.parse(localStorage.getItem('radar.saved')).find(x=>x.id===id).note,seed.id)===note.trim());
  await p.keyboard.press('Escape');await go('/saved');check('Local note survives navigation',(await p.locator('#view').innerText()).includes(note.trim()));
  // Browser-test only API mock validates the two independent authorization channels.
  let noteHeaders;await p.route('**/api/saved',async r=>{noteHeaders=r.request().headers();await r.fulfill({json:{items:[],n:0,max:2000}})});
  await p.evaluate(async()=>{setToken('test-only-not-a-live-token');await savedApi('GET');setToken('')});
  check('Notes header does not replace site Basic auth',noteHeaders['x-radar-notes-token']==='test-only-not-a-live-token'&&!(noteHeaders.authorization||'').startsWith('Bearer '));await p.unroute('**/api/saved');
  for(const width of [1440,1024,390,320])for(const theme of ['light','dark']){
   await p.setViewportSize({width,height:1000});await go('/all?period=0&sort=rel');await p.waitForSelector('#grid .card');if(await p.getAttribute('html','data-theme')!==theme)await p.click('#theme-toggle');
   check(`Portrait layout ${width} ${theme}`,await p.locator('#grid .thumb').first().evaluate(e=>{const r=e.getBoundingClientRect();return r.height>r.width&&document.documentElement.scrollWidth<=innerWidth}));
   if(width===1440||width===390)await p.screenshot({path:out+`/catalog-${width}-${theme}.png`});
  }
  check('No JavaScript errors',!errors.length,errors);
 }catch(e){check('Acceptance completed',false,e.stack)}finally{fs.writeFileSync(out+'/results.json',JSON.stringify({base,checks,errors},null,2));await browser.close();process.exitCode=checks.some(x=>!x.ok)?1:0;}
})();
