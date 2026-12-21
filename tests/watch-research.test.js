const test=require('node:test');
const assert=require('node:assert/strict');
const create=require('../site/watch-research.js');
global.DashboardUI={icon:()=>''};
const esc=v=>String(v??'').replaceAll('&','&amp;').replaceAll('"','&quot;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const research=create({esc,fmt:String,money:(v)=>v==null?'–':String(v),signed:String});
const t='SAMPLE', stamp='2026-12-21T16:00:00+09:00';
const row={ticker:t,market:'us',name:'company',price:null,error:true};

function snapshot() {
  const item={ticker:t,market:'us',started:'2026-12-20T07:00:00Z',deadline:stamp,
    report:{state:'waiting',coverage:{quarter:false},financial:{}}};
  const data={watchResearch:{version:1,items:{[t]:item}},generated_at:stamp,watchlist:{us:[row],kr:[]}};
  return {data,item};
}
test('only matching market and ticker on a supported report restore a missing price',()=>{
  const {data,item}=snapshot();
  assert.ok(research.withoutQuotes(data));
  assert.equal(research.card(data,{...row,market:'kr'},true),'');
  assert.equal(research.card(data,{...row,ticker:'constructor'},true),'');
  assert.equal(research.queue(data,[],true),'');
  assert.match(research.queue(data,[row],true),/href="#stocks\/SAMPLE\/research"/);
  data.watchlist.us.push(row);
  assert.equal(research.withoutQuotes(data),false);
  data.watchlist.us.pop();
  item.ticker='OTHER';
  assert.equal(research.withoutQuotes(data),false);
  item.ticker=t;
  data.watchResearch.version=9;
  assert.equal(research.withoutQuotes(data),false);
  assert.equal(research.card(data,row,true),'');
});

test('exactly at 24 hours, pending issuers clearly show the miss and do not claim completion',()=>{
  const {data,item}=snapshot();
  let body=research.card(data,row,true);
  assert.match(body,/첫 분석 지연/);
  assert.match(body,/24시간 경과/);
  assert.match(body,/12\.21 16:00/);
  item.report={state:'hold',financial:{blocked:'identity'}};
  body=research.card(data,row,true);
  assert.match(body,/검증 보류/);
  assert.doesNotMatch(body,/주요 항목을 확인했습니다|wr-calc|wr-team/);
  delete item.report;
  item.interrupted=true;
  body=research.card(data,row,true);
  assert.match(body,/분석 재시도/);
  assert.doesNotMatch(body,/주요 항목을 확인했습니다|undefined|NaN|Infinity/);
});

test('untrusted filings, research names and follow-up labels cannot supply markup or script URLs',()=>{
  const {data,item}=snapshot();
  const raw='<img src=x onerror=alert(0)>';
  const shown={...row,name:raw};
  item.report.identity={name:raw};
  item.report.filings=[
    {date:'2026-12-18',form:raw,url:'javascript:alert(1)'},
    {date:'2026-12-19',form:raw,url:'https://identity@invalid.example/'},
    {date:'2026-12-20',form:'10-Q',url:'https://www.sec.gov/example'}
  ];
  item.report.articles=[{at:stamp,publisher:raw,title:raw,url:'data:text/html,script'}];
  const html=research.queue(data,[shown],false)+research.card(data,shown,false);
  assert.doesNotMatch(html,/<img|href="javascript:|href="data:|identity@invalid/);
  assert.match(html,/&lt;img/);
  assert.match(html,/href="https:\/\/www.sec.gov\/example" rel="noopener noreferrer"/);
});

test('retained reports, overdue partial and ready statuses stay distinct',()=>{
  const {data,item}=snapshot();
  item.firstReport=stamp;
  item.report.state='partial';
  assert.match(research.queue(data,[row],false),/일부 자료 대기/);
  item.report.financial.waiting=true;
  assert.match(research.queue(data,[row],false),/이전 분석 유지/);
  item.report.financial={};
  item.report.state='ready';
  assert.match(research.queue(data,[row],false),/1개 주요 자료 확인/);
  item.interrupted=true;
  assert.match(research.queue(data,[row],false),/0개 주요 자료 확인/);
});

