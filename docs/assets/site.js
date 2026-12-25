/* Comtrack shared shell: theme, header, footer, chart helpers.
   Loaded in <head> without defer so the theme is set before first paint. */

// Sentence to show when the tanker transits are too old to be current, else null. t is the "transits" block of
// data/status/weekly.json: the rule itself is PAUSE_DAYS in analysis/series.py, applied here to the reader's date.
function transitPause(t, now) {
  if (!t || !t.last_day || (now - Date.parse(t.last_day + 'T00:00:00Z')) / 864e5 < t.pause_days + 1) return null;
  const day = new Date(t.last_day + 'T00:00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });
  return t.announced ? `IMF PortWatch has suspended its updates while it changes AIS provider; transit counts stop on ${day}.`
    : `No new data has come from IMF PortWatch for more than ${t.pause_days} days; transit counts stop on ${day}.`;
}
(function () {
  const root = document.documentElement;
  const base = (document.currentScript && document.currentScript.src || '').replace(/assets\/site\.js.*$/, '');
  root.classList.add('js');

  // Theme: saved choice, else the system setting.
  const media = matchMedia('(prefers-color-scheme: dark)');
  const saved = () => { try { return localStorage.getItem('theme'); } catch (e) { return null; } };
  const apply = t => { root.dataset.theme = t; document.dispatchEvent(new CustomEvent('themechange', { detail: t })); };
  apply(saved() || (media.matches ? 'dark' : 'light'));
  media.addEventListener('change', e => { if (!saved()) apply(e.matches ? 'dark' : 'light'); });

  // Site map: one place to add a page.
  const NAV = [
    ['Monitor', [['map.html', 'Flow map'], ['flows.html', 'Trade flows'], ['stress.html', 'Stress index'], ['radar.html', 'Radar'], ['dark.html', 'Dark tankers']]],
    ['Analysis', [['analyse.html', 'Hormuz vs Brent'], ['premium.html', 'Risk premium'], ['refined.html', 'Refined products'], ['backtest.html', 'Backtest'], ['simulator.html', 'Simulator']]],
    ['Research', [['research/hormuz-note.html', 'Research note'], ['brief/', 'Weekly brief'], ['methodology.html', 'Methods'], ['data.html', 'Open data']]],
  ];
  const here = location.pathname.replace(/^.*\/docs\//, '').replace(/^\/comtrack\//, '').replace(/^\//, '');
  const page = (here.match(/((research|brief)\/)?[^/]*$/) || [''])[0] || 'index.html';
  const isHere = h => h === page || (h.endsWith('/') && page.startsWith(h));

  const ICON = {
    sun: '<svg class="i-sun" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
    moon: '<svg class="i-moon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.5 14.5A8.5 8.5 0 1 1 9.5 3.5a7 7 0 0 0 11 11z"/></svg>',
  };

  function shell() {
    const item = ([h, t]) => `<li><a href="${base}${h}"${isHere(h) ? ' aria-current="page"' : ''}>${t}</a></li>`;
    const header = document.createElement('header');
    header.className = 'site-header';
    header.innerHTML = `<div class="bar"><a class="brand" href="${base}">Comtrack</a>
      <nav class="site-nav" aria-label="Site">${NAV.map(([g, links]) => `<details class="menu" name="nav"><summary>${g}</summary><ul>${links.map(item).join('')}</ul></details>`).join('')}</nav>
      <div class="tools"><a href="https://github.com/julesvntr/comtrack">Code</a>
        <button class="icon-btn" type="button" data-theme-switch aria-label="Switch light or dark theme" title="Light or dark">${ICON.sun}${ICON.moon}</button></div></div>`;
    document.body.prepend(header);
    // Second bar: the other pages of the same group.
    const group = NAV.find(([, links]) => links.some(([h]) => isHere(h)));
    if (group) {
      const crumb = document.createElement('nav');
      crumb.className = 'crumb'; crumb.setAttribute('aria-label', group[0]);
      crumb.innerHTML = `<ul>${group[1].map(item).join('')}</ul>`;
      header.after(crumb);
      const on = crumb.querySelector('[aria-current]'), ul = crumb.firstElementChild;
      if (on && ul.scrollWidth > ul.clientWidth) ul.scrollLeft = on.offsetLeft - ul.offsetLeft - 16;
    }
    // Menus: one open at a time, closed by Escape, by a tap elsewhere or when the focus leaves.
    const menus = [...header.querySelectorAll('.menu')];
    menus.forEach(m => {
      m.addEventListener('toggle', () => { if (m.open) menus.forEach(o => { if (o !== m) o.open = false; }); });
      m.addEventListener('focusout', e => { if (e.relatedTarget && !m.contains(e.relatedTarget)) m.open = false; });
    });
    document.addEventListener('pointerdown', e => menus.forEach(m => { if (!m.contains(e.target)) m.open = false; }));
    document.addEventListener('keydown', e => { if (e.key === 'Escape') menus.forEach(m => { if (m.open) { m.open = false; m.querySelector('summary').focus(); } }); });
    // Skip link: the first keyboard stop jumps over the navigation to the page content.
    const main = document.querySelector('main');
    if (main) {
      if (!main.id) main.id = 'main';
      const skip = document.createElement('a');
      skip.className = 'skip'; skip.href = '#' + main.id; skip.textContent = 'Skip to content';
      document.body.prepend(skip);
    }

    if (!document.body.dataset.nofooter) {
      const f = document.createElement('footer');
      f.className = 'site-footer';
      f.innerHTML = `<div class="in"><div><p>Oil flows through seven maritime chokepoints, rebuilt every week from free public data. Research project by Jules Ventre, not investment advice.</p>
        <nav aria-label="About"><a href="${base}methodology.html">Methods</a><a href="${base}data.html">Open data</a><a href="${base}status.html">Data status</a><a href="${base}changelog.html">Changelog</a><a href="https://github.com/julesvntr/comtrack">Code</a><button type="button" data-theme-switch>Light or dark theme</button></nav></div>
        <p>Sources: UN Global Platform and IMF PortWatch; U.S. Energy Information Administration; Board of Governors of the Federal Reserve System (H.10); GDELT Project; Global Fishing Watch; CEPII BACI; contains modified Copernicus Sentinel data, scenes via Microsoft Planetary Computer; traffic estimates from Kpler, Vortexa and IEA as cited on each page. Map tiles © Esri, HERE, Garmin, OpenStreetMap contributors.</p></div>`;
      document.body.append(f);
    }
    document.querySelectorAll('[data-theme-switch]').forEach(b => { b.onclick = () => {
      const t = root.dataset.theme === 'dark' ? 'light' : 'dark';
      try { localStorage.setItem('theme', t); } catch (e) {}
      apply(t);
    }; });

    // Source and method column: <aside class="side" data-sources="eia,portwatch" data-method="risk_premium">, read from the register.
    document.querySelectorAll('.side[data-sources]').forEach(side => load('sources.json').then(({ sources }) => {
      side.insertAdjacentHTML('beforeend', `<div><h3>Sources and licences</h3><ul>${side.dataset.sources.split(',').map(k => sources[k]).filter(Boolean)
        .map(s => `<li><a href="${esc(s.url)}">${esc(s.short)}</a>: ${esc(s.licence)}</li>`).join('')}</ul></div>
        <div><h3>Method</h3><p><a href="${base}methodology.html#${esc(side.dataset.method)}">Full method, limits and code</a></p></div>`);
    }).catch(() => {}));

    // Notice on the pages that show transits: <p data-pause="what follows from it" hidden>.
    const pauses = document.querySelectorAll('[data-pause]');
    if (pauses.length) load('status/weekly.json').then(w => {
      const text = transitPause(w.transits, Date.now());
      if (text) pauses.forEach(n => { n.innerHTML = `<b>${esc(text)}</b> ${esc(n.dataset.pause)}${page === 'status.html' ? '' : ` <a href="${base}status.html">Data status</a>`}`; n.hidden = false; });
    }).catch(() => {});

    // Wide tables scroll sideways on phones instead of pushing the page.
    document.querySelectorAll('main table').forEach(t => {
      if (t.closest('.tbl, .tbl-x')) return;
      const w = document.createElement('div'); w.className = 'tbl-x'; t.before(w); w.append(t);
    });
  }
  // SVG presentation attributes do not resolve var() in every browser: move them to inline style.
  const fix = n => ['fill', 'stroke', 'stop-color'].forEach(a => {
    const v = n.getAttribute(a);
    if (v && v.includes('var(')) { n.style.setProperty(a, v); n.removeAttribute(a); }
  });
  new MutationObserver(ms => ms.forEach(m => m.addedNodes.forEach(n => {
    if (n.nodeType !== 1) return;
    if (n instanceof SVGElement) fix(n);
    if (n.querySelectorAll) n.querySelectorAll('svg, svg *').forEach(fix);
    if (owner && !owner.isConnected) close();
    if (n.matches('[data-metric]')) info(n);
    if (n.querySelectorAll) n.querySelectorAll('[data-metric]').forEach(info);
  }))).observe(root, { childList: true, subtree: true });

  // Methodology: an "i" button next to any element with data-metric="id" opens the entry of
  // data/metrics.json for that figure (definition, source, licence, latest data, uncertainty).
  const cache = {};
  const load = f => cache[f] || (cache[f] = fetch(base + 'data/' + f).then(r => {
    if (!r.ok) throw new Error(f);
    return f.endsWith('.json') ? r.json() : r.text();
  }));
  const dig = (doc, path) => path.split('.').reduce((o, k) => o == null ? null : Array.isArray(o) ? o.at(+k) : o[k], doc);
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const num = (v, f) => v == null || isNaN(v) ? 'n/a' : f === 'pct'
    ? (100 * v).toLocaleString('en-US', { maximumFractionDigits: 1 }) + '%'
    : Number(v).toLocaleString('en-US', { minimumFractionDigits: +f || 0, maximumFractionDigits: +f || 0 });
  const day = s => !s ? 'n/a' : /^\d{4}$/.test(s) ? s
    : new Date(String(s).slice(0, 10) + 'T00:00:00Z').toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
  // Fill {{file:path|format}} templates from the current data files.
  async function fill(text) {
    const parts = [...String(text).matchAll(/\{\{([^}|:]+):([^}|]+)(?:\|([^}]+))?\}\}/g)];
    const vals = await Promise.all(parts.map(([, f, p, k]) => load(f).then(d => num(dig(d, p), k)).catch(() => 'n/a')));
    let i = 0;
    return esc(text).replace(/\{\{[^}]+\}\}/g, () => vals[i++]);
  }
  // Date of the latest observation behind a metric.
  async function asOf(a) {
    if (a.value) return day(a.value);
    try {
      if (a.path) return day(dig(await load(a.file), a.path));
      const [head, ...rows] = (await load(a.file)).trim().split(/\r?\n/), c = head.split(',').indexOf(a.column);
      return day(rows.map(r => r.split(',')[c]).filter(Boolean).sort().pop());
    } catch (e) { return 'n/a'; }
  }
  const register = () => Promise.all([load('metrics.json'), load('sources.json')]).then(([m, s]) =>
    ({ metrics: Object.fromEntries(m.metrics.map(x => [x.id, x])), sources: s.sources }));
  const pop = document.createElement('div');
  pop.className = 'mi-pop'; pop.setAttribute('role', 'dialog'); pop.tabIndex = -1; pop.hidden = true;
  let owner = null;
  function close() { if (owner) owner.setAttribute('aria-expanded', 'false'); owner = null; pop.hidden = true; }
  async function open(btn, id) {
    if (owner === btn) return close();
    close(); owner = btn; btn.setAttribute('aria-expanded', 'true');
    if (!pop.isConnected) document.body.append(pop);
    pop.innerHTML = '<p class="note">Loading the methodology...</p>'; pop.hidden = false; place(btn);
    try {
      const { metrics, sources } = await register(), m = metrics[id];
      if (!m) throw new Error(id);
      const src = m.sources.map(k => sources[k]).filter(Boolean)
        .map(s => `${esc(s.short)} (<a href="${esc(s.licence_url)}" target="_blank" rel="noopener">licence</a>)`).join(', ');
      const [unc, when] = await Promise.all([fill(m.uncertainty), asOf(m.as_of)]);
      if (owner !== btn) return;
      pop.setAttribute('aria-label', m.name);
      pop.innerHTML = `<div class="mi-h">${esc(m.name)}</div><p>${esc(m.definition)}</p>
        <dl><dt>Source</dt><dd>${src}</dd><dt>Latest data</dt><dd>${when}, ${esc(m.frequency.split('. ')[0].replace(/\.$/, '').replace(/^./, c => c.toLowerCase()))}</dd>
        <dt>Uncertainty</dt><dd>${unc}</dd></dl>
        <a class="mi-more" href="${base}methodology.html#${esc(id)}">Full method, limits and code</a>`;
      place(btn);
      // Keyboard users land in the popover; Escape brings them back to the button.
      if (document.activeElement === btn) pop.focus({ preventScroll: true });
    } catch (e) { pop.innerHTML = '<p class="note">Methodology unavailable for now. See <a href="' + base + 'methodology.html">the methodology page</a>.</p>'; }
  }
  function place(btn) {
    const b = btn.getBoundingClientRect(), w = Math.min(340, innerWidth - 16);
    pop.style.width = w + 'px';
    pop.style.left = Math.max(8, Math.min(b.left + scrollX - 12, scrollX + innerWidth - w - 8)) + 'px';
    const below = b.bottom + 8 + pop.offsetHeight < innerHeight || b.top < pop.offsetHeight + 8;
    pop.style.top = (below ? b.bottom + scrollY + 8 : b.top + scrollY - pop.offsetHeight - 8) + 'px';
  }
  function info(node) {
    if (node.dataset.mi) return;
    node.dataset.mi = '1';
    const id = node.dataset.metric, at = node.querySelector(':scope > .k, :scope > .title, :scope > .ss') || node;
    const btn = document.createElement('button');
    btn.type = 'button'; btn.className = 'mi'; btn.textContent = 'i';
    btn.setAttribute('aria-label', 'How this figure is built'); btn.setAttribute('aria-expanded', 'false'); btn.title = 'Source and method';
    btn.addEventListener('click', e => { e.preventDefault(); e.stopPropagation(); open(btn, id); });
    at.append(btn);
  }
  document.addEventListener('pointerdown', e => { if (owner && !pop.contains(e.target) && e.target !== owner) close(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && owner) { const b = owner; close(); b.focus(); } });
  addEventListener('resize', close);

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', shell); else shell();
  const scan = () => document.querySelectorAll('[data-metric]').forEach(info);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', scan); else scan();

  // Chart helpers shared by the pages.
  window.CT = {
    // Methodology register and helpers, shared with methodology.html.
    register, fill, asOf, day,
    // Legend swatch that reproduces a line's exact dash pattern and width (CSS borders cannot).
    swatch(color, dash, w = 2) {
      return `<svg class="sw" width="24" height="10" viewBox="0 0 24 10" aria-hidden="true"><line x1="1" y1="5" x2="23" y2="5" style="stroke:${color}" stroke-width="${w}"${dash ? ` stroke-dasharray="${dash}"` : ''}/></svg>`;
    },
    // Drawing width for an SVG chart: the width it has on the page, so its text keeps its size at every width.
    width(node, design) {
      const w = (node && node.clientWidth) || design;
      return w >= 640 ? Math.round(w) : Math.max(320, Math.round(w - 4));
    },
    // Leaflet basemap that follows the theme (Esri light or dark gray canvas, no key needed).
    // The grey tiles are recoloured to the sea and land of the charts by a two-tone filter (comtrack.css).
    basemap(map) {
      if (!document.getElementById('sea-light')) {
        const tone = (id, r, g, b) => `<filter id="${id}" color-interpolation-filters="sRGB"><feColorMatrix type="saturate" values="0"/><feComponentTransfer>${[['R', r], ['G', g], ['B', b]]
          .map(([c, [k, m]]) => `<feFunc${c} type="linear" slope="${k}" intercept="${m}"/>`).join('')}</feComponentTransfer></filter>`;
        document.body.insertAdjacentHTML('beforeend', `<svg width="0" height="0" style="position:absolute" aria-hidden="true">${tone('sea-light', [1.041, -0.0225], [0.587, 0.415], [0.421, 0.57])}${tone('sea-dark', [0.657, -0.013], [0.435, 0.1275], [0.398, 0.1687])}</svg>`);
      }
      const url = t => `https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_${t === 'dark' ? 'Dark' : 'Light'}_Gray_Base/MapServer/tile/{z}/{y}/{x}`;
      const layer = L.tileLayer(url(root.dataset.theme), { maxZoom: 16,
        attribution: 'Tiles &copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors' }).addTo(map);
      document.addEventListener('themechange', e => layer.setUrl(url(e.detail)));
      return layer;
    },
    // Year on a time axis, shortened when the chart is narrow.
    year(y, W) { return W < 560 ? "'" + String(y).slice(2) : String(y); },
    // Hover on desktop, tap and drag on touch screens.
    hover(node, move) {
      node.addEventListener('pointermove', move);
      node.addEventListener('pointerdown', move);
    },
    // Hide on mouse exit, or on a tap outside the chart on touch screens.
    leave(node, hide) {
      node.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse') hide(e); });
      document.addEventListener('pointerdown', e => {
        const scope = node.closest('.fig, .csi, figure') || node.ownerSVGElement || node;
        if (!scope.contains(e.target)) hide(e);
      });
    },
  };
})();
