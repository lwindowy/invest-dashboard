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


test('a comparison with the growth threshold stays separate from management guidance and original results',()=>{
  const {data,item}=snapshot();
  item.report.state='partial';
  item.report.nextTest={base:'2025-12-31',currency:'USD',prior:2000000,growth:20,threshold:2400000,kind:'public',setAt:stamp,
    guidance:{url:'https://www.sec.gov/x',issued:'2026-11-11',low:2200000,high:2300000,lowGrowth:10,highGrowth:15,position:'above'}};
  item.report.priorTest={end:'2026-09-30',currency:'USD',source:'sec',priorSource:'public',setAt:stamp,threshold:1500000,actual:1900000,gap:26.67,margin:3.5};
  const html=research.card(data,row,true);
  assert.match(html,/필요한 매출이 회사 전망 상단보다 높습니다/);
  assert.match(html,/지난 분석에서 정한 기준과 실제 실적/);
  assert.match(html,/전년 동기 대비 3.5/);
  assert.match(html,/기준 대비 26.67/);
  assert.doesNotMatch(html,/잉여현금|undefined|NaN/);
});

test('finance views explain the omitted cash yield and multiple-based valuation even before prices return',()=>{
  const {data,item}=snapshot();
  item.report.industry={key:'finance',name:'금융·보험'};
  item.report.state='partial';
  let html=research.card(data,row,true);
  assert.match(html,/자산 건전성/);
  assert.doesNotMatch(html,/가치 비교와 3년 시나리오/);
  item.report.valuation={currency:'USD',asof:'2026-12-18',market_cap:100,priceBook:1.23};
  html=research.card(data,row,true);
  assert.match(html,/시가총액 \/ 자기자본/);
  assert.doesNotMatch(html,/잉여현금 수익률|undefined|NaN/);
});

test('domestic balances retain the secondary source and explain an EPS mismatch',()=>{
  const {data,item}=snapshot();
  const local={...row,market:'kr'};
  item.market='kr';
  data.watchlist={us:[],kr:[local]};
  item.report.industry={key:'chips',name:'반도체'};
  item.report.financial={currency:'KRW',kind:'yahoo',end:'2026-03-31',shareCheck:'income',
    quarters:[{end:'2026-03-31',revenue:30000000000}]};
  item.report.operations={balances:{source:'yahoo',base:'2025-03-31',end:'2026-03-31',issued:'2026-06-25',
    url:'https://finance.yahoo.com/quote/005930.KS/balance-sheet/',rows:[{label:'완제품 재고',prior:10,amount:20,rate:100}]}};
  item.report.state='partial';
  const html=research.card(data,local,true);
  assert.match(html,/완제품 재고/);
  assert.match(html,/0\.5% 넘게/);
  assert.match(html,/평가충당금/);
  assert.doesNotMatch(html,/전년 공시|undefined|NaN/);
});
