'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const screen=require('../site/industry-scan.js');
const rows=[
  {t:'ONE',name:'One',themes:[0,1],industry:'IT',sic:'7372',growth:28,growthPass:true,status:'incomplete',
    value:{cheap:true,gap:22,group:'칩 설계'},financial:{opMargin:20}},
  {t:'TWO',name:'Two',themes:[1],industry:'IT',growth:25,growthPass:true,status:'risk',
    value:{cheap:true,gap:45},financial:{},quarterValue:{gap:35}},
  {t:'THREE',name:'Three',themes:[0],industry:'식품',growth:31,growthPass:true,status:'other',
    value:{},financial:{},quarterValue:{gap:40}},
  {t:'FOUR',name:'Four',themes:[],industry:'IT',growth:9,growthPass:false,status:'other',
    value:{cheap:false,gap:-3},financial:{opMargin:12}}
];
function select(extra) {
  return screen.select(rows,{mode:'both',sort:'default',...extra},['TWO'],new Map([['TWO','둘째 기업']]));
}
test('intersections, provisional sales matches and incomplete coverage are separate',()=>{
  assert.deepEqual(select().counts,{both:2,sales:2,growth:3,priced:3,all:4});
  assert.deepEqual(select({scope:'theme:0'}).list,[rows[0]]);
  assert.deepEqual(select({mode:'sales',scope:'theme:0'}).list,[rows[2]]);
  assert.deepEqual(select({scope:'IT',kept:true}).list,[rows[1]]);
  assert.equal(select({scope:'식품'}).list.length,0);
});
test('matches a local name, sector label or SEC code and sorts missing values last',()=>{
  assert.deepEqual(select({query:'둘째기업'}).list,[rows[1]]);
  assert.deepEqual(select({query:'칩설계'}).list,[rows[0]]);
  assert.deepEqual(select({query:'7372'}).list,[rows[0]]);
  assert.deepEqual(select({sort:'discount'}).list,[rows[1],rows[0]]);
  assert.deepEqual(select({mode:'all',sort:'margin'}).list.slice(0,2),[rows[0],rows[3]]);
});
test('negative changes, missing valuation and the 3-year doubling hurdle',()=>{
  const base=screen.scenario(15,15,0);
  assert.equal(base.total,0);
  assert.ok(Math.abs(base.double-25.9921)<.001);
  assert.equal(screen.scenario(15,30,0).double,0);
  assert.ok(Math.abs(screen.scenario(20,10,-10).total+63.55)<.001);
  for (const bad of [null,undefined,0,-1,NaN,Infinity]) {
    assert.equal(screen.scenario(bad,15,1),null);
    assert.equal(screen.scenario(15,bad,1),null);
  }
  assert.equal(screen.scenario(15,15,-100),null);
});
test('old or incomplete data never displays a fresh qualitative review',()=>{
  assert.equal(screen.status({status:'research'},false),'갱신 대기');
  assert.equal(screen.status(rows[0],true),'근거 보완');
  assert.equal(screen.status(rows[1],true),'위험 점검');
  assert.equal(screen.status(rows[2],true),'PER 비교 대기');
});

test('prospective results hide early returns and separate misses from missing observations',()=>{
  const base={ticker:'TEST',end:'2026-09-30',due:'2027-12-20',sales:100,peers:[],risks:[],missing:[]};
  const log={samples:{a:{...base,cheap:true},b:{...base,cheap:false},c:{...base,cheap:false}},
    outcomes:{a:{sales:0},b:{sales:200}}};
  const before=screen.observation(log,'2027-12-19');
  assert.equal(before.cheap.observed,0);
  assert.equal(before.rows[0][23],undefined);
  const after=screen.observation(log,'2027-12-20');
  assert.deepEqual(after.cheap,{total:1,due:1,observed:1,doubled:0});
  assert.deepEqual(after.other,{total:2,due:2,observed:1,doubled:1});
  assert.deepEqual(after.misses,['TEST 2026-09-30']);
});
