const {test} = require('node:test');
const assert = require('node:assert/strict');
const bridge = require('../site/return-bridge.js');
const entry={mode:'profit',price:100,start:30,growth:40,dilution:3,multiple:25,hurdle:15};
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-7,JSON.stringify([a,b]));
test('a change to valuation and to share count both change the profit hurdle',()=>{
  const z=bridge.project(entry);
  near(z.target,152.0875);
  near(z.need,25.87190752);
  near(z.exit,209.26239277);
  near(z.gap,14.12809248);
  near(bridge.project({...entry,growth:z.need}).annual,15);
  near(bridge.project({...entry,growth:z.double}).total,100);
  near(bridge.project({...entry,dilution:z.limit}).annual,15);
  near(bridge.project({...entry,multiple:z.needMultiple}).annual,15);
});
test('at a loss a required margin can be calculated but a price cannot',()=>{
  const a={...entry,mode:'margin',start:3,margin:0};
  const z=bridge.project(a);
  assert.equal(z.exit,undefined);
  const b=bridge.project({...a,margin:z.needMargin});
  near(b.annual,15);
  near(b.need,a.growth);
  near(bridge.project({...a,margin:10}).exit,bridge.project(entry).exit);
  assert.ok(!bridge.describe(a)[0].includes('undefined'));
  assert.equal(bridge.project({...a,margin:-5}).exit,undefined);
});
test('reject invalid inputs, never echo untrusted fields',()=>{
  for(const bad of [{hurdle:NaN},{growth:Infinity},{price:0},{mode:'<script>'},{mode:'constructor'},
    {mode:'margin'},{dilution:-100},{multiple:0},{growth:false},{multiple:'1'},{mode:[]}]){
    assert.equal(bridge.project({...entry,...bad}),null);
    assert.equal(bridge.form({...entry,...bad}),'');
  }
  const indexed=bridge.project({...entry,price:null,mode:'equity'});
  assert.equal(indexed.exit,undefined);
  near(indexed.total,109.26239277);
});
test('collector and browser agree across modes and ranges',()=>{
  const {execFileSync}=require('node:child_process');
  const inputs=[];
  for(const mode of ['profit','margin','sales','equity'])
    for(const dilution of [-25,0,3,50])
      for(const growth of [-30,0,25,100]) inputs.push({...entry,mode,growth,dilution,margin:growth,hurdle:20});
  const results=JSON.parse(execFileSync('python3',['-c',
    'import sys, json\nsys.path.insert(0,"scripts")\nfrom return_bridge import project\nprint(json.dumps([project(**a) for a in json.load(sys.stdin)]))'],
    {cwd:require('node:path').resolve(__dirname,'..'),input:JSON.stringify(inputs)}));
  for (const [index,z] of results.entries()) {
    const actual=bridge.project(inputs[index]);
    assert.deepEqual(Object.keys(actual).sort(),Object.keys(z).sort());
    for(const key of Object.keys(z)) near(actual[key],z[key]);
  }
});

