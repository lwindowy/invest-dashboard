'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const screen=require('../site/sector-demand.js').create({esc:String});

const topic={name:'산업'};
const item={t:'AAA',cik:1,end:'2026-06-30',issued:'2026-08-01',archived:true,url:'',note:'',
  metrics:[['계약','잔액',1234,'억 달러','약'],['실적','증가율',15,'%','전년 대비 약'],
    ['가동','전력',4.6,'GW','초과'],['계약','건수',2,'건','계약']]};
const group={question:'주문이 늘었나',test:'판매와 비교',stop:'취소 가능',items:[item],pool:1,breadth:{total:1}};
const d={reviewDay:'2026-12-21',sectorDemand:{day:'2026-12-21',groups:{[topic.name]:group}}};

test('dates and approximation are visible in the collapsed industry summary and company detail',()=>{
  const panel=screen.theme(d,topic);
  assert.match(panel.split('</summary>')[0],/과거 자료 · AAA · 2026-06-30 · 잔액 약 1,234억 달러/);
  const detail=screen.company({t:'AAA',cik:1},d);
  assert.match(detail,/<b>약 15%<\/b><small>전년 대비<\/small>/);
  assert.match(detail,/<b>4.6GW 초과<\/b>/);
  assert.match(detail,/<b>2건<\/b><small>계약<\/small>/);
  assert.equal(screen.company({t:'AAA',cik:2},d),'');
  assert.equal(screen.theme({...d,reviewDay:'2026-12-22'},topic),'');
});
