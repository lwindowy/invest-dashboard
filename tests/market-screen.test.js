const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const mk=global.MarketScreen=require('../site/market-screen.js');
const access=global.MarketAccess=require('../site/market-access.js');
const company=global.MarketCompany=require('../site/market-company.js');
const recovery=global.MarketRecovery=require('../site/market-recovery.js');
const comparison=global.MarketComparison=require('../site/market-comparison.js');
const portfolio=require('../site/market-portfolio.js');
const first=require('../site/market-first.js');
const lab=require('../site/market-validation.js');
const study=name=>JSON.parse(fs.readFileSync(path.join(__dirname,'..','site','studies','market-'+name+'.json')));
const report=study('validation');

test('sector counts preserve every issuer, overlap, missing rows and empty sectors',()=>{
  const a={industry:'전자',status:'candidate',slot:1,early:{stage:'relative'},step:'pass'};
  const results=mk.coverage([a,{industry:'기계',status:'hold',wait:'shares'},{...a,status:'turn',slot:null,early:{stage:'risk'}}]);
  assert.deepEqual(results,[
    {sector:'전자',total:2,comparable:2,picks:1,early:1,basket:1,room:2,overlap:1,unique:2},
    {sector:'기계',total:1,comparable:0,picks:0,early:0,basket:0,room:0,overlap:0,unique:0},
  ]);
});

test('annual supplemental price counts stay distinct from the quarterly decisions',()=>{
  const archive=report.archive, all=archive.periods['5'];
  assert.equal(Object.keys(archive.yearly).length,7);
  for (const key of ['all','simple','early']) {
    for (const col of ['n','known','exits','loss','half','five','ten']) {
      assert.equal(Object.values(archive.yearly).reduce((n,r)=>n+(r[key][col]||0),0),all[key][col]);
    }
  }
  assert.ok(!report.horizons['60']);
});

test('quote archive and dashboard have to refer to the same release and issuer',()=>{
  const summary={generated:'date',asof:'2026-01-01',total:1};
  const row={t:'A',cik:55};
  const book={...summary,version:1,rows:{A:row}};
  assert.ok(mk.current(book,summary));
  for (const part of [{generated:'later'},{version:2},{asof:'bad'},{rows:{}},{rows:{B:row}},
    {rows:{A:{...row,cik:0}}},{rows:{'X/':{...row,t:'X/'}}}]) {
    assert.ok(!mk.current({...book,...part},summary));
  }
  for(const t of ['','a','AAA/B','AAA%22','constructor','__proto__',null,90]) assert.ok(!mk.valid(t));
  assert.equal(mk.pick(mk.reasons,'constructor','missing'),'missing');
  assert.equal(company.source(10,'https://example.com/'),'');
  assert.equal(company.source('10','0000000010-26-000142'),'');
  assert.match(company.source(10,'0000000010-26-000142'),/^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\/10\/000000001026000142\/0000000010-26-000142-index.html$/);
});

test('no ticker hard-coding, cohorts can overlap, unsupported valuations do not sort first',()=>{
  const candidates=[
    {t:'AX',industry:'소매',name:'Hello',rank:2,status:'candidate',score:67,early:{stage:'relative',code:'step'},growth:18},
    {t:'BAR',industry:'금속',status:'candidate',rank:1,score:79,model:{cases:[{},{mode:'profit',gap:9}]}},
    {t:'X',industry:'금속',reason:'mixed',status:'hold',score:98,model:{cases:[{},{mode:'profit',gap:97}]}},
    {t:'NEW',industry:'토목',status:'risk',score:55,early:{stage:'cash',code:'step'},evidence:{themes:['교량']}}
  ];
  const selected=filter=>mk.select(candidates,{mode:'all',mine:new Set(['BAR']),query:'',...filter}).map(x=>x.t);
  assert.deepEqual(selected({mode:'picks'}),['BAR','AX']);
  assert.deepEqual(selected({mode:'early'}),['AX']);
  assert.deepEqual(selected({type:'union'}),['BAR','AX']);
  candidates[3].step='pass';
  assert.deepEqual(selected({type:'union'}),['BAR','AX','NEW']);
  assert.deepEqual(selected({mode:'change',type:'step'}),['AX','NEW']);
  assert.deepEqual(selected({query:'교량'}),['NEW']);
  assert.deepEqual(selected({query:'heLlo'}),['AX']);
  assert.deepEqual(selected({mode:'saved'}),['BAR']);
  assert.deepEqual(selected({sector:'금속',sort:'gap'}),['BAR','X']);
  assert.equal(selected({sort:'score'}).at(-1),'X');
  assert.equal(mk.baseCase(candidates[2]),undefined);
  assert.equal(mk.points(undefined),'–');
  assert.doesNotMatch(company.verdict(candidates[2]),/97|undefined|NaN/);
});

test('listing and detail files cannot silently cross issuer, version or release',()=>{
  const row={t:'EX',cik:36,acc:'0000010110-25-000242',status:'candidate'};
  const list={version:1,generated:'a',asof:'b',digest:'content',rows:{EX:row}};
  const part={...list,bucket:4,rows:{EX:{...row,score:67.4}}};
  assert.equal(mk.detail(part,list,'EX').score,67.4);
  for(const x of [{version:0},{generated:'c'},{asof:'a'},{digest:'old'},{bucket:2},{rows:{EX:{...row,cik:37}}},
      {rows:{EX:{...row,acc:'old'}}},{rows:{}}]) assert.throws(()=>mk.detail({...part,...x},list,'EX'));
});

for (const [name,raw,report] of [['2022–25',study('records'),study('validation')],['2020–21',study('vintage-records'),study('vintages')]]) {
  const audit=lab.expand(raw,report);
  test(name+' audit has no future filings, duplicate issuers or retroactive selections',()=>{
    assert.throws(()=>lab.expand({...raw,vintage:'other'},report));
    assert.throws(()=>lab.expand({...raw,rows:[raw.rows[1],...raw.rows.slice(1)]},report));
    assert.throws(()=>lab.expand({...raw,version:99},report));
    assert.throws(()=>lab.expand({...raw,rows:raw.rows.slice(1)},report));
    assert.throws(()=>lab.expand({...raw,asof:'2099-12-31'},report));
    assert.equal(new Set(audit.map(r=>r.cik+'-'+r.day)).size,audit.length);
    for(const period of report.coverage) {
      const rows=audit.filter(r=>r.day===period.day);
      assert.ok(period.registry<period.day);
      assert.equal(rows.length,period.paired-Object.values(period.waits).reduce((q,n)=>q+n,0));
      const selected=rows.filter(x=>x.slot);
      assert.ok(selected.length<=20);
      for(const r of selected) assert.ok(r.rank && selected.filter(x=>x.industry===r.industry).length<=2);
      for(const r of rows) {
        assert.ok(r.filed<=r.day);
        assert.ok(company.source(r.cik,r.acc));
        assert.equal(r.status==='candidate',!!r.rank);
        assert.ok(Object.hasOwn(mk.reasons,r.reason));
        if (r.observed) {
          assert.ok(company.source(r.cik,r.observed.acc));
          assert.ok(r.m36 && r.observed.filed>r.day);
        }
      }
    }
  });

  test(name+' independent recomputation of realised outcomes, index excess, losses and missed winners',()=>{
    for (const [months,result] of Object.entries(report.horizons)) {
      const points=Object.fromEntries(result.series.map(x=>[x.day,x]));
      for(const x of result.series) assert.ok(x.day<x.start&&x.start<x.end&&x.end<=report.asof);
      for(const scope of ['all','basket','candidate','simple','early','discountTurn','sustained','room','union']) {
        const find=(type)=>lab.filter(audit,{q:'',months,result:type,scope,sort:'date'});
        const all=find('all'), stats=result.groups[scope];
        const outcomes=all.filter(r=>Array.isArray(r['m'+months]));
        assert.equal(stats.n,all.length);
        assert.equal(stats.known,outcomes.length);
        assert.equal(find('missing').length,stats.n-stats.known);
        assert.equal(find('exit').length,stats.exits);
        for(const k of ['five','ten','loss','half']) assert.equal(find(k).length,stats[k]);
        const changes=outcomes.map(r=>r['m'+months][0]);
        const mean=x=>x.reduce((a,b)=>a+b,0)/x.length;
        const approx=(x,y)=>assert.ok(Math.abs(x-y)<.000501,JSON.stringify([months,scope,x,y]));
        approx(mean(changes),stats.mean);
        for(const [bench,k] of [['SPY','excess'],['QQQ','tech']]) {
          approx(mean(outcomes.map((r,i)=>changes[i]-points[r.day].benchmarks[bench].gain)),stats[k]);
        }
        assert.ok(Math.abs(mean(changes.concat(Array(stats.n-stats.known).fill(-100)))-stats.floor)<.00501);
        if (scope==='union') {
          approx(mean(all.map(r=>(Array.isArray(r['m'+months])?r['m'+months][0]:-100)-points[r.day].benchmarks.SPY.gain)),stats.floorExcess);
          assert.equal(all.length,result.priceCheck.union.prices.n);
          assert.equal(new Set(all.map(x=>x.day+'/'+x.cik)).size,all.length);
          for(const [name,r] of Object.entries(result.sectors)) {
            assert.equal(r.union.n,all.filter(x=>x.industry===name).length);
            assert.equal(r.union.known,outcomes.filter(x=>x.industry===name).length);
          }
        }
        if (scope==='all') {
          assert.equal(find('missed').length,stats.five-result.groups.candidate.five);
          const union=all.filter(r=>r.rank || r.stage==='relative' || r.step==='pass');
          assert.equal(result.priceCheck.union.prices.n,union.length);
          assert.equal(result.priceCheck.union.prices.five,union.filter(r=>r['m'+months][0]>=400).length);
          assert.equal(Object.values(result.outcomes).reduce((sum,c)=>sum+c,0),all.length);
        }
        if(months==='36'){
          const a=result.checkup[scope];
          assert.equal(all.filter(r=>r.observed).length,a.linked);
          assert.equal(all.filter(r=>r.observed?.enough).length,a.reached);
          assert.equal(a.both,a.neither+a.bothYes+a.onlyEarnings+a.onlyStock);
          for (const r of all) if (r.observed) assert.ok(r.observed.filed<=points[r.day].end);
        }
      }
    }
  });
}

test('app alerts stay unread until the reader explicitly saves the receipt',()=>{
  const items={events:[{day:'2026-03-01',t:'ONE',kind:'entered'}]};
  const store={get:()=>store.key};
  assert.equal(lab.unseen(items,store),1);
  assert.match(lab.alert(items,store),/1건 보기/);
  store.key=JSON.stringify(items.events[0]);
  assert.equal(lab.alert(items,store),'');
  items.events.push({...items.events[0],t:'TWO'});
  assert.equal(lab.unseen(items,store),1);
});

test('prospective returns never assume zero for a stopped, pending or not-yet-due holding',()=>{
  const p=(gain,x={})=>({gain,marks:{6:{gain:gain-3}},...x});
  const a={selected:[{t:'A'},{t:'B'},{t:'C'}],
    positions:{SPY:p(3),QQQ:p(7),A:p(12),B:p(200,{stop:'identity'}),C:p(24,{pending:'2026-03-01'})}};
  const [now,six,one]=lab.performance(a);
  assert.deepEqual([now.average,now.sp,now.q,now.known,now.total],[12,9,5,1,3]);
  assert.equal(six.known,3);
  assert.equal(one.average,null);
  assert.equal(one.sp,null);
});

test('industry demand filters keep buying signals separate from price screening',()=>{
  const p={phase:'expanding',driver:'compute',breadth:'mixed',slower:true};
  const list=[
    {t:'AX',pulse:p},{t:'B',pulse:{...p,slower:false}},
    {t:'C',pulse:{...p,phase:'fading',breadth:'expanding'}},
    {t:'D',pulse:p,wait:'price'},{t:'EX',wait:'discrepancy',reason:'discrepancy'}
  ];
  const tickers=type=>mk.select(list,{mode:'all',query:'',type}).map(x=>x.t);
  assert.deepEqual(tickers('slower'),['AX']);
  assert.deepEqual(tickers('demand'),['AX','B']);
  assert.deepEqual(tickers('peers'),['C']);
  assert.deepEqual(tickers('driver-compute'),['AX','B','C']);
  assert.deepEqual(tickers('discrepancy'),['EX']);
});

test('industry signals reconcile to actual filings, overlapping cohorts, prices and all outcome paths',()=>{
  const raw=study('records');
  assert.throws(()=>lab.expand({...raw,signals:'unmatched'},report));
  const audit=lab.expand(raw,report);
  const filter={q:'',sort:'date',scope:'all',result:'all'};
  for (const months of ['12','36']) {
    const h=report.horizons[months],demand=h.demandStudy;
    const end=Object.fromEntries(h.series.map(x=>[x.day,x.end]));
    const due=audit.filter(x=>x['m'+months]!=null);
    for (const r of due) {
      const p=r.pulse;
      if (!p) continue;
      const proof=p['report'+months],result=p['operating'+months];
      if (!proof) {
        assert.equal(result,null);
        continue;
      }
      const [acc,filed,key,initial,actual,op]=proof;
      assert.ok(company.source(r.cik,acc));
      assert.ok(filed>r.day && filed<=end[r.day]);
      assert.ok(initial>0 && Number.isFinite(actual));
      assert.ok(key==='sales'?Number.isFinite(op):key==='net'&&op===null);
      const yrs=Number(months)/12;
      assert.equal(result,actual*100**yrs>=initial*110**yrs && (key==='net'||op>0));
    }
    for (const [flow,groups] of Object.entries({...demand.sets,...demand.branches})) {
      for (const [cycle,g] of Object.entries(groups)) {
        const rows=lab.filter(audit,{...filter,months,flow,cycle});
        const verified=rows.filter(r=>r.pulse['report'+months]);
        const priced=rows.filter(r=>Array.isArray(r['m'+months]));
        assert.equal(g.n,rows.length);
        assert.equal(g.issuers,new Set(rows.map(r=>r.cik)).size);
        assert.equal(g.known,priced.length);
        assert.equal(g.half,priced.filter(x=>x['m'+months][0]<=-50).length);
        assert.equal(g.five,priced.filter(x=>x['m'+months][0]>=400).length);
        assert.equal(g.verified,verified.length);
        assert.equal(g.met,verified.filter(r=>r.pulse['operating'+months]).length);
        if (priced.length) {
          const spy=Object.fromEntries(h.series.map(x=>[x.day,x.benchmarks.SPY.gain]));
          const excess=priced.reduce((v,x)=>v+x['m'+months][0]-spy[x.day],0)/priced.length;
          assert.ok(Math.abs(g.excess-excess)<.000501);
        }
      }
    }
  }
});

for (const [file,summary] of [['records','validation'],['vintage-records','vintages']]) {
  test(file+' first issuer outcomes and size-matched peers use the original dates and all four prices',()=>{
    const raw=study(file), report=study(summary);
    assert.throws(()=>lab.expand({...raw,controls:'other'},report));
    assert.throws(()=>lab.expand({...raw,spendVersion:'other'},report));
    assert.throws(()=>lab.expand({...raw,recoveryVersion:'other'},report));
    const rows=lab.expand(raw,report),average=n=>n.reduce((x,y)=>x+y,0)/n.length;
    const broken=structuredClone(raw.matches);
    const first=Object.values(broken).flat().find(x=>x[3].length===3);
    first[3][0][0]=first[0];
    assert.throws(()=>lab.expand({...raw,matches:broken},report));
    const outlays=structuredClone(raw.spendData);
    Object.values(outlays).flat()[0][4]=-1;
    assert.throws(()=>lab.expand({...raw,spendData:outlays},report));
    const damaged=structuredClone(raw.recoveryData);
    Object.values(damaged).flat()[0][1]=4;
    assert.throws(()=>lab.expand({...raw,recoveryData:damaged},report));
    const approx=(x,y)=>assert.ok(Math.abs(x-y)<.000501,JSON.stringify([x,y]));
    for(const [months,h] of Object.entries(report.horizons)){
      const s=h.issuerStudy,points=Object.fromEntries(h.series.map(x=>[x.day,x.benchmarks.SPY.gain]));
      const find=(scope,timing,result='all')=>lab.filter(rows,{q:'',scope,timing,months,sort:'date',result});
      const base=find('all','initial');
      assert.equal(new Set(base.map(r=>r.cik)).size,s.baseline.total);
      assert.equal(base.length,s.baseline.total);
      assert.equal(find('all','initial','outside').length,s.baseline.five-s.lanes.union.eligible.five);
      const cash=h.spending;
      for(const [key,g] of Object.entries(h.recovery)){
        const full=find(key,''),before=find(key,'initial'),pick=find(key,'first');
        assert.equal(full.length,g.n);
        assert.equal(before.length,g.initial.total);
        assert.equal(pick.length,g.signal.total);
        assert.equal(new Set(pick.map(x=>x.cik)).size,pick.length);
        assert.equal(find(key,'first','five').length,g.signal.five);
        assert.equal(find(key,'first','half').length,g.signal.half);
        for (const x of pick) {
          assert.equal(x.reason,'loss');
          assert.equal(recovery.csv(x).length,recovery.headers.length);
          if (key==='belowSales') assert.ok(x.ps<=x.recovery.peer+.0051 && x.recovery.funds && x.recovery.sales && x.recovery.margin);
        }
        if(g.accounting) for(const [outcome,z] of Object.entries(g.accounting)){
          const cases=find(key,'first','later-'+outcome);
          assert.equal(cases.length,z.total);
          assert.equal(cases.filter(v=>Array.isArray(v['m'+months])).length,z.known);
          assert.equal(cases.filter(v=>v['m'+months][0]>=400).length,z.five);
          assert.equal(cases.filter(v=>v['m'+months][0]<=-50).length,z.half);
        }
      }
      assert.equal(find('spend','').length,cash.changed.n);
      assert.equal(find('extra','').length,cash.changed.added);
      assert.equal(find('extra','initial').length,cash.earliest.total);
      assert.equal(find('extra','initial','five').length,cash.earliest.five);
      for(const [scope,stats] of [['extra',cash.changed.first],['combined',cash.combined]]){
        const picked=find(scope,'first');
        assert.equal(picked.length,stats.total);
        assert.equal(find(scope,'first','five').length,stats.five);
        assert.equal(find(scope,'first','half').length,stats.half);
        const spread=picked.filter(x=>Array.isArray(x['m'+months])).map(x=>x['m'+months][0]-points[x.day]);
        assert.equal(spread.length,stats.known);
        approx(average(spread),stats.excess);
        for(const r of picked.filter(x=>x.spend)) {
          assert.equal(comparison.member(r,'union'),false);
          assert.ok(r.spend.capex>=0);
          const csv=comparison.csv(r,months);
          assert.equal(csv.length,comparison.headers.length);
          assert.equal(csv.at(-3),r.spend.ocf-r.spend.capex);
        }
      }
      for (const [k,lane] of Object.entries(s.lanes)) {
        const {matched:m,signal:g,eligible:e}=lane;
        const all=find(k,'first'),initial=find(k,'initial'),complete=find(k,'paired');
        assert.equal(new Set(all.map(r=>r.cik)).size,all.length);
        assert.equal(all.length,g.total);
        assert.equal(initial.length,e.total);
        assert.equal(find(k,'initial','five').length,e.five);
        assert.equal(find(k,'initial','half').length,e.half);
        assert.equal(find(k,'first','missing').length,g.total-g.known);
        assert.equal(find(k,'first','five').length,g.five);
        const earlier=new Map();
        for (const x of find(k,'')) earlier.set(x.cik,x.day);
        for (const r of all) assert.equal(earlier.get(r.cik),r.day);
        const spread=all.filter(x=>Array.isArray(x['m'+months])).map(x=>x['m'+months][0]-points[x.day]);
        approx(average(spread),g.excess);
        approx(average(spread.sort((a,b)=>a-b).slice(0,-3)),g.lessThree);
        assert.equal(complete.length,m.complete);
        assert.equal(all.filter(x=>x.match.others.length===3).length,m.placed);
        const gaps=[];
        for (const r of complete){
          assert.equal(comparison.csv(r,months).length,comparison.headers.length);
          const returns=r.match.others.map(({item:x})=>{
            assert.equal(r.day,x.day);
            assert.equal(x.sic.slice(0,2),r.sic.slice(0,2));
            assert.ok(!(x.rank||x.stage==='relative'||x.step==='pass'));
            return x['m'+months][0];
          });
          gaps.push(r['m'+months][0]-average(returns));
        }
        approx(average(gaps),m.gap);
        assert.equal(gaps.filter(x=>x>0).length,m.wins);
      }
    }
  });
}

test('present index coverage does not conflate stock classes or recycled tickers',()=>{
  const row={t:'A',cik:11,rank:1},book={
    rows:{A:row,B:{t:'B',cik:13,rank:2}},
    skipped:{'A-B':['other',11,'A'],X:['period',31,'2026-06-30'],BAD:['other',10,'A'],D:['ambiguous']},
    spReference:{fetched:'2026-12-20',entries:{A:11,'A-B':11,B:14,X:31,Y:23,'<img>':1,Z:'eleven'}}
  };
  assert.equal(access.inspect(book,'A',11).record,row);
  for(const id of [false,null,'11',0,19]) assert.match(access.inspect(book,'A',id).message,/일치하지/);
  assert.equal(access.inspect(book,'X').source,31);
  assert.match(access.inspect(book,'X').message,/26\.06\.30/);
  assert.match(access.inspect(book,'D').message,/여러 기업/);
  assert.ok(!access.inspect(book,'BAD').related);
  assert.equal(access.inspect(book,'D"'),null);
  const coverage=access.coverage(book);
  assert.deepEqual(coverage.filter(r=>r.record).map(x=>x.t),['A']);
  assert.deepEqual(coverage.filter(r=>r.related).map(x=>x.t),['A-B']);
  assert.equal(coverage.length,5);
  let rows;
  const html=access.report(book,(id,headers,data)=>{rows=data;return '';});
  assert.match(html,/저평가 후보 1곳/);
  assert.equal(rows.filter(r=>r[6]).length,1);
  assert.deepEqual(access.coverage({...book,spReference:null}),[]);
});

test('saved views do not attach a star or a research report to an unrelated issuer',()=>{
  const book={rows:{A:{cik:1},B:{cik:2},C:{cik:3},Z:{cik:7}},skipped:{'X-B':['other',1,'A']}};
  const watch=(ticker,cik)=>({ticker,cik,market:'us'});
  const items={A:watch('A',19),B:{...watch('B',2),conflict:true},C:watch('C',null),Y:watch('Y',4)};
  const codes=new Set(['A','B','C','Z','X-B','Y','<img>']),data={watchResearch:{items}};
  assert.deepEqual([...access.matched(book,data,codes)],['Z']);
  const list=query=>access.missing(book,data,{mode:'saved',query},codes,true,x=>x);
  assert.match(list(''),/5개/);
  assert.doesNotMatch(list(''),/<img>|stocks\/B|CIK=19/);
  assert.match(list('Y'),/stocks\/Y\/research/);
  assert.match(list('Y'),/CIK=4/);
  assert.match(list('x.b'),/market\/company\/A\/1/);
  assert.equal(list('Z'),'');
  assert.equal(list('X"'),'');
});

test('quarterly accounts reconcile receipt counts, entry failures and dates before rendering',()=>{
  const src=study('portfolio');
  assert.ok(portfolio.matches(src));
  assert.equal(portfolio.all(src,'union').flat().length,637);
  const bad={...src,quarters:src.quarters.slice()};
  bad.quarters[1]={...src.quarters[1],start:'2022-06-14'};
  assert.ok(!portfolio.matches(bad));
  const b=src.quarters[0];
  bad.quarters=[{...b,rows:b.rows.slice(1)},...src.quarters.slice(1)];
  assert.ok(!portfolio.matches(bad));
  b.rows[0][0]='<fake>';
  assert.ok(!portfolio.matches(src));
});

test('growth control keeps exact threshold inputs in both the audit and the account',()=>{
  const records=study('records');
  const rows=records.rows.map(row=>Object.fromEntries(records.columns.map((k,i)=>[k,row[i]])));
  const simple=new Set(portfolio.all(study('portfolio'),'simple').flat().map(r=>r[1]+'/'+r[2]));
  for (const r of rows) assert.equal(!!comparison.member(r,'simple'),simple.has(r.cik+'/'+r.acc));
  assert.equal(rows.find(r=>r.t==='GPC'&&r.day==='2023-03-10').growth,14.9992);
  assert.equal(rows.find(r=>r.t==='WMB'&&r.day==='2025-09-10').prior,9.9964);
});

test('additional exchange and issuer estimates require matching SEC links, dates and price units',()=>{
  const x=require('../site/market-continuity.js'),extra=study('continuity').periods;
  for (const [n,base] of [[36,report],[60,study("vintages")]]) {
    const r=extra[n],h=base.horizons[n],e=r.events.find(a=>a.kind==='exchange');
    assert.ok(x.consistent(r,h));
    assert.ok(!x.consistent({...r,events:[...r.events,e]},h));
    assert.ok(!x.validEvent({...e,notice:e.notice.replace('sec.gov','sec.example')}));
    assert.ok(!x.validEvent({...e,ratio:e.ratio+1}));
    assert.ok(!x.validEvent({...e,start:0}));
    assert.ok(!x.validEvent({...e,other:'<invalid>'}));
    const sym=r.events.find(a=>a.kind==='symbol');
    assert.ok(!x.validEvent({...sym,issuer:42}));
    assert.ok(!x.validEvent({...sym,shares:20}));
  }
});

test('the initial decision never learns from a subsequent selection or a future return',()=>{
  const acc='0000000020-26-000011',marked='2027-01-15';
  const selected=['A','B','C','D','E'].map((t,i)=>({t,cik:i+1,flags:[3,16,8,0,4][i],acc}));
  const priced=gain=>({entry:2,asof:marked,gain,marks:{6:{gain}}});
  const positions={A:priced(100),B:priced(400),C:priced(-50),D:priced(-99),E:{stop:'identity'},
    SPY:priced(10),QQQ:{stop:'late'}};
  const run={observed:'2026-06-15',marked,due:['2026-12-16','2027-06-16'],selected,positions,
    later:{B:{observed:'2027-01-08',flags:4},D:{observed:'2026-12-16',flags:8}}};
  const at=term=>first.expand({run},term);
  const names=(term,scope)=>at(term).filter(x=>first.rowMatches(x,scope)).map(x=>x.t);
  assert.deepEqual(names('6','picked'),['A','C','E']);
  assert.deepEqual(names('6','later'),['D']);
  assert.deepEqual(names('now','later'),['B','D']);
  assert.deepEqual(names('6','skipped'),['B']);
  assert.deepEqual(names('6','avoided'),['D']);
  assert.deepEqual(names('6','unknown'),['E']);
  assert.equal(at('6')[1].simple,true);
  assert.deepEqual(first.summary(at('6')),{n:5,due:5,known:4,average:87.75,versus:77.75,pairs:4,twice:2,five:1,half:2});
  assert.equal(names('12','pending').length,5);
  assert.equal(first.summary(at('12')).average,null);
  positions.C.pending=marked;
  positions.SPY.pending=marked;
  assert.deepEqual(names('now','unknown'),['C','E']);
  assert.equal(first.summary(at('now')).versus,null);
  assert.equal(first.summary(at('6')).pairs,4);
  assert.throws(()=>first.expand({a:run,b:run},'now'));
  selected[1].acc='missing';
  assert.throws(()=>at('6'));
});
