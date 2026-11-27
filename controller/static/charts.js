/* Gráficos SVG leves, sem dependências.
 * Regras: cor segue a entidade (ordem fixa), marcas finas, grade recessiva,
 * um eixo Y só, tooltip em hover, legenda quando há >= 2 séries. */
(function () {
  const NS = 'http://www.w3.org/2000/svg';
  // Paleta categórica validada (modo escuro), em ordem fixa
  const SERIES = ['#3987e5', '#d95926', '#199e70', '#c98500', '#d55181', '#0ca30c', '#9085e9', '#e66767'];

  const tip = document.createElement('div');
  tip.className = 'viz-tip';
  document.body.appendChild(tip);
  function showTip(html, ev) {
    tip.innerHTML = html;
    tip.style.display = 'block';
    const r = tip.getBoundingClientRect();
    let x = ev.clientX + 14, y = ev.clientY + 14;
    if (x + r.width > innerWidth - 8) x = ev.clientX - r.width - 14;
    if (y + r.height > innerHeight - 8) y = ev.clientY - r.height - 14;
    tip.style.left = x + 'px'; tip.style.top = y + 'px';
  }
  const hideTip = () => { tip.style.display = 'none'; };

  function el(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fmtS = v => v == null ? '–' : (v < 10 ? v.toFixed(2) : v.toFixed(1)).replace('.', ',') + ' s';

  function niceMax(v) {
    if (!(v > 0)) return 1;
    const p = Math.pow(10, Math.floor(Math.log10(v)));
    for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p;
    return 10 * p;
  }
  function timeFmt(span) {
    if (span <= 3600 * 1000) return d => d.toLocaleTimeString('pt-BR', {hour: '2-digit', minute: '2-digit', second: '2-digit'});
    if (span <= 86400 * 1000 * 1.5) return d => d.toLocaleTimeString('pt-BR', {hour: '2-digit', minute: '2-digit'});
    return d => d.toLocaleDateString('pt-BR', {day: '2-digit', month: '2-digit'}) + ' ' +
                d.toLocaleTimeString('pt-BR', {hour: '2-digit', minute: '2-digit'});
  }

  function frame(host, h) {
    host.innerHTML = '';
    const w = Math.max(host.clientWidth, 280);
    const svg = el('svg', {width: w, height: h, viewBox: `0 0 ${w} ${h}`, class: 'viz', role: 'img'}, host);
    return {svg, w, h};
  }
  function empty(host, msg) {
    host.innerHTML = `<div class="viz-empty">${esc(msg)}</div>`;
  }
  function legend(host, items) {
    if (items.length < 2) return;
    const lg = document.createElement('div');
    lg.className = 'viz-legend';
    lg.innerHTML = items.map(i => `<span><i style="background:${i.color}"></i>${esc(i.name)}</span>`).join('');
    host.appendChild(lg);
  }

  /* Linha + pontos ao longo do tempo. series: [{name,color,points:[[ms,value,meta]]}] */
  function timeSeries(host, series, opt = {}) {
    const pts = series.flatMap(s => s.points);
    if (!pts.length) return empty(host, opt.empty || 'Sem dados no período');
    const {svg, w, h} = frame(host, opt.height || 240);
    const m = {l: 46, r: 14, t: 12, b: 26};
    let x0 = Math.min(...pts.map(p => p[0])), x1 = Math.max(...pts.map(p => p[0]));
    const pad = Math.max((x1 - x0) * 0.05, 15000); x0 -= pad; x1 += pad;
    const yMax = niceMax(Math.max(...pts.map(p => p[1])) * 1.1);
    const X = t => m.l + (t - x0) / (x1 - x0) * (w - m.l - m.r);
    const Y = v => h - m.b - v / yMax * (h - m.t - m.b);
    const g = el('g', {}, svg);
    for (let i = 0; i <= 4; i++) {
      const v = yMax * i / 4, y = Y(v);
      el('line', {x1: m.l, x2: w - m.r, y1: y, y2: y, class: i ? 'grid' : 'axis'}, g);
      el('text', {x: m.l - 8, y: y + 3.5, class: 'tick', 'text-anchor': 'end'}, g).textContent = fmtS(v).replace(',00', '');
    }
    const tf = timeFmt(x1 - x0), nT = Math.max(2, Math.min(6, Math.floor((w - m.l) / 110)));
    for (let i = 0; i <= nT; i++) {
      const t = x0 + (x1 - x0) * i / nT;
      el('text', {x: X(t), y: h - 7, class: 'tick', 'text-anchor': i === 0 ? 'start' : i === nT ? 'end' : 'middle'}, g)
        .textContent = tf(new Date(t));
    }
    const all = [];
    series.forEach(s => {
      if (!s.points.length) return;
      const d = s.points.map((p, i) => `${i ? 'L' : 'M'}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join('');
      el('path', {d, class: 'line', stroke: s.color}, svg);
      s.points.forEach(p => {
        el('circle', {cx: X(p[0]), cy: Y(p[1]), r: 4, fill: s.color, class: 'dotm'}, svg);
        all.push({x: X(p[0]), y: Y(p[1]), p, s});
      });
    });
    // camada de hover: crosshair + ponto mais próximo
    const cross = el('line', {y1: m.t, y2: h - m.b, class: 'cross', visibility: 'hidden'}, svg);
    const ring = el('circle', {r: 6.5, class: 'ring', visibility: 'hidden'}, svg);
    const hit = el('rect', {x: m.l, y: m.t, width: w - m.l - m.r, height: h - m.t - m.b, fill: 'transparent'}, svg);
    hit.addEventListener('mousemove', ev => {
      const r = svg.getBoundingClientRect(), mx = ev.clientX - r.left, my = ev.clientY - r.top;
      let best = null, bd = Infinity;
      for (const a of all) { const d = Math.hypot(a.x - mx, (a.y - my) * 0.6); if (d < bd) { bd = d; best = a; } }
      if (!best) return;
      cross.setAttribute('x1', best.x); cross.setAttribute('x2', best.x); cross.setAttribute('visibility', 'visible');
      ring.setAttribute('cx', best.x); ring.setAttribute('cy', best.y); ring.setAttribute('stroke', best.s.color);
      ring.setAttribute('visibility', 'visible');
      showTip(`<div class="tt-h"><i style="background:${best.s.color}"></i>${esc(best.s.name)}</div>
        <div class="tt-r"><span>Recuperação</span><b>${fmtS(best.p[1])}</b></div>
        <div class="tt-r"><span>Falha em</span><b>${new Date(best.p[0]).toLocaleString('pt-BR')}</b></div>
        ${best.p[2] ? `<div class="tt-r"><span>Origem</span><b>${esc(best.p[2])}</b></div>` : ''}`, ev);
    });
    hit.addEventListener('mouseleave', () => { cross.setAttribute('visibility', 'hidden'); ring.setAttribute('visibility', 'hidden'); hideTip(); });
    legend(host, series.filter(s => s.points.length));
  }

  /* Barras horizontais. items: [{label,value,color,detail}] */
  function hbars(host, items, opt = {}) {
    const data = items.filter(i => i.value != null);
    if (!data.length) return empty(host, opt.empty || 'Sem dados no período');
    const row = 30, {svg, w, h} = frame(host, data.length * row + 26);
    const labW = Math.min(150, Math.max(...data.map(d => d.label.length)) * 7 + 12);
    const m = {l: labW, r: 64, t: 6, b: 20};
    const max = opt.max ?? niceMax(Math.max(...data.map(d => d.value)) * 1.05);
    const X = v => m.l + v / max * (w - m.l - m.r);
    for (let i = 0; i <= 4; i++) {
      const v = max * i / 4;
      el('line', {x1: X(v), x2: X(v), y1: m.t, y2: h - m.b, class: i ? 'grid' : 'axis'}, svg);
      el('text', {x: X(v), y: h - 5, class: 'tick', 'text-anchor': i === 0 ? 'start' : 'middle'}, svg).textContent = opt.tick ? opt.tick(v) : v;
    }
    data.forEach((d, i) => {
      const y = m.t + i * row + 6, bh = 14, bw = Math.max(X(d.value) - m.l, 2);
      el('text', {x: m.l - 10, y: y + bh / 2 + 4, class: 'lab', 'text-anchor': 'end'}, svg).textContent = d.label;
      // barra com ponta arredondada (4px) e base reta ancorada no eixo
      const r = Math.min(4, bw / 2);
      el('path', {d: `M${m.l},${y}h${bw - r}a${r},${r} 0 0 1 ${r},${r}v${bh - 2 * r}a${r},${r} 0 0 1 -${r},${r}h-${bw - r}z`,
                  fill: d.color, class: 'bar'}, svg);
      el('text', {x: m.l + bw + 6, y: y + bh / 2 + 4, class: 'val'}, svg).textContent = opt.fmt ? opt.fmt(d.value) : d.value;
      const hit = el('rect', {x: 0, y: y - 6, width: w, height: row, fill: 'transparent'}, svg);
      hit.addEventListener('mousemove', ev => showTip(`<div class="tt-h"><i style="background:${d.color}"></i>${esc(d.label)}</div>${d.detail || ''}`, ev));
      hit.addEventListener('mouseleave', hideTip);
    });
  }

  /* Colunas por intervalo de tempo (uma série). buckets: [{t0,t1,count}] */
  function columns(host, buckets, opt = {}) {
    if (!buckets.some(b => b.count)) return empty(host, opt.empty || 'Nenhuma falha injetada no período');
    const {svg, w, h} = frame(host, opt.height || 200);
    const m = {l: 34, r: 10, t: 10, b: 26};
    const max = niceMax(Math.max(...buckets.map(b => b.count)));
    const bw = (w - m.l - m.r) / buckets.length, Y = v => h - m.b - v / max * (h - m.t - m.b);
    for (let i = 0; i <= 4; i++) {
      const v = max * i / 4;
      if (v % 1 && max < 4) continue;
      el('line', {x1: m.l, x2: w - m.r, y1: Y(v), y2: Y(v), class: i ? 'grid' : 'axis'}, svg);
      el('text', {x: m.l - 8, y: Y(v) + 3.5, class: 'tick', 'text-anchor': 'end'}, svg).textContent = Math.round(v * 10) / 10;
    }
    const tf = timeFmt(buckets.at(-1).t1 - buckets[0].t0), step = Math.ceil(buckets.length / 6);
    buckets.forEach((b, i) => {
      const x = m.l + i * bw, gap = Math.min(2, bw * .15), cw = Math.max(bw - gap * 2, 1), y = Y(b.count), hh = h - m.b - y;
      if (b.count) {
        const r = Math.min(4, cw / 2, hh);
        el('path', {d: `M${x + gap},${h - m.b}v-${hh - r}a${r},${r} 0 0 1 ${r},-${r}h${cw - 2 * r}a${r},${r} 0 0 1 ${r},${r}v${hh - r}z`,
                    fill: opt.color || SERIES[0], class: 'bar'}, svg);
      }
      if (i % step === 0) el('text', {x: x + bw / 2, y: h - 7, class: 'tick', 'text-anchor': 'middle'}, svg).textContent = tf(new Date(b.t0));
      const hit = el('rect', {x, y: m.t, width: bw, height: h - m.t - m.b, fill: 'transparent'}, svg);
      hit.addEventListener('mousemove', ev => showTip(`<div class="tt-h">${new Date(b.t0).toLocaleString('pt-BR')} – ${new Date(b.t1).toLocaleTimeString('pt-BR')}</div>
        <div class="tt-r"><span>Falhas injetadas</span><b>${b.count}</b></div>
        ${b.ok != null ? `<div class="tt-r"><span>Recuperadas</span><b>${b.ok}</b></div>` : ''}`, ev));
      hit.addEventListener('mouseleave', hideTip);
    });
  }

  window.Viz = {SERIES, timeSeries, hbars, columns, fmtS};
})();
