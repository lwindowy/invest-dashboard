// Offline presentation of the issuer-level screen. Selection never changes the public study.
'use strict';
const IndustryScan = (() => {
  const filters = {
    both:['성장과 할인',r=>['research','incomplete','paused','risk'].includes(r.status)],
    early:['초기 변화',r=>!!r.signal],
    sales:['매출 기준 단서',r=>r.growthPass && r.quarterValue?.gap>=20],
    demand:['선수 대금',r=>!!r.demand],
    growth:['성장 통과',r=>r.growthPass],
    priced:['PER 비교',r=>Number.isFinite(r.value.gap)],
    all:['전체',()=>true]
  };
  const names={review:'매출 범위 확인',research:'심층 조사 가능',incomplete:'근거 보완',risk:'위험 점검',paused:'갱신 대기',special:'별도 기준'};
  function status(r,live) {
    if (r.status==='research' && !live) return names.paused;
    return names[r.status] || (r.growthPass===null?'성장 미확인':!r.growthPass?'성장 기준 미달':
      r.value.cheap===false?'할인 기준 미달':'PER 비교 대기');
  }
  function select(rows, {scope,query,mode,sort,kept,signal,proof}, saved, labels) {
    const norm=s=>String(s || '').toLowerCase().replace(/\s+/g,'');
    const key=norm(query);
    const pool=rows.filter(r=>(!kept || saved.includes(r.t)) &&
      (!scope || (scope.startsWith('theme:') ? r.themes.includes(+scope.slice(6)) : r.industry===scope)) &&
      (!key || [r.name,r.t,r.sic,labels.get(r.t),r.value.group,...(r.book?.drivers?.lines||[]).map(x=>x.name)].some(v=>norm(v).includes(key))));
    const counts=Object.fromEntries(Object.entries(filters).map(([k,[,fn]])=>[k,pool.filter(fn).length]));
    const early=pool.filter(filters.early[1]);
    const verified=r=>r.book?.checks?.clear?.length===8;
    const priced=r=>verified(r) && (r.book?.priceChecks?.missing.length===0 || !!r.book?.clue);
    const subset=r=>(!signal||r.signal===signal||(signal==='mix' && r.book?.mix)) && (!proof || (proof==='new'?verified(r)&&r.growthPass===false:
      proof==='pending'?verified(r)&&r.growthPass===null:proof==='relative'?!!r.book?.clue:
      proof==='unpriced'?verified(r)&&!priced(r):proof==='below'?priced(r)&&!r.book?.clue:
      proof==='stable'?r.book?.clue==='stable':proof==='clear'?verified(r):proof==='risk'?r.book?.checks?.fail?.length:
      proof==='unknown'?r.book?.checks?.missing?.length:proof==='outside'?!r.growthPass:true));
    const list=pool.filter(r=>filters[mode][1](r) && (mode!=='early'||subset(r)));
    const extra=early.filter(r=>!r.growthPass).length;
    const clear=early.filter(verified).length;
    const order={research:0,paused:1,incomplete:1,risk:2,other:3,special:4,review:5};
    const priority=r=>mode==='early'?(r.book?.clue==='stable'?-2:r.book?.clue?-1:verified(r)?0:
      r.book?.checks?.fail?.length?2:1):order[r.status];
    const value=r=>sort==='demand'?r.demand?.gap:sort==='growth'?r.growth:sort==='discount'?r.value.gap:sort==='margin'?r.financial.opMargin:
      sort==='perShare'?r.financial.perShare??r.book?.current?.perShare:sort==='change'?r.financial.improvement:
      sort==='cash'?r.financial.cash??r.book?.ytd?.ocf??r.book?.current?.ocf:sort==='sales'?r.quarterValue?.gap:null;
    list.sort((a,b)=>(sort==='default' ? priority(a)-priority(b) : 0) ||
      ((value(b)??-Infinity)-(value(a)??-Infinity)) || a.t.localeCompare(b.t));
    const growthPriced=pool.filter(r=>r.growthPass && filters.priced[1](r)).length;
    return {counts,list,growthPriced,extra,clear,compared:early.filter(priced).length,clues:early.filter(r=>r.book?.clue).length,
      stable:early.filter(r=>r.book?.clue==='stable').length};
  }
  function scenario(fpe, multiple, growth) {
    if (![fpe,multiple,growth].every(Number.isFinite) || fpe<=0 || multiple<=0 || growth<=-100) return null;
    const ratio=(1+growth/100)**3*multiple/fpe;
    return {total:100*(ratio-1),annual:100*(Math.cbrt(ratio)-1),
      double:100*(Math.cbrt(2*fpe/multiple)-1)};
  }
  function observation(log,day) {
    const tally=()=>({total:0,due:0,observed:0,doubled:0});
    const cheap=tally(),other=tally(),rows=[],misses=[];
    for (const [key,s] of Object.entries(log?.samples || {})) {
      const group=s.cheap?cheap:other;
      group.total++;
      const due=s.due<=day;
      const result=due?log.outcomes?.[key]:null;
      if (due) group.due++;
      if (result && Number.isFinite(result.sales)) {
        group.observed++;
        if (result.sales>=2*s.sales) {
          group.doubled++;
          if (!s.cheap) misses.push(s.ticker+' '+s.end);
        }
      }
      rows.push([s.day,s.ticker,s.cik,s.acc,s.end,s.industry,s.growth,s.margin,s.sales,s.quoteDate,s.price,
        s.fpe,s.group,s.peers.join(' '),s.median,s.cheap?'충족':'미달',s.status,s.risks.join(' / '),s.missing.join(' / '),
        s.due,due?result?'확인':'누락':'대기',result?.seen,result?.end,result?.sales,result?.margin,result?.acc]);
    }
    return {cheap,other,rows,misses};
  }
  function create({readData,esc,saved,toggle,csvBtn,today,entries}) {
    let cache, exact='', query='',scope='',mode='both',signal='',proof='',sort='default',kept=false,selected='',limit=15;
    const fmt=(x,n=1,unit='')=>Number.isFinite(x)?
      (x!==0 && Math.abs(x)<.5*10**-n?'약 0':x.toLocaleString('ko-KR',{maximumFractionDigits:n}))+unit:'미확인';
    const pct=(n,unit='%')=>fmt(n,1,unit);
    const mult=n=>fmt(n,1,'배');
    const diff=n=>!Number.isFinite(n)?'비교 대기':n===0?'같은 수준':pct(Math.abs(n))+(n>0?' 낮음':' 높음');
    const usd=n=>Number.isFinite(n)?'$'+fmt(n,2):'미확인';
    const li=(title,value)=>`<div><dt>${title}</dt><dd>${value}</dd></div>`;
    const external=(url,label)=>{
      try {
        if (new URL(url).protocol==='https:') return `<a class="ui-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`;
      } catch {}
      return esc(label);
    };
    const quoteFor=(r,g)=>r.book?.quote || g.quotes[r.t] || {};
    const filing=r=>`https://www.sec.gov/Archives/edgar/data/${r.cik}/${r.acc.replaceAll('-','')}/${r.acc}-index.html`;
    const tools={esc,fmt,pct,mult,usd,li,external,csvBtn};
    const book=ResearchBook.create(tools);
    const backup=FilingBackup.create({...tools,today});
    const demandUI=SectorDemand.create(tools);
    const leaders=ManagementReview.create(tools);
    function prices(r,q,g) {
      const v=r.value, peers=v.peers, trial=r.quarterValue;
      return `<details class="rb-step" data-lens="2"><summary>2　가격과 비교 기업 <span>${Number.isFinite(v.median)?'선행 PER '+mult(q.fpe):r.book?.relative?'매출 배수 '+r.book.relative.peers.length+'곳':'선행 PER 대기'}</span></summary>
        ${book.market(r,q,g)}
        ${v.cheap?`<p><b>비교군 민감도</b>　${v.robust==null?'비교사가 3곳뿐이라 한 곳을 빼고 검증할 수 없습니다.':
          `한 곳씩 빼면 할인 폭이 ${pct(v.lowGap)}~${pct(v.highGap)}입니다. ${v.robust?'모든 경우 20% 이상입니다.':'일부 비교에서 20%에 미달합니다.'}`}</p>`:''}
        ${v.matched?`<p>결산일 차이 31일 이내인 ${esc(v.matched.join(' · '))}의 중앙값은 매출 증가율 ${pct(v.medianGrowth)}, 영업이익률 ${pct(v.medianMargin)}입니다.</p>`:''}
        ${v.median?`<div class="ig-assume"><h4>3년 뒤 이익과 평가 배수가 달라진다면</h4>
          <p>주가가 그대로이고 비교사 중앙값에 도달할 때 필요한 예상 주당이익 연평균 변화는 <b>${pct(v.hurdle)}</b>입니다.</p>
          <div class="ig-controls"><label>주당이익 연간 변화<input type="number" min="-90" max="100" step="1" value="0" data-ig-eps aria-label="주당이익 연간 변화율 퍼센트"></label>
          <label>3년 뒤 선행 PER<select data-ig-per><option value="${q.fpe}">현재 ${mult(q.fpe)}</option>
          <option value="${v.median}">중앙값 ${mult(v.median)}</option><option value="${v.median*.7}">중앙값의 70%</option></select></label></div>
          <output data-ig-output></output><small>예상 주당이익과 배수만 바꾼 달러 기준 가정입니다. 배당·비용·환율은 제외합니다. 실제 이익과 배수가 함께 하락할 수 있습니다.</small></div>`:
          '<p>본인과 다른 발행사 3곳 이상의 양수 선행 PER이 필요합니다. 미확인·적자 배수는 할인으로 계산하지 않습니다.</p>'}
        ${trial?`<h4>매출 기준 단서</h4><p>${esc(trial.asof)} 시가총액 ÷ 분기 매출 ${mult(trial.multiple)} · 비교 중앙값 ${mult(trial.median)}보다 ${diff(trial.gap)}</p>
        <p>${Object.entries(trial.peers).map(([t,n])=>esc(t)+' '+mult(n)).join(' · ')}</p>
        <small>분기 매출을 연환산하지 않았습니다. 낮은 이익률이나 계절성으로도 차이가 납니다. PER 판단에는 쓰지 않습니다.</small>`:''}
        <p>${external('https://finance.yahoo.com/quote/'+encodeURIComponent(r.t)+'/key-statistics/','Yahoo Finance 배수 확인')}</p></details>`;
    }
    function track(x) {
      if (!x) return '<p>3개 회계연도의 현금 창출력을 확인할 자료가 부족합니다.</p>';
      return `<h4>자본 배분 기록</h4>
        <small>${esc(x.checked)} 수집 · ${x.matched?'SEC 연차보고서 대조':'장기 재무 보관본 · 현재 판정에 사용하지 않음'}</small>
        ${x.start?`<p>${esc(x.start)} ~ ${esc(x.end)} · 연속 3개 회계연도</p>
        <dl class="ig-dl">${li('매출 연평균 증가율',pct(x.cagr))}${li('영업이익률 변화',pct(x.marginChange,'%p'))}
        ${li('영업현금흐름 / 순이익',pct(x.conversion))}${li('잉여현금흐름 흑자',fmt(x.positiveYears,0,'년'))}
        ${li('누적 설비투자',usd(x.capex))}${li('누적 자사주 매입',usd(x.buyback))}
        ${li('주식 보상 / 매출',pct(x.sbcPct))}${li('누적 잉여현금흐름',usd(x.fcf))}</dl>
        <small>증가율과 이익률 변화는 첫해와 마지막 해를 비교합니다. 현금 전환율과 보상 비율은 3개년 합계 기준입니다. 실제 임원 재임 기간과는 다를 수 있습니다.</small>`:''}
        ${x.quarterEnd?`<p>장기 재무 보관본 · ${esc(x.quarterEnd)} 부채총계 / 자산 ${pct(x.liabilitiesPct)}. 접수번호 재확인 전입니다.</p>`:''}`;
    }
    function management(r,d) {
      const m=r.management;
      const x=r.execution?.quarter || r.execution?.year;
      const hint=x?.n?(r.execution?.quarter?'분기':'연간')+' 전망 대조 '+x.n+'건':r.book?.evidence?.goal?'이행 점검':m.people?.length?'명단 '+m.people.length+'명':'명단 미확인';
      return `<details class="rb-step" data-lens="5"><summary>5　경영진과 공시 <span>${hint}</span></summary>
        ${backup.earnings(r,d)}
        ${m.people?.length?`<p>${esc(m.peopleDate)} 확인 · 공개 명단 일부</p>${m.people.map(p=>`<p>${external(p.url,p.name)} · ${esc(p.role)}</p>`).join('')}`:'<p>발행사와 연결된 최근 임원 명단이 없습니다.</p>'}
        ${book.management(r,d)}
        ${backup.events(r,d)}
        <h4>SEC 제출 목록 확인 범위</h4>
        <p>${m.eventDate?esc(m.eventDate)+' 수집'+(m.partial?' · 일부 공시만 확인':' · SEC 제출 목록'):'공시 목록 미확인'}</p>
        ${m.events?.map(e=>`<p>${external(e.url,e.date+' '+e.items.join(' · '))}</p>`).join('') || (m.eventDate && !m.partial?'<p>수집 목록에서 점검 대상 8-K 항목이 발견되지 않았습니다.</p>':'')}
        ${m.trades && !r.book?.insiders?`<p>내부자 신고 거래 중 매수 ${m.trades.buy}건 · 매도 ${m.trades.sell}건. 매도 중 ${m.trades.plan}건은 계획 표시가 있는 신고서에 포함됐습니다. 개인 사정이나 보상 행사도 있으므로 방향만으로 평가하지 않습니다.</p>`:''}
        <p>${m.proxy?external(m.proxy.url,m.proxy.date+(m.proxy.form==='DEF 14A/A'?' 정정 위임장':' 주주총회 위임장')):r.book?.pay?'보상 자료의 위임장 참조':r.book?.proxyReceipt?'위임장 보관본 확인 · 최신 제출 여부 미확인':'주주총회 위임장 미확인'} · ${external('https://www.sec.gov/edgar/browse/?CIK='+r.cik+'&owner=include','전체 공시')}</p>
        <p>전년 목표와 실제 성과, 경영진 보상 조건, 주식 발행 후 주당 성과를 대조하세요. 임원 공시에는 선임·퇴임과 보상 변경이 함께 포함될 수 있습니다.</p></details>`;
    }

    function sectorEvidence(r,g,d) {
      const themes=r.themes.map(i=>d.sectors?.find(s=>s.name===g.themes[i])).filter(Boolean);
      if (!themes.length) return '';
      return `<details><summary>산업별 성장 가설 <span>${themes.length}개 분야</span></summary>
        <small>탐색 목록에 연결된 산업입니다. 해당 기업의 매출 기여와 실제 계약은 따로 확인하세요.</small>
        ${themes.map(s=>`<h4>${esc(s.name)}</h4><p>${esc(s.demand)}</p>
          <p><b>현재 제약</b>　${esc(s.now)} · ${esc(s.value)}</p>
          <p><b>반론</b>　${esc(s.risk)}</p>
          <p>${esc(s.study)} <a class="ui-link" href="#opportunities/explore/value/theme/${encodeURIComponent(s.name)}">산업 내 비교 →</a></p>`).join('')}</details>`;
    }
    function recordForm(r,history,question,conflict,nextDate) {
      const old=history.records[0];
      if (history.error || conflict || (old && old.issuer?.cik!==r.cik)) return '<p>기존 기록의 발행사나 저장 상태를 확인할 수 없어 새 기록 연결을 보류했습니다. 내 기록에서 확인해 주세요.</p>';
      return `<details><summary>내 판단 기록 <span>${old?esc(old.day)+' · '+esc(old.verdict):'기기 안에 저장'}</span></summary>
        <form class="ig-note">
          <p>기존 가설 일지 맨 위에 새 점검을 추가합니다. 입력한 내용은 이 브라우저에서만 보이며 내 기록에서 백업할 수 있습니다.</p>
          <label>투자 가설<textarea name="idea" required maxlength="600" rows="2">${esc(old?.idea || question.title || '')}</textarea></label>
          <label>반론과 다음에 확인할 지표<textarea name="counter" maxlength="600" rows="2">${esc(old?.counter || question.risk || '')}</textarea></label>
          <label>경영진의 약속과 실제 결과, 출처<textarea name="evidence" required maxlength="360" rows="2" placeholder="예시 · 연초에 제시한 이익률과 이번 분기 실적 비교, 보고서 날짜"></textarea></label>
          <div class="ig-controls"><label>가설 판단<select name="verdict">${['검토 중','강화','유지','약화','무효'].map(x=>`<option>${x}</option>`).join('')}</select></label>
          <label>재점검일<input type="date" required name="due" value="${esc(old?.due || nextDate || '')}"></label></div>
          <button class="btn small" type="submit">내 기록에 추가</button> <a href="#journal" class="ui-link">일지 보기</a>
          <p role="status"></p>
        </form></details>`;
    }
    function record(form,r,g,q,history,live){
      const fields=new FormData(form);
      const msg=form.querySelector('[role="status"]');
      const text=k=>String(fields.get(k)||'').trim();
      if (!text('idea') || !text('evidence')) {msg.textContent='가설과 확인한 근거를 적어 주세요.';return;}
      const note=`${live?'분석일':'이전 자료 대조'} ${g.day} · SEC ${g.fetched || '미확인'} · ${status(r,live)} · 주가 ${usd(q.price)} (${q.asof || '미확인'}${q.reference?' · 보관 자료':''}) · 공시 매출 배수 ${mult(r.book?.ttm?.ps)} · FCF 수익률 ${pct(r.book?.ttm?.cashYield)} · 선행 PER ${mult(q.fpe)} · 비교 ${mult(r.value.median)} (${r.value.peers.join(', ') || '미확인'}) · 유동비율 ${mult(r.financial.liquidity)} · 주식 수 ${pct(r.financial.dilution)} · 경영진 점검 ${text('evidence')}`;
      const prev=history.records[0] || {};
      const row={day:today(),verdict:text('verdict'),due:text('due'),idea:text('idea'),counter:text('counter'),note,
        issuer:{cik:r.cik,name:r.name.slice(0,250),acc:r.acc},
        q:{end:r.end,sales:r.growth,margin:r.financial.opMargin??null,cash:null,shares:null}};
      for (const k of ['metric','op','limit','condition']) if (prev[k]!=null) row[k]=prev[k];
      const result=Journal.append(r.t,row,history.raw);
      if (typeof result==='string') {msg.textContent=result;return;}
      form.querySelector('button').disabled=true;
      form.closest('article').querySelector('[data-ig-private]').innerHTML=`<p class="ig-personal"><b>내 판단 · ${esc(row.verdict)}</b>　${esc(row.idea)} · 재점검 ${esc(row.due)}</p>`;
      form.closest('details').querySelector('summary span').textContent=row.day+' · '+row.verdict;
      msg.textContent='가설과 당시 수치를 내 기록에 추가했습니다.';
    }
    function detail(r,g,d,labels,live) {
      const t=r.t, v=r.value, q=quoteFor(r,g), f=r.financial;
      const picked=saved().includes(t);
      const sample=d.issuerResearch?.[t];
      const same=sample?.cik===r.cik && sample.acc===r.acc && sample.end===r.end;
      const question=same && sample.question || {};
      const evidence=r.book?.evidence, fromReport=evidence?.kind==='statement';
      const sector=d.sectors?.find(s=>s.name===g.themes[scope.startsWith('theme:')?+scope.slice(6):r.themes[0]]);
      const read=ResearchBook.assessment(r);
      const next=evidence?.next || question.next || read.next || sector?.study || '다음 분기에도 매출과 영업이익률이 함께 개선되는지 확인하세요.';
      const conflict=(d.stocks?.[t] && d.sec?.companies?.[t]?.cik!==r.cik) || (sample && !same);
      const nextDate=conflict?null:d.events_all?.find(e=>e.ticker===t && e.kind==='실적' && !e.stale &&
        !e.reported && e.date>=today())?.date;
      const problem=evidence?.counter || r.risks?.[0] || read.concern || question.risk || sector?.risk || '일회성 수주나 인수 효과로 성장률이 높아졌을 수 있습니다.';
      const growthIssues=[
        r.base<1e7 && '전년 동기 매출 1천만 달러 미만',
        r.growth<15 && '이번 성장률 '+pct(r.growth)+'로 15% 미만',
        Number.isFinite(r.prior) && r.prior<10 && '직전 성장률 '+pct(r.prior)+'로 10% 미만',
        Number.isFinite(f.opMargin) && f.opMargin<=0 && '영업흑자 미달',
        Number.isFinite(f.improvement) && f.improvement<=0 && '영업이익률 개선 미달 ('+pct(f.improvement,'%p')+')'
      ].filter(Boolean);
      const x=r.book?.ttm||{}, showTrail=!Number.isFinite(v.median) && Number.isFinite(x.ps);
      const decision=r.scopeConflict?'같은 공시 안에 매출이 다른 두 항목이 있습니다. 통합 매출인지 확인할 때까지 판정을 보류합니다.':
        r.status==='special' && v.group==='AI 클라우드 인프라' && r.risks?.[0]?
          `SEC 업종 코드 ${esc(r.sic)}와 실제 사업을 구분했습니다. ${esc(r.risks[0])}`:
        r.status==='special'?'금융·부동산은 별도 기준이 필요합니다.':
        r.growthPass===false?(growthIssues.length?'기존 성장 기준 · '+growthIssues.join(' / '):'성장 조건을 모두 충족하지 않았습니다.'):
        r.growthPass===null?'두 분기의 성장과 수익성을 확인할 자료가 부족합니다.':
        v.cheap===undefined?'성장 조건을 충족했지만 비교할 선행 PER이 부족합니다.':
        !v.cheap?'성장 조건을 충족했지만 선행 PER 할인 폭이 20%에 미달합니다.':
        '두 분기 연속 매출이 늘고 영업이익률이 개선됐습니다. 선행 PER도 비교사 중앙값보다 20% 이상 낮습니다.';
      const history=Journal.read(t);
      const last=history.records[0];
      const personal=!conflict && last?.issuer?.cik===r.cik?`<p class="ig-personal"><b>내 판단 · ${esc(last.verdict)}</b>　${esc(last.idea)}
        ${last.issuer.acc!==r.acc?' · 기록 당시와 공시가 달라졌습니다.':''} ${last.due?' · 재점검 '+esc(last.due):''}</p>`:'';
      const link=entries().some(x=>x.ticker===t && x.acc===r.acc && (!x.cik || x.cik===r.cik));
      const html=`<div class="ig-heading"><div><small>${esc(v.group || r.industry)} · ${esc(r.end)} 종료 분기</small>
        <h3 id="ig-title" tabindex="-1">${esc(t)} ${labels.get(t)===t?'':esc(labels.get(t))}</h3></div>
        <button type="button" class="btn small" data-ig-save aria-pressed="${picked}">${picked?'보관 해제':'보관하기'}</button></div>
        <div class="ig-tags">${r.book?.clue?`<b class="ig-tag rb-clue">${r.book.clue==='stable'?'매출 배수·현금 조건 유지':'매출 배수·현금 단서'}</b>`:''}<b class="ig-tag" data-state="${esc(r.status)}">${r.book?.clue?'기존 검사 · ':''}${status(r,live)}</b>
        ${v.cheap?`<b class="ig-tag" data-state="${v.robust===false?'risk':'sample'}">${v.robust===false?'비교군에 민감':v.robust?'한 곳 제외해도 할인 유지':'비교사 3곳 · 민감도 미확인'}</b>`:''}${labels.get(t)===r.name?'':esc(r.name)}</div>
        ${exact?`<div class="ig-return"><button type="button" class="ui-link" data-ig-top>검색·목록 ↑</button><small>${live?'':'판정 대기 · '}SEC ${esc(g.fetched || '미확인')}</small></div>`:''}
        <dl class="ig-stats">${li('매출 증가율',pct(r.growth))}${li('영업이익률',pct(f.opMargin))}
          ${showTrail?li('공시 매출 배수',mult(x.ps))+li('FCF 수익률',pct(x.cashYield)):li('선행 PER',mult(q.fpe))+li('비교 중앙값',mult(v.median))}</dl>
        ${backup.detail(r,d)}
        ${book.summary(r,!!g.replay?.examples)}
        <div class="ig-box"><h4>${esc(evidence?.question || question.title || '성장에 비해 가격이 낮을까?')}</h4>
        <p>${evidence?esc(evidence.read):read.why?esc(read.why):decision}</p>
        ${fromReport && read.why?`<p>${esc(read.why)}</p>`:''}
        ${!evidence && read.why?`<small>${decision}</small>`:''}
        ${evidence?`<small>${decision}　${external(evidence.url,evidence.date+(fromReport?' 분기 공시 · 보관 자료':' 발표'))}</small>`:''}
        ${question.idea?`<p>${esc(question.idea)}</p>`:''}</div>
        <p data-ig-brief><b>반론</b>　${esc(problem)}</p>
        ${read.concern && problem!==read.concern && (!evidence || fromReport)?`<p data-ig-brief>${esc(read.concern)}</p>`:''}
        ${Number.isFinite(v.medianMargin) && f.opMargin<v.medianMargin?`<p data-ig-brief>영업이익률이 비교사 중앙값 ${pct(v.medianMargin)}보다 ${pct(v.medianMargin-f.opMargin,'%p')} 낮습니다. 수익성 차이가 낮은 배수를 설명하는지 확인하세요.</p>`:''}
        <p data-ig-brief><b>다음 확인</b>　${esc(next)} ${nextDate?`<a class="ui-link" href="#calendar">실적 예정 ${esc(nextDate)}</a>`:''}</p>
        ${r.risks?.length>1 || (evidence && r.risks?.length && r.status!=='special') || r.missing?.length?`<details class="ig-caution"><summary>최신 공시로 재확인할 사항 <span>${(r.risks?.length||0)+(r.missing?.length||0)}개</span></summary>
        ${r.book?.archive || r.book?.retained?'<p>아래는 새 판정을 위한 확인 목록입니다. 다른 항목의 보관 수치는 참고용입니다.</p>':''}
        ${r.risks?.map(x=>`<p>${esc(x)}</p>`).join('')||''}${r.missing?.length?`<p>추가 확인 · ${esc(r.missing.join(' / '))}</p>`:''}</details>`:''}
        ${book.growth(r)}
        ${prices(r,q,g)}
        ${book.finance(r,q,filing)}
        ${book.business(r,d,g.demand,g.advanceStudy?.[r.industry],sectorEvidence(r,g,d),same && sample.evidence?.summary && sample.evidence.cik===r.cik?`<details><summary>사업 근거 <span>${esc(sample.evidence.filed)} 연차보고서</span></summary>
        <p>${esc(sample.evidence.summary)}</p><p lang="en">${esc(sample.evidence.text)}</p>${external(sample.evidence.url,'SEC 연차보고서')}</details>`:'')}
        ${management(r,d)}
        ${book.capital(r,r.book?.years && !r.track?.start?'':track(r.track))}
        ${book.scenario(r,q)}
        <div data-ig-private>${personal}</div>${recordForm(r,history,question,conflict,nextDate)}
        <div class="ig-links">${external(filing(r),'SEC 원문')}
        ${link?`<a class="ui-link" href="#opportunities/review/${encodeURIComponent(t)}" data-od-company="${esc(t)}">기업 검토 →</a>`:''}
        ${d.stocks?.[t] && !conflict?`<a class="ui-link" href="#stocks/${encodeURIComponent(t)}">종목 분석 →</a>`:''}
        <button type="button" class="ui-link" data-ig-back>목록으로 ↑</button></div>`;
      return {html,history};
    }
    function followUp(log,day) {
      const {cheap,other,rows,misses}=observation(log,day);
      const comparison=(label,a)=>`<tr><th scope="row">${label}</th><td>${a.total}</td><td>${a.total-a.due}</td><td>${a.due-a.observed}</td>
        <td>${a.observed?a.doubled+' / '+a.observed:'대기'}</td></tr>`;
      return `<details class="ig-rules"><summary>1년 뒤 매출 검증 <span>${rows.length}건 관측</span></summary>
        <p>정상 수집일에 성장 조건과 선행 PER 비교 요건을 갖춘 첫 기록을 기업·분기마다 한 번 보존합니다. 같은 기업의 여러 분기는 독립적인 표본이 아닙니다.</p>
        ${rows.length?`<table><caption>매출 2배 달성 건수 / 후속 실적을 확인한 건수</caption>
        <thead><tr><th>할인 20%</th><th>누적</th><th>대기</th><th>누락</th><th>달성</th></tr></thead>
        <tbody>${comparison('충족',cheap)}${comparison('미달',other)}</tbody></table>
        ${misses.length?`<p>할인 기준을 넘지 못했지만 매출이 두 배 이상 성장한 기업 · ${esc(misses.slice(-8).join(', '))}</p>`:''}
        ${csvBtn('industry-followup',['관측일','기업','CIK','공시','분기말','업종','성장률','영업이익률','매출','주가일','주가','선행 PER','비교군','비교사','중앙값','할인','당시 상태','위험','미확인','평가일','확인 상태','후속 확인일','후속 분기말','후속 매출','후속 이익률','후속 공시'],rows,'industry_observations')}`:
        '<p>아직 정상 관측 기록이 없습니다. 이전 자료를 소급해 성과로 집계하지 않습니다.</p>'}
        <p>첫 관측일에서 1년이 지난 후, 같은 발행사·같은 매출 항목의 365일 전후 10일 이내 분기를 대조합니다. 주가 수익률이나 공개 최종 선정의 성과는 별도로 봐야 합니다.</p></details>`;
    }
    function demandBoard(g) {
      const groups=Object.entries(g.demand?.groups||{}).sort((a,b)=>b[1].n-a[1].n);
      const contracts=demandUI.study(g);
      if (!groups.length) return contracts;
      const pairs=g.rows.filter(r=>r.demand);
      const study=g.advanceStudy;
      const outcome=study?.['전체'];
      const matched=outcome?.matched;
      const history=outcome?`<details id="ig-demand-history"><summary>실제로 다음 분기에 매출 성장률이 올랐나</summary>
        <p>2022~2025년 공시에서 선수 대금 증가율이 매출 증가율을 웃돌았을 때 다음 분기 매출 성장이 빨라진 비율은 ${pct(100*outcome.halves[0].faster/outcome.halves[0].n)}였습니다. 나머지 집단은 ${pct(100*outcome.halves[1].faster/outcome.halves[1].n)}였습니다.</p>
        <p>업종 코드가 같고 결산·제출일 차이가 각각 31일 이내, 현재 매출 증가율 차이가 5%p 이내인 ${matched.total}쌍을 따로 비교했습니다. 다음 실적이 있는 ${matched.n}쌍 중 ${matched.ahead}쌍에서 선수 대금이 앞선 쪽의 성장률 변화가 더 컸습니다. 차이의 중앙값은 ${pct(matched.median,'%p')}입니다.</p>
        <table class="rb-data"><caption>다음 분기 매출 증가율 상승 비율 · 비교 쌍의 변화 차이</caption><thead><tr><th scope="col">공시 연도</th><th scope="col">선수 대금 우세</th><th scope="col">그 외</th><th scope="col">비교 쌍</th><th scope="col">중앙값</th></tr></thead>
        <tbody>${Object.entries(study).filter(([k])=>/^20\d\d$/.test(k)||k==='전체').map(([k,v])=>`<tr><th scope="row">${esc(k)}</th>${v.halves.map(x=>`<td>${pct(100*x.faster/x.n)}<br>${x.n}건</td>`).join('')}<td>${v.matched.n}</td><td>${pct(v.matched.median,'%p')}</td></tr>`).join('')}</tbody></table>
        <small>회계 1→2분기와 2→3분기만 대조합니다. 동일 기업이 여러 번 포함되며 다음 실적이 없는 관측은 비율에서 뺐습니다. 합병이나 기저 효과는 남아 있습니다. 주가 상승률과는 다른 지표입니다.</small>
        </details>`:'';
      const records=pairs.map(r=>{
        const x=r.demand;
        return [r.t,r.cik,r.industry,r.end,x.filed,r.acc,x.previous,x.oldFiled,x.previousAcc,x.tag,x.old,x.amount,x.rate,r.growth,x.gap,x.live?'수집':'보관'];
      });
      return `<details class="ig-rules" id="ig-demand"><summary>산업별 선행 수요 · ${groups.length}개 업종과 개별 기업 ${pairs.length}곳</summary>
        <p>납품 전에 받은 돈이나 미리 청구한 대금이 매출보다 빨리 늘고 있나요? 업종을 누르면 유동계약부채 또는 유동이연매출을 전년과 대조한 기업을 볼 수 있습니다.</p>
        <small>동일 항목을 두 해 모두 확인한 기업이 5곳 이상인 업종입니다. 증가율은 같은 기업 집합의 중앙값입니다. 수주 잔고와 달리 결제 조건·서비스 기간에도 영향을 받습니다. 다음 분기의 실제 매출 전환을 확인하세요.</small>
        ${contracts}${history}
        <table class="rb-data"><caption>전년 동기 대비 · 비교 기업 수 / 업종 전체</caption>
        <thead><tr><th scope="col">업종</th><th scope="col">대조</th><th scope="col">선수 대금</th><th scope="col">매출</th><th scope="col">매출 증가율 초과</th></tr></thead>
        <tbody>${groups.map(([k,v])=>`<tr><th scope="row"><button class="ui-link" type="button" data-ig-sector="${esc(k)}">${esc(k)}</button></th><td>${v.n} / ${v.total}</td><td>${pct(v.rate)}</td><td>${pct(v.sales)}</td><td>${v.ahead}곳</td></tr>`).join('')}</tbody></table>
        ${csvBtn('customer-demand',['종목','CIK','업종','결산','제출','접수번호','전년 결산','전년 제출','전년 접수번호','항목','전년 달러','현재 달러','선수 대금 증가율','매출 증가율','차이 %p','자료'],records,'customer-demand')}
      </details>`;
    }
    function overview(g,open) {
      const path='#opportunities/explore/value/';
      const {counts,clear,compared,clues,stable}=select(g.rows,{mode:'early',sort:'default'},[],new Map());
      const profiles=g.rows.filter(r=>r.book?.evidence).sort((a,b)=>a.t.localeCompare(b.t));
      const links=profiles.map(r=>`<a href="${path}${encodeURIComponent(r.t)}" title="${esc(r.name)}">${esc(r.t)}</a>`).join('');
      return `<details class="ig-overview" ${open?'open':''}>
        <summary>기업 분석 요약 · 보고서 바로가기</summary>
        <p>전체 산업 기준으로 초기 변화 ${fmt(counts.early,0)}곳 중 재무 조건을 모두 충족한 기업은 ${fmt(clear,0)}곳입니다.
        가격까지 비교한 ${fmt(compared,0)}곳 중 ${fmt(clues,0)}곳이 가격 조건을 충족했고, 비교사를 한 곳씩 빼도 남는 기업은 ${fmt(stable,0)}곳입니다.</p>
        <nav aria-label="전체 산업 분석 결과"><a href="${path}view/early">초기 변화</a>
        ${clues?`<a href="${path}view/relative">재무와 가격 ${fmt(clues,0)}곳</a>`:''}
        ${g.replay?.examples?'<a href="'+path+'view/past">과거 검증</a>':''}</nav>
        ${links?`<h4>사업 근거와 반론을 정리한 기업</h4><nav aria-label="기업별 분석 보고서">${links}</nav>`:''}
        ${leaders.board(g)}
        <p><small>종목을 선택하면 일곱 가지 분석과 3년 시나리오를 볼 수 있습니다. 보고서 저장 후 브라우저 인쇄 메뉴에서 PDF로 저장할 수 있습니다.</small></p>
      </details>`;
    }
    function mountContent(root,g,d) {
      const $=s=>root.querySelector(s);
      const labels=new Map(g.rows.map(r=>{
        const local=d.sec?.companies?.[r.t]?.cik===r.cik && d.stocks?.[r.t]?.name;
        return [r.t,local||ReviewModel.label({}, {ticker:r.t,cik:r.cik,refs:[],name:r.name})];
      }));
      const live=g.fresh && today()===g.day;
      const path=location.hash.split('/');
      let target='';
      try { target=decodeURIComponent(path[3] || ''); } catch {}
      if (target) {
        signal=proof=exact=scope=query=selected='';
        kept=false;sort='default';limit=15;
        if (target==='view' && ['early','relative','past','brief'].includes(path[4])) {
          mode='early';
          proof=path[4]==='relative'?'relative':'';
        } else if (target==='theme') {
          let theme;
          try { theme=decodeURIComponent(path[4] || ''); } catch {}
          const n=g.themes.indexOf(theme);
          if (n>=0) scope='theme:'+n;
          mode='both';
        } else {
          mode='all';
          exact=selected=query=target;
        }
      }
      const industryName=(k,name)=>{
        const match=g.rows.filter(r=>typeof k==='number'?r.themes.includes(k):r.industry===k);
        return `${name} · ${match.filter(filters.both[1]).length}/${match.length}${match.length?'곳':''}`;
      };
      const options=items=>items.map(([k,label])=>`<option value="${esc(k)}">${esc(label)}</option>`).join('');
      const sectors=[...new Set(g.rows.map(r=>r.industry))].sort((a,b)=>a.localeCompare(b,'ko'));
      root.innerHTML=`<div class="ig-top"><div class="ig-heading"><div><h2>산업별 가치와 성장</h2>
        <p>${esc(g.quarter || '분기 미확인')} · 미국 상장사 ${fmt(g.stats.count,0)}곳 분석 · 선행 PER 비교 ${fmt(g.stats.comparable,0)}곳</p></div>
        <span id="ig-export"></span></div>
        ${live?'':`<p class="ig-warning">${g.fetched?'SEC '+esc(g.fetched)+' 자료로 대조 중입니다.':'SEC 자료를 기다리고 있습니다.'} 최신 자료 확인 전까지 신규 판정을 보류합니다.</p>`}
        ${backup.overview(d,g.rows)}
        ${overview(g,target==='view' && path[4]==='brief')}
        ${demandBoard(g)}
        <div class="ig-search">
          <label><span class="sr-only">산업 또는 주제</span><select id="ig-scope"><option value="">모든 산업</option>
          <optgroup label="관심 산업 · 성장과 할인 / 전체">${options(g.themes.map((n,i)=>['theme:'+i,industryName(i,n)]))}</optgroup>
          <optgroup label="SEC 업종 · 성장과 할인 / 전체">${options(sectors.map(n=>[n,industryName(n,n)]))}</optgroup></select></label>
          <button type="button" id="ig-tools" class="btn small" aria-expanded="false">검색·정렬</button>
          <label><span class="sr-only">기업명 또는 종목 코드 검색</span><input type="search" id="ig-query" placeholder="기업명, 코드, 비교군, 제품 검색" autocomplete="off"></label>
          <label><span class="sr-only">정렬 기준</span><select id="ig-sort">${options(Object.entries({default:'확인 상태순',growth:'매출 증가율순',perShare:'주당 매출 증가율순',change:'이익률 개선순',margin:'영업이익률순',discount:'PER 할인순',sales:'매출 대비 할인순',cash:'영업현금흐름순',demand:'선수 대금과 매출 증가율 차이순'}))}</select></label>
          <button type="button" class="btn small" id="ig-saved" aria-pressed="${kept}">보관만</button>
          <button type="button" class="ui-link" data-ig-reset>초기화</button></div>
        <div class="ig-filters" role="group" aria-label="조회 조건">${Object.entries(filters).map(([key,[title]])=>
          `<button type="button" data-ig-mode="${key}">${title} <b></b></button>`).join('')}</div>
        <div id="rb-controls" hidden><label>변화 유형<select id="rb-type"><option value="">모든 유형</option>${options(Object.entries(InflectionStudy.labels))}</select></label>
        <label>재무와 가격<select id="rb-proof">${options(Object.entries({'':'모든 기업',relative:'재무 8개 + 가격 단서',stable:'비교사 제외 후에도 유지',
          clear:'재무 8개 충족',unpriced:'8개 충족 · 가격 비교 대기',below:'8개 충족 · 가격 조건 미달',new:'8개 충족 · 기존 성장 미달',pending:'8개 충족 · 기존 성장 미확인',outside:'기존 성장 조건 밖',risk:'재무 미달 있음',unknown:'재무 미확인 있음'}))}</select></label>
        <button id="rb-matches" class="btn small" type="button"></button></div>
        <p class="ig-help" id="ig-help"></p></div>
        <div class="ig-grid"><div class="ig-rail"><p class="sr-only" id="ig-count" role="status"></p>
        <div id="ig-list"></div></div><article id="ig-report" aria-labelledby="ig-title"></article></div>
        ${InflectionStudy.render(g,d.industryHistory,{esc,fmt,pct,mult,usd,external,csvBtn})}
        ${followUp(d.industryHistory,g.day)}
        <details class="ig-rules"><summary>선별 기준과 한계</summary>
        <p>${esc(g.day)} 계산 · SEC 비교 자료 ${fmt(g.stats.count+g.stats.excluded,0)}곳 중 발행사·분기·매출 범위 등 ${fmt(g.stats.excluded,0)}곳 제외. S&amp;P 500 분기 매출 배수 비교 ${fmt(g.stats.salesCompared,0)}곳. 업종별 자료 범위가 달라집니다.</p>
        <p><b>초기 변화</b>　전년 동기 매출 1천만 달러 이상이 공통 조건입니다. 영업흑자 전환은 성장 10%와 이익률 개선 3%p 이상, 적자 축소는 성장 15%와 개선 5%p 이상·영업률 −35% 이상입니다. 양쪽 흑자는 이익률 2%p 개선과 성장 20% 이상 또는 성장 10% 이상·직전 성장 대비 5%p 가속을 봅니다. 고성장 유지는 성장 25% 이상, 직전 10% 이상, 영업률 10% 이상과 하락 2%p 이내입니다.</p>
        <p>사업 전환은 매출 구성이 확인된 기업에서 부문 매출과 비중이 함께 늘고 비중이 30% 이상, 전년보다 20%p 이상 증가한 경우입니다. 보관 공시로 찾은 경우 해당 부문 매출 1천만 달러 이상, 두 해 합계 일치도 요구합니다. 다른 유형과 겹칠 수 있고 인수나 매각이 원인일 수 있습니다. 금융 분류 기업은 개별 확인한 사업부 전환 외 일반 비교를 유보합니다. 8개 재무 조건은 참고 자료까지 쓴 보조 검사입니다. 가격·경영진 점검과 공개 승인을 대신하지 않습니다.</p>
        <p><b>재무와 가격 함께 보기</b>　8개를 모두 충족하고 최근 4분기 영업흑자, 주식보상 차감 후 FCF 양수, 공시 매출 배수 20% 이상 할인, FCF 수익률이 양수이면서 비교 중앙값 이상인 경우입니다. 각 지표는 같은 날 가격과 31일 이내 결산을 비교합니다. 비교사를 하나씩 제외하고도 3곳 이상이 남아야 유지 여부를 계산합니다.</p>
        <p><b>성장</b>　전년 동기 매출 1천만 달러 이상, 최근 분기 매출 15% 이상 증가, 직전 분기도 전년 대비 10% 이상 증가, 최근 분기 영업 흑자와 영업이익률 개선을 모두 요구합니다.</p>
        <p><b>가격</b>　직접 정한 사업 분야, S&amp;P 500 세부 업종, SEC 업종 순으로 비교합니다. 8곳을 넘으면 분기 매출이 가까운 기업을 우선합니다. 최근 7일 안에 날짜가 같고 양수인 선행 PER 3곳 이상의 중앙값보다 20% 이상 낮으면 할인으로 봅니다. 추정치가 틀리거나 비교사 전체가 고평가됐을 수 있습니다.</p>
        <p><b>재무</b>　누적 영업현금흐름 양수, 유동비율 1.2배 이상, 부채총계가 자산의 80% 이하, 매출총이익률 하락 2%p 이내, 주식 수 증가 10% 이하, 주당 매출 성장 10% 이상, FCF 수익률 양수와 비교사 중앙값 이상을 확인합니다.</p>
        <p><b>경영진</b>　최근 명단·위임장·임원과 감사 관련 공시, 주식 보상과 희석을 확인합니다. 3개년 누적 영업현금흐름이 순이익의 70% 미만이거나 잉여현금흐름 흑자가 2회 미만이면 점검합니다. 자료 존재만으로 역량을 판정할 수 없습니다. 성장률과 영업이익률이 모두 비교사보다 낮거나 현금·희석·감사 위험이 있으면 별도 점검합니다.</p>
        <p>실험용 기준입니다. 금융·부동산은 별도 검토하며, SEC 업종만 일치한 경우 사업 비교가 필요합니다. 자동으로 공개 선정하거나 매매를 권하지 않습니다. 관심 산업에는 탐색용 연관 기업이 포함되며 중복될 수 있습니다.</p></details>`;

      InflectionStudy.bind(root);
      const list=$('#ig-list'), report=$('#ig-report'), search=$('#ig-query'), selectScope=$('#ig-scope');
      const byTicker=new Map(g.rows.map(r=>[r.t,r]));
      const tools=$('#ig-tools');
      tools.setAttribute('aria-expanded',String(!!query || kept || sort!=='default'));
      tools.onclick=()=>tools.setAttribute('aria-expanded',String(tools.getAttribute('aria-expanded')!=='true'));
      search.value=query;
      selectScope.value=scope;
      if (selectScope.selectedIndex<0) selectScope.value=scope='';
      $('#ig-sort').value=sort;
      function show(t,move) {
        selected=t;
        const r=byTicker.get(t);
        report.hidden=!r;
        if (!r) { report.innerHTML=''; return; }
        list.querySelectorAll('[data-ig-company]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.igCompany===t)));
        const {html,history}=detail(r,g,d,labels,live);
        report.innerHTML=html;
        const q=quoteFor(r,g);
        book.bind(report,r,q);
        ResearchReport.bind(report,r,g,q);
        const eps=$('[data-ig-eps]'), per=$('[data-ig-per]');
        if (eps) {
          function update(){
            const result=eps.validity.valid && scenario(q.fpe,+per.value,eps.valueAsNumber);
            $('[data-ig-output]').textContent=result?`3년 누적 ${pct(result.total)} · 연평균 ${pct(result.annual)}. 이 배수에서 주가가 두 배가 되려면 주당이익이 매년 ${pct(result.double)} 변해야 합니다.`:'−90~100% 사이의 정수를 입력하세요.';
          }
          eps.oninput=per.onchange=update;
          update();
        }
        const form=$('.ig-note');
        if (form) form.onsubmit=e=>{e.preventDefault();record(form,r,g,q,history,live);};
        if (move) {
          $('#ig-title').focus({preventScroll:true});
          if (matchMedia('(max-width:820px)').matches || report.getBoundingClientRect().top<0) report.scrollIntoView();
        }
      }
      function results(focusMore=false) {
        const collection=saved();
        const {list:rows,counts,growthPriced,extra,clear,compared,clues,stable}=select(exact?g.rows.filter(r=>r.t===exact):g.rows,{scope,query,mode,sort,kept,signal,proof},collection,labels);
        $('#rb-controls').hidden=mode!=='early';
        $('#rb-type').value=signal;
        $('#rb-proof').value=proof;
        $('#rb-matches').hidden=!clues;
        $('#rb-matches').textContent=`재무와 가격 함께 보기 ${clues}곳`;
        $('#rb-matches').setAttribute('aria-pressed',String(proof==='relative' && !signal));
        root.querySelectorAll('[data-ig-mode]').forEach(b=>{
          b.setAttribute('aria-pressed',String(b.dataset.igMode===mode));
          b.querySelector('b').textContent=fmt(counts[b.dataset.igMode],0);
        });
        $('#ig-count').textContent=filters[mode][0]+' '+rows.length+'곳';
        $('#ig-saved').setAttribute('aria-pressed',String(kept));
        $('#ig-export').innerHTML=rows.length?csvBtn('industry-scan',
          ['계산일','SEC 수집일','새 판정 가능','종목','기업','CIK','분기 말','접수번호','업종','비교군','매출 성장률(%)','직전 성장률(%)','영업이익률(%)','주가 기준일','주가(USD)','선행 PER','비교사','비교 중앙값','PER 할인(%)','FCF 수익률(%)','유동비율','기본 주식 수 변화(%)','부채/자산(%)','분기 매출 배수 할인(%)','경영진 확인일','상태','위험','미확인','한 곳 제외 할인 최저(%)','한 곳 제외 할인 최고(%)','비교 영업이익률(%)','비교 성장률(%)','초기 변화','재무 충족','재무 미달','재무 미확인','최근 12개월 매출 배수','비교 매출 배수','FCF 수익률 차이(%p)','참고 주당 매출 증가율','참고 분기 FCF','참고 누적 FCF','보조 근거 제출일',
            '보관 종가 대조','시가총액(USD)','공시 매출 배수','공시 FCF 수익률(%)','주식보상 차감 수익률(%)','후행 PER','참고 비교사','매출 배수 할인(%)','공시 FCF 수익률 차이(%p)','가격 단서','12개월 FCF(USD)','12개월 보상 차감 FCF(USD)','연속 10% 성장 분기','보상 기준일','보상 총액(USD)','보상 가치조정액(USD)','참고 유동비율','참고 기본주식 변화(%)','참고 부채/자산(%)','가장 크게 성장한 항목(증가액 기준)','성장 기여도(%p)','해당 항목 전년 고정 시 성장률(%)','최대 매출 항목','현재 비중(%)','가격 조건 미달','가격 조건 미확인','직전 분기 말 주식 수','최근 분기 말 주식 수','분기 순증감(주)','분기 증감 사유(주)','직전 분기 공시','영업이익·FCF 흑자 비교사','흑자 비교사 대비 할인(%)','흑자 비교사 대비 수익률 차이(%p)',
            '3개년 순이익률(%)','3개년 FCF 마진(%)','3개년 순이익률 적용 PER','3개년 FCF 마진 적용 수익률(%)','사업 질문','경쟁·수요 반론','가설 재검토 조건','사업 근거',
            '분기보고서','위임장 공시일','위임장','위임장 근거','경영진 등 8-K 확인 항목','8-K 원문'],
          rows.map(r=>[g.day,g.fetched,live?'예':'아니오',r.t,r.name,r.cik,r.end,r.acc,r.industry,r.value.group,r.growth,r.prior,r.financial.opMargin,
            quoteFor(r,g).asof,quoteFor(r,g).price,g.quotes[r.t]?.fpe,r.value.peers.join(' '),r.value.median,r.value.gap,g.quotes[r.t]?.fcf_yield,
            r.financial.liquidity,r.financial.dilution,r.financial.liabilitiesPct,r.quarterValue?.gap,r.management.peopleDate,status(r,live),r.risks?.join(' / '),r.missing?.join(' / '),r.value.lowGap,r.value.highGap,r.value.medianMargin,r.value.medianGrowth,
            r.book?.trigger,r.book?.checks?.clear.join(' / '),r.book?.checks?.fail.join(' / '),r.book?.checks?.missing.join(' / '),g.quotes[r.t]?.ps,r.value.salesBasis?.median,r.value.cashBasis?.gap,
            r.book?.current?.perShare,r.book?.current?.fcf,r.book?.ytd?.fcf,r.book?.archive?.filed,
            quoteFor(r,g).reference?'예':'',quoteFor(r,g).market_cap,r.book?.ttm?.ps,r.book?.ttm?.cashYield,r.book?.ttm?.ownerYield,r.book?.ttm?.pe,
            r.book?.relative?.peers.join(' '),r.book?.relative?.ps?.gap,r.book?.relative?.cashYield?.gap,
            ({stable:'제외해도 유지',sensitive:'비교사에 민감',small:'제외 표본 부족'})[r.book?.clue],
            r.book?.ttm?.fcf,r.book?.ttm?.afterSbc,r.book?.streak,r.book?.pay?.end,r.book?.pay?.total,r.book?.pay?.adjusted,
            r.book?.current?.liquidity,r.book?.current?.dilution,r.book?.current?.liabilitiesPct,
            r.book?.drivers?.leading,r.book?.drivers?.lift,r.book?.drivers?.flat,r.book?.drivers?.lines[0].name,r.book?.drivers?.lines[0].weight,
            r.book?.priceChecks?.fail.join(' / '),r.book?.priceChecks?.missing.join(' / '),r.book?.shares?.start,r.book?.shares?.end,r.book?.shares?.net,
            r.book?.shares?.moves.map(x=>x.label+' '+x.shares).join(' / '),r.book?.shares?.prevAcc,
            r.book?.relative?.profitable?.peers.join(' '),r.book?.relative?.profitable?.ps?.gap,r.book?.relative?.profitable?.cashYield?.gap,
            r.book?.margins?.netMargin,r.book?.margins?.fcfMargin,r.book?.margins?.pe,r.book?.margins?.cashYield,
            r.book?.evidence?.question,r.book?.evidence?.counter,r.book?.evidence?.break,r.book?.evidence?.url,
            filing(r),r.management?.proxy?.date||r.book?.pay?.filed||r.book?.proxyReceipt?.date,
            r.management?.proxy?.url||((r.book?.pay||r.book?.proxyReceipt)?.acc?filing({cik:r.cik,acc:(r.book.pay||r.book.proxyReceipt).acc}):''),
            r.management?.proxy?'제출 목록':r.book?.pay?'보상 대조':r.book?.proxyReceipt?'보관 · 최신 여부 미확인':'미확인',
            [...(r.management?.events||[]),...(r.book?.events||[])].map(x=>x.date+' '+(x.codes||[]).join(' ')).join(' / '),
            [...(r.management?.events||[]),...(r.book?.events||[])].filter(x=>x.acc).map(x=>filing({cik:r.cik,acc:x.acc})).join(' / ')
          ]),'industry-scan'):'';
        $('#ig-help').textContent=({
          both:`성장 조건을 통과한 ${fmt(counts.growth,0)}곳 중 ${fmt(growthPriced,0)}곳의 선행 PER을 비교했습니다. 중앙값보다 20% 이상 낮은 기업을 표시합니다.`,
          early:`초기 변화 ${counts.early}곳 중 재무 8개 충족 ${clear}곳 · 가격 비교 가능 ${compared}곳, 대기 ${clear-compared}곳 · 가격 조건 충족 ${clues}곳 · 비교사 한 곳씩 제외해도 유지 ${stable}곳. 현재 ${rows.length}곳 표시.`,
          sales:'성장 조건을 통과하고 시가총액을 한 분기 매출로 나눈 값이 비교 중앙값보다 20% 이상 낮습니다. 계절성과 마진 차이에 주의하세요.',
          growth:'전년 대비 두 분기 연속 매출 성장과 영업 흑자·이익률 개선을 확인했습니다. 가격은 별도 검토가 필요합니다.',
          priced:'최근 7일 안에 선행 PER을 같은 날짜로 비교할 수 있는 기업입니다. 금융·부동산은 별도 기준이 필요합니다.',
          demand:'전년 동기와 같은 유동계약부채 또는 유동이연매출을 확인한 기업입니다. 작은 기저와 청구 시점에 유의하세요.',
          all:'같은 발행사를 한 번만 표시합니다. 미확인은 0점이나 탈락으로 계산하지 않습니다.'
        })[mode];
        const shown=rows.slice(0,limit);
        list.innerHTML=shown.map(r=>`<button type="button" data-ig-company="${esc(r.t)}">
          <span><b>${esc(r.t)}${collection.includes(r.t)?' ★':''}</b><small>${esc(labels.get(r.t))}</small></span>
          <span><b>${pct(r.growth)}</b><small>매출 증가율</small></span>
          ${mode==='demand'?`<span><b>${pct(r.demand.rate)}</b><small>선수 대금 증가율</small></span>`:mode==='early'?`<span class="rb-reason"><b>${esc(signal==='mix'&&r.book?.mix?'사업 전환':r.book?.trigger||'확인 중')}</b><small>${r.book?.clue==='stable'?'재무 + 가격 유지':r.book?.clue?'재무 + 가격 단서':r.book?.checks?.clear?.length===8?(r.book?.priceChecks?.missing.length===0?'가격 조건 미달':'가격 비교 대기'):r.book?.checks?.fail?.length?'재무 미달 있음':'재무 미확인'}</small></span>`:
            `<span><b>${diff((mode==='sales'?r.quarterValue:r.value)?.gap)}</b><small>${mode==='sales'?'매출 배수':'선행 PER'}</small></span>`}
        </button>`).join('')+(shown.length<rows.length?`<button class="ui-link" type="button" data-ig-more>더 보기 · ${shown.length} / ${rows.length}</button>`:'') ||
          `<p class="ig-empty">이 조건에 해당하는 기업이 없습니다. ${counts.all && mode!=='all'?
            '<button class="ui-link" data-ig-mode="all">현재 범위 전체 보기</button>':'<button class="ui-link" data-ig-reset>초기화</button>'}</p>`;
        if (!focusMore) show(shown.some(r=>r.t===selected)?selected:shown[0]?.t || '',false);
        else {
          list.querySelectorAll('[data-ig-company]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.igCompany===selected)));
          list.children[limit-15]?.focus();
        }
      }
      function refresh(){
        if (location.hash.startsWith('#opportunities/explore/value/')) history.replaceState(null,'','#opportunities/explore/value');
        exact='';limit=15;selected='';results();list.scrollTop=0;
      }
      root.onclick=e=>{
        const b=e.target.closest('button');
        if (!b) return;
        if (b.hasAttribute('data-ig-sector')) {
          selectScope.value=scope=b.dataset.igSector;
          search.value=query=signal=proof='';kept=false;mode='demand';
          $('#ig-sort').value=sort='demand';
          $('#ig-demand').open=false;
          refresh();
          $('[data-ig-mode=demand]').focus();
          selectScope.scrollIntoView({block:'center'});
        }
        if (b.hasAttribute('data-ig-company')) {
          if (b.dataset.igCompany!==selected) show(b.dataset.igCompany,true);
          else {$('#ig-title').focus({preventScroll:true});report.scrollIntoView();}
        }
        if (b.hasAttribute('data-ig-mode')) {
          mode=b.dataset.igMode;refresh();
          if (!b.isConnected) root.querySelector('.ig-filters [aria-pressed=true]')?.focus();
        }
        if (b.hasAttribute('data-ig-more')) {limit+=15;results(true);}
        if (b.id==='ig-saved') {kept=!kept;refresh();}
        if (b.hasAttribute('data-ig-top')) {
          selectScope.focus({preventScroll:true});
          window.scrollTo(0,0);
        }
        if (b.hasAttribute('data-ig-back')) {
          const active=list.querySelector('[aria-pressed=true]');
          active?.focus();active?.scrollIntoView({block:'center'});
        }
        if (b.hasAttribute('data-ig-save')) {
          const action=toggle(selected);
          if (!action) {b.textContent='저장 권한 확인';return;}
          b.setAttribute('aria-pressed',String(action.adding));
          b.textContent=action.adding?'보관 해제':'보관하기';
          if (kept) {
            refresh();
            ($('#ig-report:not([hidden]) [data-ig-save]') || $('#ig-saved')).focus();
          } else list.querySelector('[aria-pressed=true] b').textContent=selected+(action.adding?' ★':'');
        }
        if (b.hasAttribute('data-ig-reset')) {
          signal=proof='';kept=false;mode='both';search.value=query=selectScope.value=scope='';$('#ig-sort').value=sort='default';
          refresh();if (search.offsetWidth) search.focus();else selectScope.focus();
        }
      };
      $('#rb-matches').onclick=()=>{signal='';proof=proof==='relative'?'':'relative';refresh();};
      $('#rb-type').onchange=e=>{signal=e.target.value;refresh();};
      $('#rb-proof').onchange=e=>{proof=e.target.value;refresh();};
      $('#mr-filter')?.addEventListener('change', e=>{ $('#mr-results').innerHTML=leaders.filter(g,e.target.value); });
      search.oninput=()=>{query=search.value;mode=query.trim()?'all':'both';refresh();};
      selectScope.onchange=()=>{scope=selectScope.value;refresh();};
      $('#ig-sort').onchange=e=>{sort=e.target.value;refresh();};
      results();
      if (target && exact && $('#ig-title') && matchMedia('(max-width:820px)').matches) {
        $('#ig-title').focus({preventScroll:true});
        report.scrollIntoView({block:'start'});
      }
      if (target && exact && path[4]==='execution' && $('#ig-title')) {
        const step=$('[data-lens="5"]');
        step.open=true;
        step.querySelector('summary').focus({preventScroll:true});
        step.scrollIntoView({block:'start'});
      }
      if (target==='view' && path[4]==='brief') {
        const summary=$('.ig-overview>summary');
        summary.focus({preventScroll:true});
        $('.ig-top').scrollIntoView({block:'start'});
      }
      if (target==='view' && path[4]==='past' && $('#rb-past')) {
        $('#rb-past').open=true;
        const heading=$('#rb-past>summary');
        heading.focus({preventScroll:true});
        heading.scrollIntoView({block:'start'});
      }
    }
    async function mount(d) {
      const root=document.getElementById('ig');
      if (!root) return;
      root.innerHTML='<p role="status" class="ig-empty">산업별 기업을 대조하고 있습니다…</p>';
      try {
        if (cache?.generated_at!==d.generated_at) {
          const g=await readData('data/industry-scan.json');
          if (!root.isConnected) return;
          if (g?.generated_at!==d.generated_at || g.version!==1 || g.day!==d.reviewDay ||
              !Array.isArray(g.rows) || g.rows.length!==g.stats?.count) throw Error();
          cache=g;
        }
        if (!cache.rows.length) {
          root.innerHTML='<div class="ig-top"><p class="ig-empty" role="status">같은 분기 공시 자료를 기다리고 있습니다. 아직 기업을 비교할 수 없습니다.</p>'+backup.overview(d,[],true)+'</div>';
          return;
        }
        mountContent(root,cache,d);
      } catch {
        if (!root.isConnected) return;
        cache=null;
        root.innerHTML='<div class="ig-top"><p class="ig-empty" role="status">대시보드와 같은 시각의 분석 자료를 받지 못했습니다. <button class="btn small" type="button">다시 받기</button></p>'+backup.overview(d,[],true)+'</div>';
        root.querySelector('button').onclick=()=>mount(d);
      }
    }
    return {mount,visibleTicker:()=>document.getElementById('ig')?selected:''};
  }
  return {create,scenario,select,status,observation};
})();
if (typeof module!=='undefined') module.exports=IndustryScan;
