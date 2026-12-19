const test = require('node:test');
const assert = require('node:assert/strict');
const value = require('../site/valuation.js');

const dates = ['2025-12-31','2026-03-31','2026-06-30','2026-09-30'];
function fixture() {
  const s = {price:20, currency:'USD', fund:{net_cash:30, market_cap:200, currency:'USD',
    quarters:dates.map(date => ({date,fcf:4}))}};
  const j = {financials:{currency:'USD', quarterly:dates.map(end => ({end,net_cash:0})),
    ttm:{end:dates.at(-1),fcf:10,sbc:3,net_income:12,revenue:400}}};
  return {s,j,c:value.context(s,j)};
}
function close(a,b) { assert.ok(Math.abs(a-b)<1e-8, a+' ≠ '+b); }

test('SEC net debt, zero cash and missing values are distinct, NI already includes compensation', () => {
  const {s,j,c} = fixture();
  assert.equal(c.cashSource,'SEC 분기 말');
  c.inp.sbc=true;
  assert.equal(value.baseFlow(c),7);
  c.inp.basis='ni';
  assert.equal(value.baseFlow(c),12);
  Object.assign(c.inp,{g1:0,g2:0,tg:0,r:10});
  close(value.fairPrice(c),12);
  c.netCash=-30;
  close(value.fairPrice(c),9);
  j.financials.quarterly.at(-1).net_cash=null;
  assert.equal(value.context(s,j).cashSource,'Yahoo');
  s.fund.net_cash=null;
  const missing = value.context(s,j);
  assert.equal(value.fairPrice(missing),null);
  assert.ok(value.returns(missing));
});

test('four successive quarters, one currency and positive finite prices required', () => {
  const {s,j} = fixture();
  assert.equal(value.context(s,{}).fcf,16);
  for (const price of [0,-1,'1',NaN,Infinity]) assert.equal(value.context({...s,price},j),null);
  assert.equal(value.context({...s,currency:'KRW'},j),null);
  j.financials.quarterly[2].start='2026-04-03';
  assert.equal(value.context(s,j).sec,false);
  s.fund.quarters[1].date='2025-12-31';
  assert.equal(value.context(s,j).fcf,null);
  j.financials.currency='KRW';
  assert.equal(value.context(s,j),null);
});

test('two-stage DCF matches flat and growing perpetuities, bounds are exact', () => {
  close(value.discounted(100,0,0,0,10),1000);
  close(value.discounted(100,3,3,3,10),103/.07);
  for (const g of [-50,-49.5,-10,0,22,149.5,150]) {
    const target=value.discounted(100,g,g,3,10);
    close(value.reverse(100,target,3,10).growth,g);
  }
  assert.ok(value.reverse(100,0.01,3,10).bound);
  assert.ok(value.reverse(100,1e10,3,10).bound);
  assert.deepEqual(value.reverse(100,-3,3,10),{});
});

test('a bad DCF input does not disable IRR, and vice versa', () => {
  const {c}=fixture();
  Object.assign(c.inp,{years:2,ge:10,exitPe:20});
  const ret=value.returns(c);
  close(ret.price,1.2*1.1*1.1*20);
  close(ret.irr,(Math.sqrt(ret.price/20)-1)*100);
  for (const bad of [{years:0},{years:-2},{years:2.1},{years:NaN},{exitPe:0},{exitPe:NaN},{ge:-100},{ge:1e300}]) {
    const x={...c,inp:{...c.inp,...bad}};
    assert.equal(value.returns(x),null);
    assert.ok(value.fairPrice(x)>0);
  }
  for (const bad of [{r:3},{g1:-100},{g2:-101},{tg:-100},{r:NaN},{g1:1e300}]) {
    const x={...c,inp:{...c.inp,...bad}};
    assert.equal(value.fairPrice(x),null);
    assert.deepEqual(value.returns(x),ret);
  }
});
