/* The ledger: seven chokepoints and Brent on one clock (home page).
   Each row is a chokepoint against its own normal: missing tankers hang below the line, extra ones stand above it.
   Colours come from the design tokens. Reads transits_weekly.json, risk_premium.json and analysis.json. */
function ledger({ host, slider, output, legend, transits, premium, events, names, oil }) {
  const T = s => Date.parse(s + 'T00:00:00Z'), DAY = 864e5;
  const fmt = (x, d = 0) => Number(x).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  const signed = x => { const r = Math.round(x); return (r > 0 ? '+' : r < 0 ? '\u2212' : '') + Math.abs(r); };
  const day = s => new Date(T(s)).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
  const path = (pts, x, y) => pts.map((p, i) => (i ? 'L' : 'M') + x(p).toFixed(1) + ',' + y(p).toFixed(1)).join('');
  const ORDER = ['hormuz', 'bab_el_mandeb', 'suez', 'cape_good_hope', 'malacca', 'bosporus', 'panama'];
  const weeks = transits.weeks, last = weeks.length - 1, cps = transits.chokepoints;
  const gap = (id, i) => cps[id].normal[i] ? cps[id].transits[i] / cps[id].normal[i] - 1 : null;
  // EIA weeks end on Friday, transit weeks start on Monday: pair them by their Monday.
  const byMonday = new Map(premium.map(r => [T(r.w) - 4 * DAY, r]));
  // Brent stops with the transits: one clock, so a pause of the transits never leaves the price running past the chart.
  const prem = premium.filter(r => T(r.w) >= T(weeks[0]) && T(r.w) < T(weeks[last]) + 7 * DAY);
  const EVENTS = [['2021-03-22', 'Suez blocked'], ['2022-02-21', 'Ukraine'], ['2023-11-13', 'Red Sea attacks'], ['2026-02-28', 'Hormuz shut']];

  let sel = last, setCursor = () => {};
  function draw() {
    const mob = innerWidth < 760, W = Math.round(host.clientWidth) || 1136;
    const left = mob ? 0 : 176, right = mob ? 0 : 196, rowH = mob ? 66 : 62, up = mob ? 20 : 24, down = mob ? 20 : 32;
    const top = mob ? 26 : 32, brentH = mob ? 130 : 142, H = top + ORDER.length * rowH + brentH + 36;
    const t0 = T(weeks[0]), t1 = T(weeks[last]) + 7 * DAY, x = t => left + (t - t0) / (t1 - t0) * (W - left - right);
    const cw = (W - left - right) / weeks.length, halo = 'stroke="var(--bg)" stroke-width="5" paint-order="stroke" stroke-linejoin="round"';
    let s = '', y0 = top;
    const base = {};
    EVENTS.forEach(([d, t], i) => {
      if (mob && i === 1) return;
      const X = x(T(d)), end = mob && i === 3;
      s += `<line x1="${X}" x2="${X}" y1="${top - 6}" y2="${H - 26}" stroke="var(--text)" stroke-dasharray="1 3"/>`
        + `<text x="${end ? W : X}" y="${top - 14}" text-anchor="${i === 0 ? 'middle' : mob ? 'end' : 'start'}" style="font-size:${mob ? 11.5 : 12.5}px;font-weight:600;fill:var(--text)">${mob ? t.replace(' attacks', '') : t}</text>`;
    });
    ORDER.forEach(id => {
      const b = base[id] = y0 + (mob ? 22 : 0) + up + 2;
      let dn = '', hi = '';
      weeks.forEach((w, i) => {
        const g = gap(id, i), X = x(T(w)).toFixed(1);
        if (g == null) return;
        if (g < 0) dn += `M${X},${b}v${(-g * down).toFixed(1)}h${cw.toFixed(2)}V${b}z`;
        else hi += `M${X},${b}v${(-Math.min(g, 1) * up).toFixed(1)}h${cw.toFixed(2)}V${b}z`;
      });
      s += `<line x1="${left}" x2="${W - right}" y1="${b + down}" y2="${b + down}" stroke="var(--border)"/><path d="${dn}" fill="var(--sig)"/><path d="${hi}" fill="var(--up)"/>`
        + `<line x1="${left}" x2="${W - right}" y1="${b}" y2="${b}" stroke="var(--text)"/>`;
      s += mob
        ? `<text x="0" y="${y0 + 13}" ${halo} style="font-size:13.5px;font-weight:650;fill:var(--text)">${names[id]}</text><text data-v="${id}" x="${W}" y="${y0 + 13}" text-anchor="end" ${halo} style="font-size:13px;fill:var(--text)"></text>`
        : `<text x="0" y="${b + 2}" style="font-size:15px;font-weight:650;fill:var(--text)">${names[id]}</text><text x="0" y="${b + 20}" style="font-size:12.5px">${oil[id] ? fmt(oil[id], 1) + ' mb/d in 2023' : 'bypass route'}</text>`
          + `<text data-v="${id}" x="${W - right + 20}" y="${b + 8}" style="font-size:22px;font-weight:700;letter-spacing:-.02em"></text><text data-n="${id}" x="${W}" y="${b + 7}" text-anchor="end" style="font-size:12.5px"></text>`;
      y0 += rowH;
    });
    // Brent, with the fair value band; the area above the band is filled
    const by = y0 + (mob ? 26 : 16), top$ = Math.max(...prem.map(r => Math.max(r.brent, r.hi))), low$ = Math.min(...prem.map(r => Math.min(r.brent, r.lo)));
    const yb = v => by + brentH - 10 - (v - low$) / (top$ - low$) * (brentH - 14), px = r => x(T(r.w));
    let over = '';
    prem.forEach((r, i) => {
      if (!i || r.brent <= r.hi) return;
      const q = prem[i - 1];
      over += `M${px(q).toFixed(1)},${yb(q.hi).toFixed(1)}L${px(q).toFixed(1)},${yb(Math.max(q.brent, q.hi)).toFixed(1)}L${px(r).toFixed(1)},${yb(r.brent).toFixed(1)}L${px(r).toFixed(1)},${yb(r.hi).toFixed(1)}z`;
    });
    s += `<path d="${path(prem, px, r => yb(r.hi))}${[...prem].reverse().map(r => 'L' + px(r).toFixed(1) + ',' + yb(r.lo).toFixed(1)).join('')}Z" fill="var(--noise)"/>`
      + `<path d="${over}" fill="var(--sig)"/><path d="${path(prem, px, r => yb(r.brent))}" fill="none" stroke="var(--text)" stroke-width="1.8" stroke-linejoin="round"/>`;
    [50, 100].forEach(v => { s += `<text x="${mob ? 0 : left - 8}" y="${yb(v) + 4}" text-anchor="${mob ? 'start' : 'end'}" ${mob ? halo : ''}>${v}</text>`; });
    s += mob
      ? `<text x="0" y="${y0 + 16}" ${halo} style="font-size:13.5px;font-weight:650;fill:var(--text)">Brent, dollars</text><text data-v="brent" x="${W}" y="${y0 + 16}" text-anchor="end" ${halo} style="font-size:13px;fill:var(--text)"></text>`
      : `<text x="0" y="${by + 18}" style="font-size:15px;font-weight:650;fill:var(--text)">Brent</text><text x="0" y="${by + 36}" style="font-size:12.5px">dollars, weekly</text>`
        + `<text data-v="brent" x="${W - right + 20}" y="${by + 40}" style="font-size:22px;font-weight:700;letter-spacing:-.02em;fill:var(--text)"></text><text data-n="brent" x="${W}" y="${by + 39}" text-anchor="end" style="font-size:12.5px"></text>`;
    for (let y = +weeks[0].slice(0, 4) + 1; y <= +weeks[last].slice(0, 4); y++) {
      s += `<text x="${x(T(y + '-01-01'))}" y="${H - 4}" text-anchor="${mob ? 'middle' : 'start'}">${mob ? "'" + (y % 100) : y}</text>`;
    }
    // Written on the chart: what happened, and the six-week price move from the event study
    const ev = Object.fromEntries((events || []).map(e => [e.id, e]));
    const note = (X, Y, t, a = 'start') => { s += `<text x="${X}" y="${Y}" text-anchor="${a}" ${halo} style="font-size:12.5px;fill:var(--text)">${t}</text>`; };
    if (!mob && W > 900) {
      const red = x(T('2023-11-13')), shut = x(T('2026-02-28'));
      note(red - 10, base.bab_el_mandeb + 20, 'Tankers leave the Red Sea', 'end');
      note(red - 10, base.cape_good_hope - 9, 'and go round the Cape', 'end');
      note(shut - 10, base.hormuz + 29, 'No sea route around it', 'end');
      // Two lines: the window of the event study starts after the line drawn at the first attacks
      if (ev.redsea) { note(red + 8, by + brentH - 28, `Brent ${signed(ev.redsea.brent_chg_pct)}% over six weeks`); note(red + 8, by + brentH - 13, `from ${day(ev.redsea.date)}`); }
      if (ev.hormuz) note(shut - 10, by + 4, `Brent ${signed(ev.hormuz.brent_chg_pct)}% over six weeks`, 'end');
    }
    s += `<line data-cur y1="${top - 4}" y2="${H - 20}" stroke="var(--text)"/><rect data-hit x="${left}" y="${top}" width="${W - left - right}" height="${H - top - 20}" fill="transparent"/>`;
    host.innerHTML = `<svg viewBox="0 0 ${W} ${H}" style="touch-action:pan-y" role="img" aria-label="Weekly tanker transits against normal at seven chokepoints, and Brent, since 2019. The slider below reads any week.">${s}</svg>`;

    const q = k => host.querySelector(k), hit = q('[data-hit]'), cur = q('[data-cur]');
    setCursor = i => {
      const X = x(T(weeks[i]) + 3.5 * DAY);
      cur.setAttribute('x1', X); cur.setAttribute('x2', X);
      ORDER.forEach(id => {
        const g = 100 * gap(id, i), v = q(`[data-v="${id}"]`), n = cps[id].transits[i], m = fmt(cps[id].normal[i]);
        if (mob) v.innerHTML = `${n} of ${m} <tspan font-weight="700">${signed(g)}%</tspan>`;
        else { v.textContent = signed(g) + '%'; v.style.fill = g <= -50 ? 'var(--sig)' : 'var(--text)'; q(`[data-n="${id}"]`).textContent = `${n} of ${m}`; }
      });
      const p = byMonday.get(T(weeks[i])), v = q('[data-v="brent"]');
      if (mob) v.innerHTML = p ? `<tspan font-weight="700">${fmt(p.brent, 1)}</tspan>, fair value ${fmt(p.fair, 1)}` : 'n/a';
      else { v.textContent = p ? fmt(p.brent, 1) : 'n/a'; q('[data-n="brent"]').textContent = p ? 'fair ' + fmt(p.fair, 1) : ''; }
    };
    const at = e => { const b = hit.getBoundingClientRect(); read(Math.max(0, Math.min(last, Math.floor((e.clientX - b.left) / b.width * weeks.length)))); };
    hit.addEventListener('pointermove', at);
    hit.addEventListener('pointerdown', at);
    hit.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') read(last); });
  }
  function read(i) {
    sel = i; slider.value = i; output.textContent = 'Week of ' + day(weeks[i]); setCursor(i);
    const p = byMonday.get(T(weeks[i]));
    slider.setAttribute('aria-valuetext', `Week of ${day(weeks[i])}: ` + ORDER.map(id => `${names[id]} ${signed(100 * gap(id, i))}%`).join(', ') + (p ? `, Brent ${fmt(p.brent, 1)} dollars` : ''));
  }
  slider.min = 0; slider.max = last;
  slider.addEventListener('input', () => read(+slider.value));
  let width = innerWidth;
  addEventListener('resize', () => { if (innerWidth !== width) { width = innerWidth; draw(); setCursor(sel); } });
  if (legend) legend.hidden = false;
  draw(); read(last);
}
