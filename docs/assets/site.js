/* Comtrack shared shell: theme, header, footer, chart helpers, reveal animations.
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
    ['Monitor', [['map.html', 'Flow map'], ['stress.html', 'Stress index'], ['radar.html', 'Radar'], ['dark.html', 'Dark tankers']]],
    ['Analysis', [['analyse.html', 'Hormuz vs Brent'], ['premium.html', 'Risk premium'], ['backtest.html', 'Backtest']]],
    ['Research', [['research/hormuz-note.html', 'Research note'], ['brief/', 'Weekly brief'], ['data.html', 'Open data']]],
  ];
  const here = location.pathname.replace(/^.*\/docs\//, '').replace(/^\/comtrack\//, '').replace(/^\//, '');
  const page = (here.match(/((research|brief)\/)?[^/]*$/) || [''])[0] || 'index.html';
  const isHere = h => h === page || (h.endsWith('/') && page.startsWith(h));
  const group = (NAV.find(g => g[1].some(l => isHere(l[0]))) || [''])[0];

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
    header.querySelector('#theme-btn').onclick = () => {
      const t = root.dataset.theme === 'dark' ? 'light' : 'dark';
      try { localStorage.setItem('theme', t); } catch (e) {}
      apply(t);
    };
    const mb = header.querySelector('#menu-btn');
    mb.onclick = () => { const o = root.classList.toggle('nav-open'); mb.setAttribute('aria-expanded', o); };
    header.querySelectorAll('.site-nav a').forEach(a => a.addEventListener('click', () => root.classList.remove('nav-open')));

    // Section label above the page title.
    const h1 = document.querySelector('main h1');
    if (h1 && group && !h1.closest('.paper') && !h1.previousElementSibling?.classList.contains('eyebrow')) {
      const e = document.createElement('p'); e.className = 'eyebrow'; e.textContent = group; h1.before(e);
    }

    if (!document.body.dataset.nofooter) {
      const f = document.createElement('footer');
      f.className = 'site-footer';
      f.innerHTML = `<div class="in"><div><a class="brand" href="${base}">${LOGO}comtrack</a><div>World oil flows through the seven maritime chokepoints, rebuilt every week from free public data. Research project by Jules Ventre, not investment advice.</div>
        <div style="margin-top:8px"><a href="https://github.com/julesvntr/comtrack">Code on GitHub</a> · <a href="${base}data.html">Open data (CSV, JSON)</a></div></div>
        <div class="src">Sources: UN Global Platform and IMF PortWatch; U.S. Energy Information Administration; FRED, Federal Reserve Bank of St. Louis; GDELT Project; Global Fishing Watch; contains modified Copernicus Sentinel data, scenes via Microsoft Planetary Computer; traffic estimates from Kpler, Vortexa and IEA as cited on each page. Map tiles © Esri, HERE, Garmin, OpenStreetMap contributors.</div></div>`;
      document.body.append(f);
    }

    // Wide tables scroll sideways on phones instead of pushing the page.
    document.querySelectorAll('main table').forEach(t => {
      if (t.closest('.tbl, .tbl-x')) return;
      const w = document.createElement('div'); w.className = 'tbl-x'; t.before(w); w.append(t);
    });

    // Reveal on scroll.
    const io = 'IntersectionObserver' in window ? new IntersectionObserver(es => es.forEach(e => {
      if (e.isIntersecting) { e.target.classList.add('in'); io.unobserve(e.target); }
    }), { rootMargin: '0px 0px -8% 0px' }) : null;
    document.querySelectorAll('.fig, .rv').forEach(n => io ? io.observe(n) : n.classList.add('in'));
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
  }))).observe(root, { childList: true, subtree: true });

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', shell); else shell();

  // Chart helpers shared by the pages.
  window.CT = {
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
