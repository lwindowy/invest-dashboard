const test = require('node:test');
const assert = require('node:assert/strict');
const create = require('../site/review-desk.js');

const make = rows=>create({
  esc:v=>String(v??'').replace(/</g,'&lt;'),fmt:String,money:String,signed:String,
  getScreen:()=>({rows}),hypothesisButton:()=>'',impliedGrowth:()=>0,
  peerPrice:(group,own,byTicker)=>({count:group.members.filter(m=>byTicker[m.symbol] && byTicker[m.symbol]!==own).length})
});
const item={ticker:'A',acc:'0000000001-26-123456',cik:1,end:'2026-09-30'};
const row={...item,status:'정성 검토',scale:{end:'2026-09-30'}};
const data={reviewDay:'2026-12-20',dailyReview:{queue:[item],bySector:{a:{date:'2026-12-07', results:[row]}}},
  industry:{groups:{test:{rows:[{name:'test',members:['A','B','B','C','D'].map(symbol=>({symbol}))}]}}}};
test('only identical accession, issuer, period and status may share evidence',()=>{
  const desk=make([]);
  const batch=results=>({date:'2026-12-20',results});
  const bad=[{cik:2},{status:'조건부 검토'},{acc:'new'},{ticker:'other'},{scale:{end:'2026-06-30'}}];
  const d={dailyReview:{queue:[item],conditional:[item],bySector:{
    other:batch(bad.map(x=>({...row,...x}))),valid:batch([row]),second:batch([row])}}};
  const found=desk.entries(d);
  assert.equal(found.length,1);
  assert.deepEqual(found[0].refs.map(x=>x.name),['valid','second']);
  d.dailyReview.bySector={};
  d.dailyReview.notes={[item.acc]:{...row,sector:'old'}};
  assert.deepEqual(desk.entries(d)[0].refs.map(x=>x.name),['old']);
  assert.deepEqual(desk.entries({}),[]);
});
test('filter stale, future, different dates and identical company from price sample',()=>{
  const rows=['A','B','C','D'].map(ticker=>({ticker,asof:'2026-12-18',fpe:10}));
  const desk=make(rows);
  assert.equal(desk.prices(data,item).count,3);
  rows[3].stale=true;
  rows[2].asof='2026-12-19';
  assert.deepEqual(desk.prices(data,item).peers,['B']);
  for(const date of ['2026-12-21','2026-12-12','bad',undefined]){
    rows[0].asof=date;
    assert.equal(desk.prices(data,item),null);
  }
});
test('no untrusted or late filing links, markup and invalid comment IDs',()=>{
  const desk=make([]);
  const old={filed:'2026-02-10',url:'https://www.sec.gov/Archives/edgar/data/1/000000000126000001/form.htm',
    checks:{execution:'<img src=x>'}};
  const render=annual=>desk.card(data,item,{date:'2026-12-19',row:{...row,annual,
    hn:{topics:{가격:1},links:{가격:'evil#1'}}}});
  assert.match(render(old),/&lt;img/);
  assert.doesNotMatch(render(old),/<img|news.ycombinator/);
  for (const change of [{filed:'2026-12-21'},{url:'javascript:bad'},{url:old.url.replace('/1/','/2/')}])
    assert.doesNotMatch(render({...old,...change}),/form.htm|&lt;img|javascript/);
});

test('legacy queue requires a unique SEC listing, filing, issuer and period before enabling notes',()=>{
  const legacy={ticker:item.ticker,acc:item.acc};
  const listing={t:item.ticker,cik:1,name:'Issuer A',end:item.end,acc:item.acc};
  const resolve=(rows,extra={})=>make([]).entries({dailyReview:{
    queue:[legacy],bySector:{one:{results:[{...row,...extra}]}}
  }},rows)[0];
  const identified=resolve([listing]);
  assert.equal(identified.name,listing.name);
  assert.equal(identified.cik,1);
  assert.equal(identified.end,item.end);
  for (const change of [{t:'B'},{acc:'other'},{cik:0},{cik:2},{end:'2025-12-01'}])
    assert.equal(resolve([{...listing,...change}]).cik,undefined);
  assert.equal(resolve([listing,listing]).cik,undefined);
  assert.equal(resolve([listing],{annual:{url:'https://www.sec.gov/Archives/edgar/data/2/000000000226000001/form.htm'}}).cik,undefined);
  assert.equal(resolve([listing],{scale:{}}).cik,undefined);
  assert.deepEqual(legacy,{ticker:item.ticker,acc:item.acc});
});
