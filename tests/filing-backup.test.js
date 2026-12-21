'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fb=require('../site/filing-backup.js').create({
  esc:String, fmt:String, pct:x=>Number.isFinite(x)?x+'%':'미확인',
  today:()=>'2026-12-21', external:(url,label)=>url+' '+label
});
const r={cik:100,acc:'0000000100-26-000001',t:'TEST'};
const report={cik:r.cik,anchor:r.acc,events:[],new:{acc:'0000000100-26-000002',end:'2026-11-30',date:'2026-12-18',form:'10-Q'},
  quarter:{sales:14e6,growth:40,margin:13}};
const data=x=>({filingBackup:{index:{records:{TEST:x},asof:'2026-12-19',matched:1,total:1}}});

test('auxiliary report is attached to only the confirmed ticker, issuer and original filing',()=>{
  for (const bad of [{...r,cik:101},{...r,acc:'another'},{...r,t:'X'}]) {
    assert.equal(fb.detail(bad,data(report)),'');
    assert.doesNotMatch(fb.overview(data(report),[bad]),/40%/);
  }
  assert.match(fb.overview(data(report),[r]),/value\/TEST/);
  assert.match(fb.overview(data(report),[],true),/0000000100-26-000002-index.html/);
  for (const warning of ['withdrawal','amended']) {
    const x={...report,new:{...report.new,[warning]:true}};
    assert.doesNotMatch(fb.detail(r,data(x)),/40%/);
    assert.doesNotMatch(fb.overview(data(x),[r]),/40%/);
  }
});

test('events covered only in part by existing evidence remain visible',()=>{
  const record={...report,events:[['2026-12-18',report.new.acc,'8-K',['5.02','4.02']]]};
  const event={acc:report.new.acc,codes:['5.02']};
  const row={...r,book:{events:[event]}};
  assert.match(fb.events(row,data(record)),/신뢰 철회/);
  event.codes.push('4.02');
  assert.equal(fb.events(row,data(record)),'');
});

test('an earnings notice newer than verified outlooks links to the filing without inferring numbers',()=>{
  const d=data({...report,earnings:{date:'2026-12-18',form:'8-K',acc:report.new.acc}});
  const x={linked:true,issued:'2026-07-03'};
  const row={...r,annualOutlooks:[x]};
  assert.match(fb.earnings(row,d),/새 공시/);
  x.revisions=[{issued:'2026-12-18',linked:true}];
  assert.equal(fb.earnings(row,d),'');
  assert.equal(fb.earnings({...r,cik:101,annualOutlooks:[x]},d),'');
});
