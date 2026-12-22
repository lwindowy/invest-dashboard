const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const market=global.MarketScreen=require('../site/market-screen.js');
const screen=global.BusinessScreen=require('../site/business-screen.js');
const issuer=global.BusinessCompany=require('../site/business-company.js');
global.MarketCompany=require('../site/market-company.js');
global.MarketRecovery=require("../site/market-recovery.js");
global.MarketComparison=require("../site/market-comparison.js");
const sic=global.MarketValidation=require('../site/market-validation.js');
const lab=require('../site/business-study.js');
const data=name=>JSON.parse(fs.readFileSync(path.join(__dirname,'..','site','studies','business-'+name+'.json')));
const report=lab.reports(data('validation'));
const catalog={
  cloud:{sector:'컴퓨팅',industry:'AI 클라우드'},dc:{sector:'컴퓨팅',industry:'데이터센터'},
  equipment:{sector:'반도체',industry:'제조 장비'},dram:{sector:'반도체',industry:'메모리'},
  bank:{sector:'금융',industry:'지역 은행'},power:{sector:'에너지',industry:'발전 설비'},
  unresolved:{sector:'보류',industry:'불명'}
};
function company(t,cik,id,score,rank=1,extra={}) {
  return {t,cik,name:'Sample '+t,sic:'1234',growth:10+cik,status:'candidate',acc:'0000000001-26-000001',
    business:{id,score,ranks:{value:rank},n:8,priceMetric:'pe',priceGap:-15,gap:1,...extra}};
}
function example() {
  const rows={
    A:company('A',1,'bank',95),
    B:company('B',2,'bank',91,2),
    C:company('C',3,'bank',90,3),
    D:company('D',4,'cloud',77,1,{related:['equipment','dc'],ranks:{value:1,early:1}}),
    E:company('E',5,'equipment',88),
    F:company('F',6,'dc',51,1,{ranks:{early:2}}),
    G:{t:'G',cik:7,sic:'6199',name:'Example',business:{id:'unresolved',stop:'unclear'}},
  };
  return {version:1,asof:'2026-12-18',generated:'stamp',digest:'x',business:{version:1,catalog},rows};
}
const meta={buckets:32,digest:'x',generated:'stamp',asof:'2026-12-18',total:7,
  business:{version:1,checked:6,comparable:6,selected:6,counts:{value:5,early:2,turn:0,supply:0}}};
const select=(f,mine)=>screen.select(screen.prepare(example(),{D:'클라우드컴퍼니'}),catalog,{...screen.fresh(),...f},mine).map(r=>r.t);

test('primary share controls order only, never discards an issuer or fills a slot',()=>{
  assert.deepEqual(select({}),['A','E','D','B','F','C']);
  assert.deepEqual(select({lane:'value'}),['A','E','D','B','C']);
  assert.deepEqual(select({sort:'score',lane:'value'}),['A','B','C','E','D']);
  assert.deepEqual(select({lane:'early'}),['D','F']);
  assert.deepEqual(select({lane:'supply'}),[]);
  assert.equal(select({scope:'all'}).at(-1),'G');
  assert.deepEqual(select({scope:'saved'},new Set(['B','G'])),['B','G']);
  assert.deepEqual(select({scope:'all',query:'클라우드 컴퍼니'}),['D']);
  assert.equal(select({scope:'all',query:'d'})[0],'D');
});
test('secondary tags are searchable without contaminating primary ranks and counts',()=>{
  assert.deepEqual(select({sector:'반도체'}),['E','D']);
  assert.deepEqual(select({sector:'반도체',primary:true}),['E']);
  assert.deepEqual(select({sector:'컴퓨팅',line:'equipment'}),[]);
  assert.deepEqual(select({query:'제조장비'}),['E','D']);
  assert.deepEqual(select({sector:'컴퓨팅'}),['D','F']);
  const groups=screen.coverage(screen.prepare(example()),catalog);
  const counts=s=>groups.find(g=>g.sector===s);
  assert.equal(counts('에너지').total,0);
  assert.equal(counts('컴퓨팅').selected,2);
  assert.equal(counts('컴퓨팅').value,1);
  assert.equal(counts('컴퓨팅').early,2);
  assert.equal(counts('반도체').selected,1);
  assert.equal(groups.reduce((n,g)=>n+g.total,0),7);
  assert.equal(groups.reduce((n,g)=>n+g.selected,0),6);
  assert.equal(screen.label(example().rows.D),'저평가 · 초기 성장');
});
test('reasons count first blockers once per primary issuer and change by lane',()=>{
  const book=example();
  book.rows.F.business.checks={value:'peers',early:'pass'};
  const list=screen.prepare(book);
  const f={...screen.fresh(),sector:'컴퓨팅'};
  assert.deepEqual(screen.exclusions(list,catalog,f).reasons,[['동종 기업 5곳 미만',1]]);
  assert.equal(screen.exclusions(list,catalog,{...f,lane:'early'}).passed,2);
  assert.equal(screen.exclusions(list,catalog,{...f,sector:'반도체'}).total,1);
  assert.equal(screen.exclusions(list,catalog,{...f,sector:'보류'}).reasons[0][0],'사업 구분 부족');
  for(const lane of screen.types) {
    const result=screen.exclusions(list,catalog,{lane});
    assert.equal(result.reasons.reduce((sum,x)=>sum+x[1],result.passed),result.total);
  }
});
test('stale industry, price basis, and rank or cohort collisions fail closed',()=>{
  assert.ok(market.current(example(),meta));
  for (const invalid of [{id:'lost'},{related:['bank']},{ranks:{value:2}},{n:4},{ranks:{early:9}},
    {priceMetric:'other'},{priceGap:null},{ranks:{supply:0}},{ranks:{other:1}},{stop:'capital'},
    {checks:{value:'hurdle'}},{checks:{value:'pass',early:'pass'}}]) {
    const book=example();
    Object.assign(book.rows.A.business,invalid);
    assert.equal(market.current(book,meta),false);
  }
  assert.equal(market.current(example(),{...meta,business:{...meta.business,checked:5}}),false);
  const book=example(),row=structuredClone(book.rows.D);
  row.business.lanes=['value','early'];
  const bucket={...book,bucket:4,rows:{D:row}};
  assert.equal(market.detail(bucket,book,'D'),row);
  for (const invalid of [{lanes:['early']},{n:6},{ranks:{value:1,early:4}},{related:['dc']},{priceGap:1.5}]) {
    const item=structuredClone(bucket);
    Object.assign(item.rows.D.business,invalid);
    assert.throws(()=>market.detail(item,book,'D'));
  }
});
test('an old rank or early thesis cannot appear as a new valuation without comparable businesses',()=>{
  const row={...example().rows.D,peer:{pe:40},rank:1,model:{cases:[{},{}]},case:{gap:6},
    pulse:{driver:'old'},recovery:'old',score:100,tags:['discount'],early:{stage:'relative'}};
  row.business={id:'cloud',checks:{value:'peers'},lanes:['early'],n:3,peers:[],flags:['burn']};
  const clean=issuer.view(row,catalog);
  assert.equal(clean.status,'observe');
  assert.equal(clean.industry,'컴퓨팅');
  assert.equal(clean.peer,null);
  assert.equal(market.baseCase(clean),undefined);
  assert.equal(clean.score,undefined);
  assert.equal(clean.tags,undefined);
  assert.deepEqual(clean.flags,['burn']);
  assert.ok(!clean.pulse&&!clean.rank&&!clean.early&&!clean.recovery);
  assert.ok(row.rank&&row.early&&row.model);
  assert.match(issuer.reason('peers','value',row.business),/3곳.*5곳/);
  assert.match(screen.priceProof('ps',-21),/매출 배수 21% 낮음/);
  assert.match(screen.priceProof('cashYield',2),/2.0%p/);
});
test('a disclosure shows the original mix without a duplicated allocation or HTML injection',()=>{
  const row={...example().rows.D,end:'2026-09-30',industry:'기존'};
  const b=row.business;
  b.related=['dc'];
  b.weights={cloud:60,dc:40};
  b.mix={axis:'<axis>',lines:[{line:'cloud',name:'<b>Cloud</b>',weight:60},{line:'dc',name:'Lease',weight:40}]};
  const html=issuer.disclosure(row,example(),x=>String(x).replaceAll('<','&lt;'),()=>'' );
  assert.equal(html.match(/60\.0%/g).length,1);
  assert.equal(html.match(/40\.0%/g).length,1);
  assert.doesNotMatch(html,/<axis>|<b>Cloud/);
  assert.match(html,/\/line\/cloud/);
  assert.match(html,/\/line\/dc/);
});
test('all frozen rows tie to every displayed vintage, horizon, first observation and missing count',()=>{
  for (const era of ['recent','older']) {
    const rows=lab.expand(data(era),report,era);
    for (const [month,h] of Object.entries(report.studies[era].periods)) {
      for (const first of [false,true]) {
        for (const [group,s] of Object.entries(first?h.first:h.groups)) {
          const f={...lab.initial(),month,group,first,era};
          const found=lab.filter(rows,f);
          assert.equal(found.length,s.n);
          assert.equal(new Set(found.map(x=>x.cik)).size,s.issuers);
          for (const [result,expected] of [['missing',s.n-s.known],['loss',s.loss],['half',s.half],['five',s.five]])
            assert.equal(lab.filter(rows,{...f,result}).length,expected);
        }
      }
      const missed=lab.filter(rows,{...lab.initial(),era,month,group:'outside',result:'five'});
      assert.equal(missed.length,h.groups.all.five-h.groups.any.five);
      assert.ok(missed.every(x=>!x.keys.length));
      const stats=lab.firstSectors(rows,month);
      const sum=key=>stats.reduce((total,s)=>total+s[key],0);
      assert.equal(sum('total'),h.first.all.n);
      assert.equal(sum('known'),h.first.all.known);
      assert.equal(sum('miss')+sum('hit'),h.first.all.five);
      const atStart={...lab.initial(),era,month,origin:true,group:'any'};
      assert.equal(sum('miss'),lab.filter(rows,{...atStart,result:'five',group:'outside'}).length);
      assert.equal(sum('selected'),lab.filter(rows,atStart).length);
      assert.equal(sum('half'),lab.filter(rows,{...atStart,result:'half'}).length);
      assert.equal(sum('hit'),lab.filter(rows,{...atStart,result:'five'}).length);
    }
  }
});
test('a late qualification cannot capture an earlier gain or erase a missing first outcome',()=>{
  const rows=[{cik:1,t:'XYZ',sector:'옛 업종',keys:[],m36:[400,-40]},
    {cik:2,t:'ABC',sector:'옛 업종',keys:['early'],m36:'terms'},
    {cik:1,t:'NEW',sector:'신규',keys:['value'],m36:[500,-5]},
    {cik:2,t:'ABC',sector:'신규',keys:['turn'],m36:[450,-5]}];
  const f={...lab.initial(),group:'any',result:'five'};
  assert.equal(lab.filter(rows,{...f,first:true}).length,1);
  assert.deepEqual(lab.filter(rows,{...f,origin:true}),[]);
  assert.deepEqual(lab.filter(rows,{...f,origin:true,group:'outside'}),[rows[0]]);
  assert.deepEqual(lab.firstSectors(rows,'36'),[
    {sector:'옛 업종',total:2,known:1,selected:1,priced:0,half:0,hit:0,miss:1}
  ]);
});
test('first observations, issuer changes, missing exits and future stamps cannot be silently substituted',()=>{
  const rows=[{cik:1,t:'XYZ',keys:['value'],m36:'terms'},{cik:1,t:'XYZ',keys:['value'],m36:[600,-40]}];
  assert.equal(lab.filter(rows,{...lab.initial(),first:true,result:'five'}).length,0);
  assert.equal(lab.filter(rows,{...lab.initial(),first:true,result:'missing'}).length,1);
  const small=data('older');
  const copy=structuredClone(small);
  copy.rows[0][copy.fields.indexOf('filed')]='2029-01-01';
  assert.throws(()=>lab.expand(copy,report,'older'));
  assert.throws(()=>lab.expand({...small,decisions:'bad'},report,'older'));
  const duplicate=structuredClone(small);
  duplicate.rows[1]=duplicate.rows[0];
  assert.throws(()=>lab.expand(duplicate,report,'older'));
});
test('in-app changes use independently stored newest-first read marks',()=>{
  const changes=[{day:'2026-12-21',t:'A'},{day:'2026-12-18',t:'B'}];
  const m={events:[],businessChanges:changes}, store={get:()=>JSON.stringify(changes[1])};
  assert.equal(lab.unseen(m,store),1);
  assert.equal(lab.unseen(m),2);
  assert.equal(sic.unseen(m,store),0);
  assert.match(lab.alert(m,store),/business\/follow/);
  assert.equal(lab.alert(m,{get:()=>JSON.stringify(changes[0])}),'');
});
