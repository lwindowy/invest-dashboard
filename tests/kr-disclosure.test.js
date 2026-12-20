const test=require('node:test');
const assert=require('node:assert/strict');
const {reference,check}=require('../site/kr-disclosure.js');
const through='2025-01-08';
function example(){
  const dart={rcept_no:'20250103000001',rcept_dt:'20250103',report_nm:'테스트 보고서',
    corp_code:'00126380',stock_code:'005930',corp_cls:'Y'};
  const krx=['traded','closed','closed','suspended','traded','traded'].map((status,i)=>({
    date:'2025-01-0'+(3+i),status,code:dart.stock_code,market:'KOSPI',
    corp_code:dart.corp_code,close:status==='traded'?100+i:null}));
  return {dart,krx};
}
test('skip receipt day, weekend and suspension even when unsorted',()=>{
  const d=example();
  d.krx.reverse();
  const r=check(d,through);
  assert.deepEqual([r.filed,r.date,r.price,r.closed,r.suspended],['2025-01-03','2025-01-07',104,2,1]);
});
test('no filling gaps or missing close with the next observation',()=>{
  for (const price of [0,-1,null,'100',Infinity]){
    const d=example();
    d.krx[4].close=price;
    assert.match(check(d,through).error,/종가/);
  }
  const d=example();
  d.krx.splice(2,1);
  assert.match(check(d,through).error,/누락/);
});
test('ambiguous, changed or delisted security cannot match',()=>{
  for (const change of [{code:'005935'},{market:'KOSDAQ'},{corp_code:'00000002'},{status:'delisted'},{status:'unknown'}]){
    const d=example();
    Object.assign(d.krx[3],change);
    assert.ok(check(d,through).error);
  }
  const d=example();
  d.krx.push(d.krx[4]);
  assert.match(check(d,through).error,/중복/);
});
test('cutoff excludes future filings and prices',()=>{
  assert.ok(check(example(),'2025-01-06').error);
  assert.ok(check(example(),'2025-01-02').error);
  const d=example();
  d.dart.rcept_no='20250104000001';
  assert.ok(check(d,through).error);
});
test('correction uses its own date',()=>{
  const d=example();
  Object.assign(d.dart,{report_nm:'[정정] 테스트 보고서',rcept_dt:'20250107',rcept_no:'20250107000001'});
  assert.equal(check(d,through).date,'2025-01-08');
});
test('use the public date when the receipt number was assigned earlier',()=>{
  const d=example();
  d.dart.rcept_no='20250102000001';
  assert.equal(check(d,through).filed,'2025-01-03');
  d.dart.rcept_no='20241301000001';
  assert.ok(check(d,through).error);
  d.dart.rcept_no='20250102000001';
  d.dart.corp_code='00164779';
  for (const r of d.krx) r.corp_code=d.dart.corp_code;
  assert.ok(check(d,through).error);
});
test('reject invalid date and different security',()=>{
  for(const fields of [{rcept_dt:'20250230',rcept_no:'20250230000001'},{stock_code:'005935'},{corp_cls:'K'}]){
    const d=example();
    Object.assign(d.dart,fields);
    assert.ok(check(d,'2025-03-01').error);
  }
});
test('reference only within the chart range with a valid next quote',()=>{
  const chart={dates:['2025-01-03','2025-01-06','2025-01-07'],close:[5,6,7]};
  assert.deepEqual(reference(chart,'2025-01-03',through),{date:'2025-01-06',price:6});
  for(const date of ['2025-01-02','2025-01-07','2025-01-09','']) assert.ok(reference(chart,date,through).error);
  chart.close[1]=null;
  assert.ok(reference(chart,'2025-01-03',through).error);
  assert.ok(reference(null,'2025-01-03',through).error);
});

test('choose issuer explicitly and flag a price or date difference',()=>{
  const {compare}=require('../site/kr-disclosure.js');
  const d=example();
  d.dart.corp_code='00164779';
  d.dart.stock_code='000660';
  for (const row of d.krx) Object.assign(row,{corp_code:d.dart.corp_code,code:d.dart.stock_code});
  assert.ok(check(d,through).error);
  const valid=check(d,through,'000660.KS');
  const c={dates:['2025-01-03','2025-01-07'],close:[100,104]};
  assert.equal(compare(valid,c,through).status,'match');
  c.close[1]=110;
  assert.equal(compare(valid,c,through).status,'price');
  c.dates[1]='2025-01-06';
  assert.equal(compare(valid,c,through).status,'date');
  c.dates[1]=c.dates[0];
  assert.ok(compare(valid,c,through).error);
});
