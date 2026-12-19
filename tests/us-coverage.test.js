const test = require('node:test');
const assert = require('node:assert/strict');
const coverage = require('../scripts/us_coverage.json');
const makeCoverage = require('../site/us-coverage.js');

function render(data) {
  let csv;
  const view = makeCoverage({
    esc:String,
    fmt:(n,d=0)=>Number(n).toLocaleString('ko-KR',{minimumFractionDigits:d,maximumFractionDigits:d}),
    csvBtn:(id,head,rows,file)=>{ csv = {id,head,rows,file}; return 'CSV'; }
  });
  return {markup:view.panel(data),csv,show:key=>view.breakdown(data,key)};
}
test('the two archived lists are the default, filing populations are separate',()=>{
  const {markup,show}=render(coverage);
  assert.match(markup,/15\.2%/);
  assert.match(markup,/6,028곳/);
  assert.match(markup,/753곳/);
  assert.match(markup,/Quotelinks/);
  assert.match(markup,/CC BY 4\.0/);
  assert.match(markup,/1603756\/000135445724000871/);
  assert.match(show('all'),/11,142곳/);
  assert.match(show('all'),/비상장사/);
  assert.match(show('2025'),/5,974곳/);
  assert.match(show('2017'),/6,816곳/);
  assert.match(show('2026'),/5,883곳/);
  assert.doesNotMatch(show('all'),/6,028곳/);
});
test('CSV preserves full, partial-year and as-of dates, with counts adding up',()=>{
  const {csv}=render(coverage);
  assert.equal(csv.rows.length,13);
  const periods=csv.rows.map(r=>r.slice(1,3));
  assert.deepEqual(periods[0],['2024-12-03','2024-12-03']);
  assert.deepEqual(periods[1],['2016-12-14','2026-09-30']);
  assert.deepEqual(periods[2],['2016-12-14','2016-12-31']);
  assert.deepEqual(periods.at(-1),['2026-01-01','2026-09-30']);
  for(const r of csv.rows) {
    assert.equal(r.length,csv.head.length);
    assert.equal(r[4],r[5]+r[6]+r[7]);
    assert.equal(r[8],(r[6]+r[7])*100/r[4]);
    assert.equal(r[10],'2026-09-30');
  }
});
test('incomplete and empty inputs never turn a gap into a zero rate',()=>{
  for(const c of [undefined,{}, {...coverage,total:{}}, {...coverage,listings:{...coverage.listings,other:-1}}]) {
    assert.equal(render(c).markup,'');
  }
  const empty={issuers:0,matched:0,other:0,missing:0,laterNotice:0};
  const {csv,show}=render({...coverage, years:{'2022':empty}});
  assert.equal(csv.rows.at(-1)[8],null);
  assert.match(show('2022'),/확인할 수 없습니다/);
  assert.doesNotMatch(show('invalid'),/NaN|undefined|Infinity|0%/);
});
