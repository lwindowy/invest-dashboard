'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const management=require('../site/management-review.js');

const ui=management.create({
  esc:String,
  fmt:n=>Number.isFinite(n)?String(n):'미확인',
  pct:n=>Number.isFinite(n)?n.toFixed(1)+'%':'미확인',
  external:(url,label)=>label,
  li:(key,value)=>key+' '+value
});

test('a period counts only once and unresolved releases have no numerical verdict',()=>{
  const a={issued:'2024-02-01',end:'2024-12-31',linked:true,low:100,high:120,actual:96,state:'below',
    revisions:[{issued:'2024-06-01',linked:true,low:90,high:100,delta:-15,state:'inside'}]};
  const pending={issued:'2026-11-01',end:'2026-12-31',linked:true,low:130,high:140,state:'pending'};
  const unresolved={...a,linked:false,revisions:[],state:'above'};
  const r={t:'TEST',cik:1,annualOutlooks:[a,pending],outlooks:[unresolved],
    execution:{year:{n:1,inside:0,above:0,below:1,cuts:1,rescued:1,pending:1,bias:-12.73,mae:12.73}}};
  const rows=management.exportData([r]);
  assert.deepEqual(rows.map(row=>row.at(-1)),['제외','포함','제외','제외']);
  assert.deepEqual(rows.map(row=>row[16]),['상단 초과','하단 미달','범위 안','기한 전']);
  const html=ui.outlooks(r);
  assert.match(html,/연도별 전망/);
  assert.match(html,/하단 충족.*0 \/ 1건/);
  assert.match(html,/원문 미대조 1건/);
  assert.doesNotMatch(html,/NaN|undefined|Infinity/);
});

test('per-share growth never mixes observations or attributes rounding to an issuance',()=>{
  const row={growth:20,end:'2026-09-30',financial:{dilution:-2},book:{current:{perShare:17}}};
  assert.equal(ui.ownership(row),'');
  row.book.current.dilution=3;
  assert.match(ui.ownership(row),/주식 수 증가/);
  row.financial.perShare=20.01;
  assert.match(ui.ownership(row),/비슷/);
  row.financial.perShare=22.5;
  assert.match(ui.ownership(row),/주식 수 감소/);
  assert.equal(ui.capital({book:{years:[{},{}],owner:{sbc:0}}}),'');
});
