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

test('research quotes survive a missing screener, peers need distinct verified issuers and the same date',()=>{
  const quotes=Object.fromEntries(['A','B','C','D','E'].map((ticker,i)=>[ticker,
    {ticker,cik:i+1,price:10,ps:i+1,fpe:12+i,asof:'2026-12-18'}]));
  const target={...item,peers:['B','C','D','E'],peerIds:{B:2,C:3,D:4,E:5}};
  const snapshot={...data,reviewPrices:{day:data.reviewDay,quotes,targets:{A:target}}};
  const desk=make([]);
  assert.equal(desk.prices(snapshot,item).psMedian,3.5);
  assert.match(desk.priceCard(snapshot,item),/\$10/);
  quotes.E.cik=3;
  target.peerIds.E=3;
  quotes.D.stale=true;
  quotes.B.asof='2026-12-19';
  const p=desk.prices(snapshot,item);
  assert.deepEqual(p.peers,['C']);
  assert.equal(p.psMedian,null);
  for(const delta of [{cik:10},{acc:'wrong'},{end:'2025-12-31'}]){
    assert.equal(desk.prices(snapshot,{...item,...delta}),null);
  }
  quotes.A.stale=true;
  assert.equal(desk.priceState(snapshot,item),'missing');
  assert.match(desk.priceCard(snapshot,item),/이전 주가/);
});

test('basic shares bridge, diluted shares and prior cash flows remain separate',()=>{
  const desk=make([]);
  assert.ok(Math.abs(desk.perShare(20,10)-100*(1.2/1.1-1))<1e-9);
  for (const shares of [null,undefined,-100,NaN]) assert.equal(desk.perShare(20,shares),null);
  const q={cik:1,topic:'topic',title:'check',idea:'idea',risk:'risk',next:'test'};
  const flows={start:'2026-01-01',end:item.end,cash:15,capex:3,fcf:12,prior:{start:'2025-01-01',end:'2025-09-30',fcf:8}};
  const issuerResearch={A:{...item,question:q,capital:{flows,dilutedChange:5}}};
  const [entry]=desk.entries({...data,issuerResearch});
  const ref=entry.refs[0];
  const model=require('../site/review-model.js');
  assert.equal(model.question(entry,ref).title,'check');
  const html=desk.card(data,entry,ref);
  assert.match(html,/희석 주식 수 변화/);
  assert.match(html,/전년 동기 현금흐름/);
  assert.match(html,/4 늘었습니다/);
  for(const change of [{cik:2},{acc:'changed'},{end:'2025-09-30'}]){
    const [other]=desk.entries({...data,issuerResearch:{A:{...issuerResearch.A,...change}}});
    assert.equal(other.research,null);
    assert.notEqual(model.question(other,ref).title,'check');
  }
});


test('a translated excerpt stays tied to the selected filing and the day it was reviewed',()=>{
  const desk=make([]);
  const source={cik:1,url:'https://www.sec.gov/Archives/edgar/data/1/000000000126123456/test.htm',
    filed:'2026-02-01',text:'Customer sales',summary:'검증한 공시',field:'customer'};
  const annual={url:source.url,filed:source.filed,checks:{customer:source.text}};
  const issuer={...item,research:{...item,evidence:source}};
  const ref={date:'2026-12-19',row:{...row,annual}};
  assert.equal(desk.disclosure(issuer,ref),source);
  assert.equal(desk.disclosure(issuer,{...ref,date:'2025-12-19'}),null);
  for (const patch of [{acc:'other'},{cik:2},{end:'2026-12-30'}])
    assert.equal(desk.disclosure({...issuer,...patch},ref),null);
  for (const patch of [{url:'javascript:example'},{filed:'2026-01-01'},{checks:{customer:'Changed'}}])
    assert.equal(desk.disclosure(issuer,{...ref,row:{...row,annual:{...annual,...patch}}}),null);
});

test('quarterly amounts and the buyer panel distinguish recognized sales and industry spending',()=>{
  const desk=make([]), ref={date:'2026-12-19',row};
  const research={...item,income:{sales:20,base:15,op:2,old:4},
    spending:{period:'2026-09',fetched:'2026-12-15',rows:[1,2,3,4,5].map(i=>({ticker:'X'+i,now:50,before:20}))}};
  const html=()=>desk.card(data,{...item,research},ref);
  assert.match(html(),/매출이 늘었지만 영업이익은 감소/);
  assert.match(html(),/클라우드 5사 설비투자/);
  assert.match(html(),/지급한 금액은 확인되지 않습니다/);
  research.spending.rows.pop();
  assert.doesNotMatch(html(),/클라우드 5사 설비투자/);
});
