/* Inputs use percentages. The same cash-flow and inverse functions serve both valuation views. */
const Valuation = (() => {
  'use strict';
  const positive = n => Number.isFinite(n) && n > 0;
  const present = n => Number.isFinite(n) ? n : null;

  function continuous(rows, dateKey) {
    return rows.length === 4 && rows.every((item, i) => {
      const end = Date.parse(item?.[dateKey]);
      if (!Number.isFinite(end)) return false;
      if (!i) return true;
      const prev = Date.parse(rows[i-1][dateKey]), days = (end-prev)/86400000;
      return days >= 80 && days <= 101 && (!item.start || Date.parse(item.start)-prev === 86400000);
    });
  }

  function context(s, j) {
    const f = s.fund || {}, fin = j.financials || {};
    const cur = s.currency, cap = j.valuation_calc?.market_cap ?? f.market_cap, price = s.price;
    if (!['USD','KRW'].includes(cur) || (f.currency && f.currency !== cur) || (fin.currency && fin.currency !== cur) ||
        !positive(cap) || !positive(price) || !positive(cap/price)) return null;
    const quarters = (fin.quarterly || []).slice(-4), latest = quarters.at(-1);
    const sec = fin.ttm && fin.ttm.end === latest?.end && continuous(quarters,'end') ? fin.ttm : null;
    const yahoo = (f.quarters || []).slice(-4);
    const validYahoo = continuous(yahoo,'date') && yahoo.every(x => Number.isFinite(x.fcf));
    const fcf = sec ? present(sec.fcf) : validYahoo ? present(yahoo.reduce((a,x) => a + x.fcf, 0)) : null;
    const ni = present(sec?.net_income), sbc = present(sec?.sbc), sales = present(sec?.revenue);
    const end = sec?.end || (validYahoo ? yahoo.at(-1).date : null);
    const secCash = sec && Number.isFinite(latest?.net_cash);
    const netCash = secCash ? latest.net_cash : present(f.net_cash);
    const cashSource = secCash ? 'SEC 분기 말' : netCash === null ? '미확인' : 'Yahoo';
    const g3 = sec ? present(fin.cagr_pct?.revenue?.['3']) : null;
    const median = j.valuation_history?.metrics?.find(m => m.key === 'pe')?.median;
    const medPe = positive(median) ? median : null;
    const g = g3 === null ? 10 : Math.max(0,Math.min(30,Math.round(g3)));
    const pe = Math.min(40,medPe || 20,ni > 0 ? cap/ni : 40);
    const inp = {basis:fcf === null ? 'ni' : 'fcf', sbc:false, g1:g, g2:Math.round(g/2), tg:3, r:10,
      years:5, ge:g, exitPe:Math.round(pe) || pe};
    return {cur,cap,price,shares:cap/price,fcf,ni,sbc,sales,end,netCash,cashSource,g3,medPe,inp,
      sec:!!sec, stale:!!(s.stale || f.stale || (sec && fin.stale))};
  }

  function discounted(base, g1, g2, tg, r) {
    if (!positive(base) || ![g1,g2,tg,r].every(Number.isFinite) || Math.min(g1,g2,tg) <= -100 || r <= tg) return null;
    let pv = 0, cash = base;
    for (let t = 1; t <= 10; t++) {
      cash *= (1 + (t <= 5 ? g1 : g2)/100) / (1 + r/100);
      pv += cash;
    }
    return present(pv + cash * (100 + tg)/(r - tg));
  }

  function reverse(base, target, tg, r) {
    if (!positive(target)) return {};
    const value = g => discounted(base,g,g,tg,r);
    let lo = -50, hi = 150;
    const min = value(lo), max = value(hi);
    if (min === null || max === null) return {};
    if (target < min) return {bound:'연 −50% 미만'};
    if (target > max) return {bound:'연 150% 초과'};
    for (let k = 0; k < 60; k++) {
      const mid = (lo + hi)/2;
      if (value(mid) < target) lo = mid;
      else hi = mid;
    }
    return {growth:(lo + hi)/2};
  }

  function baseFlow(c) {
    if (c.inp.basis === 'ni') return c.ni;
    return c.inp.sbc && Number.isFinite(c.fcf) && Number.isFinite(c.sbc) ? c.fcf - c.sbc : c.fcf;
  }

  function fairPrice(c, tg = c.inp.tg, r = c.inp.r) {
    const ev = discounted(baseFlow(c), c.inp.g1, c.inp.g2, tg, r);
    if (ev === null || !Number.isFinite(c.netCash) || !positive(c.shares)) return null;
    const value = (ev + c.netCash)/c.shares;
    return Number.isFinite(value/c.price * 100) ? present(value) : null;
  }

  function returns(c) {
    const {years, ge, exitPe} = c.inp;
    if (!Number.isSafeInteger(years) || years < 1 || !Number.isFinite(ge) || ge <= -100 ||
        !positive(exitPe) || !positive(c.ni) || !positive(c.price) || !positive(c.shares)) return null;
    const eps = c.ni/c.shares, future = eps * Math.pow(1 + ge/100, years);
    const price = future * exitPe, irr = (Math.pow(price/c.price, 1/years) - 1)*100;
    return [eps,future,price,price/c.price].every(positive) && Number.isFinite(irr) ? {eps,future,price,irr} : null;
  }

  return {continuous, context, discounted, reverse, baseFlow, fairPrice, returns};
})();
if (typeof module !== 'undefined') module.exports = Valuation;
