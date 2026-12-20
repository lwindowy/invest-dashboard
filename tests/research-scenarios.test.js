'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const S=require('../site/research-scenarios.js');
const {assessment}=require('../site/research-book.js');
const {select}=require('../site/industry-scan.js');
const close=(actual,expected,tol=1e-6)=>assert.ok(Math.abs(actual-expected)<tol,actual+' != '+expected);
const eps={mode:'eps',price:100,fpe:25,growth:10,per:25,hurdle:10};
const sales={mode:'sales',price:100,ps:2,margin:10,dilution:0,growth:10,per:20,hurdle:10};
const cloud={mode:'cloud',price:10,cap:1e9,arr:1.5e9,conversion:80,growth:10,gap:5e8,
  equity:50,discount:50,cost:10,other:1e8,margin:10,dilution:2,per:15,hurdle:12};

test('EPS starts at the forward earnings implied by price, without a second dilution haircut',()=>{
  const n=S.calculate({...eps,dilution:60});
  close(n.eps,4*1.1**3);
  close(n.exit,133.1);
  close(n.present,100);
  close(n.total,33.1);
  close(n.annual,10);
  close(n.need,10);
  close(n.double,(Math.cbrt(2)-1)*100);
  assert.equal(n.meets,true);
  assert.equal(S.calculate({...eps,per:24.99}).meets,false);
});
test('sales model discounts for three years of dilution and can reverse-solve the hurdle',()=>{
  const n=S.calculate(sales);
  close(n.exit,133.1);
  close(n.need,10);
  const d=S.calculate({...sales,dilution:10});
  close(d.eps,5);
  close(d.annual,0);
  close(d.need,13.31);
  close(d.double,20);
  const reduced=S.calculate({...sales,dilution:-10});
  assert.ok(reduced.annual>n.annual);
});
test('cloud ramp uses two further growth years, an explicit share issuance and only incremental interest',()=>{
  const x=S.calculate(cloud);
  close(x.sales,1.5e9*.8*1.1**2+1e8,.001);
  close(x.interest,2.5e7);
  close(x.issuePrice,5);
  close(x.newShares,5e7);
  close(x.issue,50);
  close(x.finalShares,1.5e8*1.02**3);
  close(x.profit,x.sales/10-2.5e7);
  close(x.exit,x.profit/x.finalShares*15);
  close(S.calculate({...cloud,margin:x.need}).annual,12);
  close(S.calculate({...cloud,margin:x.double}).total,100);
  close(x.hurdleSales,(10*1.12**3/15*x.finalShares+2.5e7)/.1,.001);
  const funded=S.calculate({...cloud,gap:0});
  const debt=S.calculate({...cloud,equity:0});
  const equity=S.calculate({...cloud,equity:100});
  assert.equal(funded.issue+funded.interest,0);
  assert.equal(debt.issue,0);
  assert.equal(equity.interest,0);
  close(debt.interest,5e7);
  close(equity.issue,100);
});
test('the IREN example reconciles source units and separates the funded programme',()=>{
  const facts=require('../config/operating_evidence.json')['1878848'];
  assert.equal(facts.bridge.service+facts.bridge.lease+facts.bridge.mining,facts.sales);
  const b=S.setup({book:{evidence:facts}},{market_cap:6017387520,price:14.18,fpe:52.5});
  assert.equal(b.mode,'cloud');
  assert.equal(b.gap,6e9);
  const [bear,base,bull]=S.examples(b.mode,b).map(x=>({...b,...x}));
  assert.equal(S.calculate(bear).exit,null);
  close(S.calculate(base).need,21.886,.002);
  close(S.calculate(base).annual,-29.8,.05);
  close(S.calculate({...base,gap:0}).annual,8.8,.05);
  close(S.calculate(bull).annual,48,.05);
});
test('never present a made-up terminal value for a nonpositive EPS or free cash rate',()=>{
  for (const s of [{...sales,margin:-10},{...sales,margin:0},{...cloud,margin:1},{...cloud,conversion:0,other:0}]) {
    const n=S.calculate(s);
    assert.equal(n.exit,null);
    assert.equal(n.present,null);
    assert.equal(n.annual,null);
    assert.equal(n.total,null);
    assert.equal(n.meets,false);
  }
  assert.equal(S.calculate({...cloud,conversion:0,other:0}).need,null);
  close(S.calculate({...sales,margin:0}).need,10);
});
test('reject bad inputs, division by zero and overflow instead of reusing the preceding run',()=>{
  for (const s of [eps,sales,cloud]) {
    for (const k of Object.keys(s)) {
      for (const v of [null,NaN,Infinity,'10',undefined]) assert.equal(S.calculate({...s,[k]:v}),null,k);
    }
  }
  for (const x of [{...eps,price:0},{...eps,fpe:0},{...sales,ps:0},{...sales,hurdle:-1},{...cloud,cap:0},
    {...eps,per:0},{...cloud,discount:100},{...cloud,gap:-1},{...cloud,equity:101},{...sales,dilution:-26},
    {...eps,price:Number.MAX_VALUE},{...cloud,conversion:101},{...eps,growth:301}]) assert.equal(S.calculate(x),null);
});
test('unpriced and negative-profit issuers default to sales without guessing a forward multiple',()=>{
  const x=S.setup({book:{ttm:{net_income:-20,ps:6.2}}},{ps:6.3,fpe:12});
  assert.equal(x.mode,'sales');
  assert.equal(x.ps,6.2);
  assert.equal(S.setup({},{}).mode,'sales');
  assert.equal(S.setup({},{fpe:12}).mode,'eps');
  assert.equal(S.setup({book:{evidence:{bridge:{contractFloor:1,capexPlan:1,committed:1}}}},{fpe:20}).mode,'eps');
  assert.equal(S.examples('eps',{fpe:1000})[1].per,250);
});
test('distinguish prior misses from frame gaps, negative cash from missing cash, and fragility from coverage',()=>{
  const sample=(t,growthPass,clue,n=8)=>({t,growthPass,signal:'turn',status:'other',financial:{},value:{},
    book:{trigger:'전환',clue,checks:{clear:Array(n).fill('x'),missing:n<8?['?']:[],fail:[]}}});
  const rows=[sample('B',false,'sensitive'),sample('A',null,'stable'),sample('C',true),sample('D',true,null,5)];
  function choose(proof) {
    return select(rows,{mode:'early',proof,sort:'default'},[],new Map()).list.map(r=>r.t);
  }
  assert.deepEqual(choose('new'),['B']);
  assert.deepEqual(choose('pending'),['A']);
  assert.deepEqual(choose('relative'),['A','B']);
  assert.deepEqual(choose('stable'),['A']);
  assert.deepEqual(choose('unknown'),['D']);
  assert.deepEqual(choose(''),['A','B','C','D']);
  assert.match(assessment({book:{ttm:{fcf:100,afterSbc:-10}}}).concern,/주식보상/);
  assert.equal(assessment({book:{ttm:{}}}).concern,'');
  assert.match(assessment({book:{relative:{ps:{gap:30},pe:{gap:-10}}}}).concern,/후행 PER/);
});

test('finance follows new filings and counts a multi-item amendment once',()=>{
  const filing={date:'2026-12-15',acc:'0000000001-26-000008',form:'8-K/A'};
  const r={end:'2026-09-30',management:{events:[{...filing,codes:['2.03'],items:['채무 발생']}]},
    book:{events:[{...filing,codes:['4.01'],names:['감사인 변경']}]}};
  assert.match(assessment(r).next,/1건.*8-K\/A.*채무 발생·감사인 변경.*차입/);
  assert.equal(assessment({...r,end:filing.date}).next,'');
});
