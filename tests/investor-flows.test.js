const test=require('node:test');
const assert=require('node:assert/strict');
const {parse,decode}=require('../site/investor-flows.js');
const today='2026-12-19';
const simple='날짜,종목코드,외국인순매수,기관순매수\r\n';
const full='일자,기관합계,기타법인,개인,외국인합계,전체\n';
const sample='2026/12/18,"-1,230",0,1200,30,0';
const read=text=>parse(text,'005930.csv',today);

test('read signed quantities and balance all investor types',()=>{
  const [r]=read(decode(new TextEncoder().encode('\ufeff'+full+sample)));
  assert.equal(r.coded,false);
  assert.equal(r.full,true);
  assert.deepEqual(r.totals,[{n:1,start:'2026-12-18',foreign:30,institution:-1230}]);
  assert.throws(()=>read(full+sample.replace('1200','1201')), /합계/);
  assert.throws(()=>parse(full+sample,'파일.csv',today), /파일명/);
  assert.throws(()=>read(simple+'20261218,000660,1,2'), /코드/);
});

test('calculate per issuer over observed dates, keeping zero distinct from missing',()=>{
  const [a,b]=parse(simple+'20261217,005930,10,0\n20261214,000660,3,-4\n2026.12.18,005930,-6,+2','all.csv',today);
  assert.equal(a.totals[1].n,2);
  assert.equal(a.totals[1].foreign,4);
  assert.equal(a.totals[1].institution,2);
  assert.equal(a.rows[0].date,'2026-12-18');
  assert.equal(b.totals[0].foreign,3);
  for (const tail of ['20261218,005930,,2','20261218,005930,-,0','20261218,005930,1.2,2',
    '20261218,005930,"1,00",2','20261218,005930,"100,2','20261218,005930,=5,2',
    '20261219,005930,0,0','20261221,005930,0,0','20260230,005930,0,0']) {
    assert.throws(()=>read(simple+tail));
  }
});

test('prevent duplicate or ambiguous dates, units and ticker names',()=>{
  assert.throws(()=>read(full+sample+'\n'+sample.replaceAll('/','-')),/중복/);
  assert.throws(()=>read('기관합계,'+full+'3,'+sample),/열 이름/);
  assert.throws(()=>read('거래대금,'+full+'3,'+sample),/단위/);
  assert.throws(()=>read('종목명,'+full+'SK하이닉스,'+sample),/회사/);
});

test('only the last five and twenty supplied dates enter period sums',()=>{
  const dates=Array.from({length:30},(_,i)=>new Date(Date.UTC(2026,8,i+1))).filter(d=>![0,6].includes(d.getUTCDay()));
  const data=dates.map((d,i)=>d.toISOString().slice(0,10)+',005930,1,'+i);
  const [r]=read(simple+data.join('\n'));
  assert.deepEqual(r.totals.map(v=>v.foreign),[1,5,20]);
  assert.equal(r.totals[2].institution,dates.slice(-20).reduce((n,d)=>n+dates.indexOf(d),0));
});
