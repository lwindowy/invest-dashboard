const test=require('node:test');
const assert=require('node:assert/strict');
const model=require('../site/review-model.js');

const ref=(name,growth,date)=>({name,date,row:{scale:{growth}},group:{demand:name}});
const a={ticker:'A',key:'queue',label:'가 나',name:'Alpha',refs:[ref('x',1,'2026-11-03'),ref('y',30,'2026-11-01')]};
const b={ticker:'B',key:'conditional',label:'가',refs:[ref('x',-8,'2026-11-04')]};
const c={ticker:'C',key:'queue',label:'다',refs:[]};
test('list facets use unique companies and the selected sector, not every occurrence',()=>{
  const filter=opt=>model.filter([c,a,b],opt,['B']);
  assert.deepEqual(filter({sort:'growth'}).list,[a,b,c]);
  assert.deepEqual(filter({sort:'date'}).list,[b,a,c]);
  assert.deepEqual(filter({only:true}).list,[b]);
  assert.deepEqual(filter({query:'가나'}).list,[a]);
  assert.deepEqual(filter({query:'ALPHA'}).list,[a]);
  assert.deepEqual(filter({sector:'x',stage:'queue'}),{all:[a,b],list:[a]});
  assert.deepEqual(filter({sector:'y'}).list,[a]);
  assert.deepEqual(model.reference(a,'y'),a.refs[1]);
  assert.equal(model.question(a,a.refs[1]).idea,'y');
  assert.ok(model.question(c).topic);
  assert.equal(model.label({},c),'C');
});
test('a revenue series must match the issuer and quarter, have a prior year and be consecutive in USD',()=>{
  const rows=Array.from({length:9},(_,i)=>({
    start:new Date(Date.UTC(2024,i*3,1)).toISOString().slice(0,10),
    end:new Date(Date.UTC(2024,i*3+3,0)).toISOString().slice(0,10),revenue:i*300
  }));
  const link='https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=000234&type=10-';
  const read=(quarterly,currency='USD',end=rows.at(-1).end)=>model.history({quarterly,currency,sec_filings:link},end,234);
  for (const [sec_filings,cik] of [[null,234],[link,235],[link,undefined],[link+'&CIK=1',234],
      [link.replace('www.sec.gov','example.org'),234]]) {
    assert.deepEqual(model.history({quarterly:rows,currency:'USD',sec_filings},rows.at(-1).end,cik),[]);
  }
  assert.deepEqual(read(rows),rows.slice(1));
  assert.deepEqual(read(rows,'USD',rows[4].end),rows.slice(0,5));
  assert.deepEqual(read(rows.slice(-4)),[]);
  assert.deepEqual(read(rows,'KRW'),[]);
  assert.deepEqual(read(rows,'USD','2024-01-01'),[]);
  assert.deepEqual(read(rows.filter((_,i)=>i!==6)),[]);
  for (const delta of [{currency:'EUR'},{revenue:null},{revenue:-1},{start:'2024-01-01'}])
    assert.deepEqual(read([...rows.slice(0,-1),{...rows.at(-1),...delta}]),[]);
});
