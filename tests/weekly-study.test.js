'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const W=require('../site/weekly-study.js');

const sunday='2026-12-20', monday='2026-12-21';
const event=(cik=1,kind='study',date=sunday)=>({
  ticker:'T'+cik,cik,name:'Company '+cik,acc:'0000000001-26-123456',end:'2026-09-30',
  date,kind,reason:'과거 공시 확인',question:'고객 지출 변화는?',due:kind==='done'?null:monday
});
const zero={date:sunday,kind:'none',reason:'근거가 부족함'};
function memory(value=null) {
  const m={getItem(k){assert.equal(k,W.key);return value;},
    setItem(k,v){assert.equal(k,W.key);value=v;},
    add(e){W.append(e,W.read(m),m);},
    events(){return W.read(m).events;}};
  return m;
}

test('do not equate old, disconnected, failed or paused reviews with an informed zero',()=>{
  const completed={date:sunday,results:['정성 검토','조건부 검토','보류','자료 부족'].map(status=>({status}))};
  const state=(overrides={})=>W.publicState({discoveries:[],dailyReview:{...completed,...overrides}},sunday);
  assert.equal(state(),'complete');
  assert.equal(W.publicState({dailyReview:completed},sunday),'disconnected');
  assert.equal(state({paused:'중단'}),'paused');
  assert.equal(state({date:'2026-12-19'}),'waiting');
  for (const results of [[],{},'x',null]) assert.equal(state({results}),'waiting');
  for (const bad of [null,{}, {status:'수집 실패'}]) assert.equal(state({results:[...completed.results,bad]}),'partial');
});

test('choose at most three distinct issuers, retain reasons and make room through hold or completion',()=>{
  const db=memory();
  [event(),event(2),event(3),{...event(),ticker:'T.A'}].forEach(db.add);
  assert.throws(()=>db.add(event(4)),/limit/);
  assert.throws(()=>db.add(zero),/occupied/);
  assert.equal(db.events().length,4);
  db.add(event(2,'hold'));
  db.add(event(4));
  db.add(event(1,'done'));
  const s=W.summary(db.events(),sunday);
  assert.deepEqual(s.study.map(x=>x.cik),[3,4]);
  assert.deepEqual(s.held.map(x=>x.cik),[2]);
  assert.deepEqual(s.next.map(x=>x.cik),[2,3,4]);
  assert.equal(s.zero,null);
  assert.equal(db.events().length,7);
});

test('zero must be explicit and is superseded by studying even if the issuer is later held',()=>{
  const db=memory();
  db.add(event(2,'hold'));db.add(zero);
  assert.deepEqual(W.summary(db.events(),sunday).zero,zero);
  db.add(event());db.add(event(1,'hold'));
  assert.equal(W.summary(db.events(),sunday).zero,null);
  db.add(zero);
  assert.equal(W.summary(db.events(),monday).zero,null);
});

test('the week changes on Monday, outstanding questions and original filing context survive',()=>{
  assert.equal(W.week('2027-01-01'),'2026-12-28');
  assert.equal(W.week(sunday),'2026-12-14');
  assert.equal(W.week(monday),monday);
  const db=memory();
  [event(),event(2,'hold'),event(3),event(4)].forEach(db.add);
  assert.equal(W.summary(db.events(),sunday).due.length,0);
  const next=W.summary(db.events(),monday);
  assert.equal(next.study.length,0);
  assert.equal(next.due.length,4);
  db.add(event(2,'done',monday));
  db.add(event(5,'study',monday));
  assert.equal(W.summary(db.events(),monday).due.some(x=>x.cik===2),false);
  assert.equal(W.summary(db.events(),sunday).study.length,3);
  for (const field of ['ticker','cik','acc','end'])
    assert.equal(W.exact(event(),{...event(),[field]:null}),false);
  assert.equal(W.exact(event(),event()),true);
});

test('a reminder uses a saved date then a confirmed upcoming date then next Monday',()=>{
  assert.deepEqual(W.schedule(sunday,monday,sunday),{due:sunday,source:'prior'});
  assert.deepEqual(W.schedule(sunday,monday,'2026-12-19'),{due:monday,source:'earnings'});
  assert.deepEqual(W.schedule(sunday,'2026-02-29'),{due:monday,source:'suggestion'});
  assert.deepEqual(W.schedule(monday,sunday),{due:'2026-12-28',source:'suggestion'});
});

test('invalid identities, timestamps, prices, unknown fields or chronological regressions never overwrite records',()=>{
  const db=memory();
  const quote={...event(),asof:'2026-12-18',price:150,fpe:25,median:29};
  db.add(quote);
  for (const patch of [{end:'2026-02-29'},{end:monday},{acc:'a'},{name:''},{ticker:'<script>'},
    {cik:'1'},{kind:'approved'},{kind:['study']},{kind:'done'},{question:' '},{reason:'a'.repeat(601)},
    {date:'2026-12-19'},{due:'2026-12-19'},{due:null},{asof:monday},{price:0},{fpe:-1},
    {median:Infinity},{asof:null},{extra:true}])
    assert.throws(()=>db.add({...quote,...patch}),/format/);
  assert.deepEqual(db.events(),[quote]);
});

test('backup imports complete missing weeks only and refuses invalid or future data',()=>{
  const db=memory(), origin=memory();
  db.add(event(1));
  origin.add(event(2));
  origin.add(event(3,'hold',monday));
  const backup=W.backup(W.read(origin)), before=W.read(db);
  assert.throws(()=>W.merge(backup,before,sunday),/future/);
  const parsed=W.merge(backup,before,monday);
  assert.deepEqual([parsed.added,parsed.skipped],[1,1]);
  assert.equal(db.events().length,1);
  W.write(parsed.events,before.raw,db);
  assert.deepEqual(db.events(),[event(1),event(3,'hold',monday)]);
  assert.equal(W.merge(backup,W.read(db),monday).added,0);
  for (const patch of [{version:2},{format:'other'},{events:[]},{events:[{}]},{more:true}])
    assert.throws(()=>W.merge(JSON.stringify({...JSON.parse(backup),...patch}),before,monday),/format/);
});

test('malformed storage, quota, silently ignored writes or concurrent edits never claim success',()=>{
  const db=memory('not JSON');
  assert.equal(W.read(db).error,true);
  assert.throws(()=>db.add(event()),/blocked/);
  assert.throws(()=>W.backup(W.read(db)),/empty/);
  assert.equal(db.getItem(W.key),'not JSON');
  const other=memory(), stale=W.read(other);
  other.add(event(2));
  assert.throws(()=>W.append(event(),stale,other),/changed/);
  other.setItem=()=>{throw Error('quota');};
  assert.throws(()=>other.add(event()),/quota/);
  other.setItem=()=>{};
  assert.throws(()=>other.add(event()),/blocked/);
  assert.deepEqual(other.events(),[event(2)]);
});
