'use strict';
/* 소재 지도: 공동 등장만 연결한다. 계산은 서버, 배치는 브라우저의 정적 좌표. */
const MATERIAL_CACHE = new Map();
let materialObserver;
let materialFocusMap = false;
function materialUrl(extra = {}) { return buildUrl('map', { ...S.f, ...extra }); }
function materialMove(extra) { go('map', { ...S.f, ...extra }, { keepFocus: true, keepScroll: true }); }
function materialTrend(n) {
  if (n.trend === 'new') return '새로 관측';
  if (n.delta_pp == null) return '비교 자료 없음';
  const d = Number(n.delta_pp);
  return `${d > 0 ? '+' : ''}${d.toFixed(2)}%p`;
}
function materialLabel(term, kind) { return (kind === 'tag' ? '#' : '') + term; }
function materialLayout(nodes, edges, width, height) {
  // Deterministic, settled layout: no continuous motion or layout library.
  const max = Math.max(1, ...nodes.map(n => n.n));
  const groups = [...new Set(nodes.map(n => n.group))];
  const pts = nodes.map((n, i) => {
    const gi = groups.indexOf(n.group), a = gi * 2.39996, central = nodes.filter(x=>x.group===n.group).length > nodes.length/2, spread = central ? 0 : 1;
    return { ...n, r: 22 + 12 * Math.sqrt(n.n / max), x: width / 2 + Math.cos(a) * width * .23 * spread + Math.cos(i * 2.4) * 60,
      y: height / 2 + Math.sin(a) * height * .22 * spread + Math.sin(i * 2.4) * 70, gx: width / 2 + Math.cos(a) * width * .23 * spread, gy: height / 2 + Math.sin(a) * height * .22 * spread };
  });
  const lookup = new Map(pts.map(n => [n.term, n]));
  const degree = new Map(nodes.map(n=>[n.term, edges.filter(e=>e.source===n.term||e.target===n.term).length || 1]));
  for (let step = 0; step < 260; step++) {
    for (let i = 0; i < pts.length; i++) for (let k = i + 1; k < pts.length; k++) {
      const a = pts[i], b = pts[k], dx = b.x - a.x || .01, dy = b.y - a.y || .01, d = Math.hypot(dx, dy);
      const gap = a.r + b.r + 35, push = Math.min(4, 110 / (d * d) + Math.max(0, gap - d) * .12);
      a.x -= dx / d * push; a.y -= dy / d * push; b.x += dx / d * push; b.y += dy / d * push;
    }
    for (const e of edges) {
      const a = lookup.get(e.source), b = lookup.get(e.target); if (!a || !b) continue;
      const dx = b.x-a.x, dy = b.y-a.y, d = Math.hypot(dx,dy) || 1, force = (d - (a.r+b.r+65)) * .003 / Math.sqrt(Math.max(degree.get(a.term),degree.get(b.term)));
      a.x += dx/d*force; a.y += dy/d*force; b.x -= dx/d*force; b.y -= dy/d*force;
    }
    for (const p of pts) { p.x += (p.gx-p.x)*.004; p.y += (p.gy-p.y)*.004; p.x = Math.max(60,Math.min(width-60,p.x)); p.y = Math.max(48,Math.min(height-65,p.y)); }
  }
  // Dense real graphs need a final collision-only pass; hub degree must not
  // pull labels back over each other once the spring layout has settled.
  for (let step=0;step<180;step++) {
    for (let i=0;i<pts.length;i++) for (let k=i+1;k<pts.length;k++) {
      const a=pts[i],b=pts[k],dx=b.x-a.x||.01,dy=b.y-a.y||.01,d=Math.hypot(dx,dy),gap=a.r+b.r+34;
      if(d<gap){const push=(gap-d)*.51;a.x-=dx/d*push;a.y-=dy/d*push;b.x+=dx/d*push;b.y+=dy/d*push;}
    }
    for(const p of pts){p.x=Math.max(60,Math.min(width-60,p.x));p.y=Math.max(48,Math.min(height-65,p.y));}
  }
  return pts;
}
function paintMaterialGraph(j, zoom = 1) {
  const host = $('#material-canvas'); if (!host || S.view !== 'map') return;
  const focusedTerm = host.contains(document.activeElement) ? document.activeElement.dataset.mapTerm : null;
  const mobile = host.clientWidth < 540, count = mobile ? 12 : 36;
  const selected = S.f.term || '', other = S.f.other || '';
  let nodes = j.nodes.slice(0,count);
  // Keep a selected node and its neighborhood visible on a small screen.
  if (selected && j.nodes.some(n=>n.term===selected)) {
    const neighbors = new Set(j.edges.filter(e=>e.source===selected||e.target===selected).flatMap(e=>[e.source,e.target]));
    nodes = [...j.nodes].sort((a,b)=>(b.term===selected?3:b.term===other?2:neighbors.has(b.term)?1:0)-(a.term===selected?3:a.term===other?2:neighbors.has(a.term)?1:0)).slice(0,count);
  }
  const ids = new Set(nodes.map(n=>n.term)), edges = j.edges.filter(e=>ids.has(e.source)&&ids.has(e.target));
  const w = Math.max(250,host.clientWidth) * zoom, h = (mobile ? 570 : 620) * zoom;
  const points = materialLayout(nodes,edges,w,h), lookup = new Map(points.map(n=>[n.term,n]));
  const groupLabel = id => j.groups?.find(g=>String(g.id)===String(id))?.label || '';
  host.innerHTML = `<svg class="material-svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" role="group" aria-label="소재 연결 지도. 키워드를 선택하면 관련 영상이 아래에 열립니다.">
    <g class="material-edges">${edges.map(e=>{
      const a=lookup.get(e.source),b=lookup.get(e.target),on=selected&&[e.source,e.target].includes(selected);
      return `<g class="material-edge${on?' on':''}" data-map-edge="${esc(e.source)}" data-map-other="${esc(e.target)}"><title>${esc(e.source)} · ${esc(e.target)}: 함께 등장한 영상 ${e.n}개</title><line x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}" stroke-width="${0.7+Math.min(1.6,Math.log2(e.n+1)/5)}"/><line class="material-edge-hit" x1="${a.x}" y1="${a.y}" x2="${b.x}" y2="${b.y}"/></g>`;
    }).join('')}</g>
    ${points.map(n=>`<g class="material-node ${esc(n.trend)}${selected===n.term?' selected':''}" role="button" tabindex="0" aria-pressed="${selected===n.term}" aria-label="${esc(materialLabel(n.term,j.kind))}, 영상 ${n.n}개, ${esc(materialTrend(n))}" data-map-term="${esc(n.term)}" transform="translate(${n.x},${n.y})"><title>${esc(n.term)} · ${esc(groupLabel(n.group))} · ${n.n}개 / ${n.chs}채널 · ${esc(materialTrend(n))}</title><circle r="${n.r}"/><text class="material-count" text-anchor="middle" dominant-baseline="central">${esc(fmt(n.n))}</text><text class="material-name" text-anchor="middle" y="${n.r+19}">${esc(materialLabel(n.term,j.kind).length>11?materialLabel(n.term,j.kind).slice(0,10)+'…':materialLabel(n.term,j.kind))}</text></g>`).join('')}</svg>`;
  if (focusedTerm) [...host.querySelectorAll('.material-node')].find(n=>n.dataset.mapTerm===focusedTerm)?.focus({preventScroll:true});
  $('#material-visible').textContent = `${nodes.length} / ${j.nodes.length}개 표시${mobile?' · 전체 소재는 아래 목록에서':''}`;
}
async function materialEvidence(j, key, ctrl) {
  const el = $('#material-evidence'), term = S.f.term, other = S.f.other || '';
  if (!term) { el.innerHTML = '<div class="material-prompt"><h2>궁금한 소재부터 골라보세요</h2><p>지도의 점이나 옆 목록을 누르면 실제 쇼츠와 연결된 소재를 확인할 수 있습니다.</p></div>'; return; }
  const node = j.nodes.find(n=>n.term===term), edges = j.edges.filter(e=>e.source===term||e.target===term).sort((a,b)=>b.n-a.n);
  el.innerHTML = `<div class="material-evidence-head"><div><p class="note">${other?'공동 등장 근거':'선택한 소재'}</p><h2 tabindex="-1" id="material-selection">${esc(materialLabel(term,j.kind))}${other?' + '+esc(materialLabel(other,j.kind)):''}</h2>${node&&!other?`<p>${fmtFull(node.n)}개 영상 · ${fmtFull(node.chs)}개 채널 <span class="material-delta ${esc(node.trend)}">${esc(materialTrend(node))}</span></p>`:''}</div><div class="explore-actions"><button class="btn" type="button" data-map-focus="${esc(term)}">이 소재 주변 펼치기</button><button class="btn" type="button" data-map-return>지도로 돌아가기</button><button class="btn" type="button" data-map-clear>선택 해제</button></div></div>
    ${edges.length?`<div class="material-neighbors" aria-label="연결된 소재">${edges.map(e=>{const t=e.source===term?e.target:e.source;return `<button type="button" class="btn${t===other?' primary':''}" data-map-edge="${esc(term)}" data-map-other="${esc(t)}">${esc(t)} <span>함께 ${fmtFull(e.n)}개</span></button>`}).join('')}</div>`:'<p class="note">표시한 소재 중 두 채널 이상에서 함께 등장한 연결은 없습니다.</p>'}
    <div id="material-videos" aria-live="polite"><p role="status">관련 쇼츠를 불러오는 중…</p></div>`;
  const qs = new URLSearchParams({kind:j.kind,period:String(j.period),topic:j.topic||'',term,other,at:String(j.now)});
  try {
    const result = await api(withHide('material-evidence?'+qs),ctrl.signal);
    if (!stillHere('map',key)||S.ctrl!==ctrl) return;
    if (j.revision && result.revision && j.revision !== result.revision) return 'revision-changed';
    S.items = result.items;
    $('#material-videos').innerHTML = `<p class="note">${other?'두 소재가 함께 등장한':'이 소재가 등장한'} ${fmtFull(result.total)}개 중 조회수순 ${result.items.length}개</p>` + (result.items.length?`<div class="grid material-video-grid">${result.items.map(v=>card(v,null)).join('')}</div>`:emptyBox('이 조건의 영상이 없습니다','기간이나 분야를 바꿨다면 다른 소재를 선택해 보세요.'));
  } catch(e) { if(e.name!=='AbortError'&&stillHere('map',key)&&S.ctrl===ctrl) $('#material-videos').innerHTML=errBox(e,'관련 쇼츠'); }
}
async function renderMaterialMap(retried = false) {
  materialObserver?.disconnect();
  const view=$('#view'),key=S.key,ctrl=new AbortController(); S.ctrl=ctrl; S.items=[];
  $('#result-line').innerHTML=filterToggle();
  view.innerHTML='<div class="material-loading" role="status">소재의 연결을 계산하고 있습니다…</div>';
  const params={kind:S.f.kind||'word',period:S.f.period||'7',topic:S.f.topic||'',focus:S.f.focus||''};
  if (retried) params.refresh = String(Date.now());
  const path=withHide('material-map?'+new URLSearchParams(params)), cacheKey=path+'|'+S.meta?.built_at;
  try {
    const cached=MATERIAL_CACHE.get(cacheKey),fresh=cached&&Date.now()-cached.at<60000,j=fresh?cached.data:await api(path,ctrl.signal);
    if (!stillHere('map',key)||S.ctrl!==ctrl) return;
    if (MATERIAL_CACHE.size>6) MATERIAL_CACHE.clear(); if (!fresh) MATERIAL_CACHE.set(cacheKey,{data:j,at:Date.now()});
    const range=j.period===1?'24시간':j.period===2?'48시간':'7일';
    const summary=`최근 ${range} ${fmtFull(j.current_videos)}개 · 직전 ${range} ${fmtFull(j.previous_videos)}개`;
    if (!j.nodes.length) { view.innerHTML=`<p class="note">${summary}</p>${emptyBox('이 조건에는 연결할 소재가 아직 적습니다','두 채널 이상에서 두 편 이상 등장한 소재를 모읍니다. 7일·전체 분야로 넓혀보세요.')}<button class="btn" type="button" data-map-reset>전체 소재로 돌아가기</button>`; return; }
    const rank=[...j.nodes].sort((a,b)=>(b.delta_pp||0)-(a.delta_pp||0)||b.n-a.n);
    view.innerHTML=`<div class="material-summary"><p>${summary}</p><div class="explore-actions">${S.f.focus?`<span>주변 탐색: <b>${esc(S.f.focus)}</b></span><button class="btn" type="button" data-map-reset>전체 지도</button>`:''}<button class="btn" type="button" data-save-search>이 지도 저장</button></div></div>
      <div class="material-workbench"><section class="material-panel" aria-label="소재 지도"><div class="material-graph-head"><div><h2>소재의 연결</h2><p id="material-visible"></p></div><div class="material-zoom" role="group" aria-label="지도 크기"><button type="button" data-map-zoom="-1" aria-label="지도 축소">−</button><button type="button" data-map-zoom="0" aria-label="지도 크기 초기화">맞춤</button><button type="button" data-map-zoom="1" aria-label="지도 확대">+</button></div></div><div id="material-canvas" class="material-canvas"></div><div class="material-legend"><span><i class="up"></i>비중 상승</span><span><i class="down"></i>하락</span><span><i class="new"></i>새로 관측</span><span><i class="stable"></i>유지·비교 없음</span></div><p class="material-hint">점 크기 = 영상 수 · 선 = 같은 영상에 함께 등장</p></section>
      <section class="material-ranking" aria-labelledby="material-rank-title"><h2 id="material-rank-title">소재별 비중 변화</h2><p class="note">현재 지도 안에서 · 직전 같은 기간 대비</p><div class="material-rank-list">${rank.map((n,i)=>`<button class="material-rank ${S.f.term===n.term?'selected':''}" type="button" data-map-term="${esc(n.term)}" aria-pressed="${S.f.term===n.term}"><span class="material-rank-no">${i+1}</span><span class="material-rank-name"><strong>${esc(materialLabel(n.term,j.kind))}</strong><small>${fmtFull(n.n)}개 · ${fmtFull(n.chs)}채널</small></span><span class="material-delta ${esc(n.trend)}">${esc(materialTrend(n))}</span></button>`).join('')}</div></section></div>
      <details class="material-method"><summary>지도 읽는 법과 집계 기준</summary><p>수집된 한국 쇼츠의 게시일로 비교합니다. 비중은 해당 소재 영상 수 ÷ 같은 기간의 전체 표본 수이며, 변화는 퍼센트포인트(%p)입니다. 조회수 성장률이나 유튜브 전체 유행 순위가 아닙니다.</p><p>제목 키워드 또는 해시태그가 같은 영상에 나온 경우에만 연결합니다. 최소 두 영상·두 채널의 연결을 표시하며, 서로 연결된 소재가 가까이 모이도록 배치합니다. 주요 소재 최대 36개와 연결 최대 70개를 선별합니다. ‘주변 펼치기’로 다른 연결을 탐색할 수 있습니다.</p><p>새로 관측은 직전 표본에 없었다는 뜻입니다. 수집 범위 변화에도 영향을 받으므로 새 유행으로 단정하지 않습니다. 대본·영상 장면은 이 지도 집계에 사용하지 않습니다.</p></details><section id="material-evidence" class="material-evidence" aria-label="관련 쇼츠"></section>`;
    let zoom=1,previousWidth=0;
    const draw=()=>paintMaterialGraph(j,zoom); draw(); previousWidth=Math.round($('#material-canvas').clientWidth);
    view.querySelectorAll('[data-map-zoom]').forEach(b=>b.onclick=()=>{zoom=b.dataset.mapZoom==='0'?1:Math.max(1,Math.min(2,zoom+Number(b.dataset.mapZoom)*.25));draw();});
    materialObserver=new ResizeObserver(entries=>{const width=Math.round(entries[0].contentRect.width);if(width!==previousWidth){previousWidth=width;draw();}});materialObserver.observe($('#material-canvas'));
    const evidenceStatus = await materialEvidence(j,key,ctrl);
    if (evidenceStatus === 'revision-changed') {
      MATERIAL_CACHE.clear();
      if (!retried) return renderMaterialMap(true);
      $('#material-videos').innerHTML = '<p role="status">새 자료가 발행 중입니다. 새로고침하면 지도와 영상을 다시 맞춥니다.</p>';
    }
    if (materialFocusMap && stillHere('map',key) && S.ctrl===ctrl) { materialFocusMap=false; $('.material-node')?.focus(); $('.material-node')?.scrollIntoView({block:'center'}); }
    if (S.f.term && stillHere('map',key) && S.ctrl===ctrl) $('#material-selection')?.focus();
  }catch(e){if(e.name!=='AbortError'&&stillHere('map',key)&&S.ctrl===ctrl)view.innerHTML=errBox(e,'소재 지도');}
}
document.addEventListener('click',e=>{
  const t=e.target.closest('[data-map-term],[data-map-edge],[data-map-focus],[data-map-clear],[data-map-reset],[data-map-return]');if(!t)return;
  if(t.hasAttribute('data-map-return')) { const node=$('.material-node.selected') || $('.material-node'); node?.focus(); node?.scrollIntoView({block:'center'}); return; }
  if(t.hasAttribute('data-map-term'))materialMove({term:t.dataset.mapTerm,other:''});
  else if(t.hasAttribute('data-map-edge'))materialMove({term:t.dataset.mapEdge,other:t.dataset.mapOther});
  else if(t.hasAttribute('data-map-focus'))materialMove({focus:t.dataset.mapFocus,term:t.dataset.mapFocus,other:''});
  else if(t.hasAttribute('data-map-clear')) { materialFocusMap=true; materialMove({term:'',other:''}); }
  else { materialFocusMap=true; go('map'); }
});
document.addEventListener('keydown',e=>{
  if((e.key==='Enter'||e.key===' ')&&e.target.matches('.material-node')){e.preventDefault();e.target.dispatchEvent(new MouseEvent('click',{bubbles:true}));}
});
