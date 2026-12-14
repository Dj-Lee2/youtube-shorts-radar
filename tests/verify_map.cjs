// Actual private-origin graph UI acceptance, plus explicitly mocked failure/race states.
const fs=require('fs');
const {chromium}=require(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const base=(process.argv[2]||'http://127.0.0.1:8794').replace(/\/$/,''),out=process.argv[3]||'/tmp/radar-map';fs.mkdirSync(out,{recursive:true});
const checks=[],errors=[];const check=(name,ok,info)=>{checks.push({name,ok:!!ok,info});console.log(`${ok?'PASS':'FAIL'} ${name}`)};
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH,args:['--no-sandbox']});
 const ctx=await browser.newContext({httpCredentials:process.env.RADAR_BROWSER_AUTH_FILE?JSON.parse(fs.readFileSync(process.env.RADAR_BROWSER_AUTH_FILE,'utf8')):undefined,viewport:{width:1440,height:1050}}),p=await ctx.newPage();p.on('pageerror',e=>errors.push(e.message));
 const api=async route=>{const r=await ctx.request.get(base+'/api/'+route);if(!r.ok())throw Error(route+': '+r.status());return r.json()};
 const go=async route=>{await p.goto(base+route,{waitUntil:'domcontentloaded'});await p.waitForFunction(()=>document.querySelector('#view')?.children.length&&!document.querySelector('#view .sk,.material-loading'));};
 try{
  const graph=await api('material-map');check('Real map has bounded nodes and edges',graph.nodes.length>0&&graph.nodes.length<=36&&graph.edges.length<=70,{nodes:graph.nodes.length,edges:graph.edges.length,cohort:graph.current_videos});
  check('All edges have actual multi-channel support',graph.edges.every(e=>e.n>=2&&e.chs>=2));
  check('Prevalence shares and pp match cohort counts',graph.nodes.every(n=>Math.abs(n.share-n.n/graph.current_videos*100)<.0011&&(graph.previous_videos?Math.abs(n.delta_pp-(n.n/graph.current_videos-n.previous_n/graph.previous_videos)*100)<.0011:n.delta_pp===null)));
  const edge=graph.edges[0],seed=graph.nodes.find(n=>n.term===edge?.source)||graph.nodes[0];
  const query=term=>'kind=word&period=7&term='+encodeURIComponent(term)+'&at='+graph.now;
  const evidence=await api('material-evidence?'+query(seed.term));check('Node count matches exact evidence',evidence.total===seed.n,{node:seed.n,evidence:evidence.total});
  if(edge){const both=await api('material-evidence?'+query(edge.source)+'&other='+encodeURIComponent(edge.target));check('Edge count matches intersection evidence',both.total===edge.n);}
  await go('/map');await p.waitForSelector('.material-node');check('One map menu, original menus retained',await p.locator('[data-nav=map]').count()===1&&await p.locator('[data-nav=discover]').count()===1&&await p.locator('[data-nav=similar]').count()===1);
  await p.locator('.material-node').first().focus();await p.keyboard.press('Enter');await p.waitForSelector('.material-video-grid .card');check('Keyboard selection opens actual portrait cards',await p.locator('.material-video-grid .thumb').first().evaluate(e=>{const r=e.getBoundingClientRect();return Math.abs(r.width/r.height-9/16)<.01}));
  check('Selected term in shareable URL',new URL(p.url()).searchParams.has('term'));
  check('Selection restores accessible focus',await p.evaluate(()=>document.activeElement.id==='material-selection'));
  const selectedUrl=p.url();await p.locator('[data-save-search]').click();await p.fill('#saved-search-name','소재 지도 검증');await p.locator('#saved-search-form button[type=submit]').click();
  check('Map condition saved locally',await p.evaluate(()=>JSON.parse(localStorage.getItem('radar.searches')).some(x=>x.name==='소재 지도 검증'&&x.url.startsWith('/map'))));
  await go('/explore');await p.getByRole('link',{name:'소재 지도 검증',exact:true}).click();await p.waitForSelector('.material-video-grid .card');check('Saved map reopens exact selected condition',p.url()===selectedUrl);
  await p.locator('[data-map-focus]').click();await p.waitForSelector('.material-video-grid .card');check('Neighborhood expansion encoded in URL',new URL(p.url()).searchParams.has('focus'));
  await p.goBack();await p.waitForSelector('.material-video-grid .card');check('Browser back restores prior map',p.url()===selectedUrl);
  if(edge){await go('/map?term='+encodeURIComponent(edge.source)+'&other='+encodeURIComponent(edge.target));await p.waitForSelector('.material-video-grid .card');check('Connection has evidence UI',(await p.locator('.material-evidence-head').innerText()).includes('공동 등장 근거'));}
  await p.locator('.material-video-grid .card').first().click();await p.waitForSelector('#detail[aria-hidden=false]');check('Existing video detail opens from map',true);await p.keyboard.press('Escape');check('Escape closes detail',await p.getAttribute('#detail','aria-hidden')==='true');
  for(const width of [1440,1024,390,320])for(const theme of ['light','dark']){
   await p.setViewportSize({width,height:1050});await go('/map');await p.waitForSelector('.material-node');if(await p.getAttribute('html','data-theme')!==theme)await p.click('#theme-toggle');await p.waitForTimeout(300);
   check(`No overflow ${width} ${theme}`,await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   check(`Map controls touch size ${width} ${theme}`,await p.locator('.material-zoom button,.material-rank,[data-save-search]').evaluateAll(es=>es.every(e=>{const r=e.getBoundingClientRect();return r.width>=44&&r.height>=44})));
   check(`Visible nodes within graph ${width} ${theme}`,await p.locator('.material-node').evaluateAll(es=>es.every(e=>{const r=e.getBoundingClientRect(),p=e.closest('svg').getBoundingClientRect();return r.left>=p.left-1&&r.right<=p.right+1&&r.top>=p.top-1&&r.bottom<=p.bottom+1})));
   if(width===1440||width===390)await p.screenshot({path:out+`/map-${width}-${theme}.png`,fullPage:true});
  }
  await p.setViewportSize({width:390,height:1000});await go('/map');await p.waitForSelector('.material-node');await p.locator('#menu-btn').click();check('Mobile map nav visible',await p.locator('[data-nav=map]').isVisible());await p.keyboard.press('Escape');check('Mobile menu Escape closes',!(await p.locator('#app').getAttribute('class')).includes('nav-open'));
  await p.locator('[data-map-zoom="1"]').click();check('Zoom expands scrollable graph',await p.locator('#material-canvas').evaluate(e=>e.scrollWidth>e.clientWidth));await p.locator('[data-map-zoom="0"]').click();check('Fit restores canvas width',await p.locator('#material-canvas').evaluate(e=>e.scrollWidth<=e.clientWidth+1));
  await p.locator('.material-node').first().focus();await p.keyboard.press('Space');await p.waitForSelector('.material-video-grid .card');check('Mobile node Space opens evidence',true);
  await p.screenshot({path:out+'/selected-mobile.png',fullPage:true});
  await p.locator('[data-map-clear]').click();await p.waitForSelector('.material-node');await p.waitForTimeout(250);check('Clear selection restores node focus',await p.evaluate(()=>document.activeElement.classList.contains('material-node')));
  await go('/map?kind=tag');await p.waitForSelector('.material-node');check('Hashtag map has visible hash labels',(await p.locator('.material-name').first().textContent()).startsWith('#'));
  await go('/map?period=1');check('24h filter handles actual data or empty state',!(await p.locator('#view').innerText()).includes('불러오지 못'));
  const cdp=await ctx.newCDPSession(p);await cdp.send('DOM.enable');await cdp.send('CSS.enable');const doc=await cdp.send('DOM.getDocument');const node=await cdp.send('DOM.querySelector',{nodeId:doc.root.nodeId,selector:'#page-title'});const fonts=await cdp.send('CSS.getPlatformFontsForNode',{nodeId:node.nodeId});check('Korean title uses bundled Pretendard glyphs',fonts.fonts.some(f=>f.familyName.includes('Pretendard')&&f.glyphCount>0),fonts.fonts);
  // Explicitly mocked empty/error/late response states; never mutate live data.
  await p.route('**/api/material-map?*',r=>r.fulfill({json:{...graph,nodes:[],edges:[]}}));await go('/map?topic=empty');check('Mock empty state offers reset',await p.locator('[data-map-reset]').count()===1);await p.unroute('**/api/material-map?*');
  await p.route('**/api/material-map?*',r=>r.fulfill({status:503,json:{error:'test unavailable'}}));await go('/map?topic=error');check('Mock failure displays retry',/다시|재시도/.test(await p.locator('#view').innerText()));await p.unroute('**/api/material-map?*');
  await p.route('**/api/material-map?*',async r=>{await new Promise(resolve=>setTimeout(resolve,500));try{await r.fulfill({json:graph})}catch{}});
  await p.goto(base+'/map?topic=race');await p.locator('#menu-btn').click();await p.locator('[data-nav=hot]').click();await p.waitForTimeout(800);check('Late map response cannot overwrite another route',new URL(p.url()).pathname==='/hot'&&await p.locator('.material-workbench').count()===0);await p.unroute('**/api/material-map?*');
  check('No JavaScript errors',!errors.length,errors);
 }catch(e){check('Acceptance completed',false,e.stack)}finally{fs.writeFileSync(out+'/results.json',JSON.stringify({base,checks,errors},null,2));await browser.close();process.exitCode=checks.some(x=>!x.ok)?1:0;}
})();
