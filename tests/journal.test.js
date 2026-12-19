const test = require('node:test');
const assert = require('node:assert/strict');
const journal = require('../site/journal.js');

function db(log={}) {
  const data=new Map(Object.entries(log));
  return {get length(){return data.size;}, key:i=>[...data.keys()][i],
    getItem:k=>data.get(k)??null, setItem:(k,v)=>data.set(k,v)};
}
const key='hypothesis.v1.TEST';
const first={day:'2026-12-20',idea:'sample',verdict:'유지',counter:'',note:'',due:'',condition:'',
  report:'2026-12-01',op:'below',metric:'sales',limit:0,q:{end:'2026-09-30',sales:0,margin:-1,shares:null}};
const raw=JSON.stringify([first]);
test('old v1 keys include the manual decision and exact quarter at save time',()=>{
  const storage=db({[key]:raw,theme:'dark'});
  const snapshot=journal.list(storage);
  assert.equal(snapshot.items.length,1);
  const updated=journal.append('TEST',{...first,verdict:'약화'},raw,storage);
  assert.deepEqual(updated.records[1],first);
  assert.equal(journal.read('TEST',storage).records[0].verdict,'약화');
  assert.deepEqual(journal.decode(journal.backup(snapshot)),snapshot.items);
  assert.equal(storage.getItem('theme'),'dark');
});
test('invalid JSON, wrong schema, quota and concurrent change never overwrite old entries',()=>{
  for (const original of ['{','{}','[null]',raw,'']){
    const storage=db({[key]:original});
    assert.equal(typeof journal.append('TEST',first,null,storage),'string');
    assert.equal(storage.getItem(key),original);
  }
  const storage=db({[key]:raw});
  storage.setItem=()=>{throw Error();};
  assert.match(journal.append('TEST',first,raw,storage),/공간/);
  assert.equal(storage.getItem(key),raw);
  const bad=db({[key]:'[null]'});
  assert.throws(()=>journal.backup(journal.list(bad)));
  assert.equal(typeof journal.append('TEST',first,'[null]',bad),'string');
});
test('restore is add-only and validates every entry before any write',()=>{
  const storage=db({[key]:raw,'hypothesis.v1.005930.KS':raw});
  const text=journal.backup(journal.list(storage));
  const target=db({[key]:'broken'});
  assert.deepEqual(journal.restore(text,target),{added:1,skipped:1,failed:0});
  assert.equal(target.getItem(key),'broken');
  assert.deepEqual(journal.restore(text,target),{added:0,skipped:2,failed:0});
  for (const change of [{ticker:'../escape'},{ticker:'TEST'},{records:[]},
      ...[{day:'2026-02-30'},{idea:[]},{metric:'other'},{q:{end:'bad'}},{private:1},{limit:'NaN'}].map(x=>({records:[{...first,...x}]}))]){
    const blank=db(), object=JSON.parse(text);
    Object.assign(object.items[1],change);
    assert.throws(()=>journal.restore(JSON.stringify(object),blank));
    assert.equal(blank.length,0);
  }
  target.setItem=()=>{throw Error();};
  assert.deepEqual(journal.restore(text,{...target,getItem:()=>null}),{added:0,skipped:0,failed:2});
});
test('quarter-age boundary uses calendar days',()=>{
  assert.equal(journal.outdated('2026-06-23','2026-12-20'),false);
  assert.equal(journal.outdated('2026-06-22','2026-12-20'),true);
  assert.equal(journal.outdated('2026-12-21','2026-12-20'),true);
  assert.equal(journal.outdated('bad','2026-12-20'),true);
});

test('queue records retain the issuer and only comparable quarterly numbers',()=>{
  const id={cik:100,name:'Example',acc:'0000000100-26-123456'};
  const item={...id,ticker:'TEST',end:'2026-09-30'};
  const ref={row:{...item,scale:{end:item.end,growth:0,margin:-1},metrics:{dilution:10,cash:200}}};
  const index=journal.candidates([{...item,refs:[ref]}]);
  const ctx=journal.context({stocks:{}},index,'TEST');
  assert.deepEqual(ctx.id,id);
  assert.deepEqual(ctx.q,{end:item.end,sales:0,margin:-1,cash:null,shares:null});
  assert.equal(journal.context({stocks:{},dailyReview:{paused:'offline'}},index,'TEST').q,null);
  assert.ok(journal.context({},index,'TEST',first).conflict);
  const saved={...first,issuer:id};
  const watched={stocks:{TEST:{name:'Example'}},sec:{companies:{TEST:{cik:100}}}};
  assert.equal(journal.context(watched,index,'TEST',saved).id.cik,100);
  watched.sec.companies.TEST.cik=200;
  assert.ok(journal.context(watched,index,'TEST',saved).conflict);
  assert.ok(journal.context({stocks:{}},index,'TEST',{issuer:{...id,cik:200}}).conflict);
  assert.deepEqual(journal.context({},new Map(),'TEST',saved),{});
});
test('backup preserves the accession and cannot merge another issuer',()=>{
  const saved={...first,issuer:{cik:100,name:'Example',acc:'0000000100-26-123456'}};
  const wrong={...saved,issuer:{...saved.issuer,cik:200}};
  const original=JSON.stringify([saved]), target=db({[key]:original});
  assert.match(journal.append('TEST',wrong,original,target),/발행사/);
  assert.equal(target.getItem(key),original);
  const other=db();
  assert.equal(journal.restore(journal.backup(journal.list(target)),other).added,1);
  assert.deepEqual(journal.read('TEST',other).records,[saved]);
  const mixed=[wrong,saved];
  assert.throws(()=>journal.restore(journal.backup({invalid:[],items:[{ticker:'TEST',records:mixed}]}),db()));
  assert.ok(journal.read('TEST',db({[key]:JSON.stringify(mixed)})).error);
});
