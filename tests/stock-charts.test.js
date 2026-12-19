const test=require('node:test');
const assert=require('node:assert/strict');
const charts=require('../site/stock-charts.js');
const a={dates:['2026-12-04','2026-12-07','2026-12-08','2026-12-09'],close:[200,20,40,30]};
const b={dates:['2026-12-07','2026-12-09','2026-12-10'],close:[40,30,20]};

test('relative performance uses a common base and end rather than different windows',()=>{
  const r=charts.align([a,b]);
  assert.deepEqual(r.dates,['2026-12-07','2026-12-09']);
  assert.deepEqual(r.values,[[100,150],[100,75]]);
  assert.equal(charts.align([a,b,{...b,close:[40,0,20]}]),null);
});

test('invalid quotes, missing input, duplicate dates and non-overlap never imply a flat return',()=>{
  assert.equal(charts.align([a,null]),null);
  assert.deepEqual(charts.observations({...b,close:[null,0,Infinity]}),[]);
  assert.deepEqual(charts.observations({...b,dates:['2026-12-09','2026-12-09','2026-12-10']}),[]);
  assert.deepEqual(charts.observations({...b,dates:['2026-02-30','2026-12-09','2026-12-10']}),[]);
  assert.deepEqual(charts.observations({...b,close:[10]}),[]);
  assert.equal(charts.align([a,{dates:['2026-01-01','2026-01-02'],close:[1,2]}]),null);
  const flat={...b,close:[1,1,1]};
  assert.deepEqual(charts.align([flat,flat]).values,[[100,100,100],[100,100,100]]);
});
