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
  assert.deepEqual(select().counts,{both:2,early:0,sales:2,demand:0,growth:3,priced:3,all:4});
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

test('product search and change-of-business filter retain operating overlaps once',()=>{
  const found={...rows[0],signal:'turn',book:{mix:{name:'Hosting'},drivers:{lines:[{name:'Cloud service'}]}}};
  const secondary={...rows[1],signal:'mix'};
  const subset=opts=>screen.select([found,secondary],{mode:'early',signal:'mix',...opts},[],new Map());
  assert.deepEqual(subset({}).list,[found,secondary]);
  assert.deepEqual(subset({query:'Cloudservice'}).list,[found]);
  assert.deepEqual(subset({signal:'turn'}).list,[found]);
});

test('price readiness, failed conditions and qualifying rows are separate',()=>{
  const input=rows.slice(0,3).map((r,i)=>({...r,signal:'scale',book:{checks:{clear:Array(8)},
    priceChecks:{missing:i===0?['PS']:[]},clue:i===1?'stable':null}}));
  const find=proof=>screen.select(input,{mode:'early',proof},[],new Map());
  assert.equal(find('').compared,2);
  assert.equal(find('').clear,3);
  assert.deepEqual(find('unpriced').list,[input[0]]);
  assert.deepEqual(find('relative').list,[input[1]]);
  assert.deepEqual(find('below').list,[input[2]]);
});

test('forward 3-year capture keeps initially unflagged issuers and withholds early outcomes',()=>{
  const {forward}=require('../site/inflection-study.js');
  const day='2026-12-19', due='2029-12-19';
  const initial={day,due,ticker:'X',sales:100,growth:false,signal:null};
  const repeat={day:'2027-01-20'}, after={day:'2029-11-28',sales:200,op:4};
  const log={firstLook:{1:{...initial,growth:true},2:initial,3:initial,4:initial,5:initial,
      6:{...initial,day:'2030-01-03'}},
    firstReturn:{2:repeat,3:repeat},firstDetection:{2:{day:'2027-03-12',signal:'turn'}},
    thirdYear:{1:after,2:after,3:after,4:{...after,sales:0},5:{...after,day:'2029-12-20'}}};
  assert.equal(forward({},day).rows.length,0);
  assert.equal(forward(log,day).reviewed,0);
  assert.equal(forward(log,'2027-01-24').later,0);
  const before=forward(log,'2029-12-18');
  assert.equal(before.rows.length,5);
  assert.equal(before.later,1);
  assert.equal(before.known,0);
  assert.ok(before.rows.every(r=>r[25]===undefined&&r.at(-1)==='관찰 중'));
  const result=forward(log,due);
  assert.deepEqual(result.totals,{both:0,growth:1,early:0,neither:4});
  assert.equal(result.reviewed,2);
  assert.equal(result.due,5);
  assert.equal(result.known,4);
  assert.equal(result.doubled,3);
  assert.equal(result.initialWins,1);
  assert.equal(result.laterWins,1);
  assert.equal(result.rows[3][25],0);
  assert.equal(result.rows[3].length,28);
  assert.equal(result.rows[3].at(-1),'미달');
  assert.equal(result.rows[4].at(-1),'미확인');
  assert.equal(forward(log,'2029-12-20').doubled,4);
});
test('paired customer balances filter excludes missing issuers and preserves negative gaps',()=>{
  const sample=rows.map((r,i)=>i===3?r:{...r,demand:{gap:[-5,12,57][i]}});
  const result=screen.select(sample,{mode:'demand',scope:'IT',sort:'demand'},[],new Map());
  assert.deepEqual(result.list.map(r=>r.t),['TWO','ONE']);
  assert.equal(result.counts.all,3);
});
