/* Comtrack shared shell: theme, header, footer, chart helpers.
   Loaded in <head> without defer so the theme is set before first paint. */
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

  const LOGO = '<svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="10.5" fill="none" stroke="var(--text)" stroke-width="1.6"/><path d="M3.5 14.5c3-1 4.5-4 8.5-4s5.5 2.6 8.5 2.2" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round"/><circle cx="12" cy="10.5" r="2.2" fill="var(--accent)"/></svg>';
  const ICON = {
    gh: '<svg width="18" height="18" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38v-1.33c-2.23.48-2.7-1.07-2.7-1.07-.36-.92-.89-1.17-.89-1.17-.73-.5.06-.49.06-.49.8.06 1.23.83 1.23.83.72 1.22 1.87.87 2.33.66.07-.52.28-.87.5-1.07-1.78-.2-3.65-.89-3.65-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.6 7.6 0 0 1 4 0c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48v2.2c0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8z"/></svg>',
    sun: '<svg class="i-sun" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>',
    moon: '<svg class="i-moon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20.5 14.5A8.5 8.5 0 1 1 9.5 3.5a7 7 0 0 0 11 11z"/></svg>',
    menu: '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M4 7h16M4 12h16M4 17h16"/></svg>',
  };

  function shell() {
    // The old breadcrumb line is replaced by the shared header.
    const old = document.querySelector('main > nav:first-child, body > nav:first-child');
    if (old) old.remove();
    const nav = NAV.map(([g, links]) => `<div class="grp"><span class="lbl">${g}</span>` +
      links.map(([h, t]) => `<a href="${base}${h}"${isHere(h) ? ' aria-current="page"' : ''}>${t}</a>`).join('') + '</div>').join('');
    const header = document.createElement('header');
    header.className = 'site-header';
    header.innerHTML = `<div class="bar"><a class="brand" href="${base}">${LOGO}comtrack</a>
      <nav class="site-nav" aria-label="Site">${nav}</nav>
      <div class="tools">
        <a class="icon-btn" href="https://github.com/julesvntr/comtrack" aria-label="Code on GitHub" title="Code on GitHub">${ICON.gh}</a>
        <button class="icon-btn" type="button" id="theme-btn" aria-label="Switch light or dark theme" title="Light or dark">${ICON.sun}${ICON.moon}</button>
        <button class="icon-btn menu-btn" type="button" id="menu-btn" aria-label="Menu" aria-expanded="false">${ICON.menu}</button>
      </div></div>`;
    document.body.prepend(header);
    // Skip link: the first keyboard stop jumps over the navigation to the page content.
    const main = document.querySelector('main');
    if (main) {
      if (!main.id) main.id = 'main';
      const skip = document.createElement('a');
      skip.className = 'skip'; skip.href = '#' + main.id; skip.textContent = 'Skip to content';
      document.body.prepend(skip);
    }
    header.querySelector('#theme-btn').onclick = () => {
      const t = root.dataset.theme === 'dark' ? 'light' : 'dark';
      try { localStorage.setItem('theme', t); } catch (e) {}
      apply(t);
    };
    const mb = header.querySelector('#menu-btn');
    mb.onclick = () => { const o = root.classList.toggle('nav-open'); mb.setAttribute('aria-expanded', o); };
    header.querySelectorAll('.site-nav a').forEach(a => a.addEventListener('click', () => root.classList.remove('nav-open')));


    if (!document.body.dataset.nofooter) {
      const f = document.createElement('footer');
      f.className = 'site-footer';
      f.innerHTML = `<div class="in"><div><a class="brand" href="${base}">${LOGO}comtrack</a><div>World oil flows through the seven maritime chokepoints, rebuilt every week from free public data. Research project by Jules Ventre, not investment advice.</div>
        <div style="margin-top:8px;display:flex;flex-wrap:wrap;gap:4px 18px"><a href="${base}methodology.html">How every figure is built</a><a href="${base}data.html">Open data (CSV, JSON)</a><a href="${base}status.html">Data status</a><a href="${base}changelog.html">Changelog</a><a href="https://github.com/julesvntr/comtrack">Code on GitHub</a></div></div>
        <div class="src">Sources: UN Global Platform and IMF PortWatch; U.S. Energy Information Administration; Board of Governors of the Federal Reserve System (H.10); GDELT Project; Global Fishing Watch; contains modified Copernicus Sentinel data, scenes via Microsoft Planetary Computer; traffic estimates from Kpler, Vortexa and IEA as cited on each page. Map tiles © Esri, HERE, Garmin, OpenStreetMap contributors.</div></div>`;
      document.body.append(f);
    }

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
  const dig = (doc, path) => path.split('.').reduce((o, k) => o == null ? null : o[k], doc);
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
    // Drawing width for an SVG chart: the design width on desktop, the real width on a phone so text stays legible.
    width(node, design) {
      const w = (node && node.clientWidth) || design;
      return w >= 640 ? design : Math.max(320, Math.round(w - 4));
    },
    // Leaflet basemap that follows the theme (Esri light or dark gray canvas, no key needed).
    basemap(map) {
      const url = t => `https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_${t === 'dark' ? 'Dark' : 'Light'}_Gray_Base/MapServer/tile/{z}/{y}/{x}`;
      const layer = L.tileLayer(url(root.dataset.theme), { maxZoom: 16,
        attribution: 'Tiles &copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors' }).addTo(map);
      document.addEventListener('themechange', e => layer.setUrl(url(e.detail)));
      return layer;
    },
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
