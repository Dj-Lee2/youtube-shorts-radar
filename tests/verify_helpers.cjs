// 화면 점검 공용 도우미(verify_site.cjs·verify_focus.cjs)
// 누르면 반응하는 칸(cursor:pointer)인데 링크·단추·입력칸 안에 있지 않은 것 = 키보드로 못 여는 칸
const unreach = pg => pg.evaluate(() => [...document.querySelectorAll('#app *')].filter(el => el.getClientRects().length
  && getComputedStyle(el).cursor === 'pointer' && !el.closest('a[href],button,input,select,textarea,summary,label,[tabindex]'))
  .map(el => el.tagName.toLowerCase() + '.' + [...el.classList].join('.')).filter((x, i, a) => a.indexOf(x) === i));
// 글자 대비 전수 검사: 보이는 글자마다 실제 글자색(opacity 포함)과 칠해진 조상 배경을 겹쳐 계산. 4.5:1(큰 글자 3:1) 미달 목록
// 썸네일 위 글자는 그림이 흰색인 가장 나쁜 경우 + .thumb::after 그늘(위 0~22% .38, 아래 62~100% .72)으로 잔다
const lowContrast = pg => pg.evaluate(() => {
  const parse = s => { let m = s.match(/rgba?\(([^)]+)\)/); if (m) { const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }; }
    m = s.match(/color\(srgb ([^)]+)\)/); if (m) { const p = m[1].split(/[ ,/]+/).filter(Boolean).map(Number); return { r: p[0] * 255, g: p[1] * 255, b: p[2] * 255, a: p.length > 3 ? p[3] : 1 }; } return { r: 0, g: 0, b: 0, a: 0 }; };
  const lin = c => { c /= 255; return c <= 0.03928 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
  const L = c => 0.2126 * lin(c.r) + 0.7152 * lin(c.g) + 0.0722 * lin(c.b);
  const blend = (fg, bg) => ({ r: fg.r * fg.a + bg.r * (1 - fg.a), g: fg.g * fg.a + bg.g * (1 - fg.a), b: fg.b * fg.a + bg.b * (1 - fg.a), a: 1 });
  const out = [], seen = new Set();
  for (const el of document.querySelectorAll('body *')) {
    if (!el.getClientRects().length || ![...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
    const cs = getComputedStyle(el), r = el.getBoundingClientRect();
    if (cs.visibility === 'hidden' || r.width <= 1 || r.height <= 1 || el.closest('[disabled],[inert],.skip-link')) continue;
    const layers = []; let thumb = null, op = 1;
    for (let e = el; e; e = e.parentElement) {
      const ecs = getComputedStyle(e);
      if (+ecs.opacity < 1) op *= +ecs.opacity;
      if (e.classList.contains('thumb')) { thumb = e; break; }
      const c = parse(ecs.backgroundColor); if (c.a > 0) { layers.push(c); if (c.a >= 1) break; }
    }
    const solid = layers.some(l => l.a >= 1);
    let acc = !thumb && !solid ? parse(getComputedStyle(document.body).backgroundColor) : { r: 255, g: 255, b: 255, a: 1 };
    if (thumb && !solid) {
      const tr = thumb.getBoundingClientRect(), f = (r.top + r.height / 2 - tr.top) / tr.height;
      acc = blend({ r: 0, g: 0, b: 0, a: f < .22 ? .38 * (1 - f / .22) : f > .62 ? .72 * ((f - .62) / .38) : 0 }, acc);
    }
    for (const c of layers.reverse()) acc = blend(c, acc);
    const fg0 = parse(cs.color); fg0.a *= op;
    const fg = blend(fg0, acc), ratio = (Math.max(L(fg), L(acc)) + 0.05) / (Math.min(L(fg), L(acc)) + 0.05);
    const px = parseFloat(cs.fontSize), need = px >= 24 || (px >= 18.66 && +cs.fontWeight >= 700) ? 3 : 4.5;
    const key = el.tagName.toLowerCase() + [...el.classList].map(c => '.' + c).join('') + '<' + (el.parentElement.className || el.parentElement.tagName.toLowerCase());
    if (ratio + 0.005 < need && !seen.has(key)) { seen.add(key); out.push(`${key} "${el.textContent.trim().slice(0, 10)}" ${ratio.toFixed(2)}`); }
  }
  return out;
});

module.exports = { unreach, lowContrast };
