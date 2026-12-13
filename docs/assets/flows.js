/* Schematic sea lanes linking the seven chokepoints, shared by the home page and the flow map.
   Waypoints are [lat, lon]. They show the main tanker routes, not exact tracks or measured volumes per lane. */
window.FLOWS = {
  routes: [
    { id: 'gulf_asia', label: 'Gulf to East Asia', via: ['hormuz', 'malacca'],
      pts: [[27.2, 50.6], [26.4, 56.3], [24.6, 59.5], [17, 66], [8, 76], [5.6, 81], [6, 90], [5.5, 96], [1.3, 103.9], [6, 108], [14, 113], [22, 118], [30.5, 124.5], [33.5, 132]] },
    { id: 'gulf_europe', label: 'Gulf to Europe via Suez', via: ['hormuz', 'bab_el_mandeb', 'suez'],
      pts: [[24.6, 59.5], [17, 57], [13.2, 50], [12.7, 43.4], [20, 38.6], [27.5, 34], [30.4, 32.5], [32.2, 31], [34.2, 24], [37, 12], [37.4, 0], [36, -5.6], [43, -10.5], [48.5, -6], [51.4, 2.5]] },
    { id: 'cape', label: 'Indian Ocean to the Atlantic via the Cape', via: ['cape_good_hope'],
      pts: [[17, 66], [5, 62], [-12, 56], [-27, 47], [-35.5, 28], [-34.6, 18.5], [-25, 8], [-5, -4], [12, -20], [30, -17], [40, -12], [48.5, -6]] },
    { id: 'black_sea', label: 'Black Sea to the Mediterranean', via: ['bosporus'],
      pts: [[44.7, 37.8], [43.2, 33], [41.1, 29.05], [40.1, 26.3], [37.5, 25], [35, 20], [37, 12]] },
    { id: 'panama', label: 'US Gulf Coast to the Pacific via Panama', via: ['panama'],
      pts: [[28.8, -90], [24, -86], [21.5, -85.6], [14, -79], [9.1, -79.7], [6.5, -80.5], [8, -88], [12, -95], [15.5, -99]] },
    { id: 'westafrica_asia', label: 'West Africa to Asia', via: ['cape_good_hope', 'malacca'],
      pts: [[4, 5], [-10, 8], [-25, 12], [-34.6, 18.5], [-36, 30], [-25, 60], [-8, 85], [-6, 102], [1.3, 103.9]] },
  ],
  // Oil carried in 2023, million barrels a day (EIA, World Oil Transit Chokepoints). The Cape is a bypass with no fixed figure.
  mbd: { malacca: 24.0, hormuz: 21.8, bab_el_mandeb: 9.3, suez: 8.8, bosporus: 3.5, panama: 2.2, cape_good_hope: null },
  // Status of one chokepoint from the stress index: transits against their own normal.
  status(cp, latest) {
    if (!latest) return 'normal';
    if (cp === 'cape_good_hope') return (latest.cape_diversion_pct || 0) > 25 ? 'diversion' : 'normal';
    const c = (latest.chokepoints || []).find(x => x.id === cp);
    if (!c) return 'normal';
    return c.transits_vs_normal_pct <= -50 ? 'disrupted' : c.transits_vs_normal_pct <= -25 || c.S >= 20 ? 'strained' : 'normal';
  },
  routeStatus(route, latest) {
    const s = route.via.map(cp => this.status(cp, latest));
    return s.includes('disrupted') ? 'disrupted' : s.includes('diversion') ? 'diversion' : s.includes('strained') ? 'strained' : 'normal';
  },
};
