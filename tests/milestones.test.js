const test = require('node:test');
const assert = require('node:assert/strict');
const {read, change, events, kinds} = require('../site/milestones.js');
const {file} = require('../site/calendar.js');
const item = {title:'공개 일정', kind:'IPO', date:'2026-12-25', status:'잠정', url:'https://example.org/press/1'};
function memory() {
  let raw = null;
  return {getItem:()=>raw, setItem:(key,v)=>{raw=v;}};
}

test('local dates can be added, corrected and removed without updating public data', () => {
  const store=memory();
  for (const kind of kinds) change(read(store), '', {...item, kind}, store);
  const saved=read(store);
  assert.equal(saved.rows.length,3);
  assert.throws(()=>change(saved, '', item, store), /이미/);
  const {id}=saved.rows[0];
  change(saved,id,{...item,date:'2024-02-29'},store);
  assert.equal(read(store).rows[0].date,'2024-02-29');
  assert.equal(read(store).rows[0].id,id);
  change(read(store),id,null,store);
  assert.equal(read(store).rows.length,2);
});

test('reject invalid dates, nonpublic links, missing titles and unknown kinds', () => {
  const store=memory();
  for (const fields of [{date:'2026-02-29'},{title:'  '},{kind:'실적'},{status:'승인'},
      ...['javascript:alert(1)','https://a:b@example.org','http://example.org','https://localhost',
        'https://127.0.0.1','https://example.org/\r\nURL:x'].map(url=>({url}))]) {
    assert.throws(()=>change(read(store),'',{...item,...fields},store));
  }
  assert.equal(read(store).raw,null);
});

test('conflicting tabs and unreadable data never replace old schedules', () => {
  const store=memory();
  const empty=read(store);
  change(empty,'',item,store);
  assert.throws(()=>change(empty,'',{...item,title:'다른 일정'},store),/변경/);
  assert.equal(read(store).rows[0].title,item.title);
  store.setItem('','{bad');
  const broken=read(store);
  assert.ok(broken.error);
  assert.throws(()=>change(broken,'',item,store));
  assert.equal(store.getItem(),'{bad');
  assert.throws(()=>change(empty,'',item,{getItem:()=>null,setItem:()=>{throw Error();}}), /저장/);
});

test('personal dates require explicit export; title and stable UID stay independent of link', () => {
  const store=memory();
  change(read(store),'',item,store);
  const rows=events(read(store));
  assert.doesNotMatch(file(rows),/VEVENT|example/);
  const text=file(rows,new Date(),true).replace(/\r\n /g,'');
  assert.match(text,/STATUS:TENTATIVE/);
  assert.match(text,/example\.org/);
  assert.ok(!text.includes(item.url));
  const next=file([{...rows[0],date:'2026-12-31'}],new Date(),true);
  assert.equal(text.match(/UID:([^\r]+)/)[1],next.match(/UID:([^\r]+)/)[1]);
});
