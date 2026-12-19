const test = require('node:test');
const assert = require('node:assert/strict');
const panel = require('../site/signal-study.js');

function render(due) {
  const candidate = {ticker:'TEST',cik:1,acc:'original',status:'정성 검토',execution:true,sales:50};
  const batch = {reviewed:2,complete:true,eligible:[candidate, candidate]};
  const group = {count:1,due:1,observed:1,doubled:1};
  const selected = ['original'];
  const stats = {complete:1,incomplete:0,mature:1,reviewed:2,eligible:2,duplicates:1,unknown:0,overlap:1,
    groups:{base:group,execution:group,pool:group},
    weeks:{'2026-12-14':{closed:true,days:7,reviewed:2,eligible:2,duplicates:1,unknown:0,due,
      pool:selected,base:selected,execution:selected}}};
  const study={version:1,asOf:'2027-12-20',days:{'2026-12-14':batch},stats,
    outcomes:{original:{seen:'2027-11-25',end:'2027-09-30',sales:120}}};
  let rows;
  const html = panel(study,{esc:String,fmt:String,csvBtn:(_,header,data)=>{
    assert.ok(data.every(r=>r.length===header.length));
    rows=data;
    return '';
  }});
  return {html,rows};
}
test('only the first selection appears in CSV and a missing day is not zero',()=>{
  const {rows,html}=render('2027-12-20');
  assert.match(html,/1\/1건 · 100%/);
  assert.equal(rows[0].at(-1),120);
  assert.equal(rows[0][17],'포함');
  assert.equal(rows[1][16],'주간 중복');
  assert.equal(rows[1][17],null);
  assert.equal(rows[1].at(-1),undefined);
  assert.equal(rows[2][3],'미확인');
  assert.equal(rows[2][5],undefined);
});
test('no release of early outcomes or fabricated history',()=>{
  assert.equal(render('2027-12-21').rows[0].at(-1),undefined);
  assert.equal(panel(undefined,{}),'');
  assert.equal(panel({version:2},{}),'');
});
