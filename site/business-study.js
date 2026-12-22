'use strict';
// The retrospective check uses a frozen SIC crosswalk. Only the separate
// monthly ledger sees live business labels, revenue weights and contracts.
const BusinessStudy=(()=>{
  const {num,iso,study,base,valid,link,count,delta,percent,points,pick}=MarketScreen;
  const {panel,table,cells,note,source,price}=MarketCompany;
  const {research,lanes}=BusinessScreen;
  const {paths,lengths,citation,stops}=MarketValidation;
  const kinds=['value','early','turn'];
  const groups={value:'저평가',early:'초기 성장',turn:'흑자 전환',any:'세 유형 합산',original:'기존 저평가',all:'전체 표본'};
  const view={overview:'과거 검증',records:'종목별 기록',follow:'실제 추적'};
  const periods={recent:'2022~25년 표본',older:'2020~21년 표본'};
  const results={all:'모든 결과',loss:'손실',half:'절반 이상 손실',gain:'상승',five:'5배 이상',exit:'현금 인수·소각',missing:'미확인'};
  const path=k=>research+(k==='overview'?'':'/'+k);
  const pair=(a,b)=>count(a)+' / '+count(b);
  const titles=keys=>keys.map(k=>pick(lanes,k)).join(' · ')||'해당 없음';
  const options=(labels,current,esc)=>Object.entries(labels).map(([k,v])=>
    `<option value="${esc(k)}" ${k===current?'selected':''}>${esc(v)}</option>`).join('');
  const filing=x=>source(x.cik,x.acc)?`<a class="ui-link" href="${source(x.cik,x.acc)}" target="_blank" rel="noopener noreferrer">공시 ↗</a>`:'–';
  const periodsFor=e=>e==='recent'?['6','12','36']:['36','60'];
  const periodOptions=(e,n,esc)=>options(Object.fromEntries(periodsFor(e).map(k=>[k,lengths[k]])),n,esc);
  const nav=(k,m,icon)=>`<div class="mk-tools mk-back">
    <a class="ui-link" href="${base}">${icon('back',15)} 사업별 발굴</a>
    <a class="ui-link" href="${study}">기존 기준 검증 ${icon('right',15)}</a></div>
    <nav class="mk-nav bs-lab-nav" aria-label="사업별 검증">${Object.entries(view).map(([key,v])=>
      `<a href="${path(key)}" ${key===k?'aria-current="page"':''}>${v}</a>`).join('')}</nav>`;
  function reports(data) {
    if (data?.version!==1 || !/^[a-f0-9]{64}$/.test(data.decisions) || iso(data.asof)==='미확인' || !data.catalog)
      throw Error('사업별 성과 파일을 확인해 주세요.');
    for (const e of Object.keys(periods)) {
      const r=data.studies[e];
      for (const n of periodsFor(e)) {
        const h=r.periods[n];
        if (h.groups.all.n+h.pending!==r.n || !Object.keys(h.benchmarks).length) throw Error('기간 불일치');
        for (const field of ['groups','first']) {
          for (const k of Object.keys(groups)) {
            const s=h[field][k];
            if (!Number.isInteger(s?.n)||s.n<0||s.known>s.n||s.issuers>s.n||s.loss>s.known||s.half>s.loss||
                s.loss+s.five>s.known || s.issuers!==h.first[k].n) throw Error('검증 건수 불일치');
          }
        }
      }
    }
    return data;
  }
  const lanesOf=r=>Array.isArray(r.checks)?kinds.filter((k,i)=>r.checks[i]==='pass'):[];
  function expand(raw,data,era) {
    const spec=data.studies[era], cols=raw?.fields;
    if (raw?.era!==era || raw.decisions!==data.decisions || raw.asof!==data.asof || raw.version!==data.version ||
      raw.rows.length!==spec.n || !Array.isArray(cols) || !['t','day','acc','filed','sic','cik','line','checks','original',
        ...periodsFor(era).map(k=>'m'+k)].every(f=>cols.includes(f))) throw Error('다른 시점의 검증 명세입니다.');
    const seen=new Set();
    const rows=raw.rows.map(values=>{
      const x=Object.fromEntries(cols.map((k,i)=>[k,values[i]])),key=x.day+'/'+x.cik;
      if (values.length!==cols.length || !valid(x.t) || !source(x.cik,x.acc) || !Object.hasOwn(data.catalog,x.line) ||
          !/^\d{4}$/.test(x.sic) || seen.has(key) || iso(x.day)==='미확인' || iso(x.filed)==='미확인' || x.filed>x.day ||
          typeof x.original!=='boolean' || !(typeof x.checks==='string' || Array.isArray(x.checks)&&x.checks.length===3))
        throw Error('당시 공시 대조 불가');
      seen.add(key);
      return {...x,keys:lanesOf(x),sector:data.catalog[x.line][0],industry:data.catalog[x.line][1]};
    });
    for (const [n,h] of Object.entries(spec.periods)) {
      for (const r of rows) {
        const out=r['m'+n],due=Object.hasOwn(h.benchmarks,r.day);
        if (due!==(out!=null)||due&&!(Array.isArray(out)?num(out[0])&&out[0]>=-100&&
          (out.length===2||out.length===3&&['reported','cash','cancel'].includes(out[2])):Object.hasOwn(paths,out)))
          throw Error('평가 날짜와 결과 불일치');
      }
      const due=rows.filter(x=>x['m'+n]!=null);
      for (const [k,s] of Object.entries(h.groups)) {
        const chosen=due.filter(x=>inGroup(x,k)), closed=chosen.filter(x=>Array.isArray(x['m'+n]));
        if (chosen.length!==s.n || closed.length!==s.known || closed.filter(x=>x['m'+n][0]<=-50).length!==s.half ||
          closed.filter(x=>x['m'+n][0]>=400).length!==s.five) throw Error('기업별 결과 합계 불일치');
      }
    }
    return rows.sort((a,b)=>a.day.localeCompare(b.day)||a.t.localeCompare(b.t));
  }
  function inGroup(x,k) {
    if (k==='all') return true;
    if (k==='original') return x.original;
    if (k==='any') return !!x.keys.length;
    if (k==='outside') return !x.keys.length;
    return x.keys.includes(k);
  }
  function filter(rows,f) {
    const seen=new Set(), query=f.query.trim().toUpperCase(), field='m'+f.month;
    return rows.filter(x=>{
      const out=x[field];
      if (out==null || !f.origin&&!inGroup(x,f.group)) return false;
      // For a first opportunity, freeze the date BEFORE testing eligibility
      // for this group. Preserve missing and negative outcomes on both bases.
      if ((f.first||f.origin)&&seen.has(x.cik)) return false;
      seen.add(x.cik);
      if (f.origin&&!inGroup(x,f.group)) return false;
      if (f.sector&&x.sector!==f.sector || query&&![x.t,String(x.cik),x.industry].some(v=>v.toUpperCase().includes(query))) return false;
      if (f.result==='all') return true;
      if (typeof out==='string') return f.result==='missing';
      return f.result==='exit'?out.length===3:f.result==='loss'?out[0]<0:f.result==='half'?out[0]<=-50:
        f.result==='gain'?out[0]>0:f.result==='five'&&out[0]>=400;
    });
  }
  const initial=()=>({era:'recent',month:'36',group:'value',first:false,origin:false,result:'all',sector:'',query:''});
  function firstSectors(rows,month) {
    const first=filter(rows,{...initial(),month,group:'all',origin:true});
    const parts=new Map();
    for (const r of first) {
      if (!parts.has(r.sector)) parts.set(r.sector,{sector:r.sector,total:0,known:0,selected:0,priced:0,half:0,hit:0,miss:0});
      const s=parts.get(r.sector), out=r['m'+month], selected=r.keys.length>0;
      s.total++;
      if (selected) s.selected++;
      if (!Array.isArray(out)) continue;
      s.known++;
      if (selected) s.priced++;
      if (selected&&out[0]<=-50) s.half++;
      if (out[0]>=400) s[selected?'hit':'miss']++;
    }
    return [...parts.values()].sort((a,b)=>b.miss-a.miss||b.total-a.total||a.sector.localeCompare(b.sector));
  }
  function originTable(rows,f,esc,csvBtn) {
    const groups=firstSectors(rows,f.month);
    const sum=k=>groups.reduce((n,g)=>n+g[k],0);
    const btn=(s,key,title,label)=>`<button type="button" class="ui-link" data-bh-origin="${key}"
      data-sector="${esc(s)}" aria-label="${esc(s||'전체 산업')} ${label} ${title}">${title}</button>`;
    const csv=csvBtn('bs-origin',['표본','기간(개월)','산업','첫 비교','가격 확인','세 유형 통과','통과 후 가격 확인','통과 후 절반 이상 손실','5배 이상 포착','5배 이상 누락'],
      groups.map(s=>[periods[f.era],f.month,s.sector,s.total,s.known,s.selected,s.priced,s.half,s.hit,s.miss]),
      'business-first-'+f.era+'-'+f.month);
    return `<details class="bs-why" data-bh-audit><summary>첫 비교일의 산업별 결과 · 5배 상승 ${count(sum('hit')+sum('miss'))}곳 중 ${count(sum('hit'))}곳 포착</summary>
      <p>${periods[f.era]}의 전체 기업을 당시 업종코드로 나눴습니다. 각 기업을 처음 비교할 수 있었던 날에 세 유형 중 하나라도 통과했는지 봅니다. 이후에 통과해도 첫날의 누락으로 남습니다.</p>
      <div class="mk-tools mk-count"><span>${lengths[f.month]} 뒤 가격 확인 ${pair(sum('known'),sum('total'))}곳</span>${csv}</div>
      ${table('첫 비교일의 산업별 결과',['산업','5배 누락','5배 포착','통과 후 50% 이상 손실','통과 중 가격 확인 / 통과','가격 확인 / 전체'],
        groups.map(s=>[btn(s.sector,'all',esc(s.sector),'전체 보기'),
          s.miss?btn(s.sector,'miss',count(s.miss),'5배 누락'):'0',s.hit?btn(s.sector,'hit',count(s.hit),'5배 포착'):'0',
          s.half?btn(s.sector,'half',count(s.half),'통과 후 절반 이상 손실'):'0',pair(s.priced,s.selected),pair(s.known,s.total)]))}
      <p>이 표는 시기와 기간만 적용합니다. 산업이나 숫자를 누르면 아래 목록에 해당 기업과 판단 근거가 나옵니다. 가격이 미확인된 경우 상승과 손실을 판정하지 않습니다.</p>
      <div class="mk-tools">${btn('','miss','놓친 기업 전체','5배 누락')}${btn('','half','통과 후 절반 이상 손실','손실')}</div>
    </details>`;
  }
  let state=initial();
  const top=(mode,esc)=>`<div class="bs-study-title">
    <h2>사업별 발굴 · ${view[mode]}</h2><div class="bs-h-controls">
    <select data-bh="era" aria-label="판정 시기">${options(periods,state.era,esc)}</select>
    <select data-bh="month" aria-label="관찰 기간">${periodOptions(state.era,state.month,esc)}</select></div></div>`;
  const once=()=>`<label class="bs-once"><input type="checkbox" data-bh="first" ${state.first?'checked':''}> 기업당 첫 판단만</label>`;
  const methods=(data,older)=>panel('검증 범위와 한계',`
    <p>당시 제출된 재무 수치와 그때의 SEC 업종코드를 현재 규칙으로 다시 읽었습니다. 지금의 기업별 분류, 매출 비중과 미이행 계약액은 소급하지 않습니다. 병목 수혜는 과거 판정에서 제외했습니다.</p>
    <p>초기 성장의 수요 근거는 연속 성장과 현금 증가 또는 구매 업종 지출로 한정됩니다. ${older?'이전 표본에는 전년 잉여현금 자료가 부족해 초기 성장 선별에 큰 제약이 있습니다.':''}당시 공시만으로 가격을 비교하지 못한 기업도 전체 표본에 남깁니다.</p>
    <p>판단 다음 거래일 종가부터 달러 가격 변화를 계산했습니다. 배당·거래 비용·세금·환율은 제외했습니다. SPY와의 차이는 같은 날짜에 확인된 건별 수익률 차이의 평균입니다.</p>
    <p>같은 기업의 분기별 판단은 서로 독립적이지 않습니다. 첫 판단은 각 유형과 표본에서 처음 조건을 충족한 날을 뜻합니다. 따라서 첫 판단끼리 비교하면 유형별 첫 날짜가 다를 수 있습니다.</p>
    <p>자료 최종일은 ${iso(data.asof)}입니다. 상장 종료는 확인한 정산 경로를 구분합니다. 결측을 전액 손실로 본 평균도 함께 표시합니다. 사후에 규칙을 설계한 비교로 실전 수익을 보장할 수 없습니다.</p>
    ${citation()}`);
  function summary(el,data,{esc}) {
    const st=state;
    const render=()=>{
      const h=data.studies[st.era].periods[st.month];
      const set=st.first?h.first:h.groups, s=set[st.group], other=set.all;
      el.innerHTML=`<section class="od-pane mk-block bs-study" data-bh-summary>
        ${top('overview',esc)}
        <p class="mk-caption">당시 공시로 확인 가능한 세 유형을 비교합니다. 병목 수혜는 실제 추적에서만 확인합니다.</p>
        <div class="bs-h-controls"><select data-bh="group" aria-label="비교할 유형">${options(groups,st.group,esc)}</select>${once()}</div>
        <div class="mk-signal"><p class="mk-kicker">${groups[st.group]} · ${lengths[st.month]} · ${count(s.issuers)}개 기업</p>
          <h3>${s.known?`평균 ${delta(s.mean)} · SPY 대비 ${points(s.excess)}`:'평가할 결과가 없습니다'}</h3>
          <p>수익 확인 ${count(s.known)}건 · 미확인 ${count(s.n-s.known)}건${s.known&&s.known<30?' · 표본이 작아 해석에 주의하세요.':''}</p>
          ${s.n?cells([['중앙값',delta(s.median)],['손실',pair(s.loss,s.known)],['절반 이상 손실',pair(s.half,s.known)],
            ['5배 이상',pair(s.five,s.known)],['SPY 초과',pair(s.wins,s.known)],['미확인 전액 손실 시',delta(s.floor)]]):''}
          <div class="mk-tools"><a class="ui-link" data-bh-link="all" href="${path('records')}">종목별 근거</a>
            <a class="ui-link" data-bh-link="loss" href="${path('records')}">손실 ${count(s.loss)}건</a>
            ${!st.first?`<a class="ui-link" data-bh-link="miss" href="${path('records')}">세 유형이 놓친 5배 상승 ${count(other.five-set.any.five)}건</a>`:''}</div>
        </div>
        <h3>같은 기간의 결과</h3>
        ${table('과거 판단과 결과',['구분','확인 / 도래','평균','SPY 대비','중앙값','절반 이상 손실','5배 이상','미확인 전액 손실 시'],
          Object.entries(groups).map(([key,name])=>{const r=set[key];return [name,pair(r.known,r.n),delta(r.mean),points(r.excess),
            delta(r.median),count(r.half),count(r.five),delta(r.floor)];}))}
        ${note('세 유형 합산은 같은 날짜의 같은 회사를 한 번만 셉니다. 기존 저평가는 이전 업종코드 기준입니다. 전체 표본에서 '+count(h.pending)+'건은 아직 기간이 끝나지 않아 제외했습니다.')}
       </section>${methods(data,st.era==='older')}`;
    };
    el.onchange=e=>{
      const k=e.target.dataset.bh;
      if (!k) return;
      st[k]=k==='first'?e.target.checked:e.target.value;
      if (k==='era') st.month=st.era==='older'?'60':'36';
      render();
      el.querySelector(`[data-bh="${k}"]`)?.focus({preventScroll:true});
    };
    el.onclick=e=>{
      const how=e.target.closest('[data-bh-link]')?.dataset.bhLink;
      if (how) Object.assign(st,{result:how==='miss'?'five':how,group:how==='miss'?'outside':st.group,query:'',sector:''});
    };
    render();
  }
  function decision(r,k) {
    const code=Array.isArray(r.checks)?r.checks[kinds.indexOf(k)]:r.checks;
    return code==='pass'?'통과':BusinessCompany.reason(code,k,r);
  }
  const parts=obs=>Array.isArray(obs)?[obs[0],obs[1],obs[2]||'close']:[null,null,obs];
  function record(r,h,n,esc) {
    const [gain,drop,code]=parts(r['m'+n]), d=h.benchmarks[r.day];
    return `<details class="bs-h-record"><summary><span><b>${esc(r.t)}</b> ${iso(r.day)}
      <small>${esc(r.industry)} · ${r.keys.length?titles(r.keys):'세 유형 미선정'}</small></span>
      <span>${num(gain)?delta(gain):pick(paths,code,'미확인')}</span></summary>
      <div><p>${iso(d.start)} → ${iso(d.end)} · ${pick(paths,code,'미확인')} · SIC ${esc(r.sic)}</p>
      ${cells([['가격 변화',delta(gain)],['SPY',delta(d.spy)],['기간 중 낙폭',percent(drop)],['당시 비교 기업',count(r.n)]])}
      <dl class="bs-h-reason">${kinds.map(k=>`<div><dt>${lanes[k]}</dt><dd>${decision(r,k)}</dd></div>`).join('')}</dl>
      <p>기존 저평가 ${r.original?'선정':'미선정'} · ${iso(r.filed)} ${filing(r)}</p></div></details>`;
  }
  function csvRecords(rows,f,h,button) {
    return button('bs-study',['판단일','종목','CIK','공시 접수번호','제출일','SIC','산업','당시 사업 분류','비교 기업 수',
      '저평가','초기 성장','흑자 전환','기존 저평가','기간(개월)','시작일','평가일','가격 변화 %','SPY %','낙폭 %','가격 처리'],
      rows.map(x=>{
        const [gain,drop,code]=parts(x['m'+f.month]),b=h.benchmarks[x.day];
        return [x.day,x.t,x.cik,x.acc,x.filed,x.sic,x.sector,x.industry,x.n,...kinds.map(k=>decision(x,k)),
          x.original?'선정':'미선정',f.month,b.start,b.end,gain,b.spy,drop,pick(paths,code,'미확인')];
      }),'business-'+f.era+'-'+f.month);
  }
  async function records(el,data,u) {
    const f=state, {esc,icon,csvBtn}=u;
    const page=20, era=f.era;
    el.innerHTML='<p class="mk-loading" role="status">당시 공시와 판단 내역을 대조하고 있습니다.</p>';
    const raw=await u.request('studies/business-'+era+'.json');
    if (!el.isConnected || era!==f.era) return;
    const rows=expand(raw,data,era);
    const sectors=Object.fromEntries([...new Set(rows.map(x=>x.sector))].sort().map(k=>[k,k]));
    if (!Object.hasOwn(sectors,f.sector)) f.sector='';
    const basis={each:'모든 판단',first:'유형별 첫 판단',origin:'기업별 첫 비교일'};
    let start=0;
    el.innerHTML=`<section class="od-pane mk-block bs-study" data-bh-records>${top('records',esc)}
      <div data-bh-industries>${originTable(rows,f,esc,csvBtn)}</div>
      <div class="bs-fields"><label class="od-search">${icon('search',16)}
        <input aria-label="과거 종목 또는 사업 검색" type="search" data-bh="query" placeholder="종목 · CIK · 사업" value="${esc(f.query)}"></label>
        <select aria-label="당시 산업" data-bh="sector">${options({'':'모든 산업',...sectors},f.sector,esc)}</select>
        <select aria-label="당시 유형" data-bh="group">${options({...groups,outside:'세 유형 미선정'},f.group,esc)}</select></div>
      <div class="bs-h-controls"><select aria-label="주가 결과" data-bh="result">${options(results,f.result,esc)}</select>
        <select aria-label="기업별 집계 기준" data-bh="basis">${options(basis,f.origin?'origin':f.first?'first':'each',esc)}</select>
        <button class="ui-link" type="button" data-bh-reset>초기화</button></div>
      <div data-bh-list></div></section>${methods(data,era==='older')}`;
    const list=el.querySelector('[data-bh-list]');
    function paint() {
      const h=data.studies[era].periods[f.month];
      const shown=filter(rows,f),slice=shown.slice(start,start+page);
      const known=shown.filter(x=>Array.isArray(x['m'+f.month])).length;
      list.innerHTML=`<div class="mk-tools mk-count"><h3 role="status">${count(shown.length)}건 · 기업 ${count(new Set(shown.map(x=>x.cik)).size)}곳</h3>
        ${shown.length?csvRecords(shown,f,h,csvBtn):''}</div>
        ${note(`가격 확인 ${count(known)}건 · 미확인 ${count(shown.length-known)}건. ${lengths[f.month]}이 지난 판단만 표시합니다.`)}
        ${f.origin?note('각 기업을 처음 비교한 날로 고정한 뒤 선택한 조건을 적용했습니다.'):f.first?note('각 기업이 선택한 유형에 처음 해당한 날입니다.'):''}
        ${slice.map(x=>record(x,h,f.month,esc)).join('')||'<p class="mk-loading">해당하는 기록이 없습니다.</p>'}
        ${shown.length>page?`<div class="mk-tools bs-h-pager"><button class="btn" data-bh-step="-1" type="button" ${start?'':'disabled'}>이전</button>
          <span>${count(start+1)}–${count(start+slice.length)} / ${count(shown.length)}</span>
          <button class="btn" data-bh-step="1" type="button" ${start+page>=shown.length?'disabled':''}>다음</button></div>`:''}`;
    }
    function refresh() {
      records(el,data,u).catch(()=>{
        if (el.isConnected) el.innerHTML=`<p class="mk-warning">과거 자료를 확인할 수 없습니다. <a class="ui-link" href="${research}">검증 요약으로</a></p>`;
      });
    }
    el.oninput=e=>{
      const k=e.target.dataset.bh;
      if (!k) return;
      if (k==='basis') {
        f.first=e.target.value==='first';
        f.origin=e.target.value==='origin';
      } else f[k]=e.target.value;
      start=0;
      if (k==='era') {f.month=f.era==='older'?'60':'36';f.sector='';refresh();return;}
      if (k==='month') {
        const box=el.querySelector('[data-bh-industries]'),open=box.querySelector('details').open;
        box.innerHTML=originTable(rows,f,esc,csvBtn);
        box.querySelector('details').open=open;
      }
      paint();
    };
    el.onclick=e=>{
      if (e.target.closest('[data-bh-reset]')) {Object.assign(f,initial());refresh();return;}
      const target=e.target.closest('[data-bh-origin]');
      if (target) {
        const {bhOrigin:key,sector}=target.dataset;
        const group=key==='all'?'all':key==='miss'?'outside':'any';
        const result=key==='all'?'all':key==='half'?'half':'five';
        Object.assign(f,{sector,group,result,first:false,origin:true,query:''});
        for (const k of ['sector','group','result','query','basis'])
          el.querySelector(`[data-bh="${k}"]`).value=k==='basis'?'origin':f[k];
        el.querySelector('[data-bh-audit]').open=false;
        start=0;
        paint();
        el.querySelector('[data-bh=sector]').focus({preventScroll:true});
        el.querySelector('[data-bh-audit]').scrollIntoView({block:'start'});
        return;
      }
      const step=e.target.closest('[data-bh-step]');
      if (!step) return;
      start+=page*Number(step.dataset.bhStep);
      paint();
      list.querySelector('summary')?.focus({preventScroll:true});
      list.scrollIntoView({block:'start'});
    };
    paint();
  }
  const current=(x,m,esc)=>valid(x.t)&&Number.isSafeInteger(x.cik)&&x.cik>0&&m.digest?
    `<a class="ui-link" href="${link(x.t)}/${x.cik}">${esc(x.t)}</a>`:esc(x.t);
  const mark='businessChangesSeen-v1';
  function unseen(m,store) {
    const events=m.businessChanges||[],last=store?.get(mark,'');
    const i=last?events.findIndex(x=>JSON.stringify(x)===last):-1;
    return i<0?events.length:i;
  }
  function alert(m,store) {
    const n=unseen(m,store);
    return n?`<div class="alert"><span class="mk-badge">사업별 발굴</span><div class="what">
      <b><a href="${path('follow')}">후보와 공시 변경 ${count(n)}건 보기</a></b>
      <span>최근 ${iso(m.businessChanges[0].day)} · 이 기기에서 읽지 않은 항목</span></div></div>`:'';
  }
  function changes(m,esc,store) {
    const events=m.businessChanges||[];
    if (!events.length) return note('정상 갱신일 사이에 판정이나 공시가 바뀌면 여기서 확인할 수 있습니다.');
    const n=unseen(m,store);
    return panel(`최근 변경 ${count(events.length)}건`,
      `<div class="mk-tools mk-count"><p role="status" data-bh-notice>${n?'읽지 않은 변경 '+count(n)+'건':'읽지 않은 변경이 없습니다.'}</p>
       ${n?'<button class="btn small" type="button" data-bh-read>모두 읽음</button>':''}</div>`+
      table('사업별 후보와 공시 변경',['종목','기준 종가일','이전','변경','제외 사유','추가 변동'],events.map((e,i)=>[
        current(e,m,esc)+(i<n?' <small>새 항목</small>':''),iso(e.day),titles(e.before),titles(e.after),
        Object.entries(e.lost||{}).map(([k,v])=>pick(lanes,k)+' · '+pick(BusinessScreen.hurdles,v,'추가 확인')).join('<br>')||'–',
        [e.filing?'공시':'',e.reclassified?'주력 사업':''].filter(Boolean).join(' · ')||'–']))+
      note('최근 160건까지 표시합니다. 지연 중에는 새로운 변경을 기록하지 않습니다. 읽음 표시는 이 기기에만 저장합니다.'),!!n);
  }
  function forward(cohort,m,key,{esc,csvBtn}) {
    const {positions,observed,reference}=cohort;
    const selected=cohort.selected.filter(x=>!key||x.lanes.includes(key));
    if (!selected.length) return '<p class="mk-loading">이 달에는 해당 조건을 통과한 기업이 없습니다.</p>';
    const summary=MarketValidation.performance({...cohort,selected});
    const csv=csvBtn('bs-follow',['선정일','기준 종가일','종목','CIK','유형','당시 산업','당시 사업','선정 근거','당시 종가','당시 공시','예정 시작','실제 시작',
      '진입가','마지막 평가','가격 변화 %','중단·보류','공백 일수',...Object.values(lengths).map(v=>v+' %')],
      [...selected,{t:'SPY'},{t:'QQQ'}].map(x=>{
        const p=positions[x.t]||{};
        const basis=[x.priceMetric?BusinessScreen.priceProof(x.priceMetric,x.priceGap):'',pick(BusinessScreen.demandLabel,x.demand)].filter(Boolean).join(' · ');
        return [observed,reference,x.t,x.cik,x.lanes?titles(x.lanes):'',x.sector,x.industry,basis,x.quote,x.acc,cohort.expected,p.start,
          p.entry,p.asof,p.pending||p.stop?null:p.gain,p.stop||p.pending,p.gaps,...Object.keys(lengths).map(n=>p.marks?.[n]?.gain)];
      }),'business-follow-'+observed);
    const status=p=>p.stop?pick(stops,p.stop,'중단'):p.pending?'시세 대기':num(p.gain)?delta(p.gain):'시작 전';
    return `<div class="mk-signal"><p class="mk-kicker">${iso(observed)} 선정 · ${iso(reference)} 종가 기준</p>
      <h3>${count(selected.length)}곳 · ${positions.SPY?.start?iso(positions.SPY.start)+'부터 추적':positions.SPY?.stop?'시작가 미확인':'다음 거래일 종가 대기'}</h3>
      <p>미국 날짜로 선정 다음 거래일인 ${iso(cohort.expected)} 종가부터 계산합니다. 영업일이 지난 뒤 가격을 확인하지 못하면 해당 사실을 남깁니다.</p></div>
      ${positions.SPY?.start?table('사업별 실제 추적',['기간','확인 / 선정','평균','SPY 대비','QQQ 대비','미확인 전액 손실 시','평가일'],
        summary.map(r=>{
          const obs=positions.SPY.marks?.[r.h];
          const due=r.h==='now'||obs;
          return [r.h==='now'?'현재':lengths[r.h],due?pair(r.known,r.total):'미도래',delta(r.average),points(r.sp),points(r.q),
            num(r.spy)?delta(r.floor):'–',r.h==='now'?iso(cohort.marked):obs?.day?iso(obs.day):obs?.stop?'미확인':'–'];
        })):''}
      <div class="mk-tools mk-count"><h3>처음 선정한 기업</h3>${csv}</div>
      ${table('월별 사업 기준 통과 기업',['기업','당시 사업','선정 유형','현재 변화','진입가','종가 기준 낙폭','확인 / 공백 일수','당시 공시'],selected.map(x=>{
        const p=positions[x.t]||{};
        return [current(x,m,esc),esc(x.industry||x.business),titles(x.lanes),status(p),price(p.entry),percent(p.drawdown),pair(p.observations,p.gaps),filing(x)];
      }))}
      ${note('기간별 수익률은 확인된 기업의 달러 가격 평균입니다. 배당·비용·세금·환율을 제외했습니다. 중간 공백이 있다면 실제 낙폭은 더 클 수 있습니다. 종목을 누르면 현재의 분석을 엽니다.')}`;
  }
  function follow(el,m,u) {
    const history=m.businessLedger||{}, keys=Object.keys(history).sort().reverse();
    el.innerHTML=`<section class="od-pane mk-block bs-study" data-bh-follow>
      <h2>사업별 후보 실제 추적</h2>
      <p>매월 처음 발표한 명단을 고정합니다. 여러 유형에 해당하는 기업은 합계에서 한 번만 셉니다.</p>
      ${m.lag||m.failed?'<p class="mk-warning">시세나 공시가 늦어져 새 명단과 변경 기록을 보류했습니다.</p>':''}
      ${keys.length?`<div class="bs-h-controls"><select data-bh="month" aria-label="선정 월">${options(Object.fromEntries(keys.map(k=>[k,k])),keys[0],u.esc)}</select>
       <select data-bh="lane" aria-label="실제 추적 유형">${options({'':'네 유형 합산',...lanes},'',u.esc)}</select></div><div data-bh-track></div>`:
        '<p class="mk-loading">첫 정상 갱신에서 선정한 기업부터 기록합니다. 기존 기준의 추적 결과는 별도로 유지합니다.</p>'}
      </section><div data-bh-events>${changes(m,u.esc,u.store)}</div>`;
    el.onclick=e=>{
      if (!e.target.closest('[data-bh-read]')) return;
      u.store.set(mark,JSON.stringify(m.businessChanges[0]));
      if (unseen(m,u.store)) {
        el.querySelector('[data-bh-notice]').textContent='이 기기에 읽음 표시를 저장하지 못했습니다.';
        return;
      }
      const section=el.querySelector('[data-bh-events]');
      section.innerHTML=changes(m,u.esc,u.store);
      section.querySelector('details').open=true;
      section.querySelector('summary').focus({preventScroll:true});
    };
    if (!keys.length) return;
    el.onchange=()=>{
      const month=el.querySelector('[data-bh=month]').value,key=el.querySelector('[data-bh=lane]').value;
      el.querySelector('[data-bh-track]').innerHTML=forward(history[month],m,key,u);
    };
    el.onchange();
  }
  async function mount(host,m,part,u) {
    const mode=Object.hasOwn(view,part)?part:'overview';
    if (mode==='overview') {
      if (state.group==='outside') state.group='any';
      state.origin=false;
    }
    host.innerHTML=nav(mode,m,u.icon)+'<div data-bs-lab><p class="mk-loading" role="status">사업별 검증 기록을 대조하고 있습니다.</p></div>';
    const el=host.querySelector('[data-bs-lab]');
    if (mode==='follow') {follow(el,m,u);return;}
    const data=reports(await u.request('studies/business-validation.json'));
    if (!el.isConnected) return;
    if (mode==='records') await records(el,data,u);
    else summary(el,data,u);
  }
  return {mount,expand,reports,filter,initial,decision,unseen,alert,firstSectors};
})();
if (typeof module!=='undefined') module.exports=BusinessStudy;
