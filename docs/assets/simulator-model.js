/* Chokepoint closure simulator: the same formulas as analysis/simulator.py (simulate).
   tests/test_simulator.py runs both on the same scenarios and checks that they agree. */
(function (root) {
  function simulate(sc) {
    const days = 7 * sc.weeks;
    const affected = sc.flow_mbd * sc.cut;
    const piped = Math.min(affected, Math.max(sc.bypass_mbd, 0));
    const seaborne = affected - piped;
    const rerouted = seaborne * sc.reroute_share;
    const stranded = seaborne - rerouted;
    // Offsets cannot exceed the stranded flow, nor empty the public emergency stocks before the end.
    const stockCap = days ? sc.stocks_bbl / (days * 1e6) : 0;
    const offset = Math.min(Math.max(sc.offsets_mbd, 0), stranded, stockCap);
    const netLoss = stranded - offset;

    const extraRt = sc.speed_kn ? 2 * sc.extra_nm / (sc.speed_kn * 24) : 0;
    const onWater = rerouted * 1e6 * extraRt;
    const freight = extraRt * sc.day_cost_usd / sc.cargo_bbl;

    const share = netLoss / sc.world_mbd;
    const brent = {};
    Object.keys(sc.eps).forEach(k => { brent[k] = sc.brent0 * share / sc.eps[k]; });
    return {
      affected_mbd: affected,
      piped_mbd: piped,
      rerouted_mbd: rerouted,
      stranded_mbd: stranded,
      offset_mbd: offset,
      net_loss_mbd: netLoss,
      net_loss_share: share,
      lost_bbl: netLoss * 1e6 * days,
      extra_days_one_way: extraRt / 2,
      extra_days_round_trip: extraRt,
      on_water_bbl: onWater,
      vlcc_equivalent: onWater / sc.cargo_bbl,
      fleet_share: onWater / sc.bbl_per_tonne / sc.fleet_dwt,
      freight_usd_bbl: freight,
      freight_cost_usd: rerouted * 1e6 * days * freight,
      stock_cover_days: stranded > 0 ? sc.stocks_bbl / (stranded * 1e6) : null,
      brent_delta: brent,
    };
  }
  const api = { simulate };
  if (typeof module === 'object' && module.exports) module.exports = api; else root.SIM = api;
})(this);
