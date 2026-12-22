/* Oil weights and status words of the seven chokepoints, for the flow map. */
window.FLOWS = {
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
};
