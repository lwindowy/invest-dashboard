// The queue is shared across the list, the mobile detail route and industry links.
// Filters live for this visit only. Bookmarks and notes use the existing storage keys.
'use strict';
function createReviewList({$,esc,fmt,signed,desk,entries,stockFile,studyBoard,bookmarks,changeBookmark,
                           recorded,canRecord,issuerStatus,retryIssuer,priceStatus,today,clearRoute}) {
  const {icon,dialog}=DashboardUI;
  const model=ReviewModel;
  const narrow=matchMedia('(max-width:820px)');
  const defaults={stage:'',sector:'',price:'',decision:'',query:'',sort:'default',only:false};
  const decisions={new:'미결정',...WeeklyStudy.types};
  const pricing={ready:'선행 PER 비교 가능',partial:'주가 확인·PER 비교 대기',missing:'주가 미확인'};
  const filters={...defaults};
  const sorts={default:'기본 순서',growth:'매출 증가율순',date:'최근 검토순',name:'이름순'};
  const stages={'':'전체',queue:'정성 검토',conditional:'조건부'};
  const by=name=>$('rd-'+name);
  const md=iso=>iso ? esc(iso.slice(5).replace('-','.')) : '';
  const ymd=iso=>iso ? esc(iso.replaceAll('-','.')) : '기준일 미확인';
  const pct=(v,sign=false,unit='%')=>Number.isFinite(v) ? sign?signed(v,1,unit):fmt(v,1)+unit : '미확인';
  let data,items=[],active,sector='',opened='',nextFocus='',back,scrollTop=0;
  const selected=()=>active && model.reference(active,sector || filters.sector);
  const label=()=>active.label+(active.ticker===active.label?'':' · '+active.ticker);
  const paused=()=>data.dailyReview?.paused || data.dailyReview?.date!==today();
  const current=()=>by('firms')?.querySelector('[aria-pressed=true]');
  const announce=text=>{by('live').textContent=text;};
  function panel(d) {
    const date=d.dailyReview?.date;
    return `<div class="od-matrix" id="review-desk">
      <section class="od-queue od-pane" aria-label="검토 대기 기업">
        <div class="od-queue-head">
          <div class="od-between">
            <h2>검토 대기 <span id="rd-count"></span><span class="od-count-unit">곳</span>${date?`<small class="od-asof">${md(date)} 기준</small>`:''}</h2>
            <div class="od-stack">
              <button class="icon-btn" id="rd-kept" data-rd="kept" aria-label="검토 대기 중 북마크만 보기" title="검토 대기 중 북마크만 보기"></button>
              <button class="icon-btn" id="rd-filter" data-rd="filter" aria-label="산업과 정렬" aria-haspopup="dialog" title="산업과 정렬">${icon('sliders',19)}</button>
            </div>
          </div>
          <label class="od-search">${icon('search',17)}<input type="search" id="rd-query" placeholder="기업명 또는 종목 코드 검색" aria-label="검토 대기 기업 검색" autocomplete="off" value="${esc(filters.query)}"></label>
          <div class="od-stages" role="group" aria-label="검토 유형">${Object.entries(stages).map(([stage,name])=>
            `<button class="od-flat" data-rd-stage="${stage}">${name} <span></span></button>`).join('')}</div>
          <div id="rd-applied"></div>
        </div>
        <div class="od-list-head"><span>기업 · 검토할 점</span><button class="od-flat" data-rd="growth" aria-haspopup="dialog">매출 전년비 ${icon('info',13)}</button></div>
        <div class="od-firms" id="rd-firms" role="group" aria-label="기업 선택"></div>
        <div class="od-list-foot"><span>전년 동기 대비 · SEC</span><button class="ui-link" data-rd="criteria" aria-haspopup="dialog">검토 기준 ${icon('info',14)}</button></div>
      </section>
      <article id="rd-detail" class="od-detail od-pane" aria-label="기업 검토 내용"></article>
      <span id="rd-live" class="od-sr" role="status"></span>
    </div>`;
  }
  function filterDialog() {
    const names=[...new Set([...(data.sectors || []).map(x=>x.name),...items.flatMap(x=>x.refs.map(y=>y.name))].filter(Boolean))];
    const option=(v,name,selected)=>`<option value="${esc(v)}"${v===selected?' selected':''}>${esc(name)}</option>`;
    const modal=dialog('rd-options','산업과 정렬',`
      <label class="ui-field">산업<select id="rd-industry"><option value="">전체 산업</option>
        ${names.map(n=>option(n,n,filters.sector)).join('')}</select></label>
      ${data.reviewPrices?`<label class="ui-field">가격 비교<select id="rd-pricing">
        ${option('','전체',filters.price)}
        ${Object.entries(pricing).map(([v,n])=>option(v,n+' · '+items.filter(x=>desk.priceState(data,x)===v).length+'곳',filters.price)).join('')}
        </select></label>`:''}
      <label class="ui-field">내 주간 결정<select id="rd-decision">${option('','전체',filters.decision)}
        ${Object.entries(decisions).map(([v,n])=>option(v,n,filters.decision)).join('')}</select></label>
      <label class="ui-field">정렬<select id="rd-sort">
        ${Object.entries(sorts).map(([k,v])=>option(k,v,filters.sort)).join('')}</select></label>
      <div class="ui-actions"><button class="btn" id="rd-reset">조건 초기화</button><button class="btn primary" id="rd-apply">적용</button></div>`);
    by('apply').onclick=()=>{
      filters.sector=by('industry').value;
      filters.sort=by('sort').value;
      filters.price=by('pricing')?.value || '';
      filters.decision=by('decision').value;
      sector='';
      modal.close();
      renderList();
    };
    by('reset').onclick=()=>{modal.close();reset();};
  }
  function reset(name='',ticker='') {
    Object.assign(filters,defaults,{sector:name});
    sector='';
    nextFocus=ticker;
    if (by('firms')) {
      by('query').value='';
      renderList();
      by('query').focus({preventScroll:true});
    }
  }
  function row(x, saved) {
    const ref=model.reference(x,filters.sector), t=x.ticker, focus=t===active?.ticker;
    const topic=model.question(x,ref).topic;
    return `<button class="od-flat od-firm" data-rd-ticker="${esc(t)}" aria-pressed="${focus}" tabindex="${narrow.matches || focus?0:-1}">
      <span class="od-identity"><span class="od-line"><strong>${esc(x.label)}</strong>
        ${x.label!==t?`<span class="od-ticker">${esc(t)}</span>`:''}
        ${saved.includes(t)?icon('book',13,true)+'<span class="od-sr">북마크</span>':''}</span>
        <span class="od-sub">${esc(topic)}${!filters.stage && x.key==='conditional'?' · 조건부':''}</span></span>
      <span class="od-growth">${pct(ref?.row.scale?.growth,true)}</span>${icon('right',15)}</button>`;
  }
  function ensureVisible() {
    const list=by('firms'), b=current();
    if (!b || narrow.matches) return;
    if (b.offsetTop<list.scrollTop) list.scrollTop=b.offsetTop;
    if (b.offsetTop+b.offsetHeight>list.scrollTop+list.clientHeight)
      list.scrollTop=b.offsetTop+b.offsetHeight-list.clientHeight;
  }
  function pricePool() {
    const states=new Map(studyBoard.current().items.map(i=>[i.cik,i.kind]));
    return items.filter(x=>(!filters.price || desk.priceState(data,x)===filters.price) &&
      (!filters.decision || (states.get(x.cik) || 'new')===filters.decision));
  }
  function renderList(keep=false) {
    const saved=bookmarks(), {all,list}=model.filter(pricePool(),filters,saved);
    const wanted=nextFocus || active?.ticker;
    active=list.find(x=>x.ticker===wanted) || list[0];
    if (active?.ticker!==wanted) sector='';
    nextFocus='';
    by('count').textContent=list.length;
    for (const b of document.querySelectorAll('[data-rd-stage]')) {
      const stage=b.dataset.rdStage;
      b.setAttribute('aria-pressed',String(stage===filters.stage));
      b.querySelector('span').textContent=stage?all.filter(x=>x.key===stage).length:all.length;
    }
    by('kept').setAttribute('aria-pressed',String(filters.only));
    by('kept').innerHTML=icon('book',18,filters.only);
    by('filter').setAttribute('aria-pressed',String(!!filters.sector || !!filters.decision || !!filters.price || filters.sort!=='default'));
    const markers=[filters.sector,pricing[filters.price],decisions[filters.decision],filters.only?'북마크':'',filters.sort!=='default'?sorts[filters.sort]:''].filter(Boolean);
    by('applied').innerHTML=markers.length?`<div class="od-between od-active-filters"><span>${esc(markers.join(' · '))}</span>
      <button class="ui-link" data-rd="reset">초기화</button></div>`:'';
    const blank=items.length?'조건에 맞는 기업이 없습니다.':paused()?'심사 자료를 기다리고 있습니다.':'현재 대기 기업이 없습니다.';
    by('firms').innerHTML=list.map(x=>row(x,saved)).join('') ||
      `<div class="od-blank">${blank}${items.length?'<button class="ui-link" data-rd="reset">조건 초기화</button> <a href="#opportunities/saved">보관함 전체 보기</a>':'<a href="#opportunities/explore">직접 탐색 열기</a>'}</div>`;
    by('firms').scrollTop=keep?scrollTop:0;
    ensureVisible();
    renderDetail();
    announce('검토 대기 '+list.length+'곳');
  }

  function narrative(ref) {
    if (!ref) return '<p class="od-analysis">이 기업의 공시 접수번호와 일치하는 심사 기록이 없습니다. 상세 화면에서 원문을 확인하세요.</p>';
    const q=model.question(active,ref);
    const line=(key,name,iconName,text)=>`<div class="od-thought od-${key}"><h4>${icon(iconName,17)}${name}</h4><p>${esc(text)}</p></div>`;
    const industry=q.specific?model.industryQuestion(active,ref):null;
    const doc=desk.disclosure(active,ref);
    const fact=doc?`<div class="od-thought od-receipt"><h4>${icon('list',17)}공시 근거</h4><div>
      <p>${esc(doc.summary)}</p>
      <details><summary>${ymd(doc.filed)} 제출 · 원문 확인</summary>
        <blockquote lang="en">${esc(doc.text)}</blockquote>
        <a href="${esc(doc.url)}" target="_blank" rel="noopener noreferrer">SEC 연차보고서 ↗</a></details></div></div>`:'';
    const related=industry?`<details class="od-industry-question"><summary>${esc(ref.name)} 관점도 보기</summary>
      <p><b>${esc(industry.title)}</b></p><p>${esc(industry.idea)}</p>
      <p>${esc(industry.risk)}</p><p>${esc(industry.next)}</p></details>`:'';
    return `<section class="od-analysis"><h3>${esc(q.title)}</h3>${fact}
      ${line('case',q.specific?'기업 가설':'가설','chart',q.idea)}${line('risk',q.specific?'병목·반론':'반론','alert',q.risk)}${line('next','다음 확인','target',q.next)}
      ${related}
      ${active.key==='conditional'?'<p class="od-conditions">조건부 검토 · 변동 원인과 회복 근거를 추가로 확인하세요.</p>':''}</section>`;
  }
  function stats(ref) {
    const s=ref.row.scale || {}, m=ref.row.metrics || {};
    const fact=(label,value,foot='전년 동기 대비')=>`<div><span>${label}</span><strong>${value}</strong><small>${foot}</small></div>`;
    return `<div class="od-stats">${fact('매출 증가율',pct(s.growth,true))}
      ${fact('영업이익률',pct(s.margin),Number.isFinite(s.change)?'전년 대비 '+pct(s.change,true,'%p'):'당기 기준')}
      ${fact('주식 수 변화',pct(m.dilution,true),'기본 가중평균')}</div>`;
  }
  function fallback(s, message) {
    const note=`<div class="od-unavailable">${icon('info',15)}<span>${message}</span></div>`;
    if (![s.before,s.margin].every(Number.isFinite)) return note;
    const min=Math.min(0,s.before,s.margin), range=Math.max(0,s.before,s.margin)-min || 1;
    const bar=(name,value,cls)=>`<div class="od-margin-row od-${cls}"><span>${name}</span>
      <div class="od-track" aria-hidden="true"><i style="left:${100*(Math.min(value,0)-min)/range}%;width:${100*Math.abs(value)/range}%"></i><b style="left:${-100*min/range}%"></b></div>
      <strong>${pct(value)}</strong></div>`;
    return `<div class="od-margins"><h4>영업이익률 비교</h4>
      ${bar('전년 동기',s.before,'old')}${bar('이번 분기',s.margin,'new')}${note}</div>`;
  }
  function revenue(holder, rows, stale) {
    const max=Math.max(...rows.map(q=>q.revenue)) || 1;
    const amount=q=>fmt(q.revenue/1e8,q.revenue>0 && q.revenue<1e9?2:0);
    holder.innerHTML=`<div class="od-bars">
      <div class="od-between"><strong>분기 매출${stale?' · 이전 자료':''}</strong><span>억 달러</span></div>
      <div class="od-bar-area">${rows.map((q,i)=>{
        const cls=i===rows.length-1?'od-latest':i===rows.length-5?'od-prior':'';
        const value=ymd(q.end)+' 매출 '+fmt(q.revenue)+'달러';
        const date=ymd(q.end).slice(2,7);
        return `<button class="od-flat od-bar ${cls}" type="button" aria-label="${amount(q)} ${date} · ${value} · 분기별 매출 표 열기" title="${value}" aria-haspopup="dialog">
          <span class="od-bar-fill" style="height:${80*q.revenue/max}%"><span>${amount(q)}</span></span>
          <span class="od-xlabel">${date}</span></button>`;
      }).join('')}</div></div>`;
    holder.onclick=e=>{
      if (!e.target.closest('.od-bar')) return;
      dialog('rd-revenue',label()+' 분기 매출',`<p class="sub">SEC · 미국 달러${stale?' · 마지막으로 확인한 이전 자료':''}</p>
        <table class="od-table"><thead><tr><th>분기 종료일</th><th>매출 (달러)</th></tr></thead>
        <tbody>${rows.map(q=>`<tr><th scope="row">${ymd(q.end)}</th><td>${fmt(q.revenue)}</td></tr>`).join('')}</tbody></table>`);
    };
  }
  async function plot(item,ref) {
    const holder=by('plot'), s=ref?.row.scale || {};
    if (!holder || !ref) return;
    const missing='같은 기준의 연속 분기 매출을 확인하지 못했습니다.';
    if (!data.stocks[item.ticker] || !s.end) {
      holder.innerHTML=fallback(s,missing);
      return;
    }
    holder.innerHTML='<div class="od-unavailable" role="status">분기 매출을 확인하고 있습니다…</div>';
    try {
      const {financials}=await stockFile(item.ticker);
      if (!holder.isConnected) return;
      const rows=model.history(financials,s.end,item.cik ?? data.sec?.companies?.[item.ticker]?.cik);
      if (rows.length) revenue(holder,rows,financials.stale);
      else holder.innerHTML=fallback(s,missing);
    } catch {
      if (holder.isConnected) holder.innerHTML=fallback(s,'매출 자료 수신 실패 · <button class="ui-link" data-rd="retry">다시 받기</button>');
    }
  }
  function noteButton() {
    if (!active) return '';
    const t=active.ticker;
    if (!canRecord(t)) return `<button class="btn small" data-rd="identity" aria-haspopup="dialog">${icon('info',16)}발행사 확인</button>`;
    return `<button class="btn primary" data-hyp="${esc(t)}" aria-haspopup="dialog">${icon('pen',16)}${recorded(t)?'내 가설':'가설 기록'}</button>`;
  }
  function updateNote() {
    if (by('note')) by('note').innerHTML=noteButton();
  }
  function schedule() {
    const now=today(), next=data.stocks[active.ticker]?.fund?.earnings?.next;
    const prior=studyBoard.current().next.find(e=>e.cik===active.cik);
    const proposed=WeeklyStudy.schedule(now,next);
    const due=prior?.due || proposed.due;
    const title=prior?'내 재점검':proposed.source==='earnings'?'실적 발표 예정':'재점검 제안';
    const info=prior && proposed.source==='earnings' && next!==due?' · 실적 예정 '+md(next):
      !prior && proposed.source==='suggestion'?' · 실적일 미확인':'';
    return `${icon('day',16)}<span>${title} <b>${ymd(due)}</b>${info}</span>`;
  }
  function renderDetail() {
    // A desktop selection or a filter may replace a company opened via a link.
    // Keep the route in sync so a refresh cannot reopen the old company.
    if (opened && active?.ticker!==opened) {
      opened='';
      back=null;
      clearRoute();
    }
    const show=!!opened && active?.ticker===opened;
    $('od-root').classList.toggle('od-opened',show);
    if (narrow.matches && !show) {by('detail').innerHTML='';return;}
    if (!active) {
      by('detail').innerHTML=`<div class="od-blank">${items.length?'검색어나 산업 조건을 바꿔 보세요.':'검토할 기업이 들어오면 이곳에 가설과 분기 실적이 표시됩니다.'}
        <a href="#opportunities/history">검증 기록 보기</a></div>`;
      return;
    }
    const ref=selected(), t=active.ticker, saved=bookmarks().includes(t);
    const sectorInput=active.refs.length>1 && !filters.sector ?
      `<label class="od-choose-sector">${esc(ref.name)} ${icon('down',14)}
        <select id="rd-ref" aria-label="심사한 산업">${active.refs.map(r=>
          `<option value="${esc(r.name)}"${ref===r?' selected':''}>${esc(r.name)} · ${md(r.date)}</option>`).join('')}</select></label>`:
      `<span>${esc(ref?.name || '심사 산업 미확인')}</span>`;
    by('detail').innerHTML=`<div class="od-mobile-back">
      <button class="ui-link" data-rd="back" id="rd-back">${icon('back',18)}검토 목록</button>
      <button class="od-flat" data-sync-open>${paused()?'자료 대기 · ':''}${md(data.dailyReview.date)} 목록</button></div>
      <div class="od-detail-in"><div class="od-headrow">
        <div class="od-company"><h2>${esc(active.label)}</h2><span>${active.label===t?'':esc(t)}</span>
          <span class="od-stage">${stages[active.key]}</span></div>
        <div class="od-actions"><button class="icon-btn od-mark" data-rd="save" aria-label="북마크" title="북마크" aria-pressed="${saved}">${icon('book',19,saved)}</button>
          <div id="rd-note">${noteButton()}</div></div></div>
        <div class="od-meta">${sectorInput}${ref?.date?`<span>·</span><span>${md(ref.date)} 검토</span>`:''}</div>
        ${narrative(ref)}
        ${ref?`<section class="od-figures"><div class="od-between"><h3>분기 실적</h3>
          <span class="od-source">SEC · ${ref.row.scale?.end?ymd(ref.row.scale.end)+' 기준':'기준일 미확인'}</span></div>
          <div class="od-financial"><div id="rd-plot"></div>${stats(ref)}</div></section>`:''}
        <div class="od-detail-foot">
          <div class="od-schedule" id="rd-schedule">${schedule()}</div>
          <div class="study-actions"><button class="ui-link" data-rd="evidence" aria-haspopup="dialog">재무·가격·공시 보기 ${icon('arrow',17)}</button>
            <a class="ui-link" href="#opportunities/explore/value/${encodeURIComponent(t)}">가치·성장 비교</a>
            ${studyBoard.control(active)}</div>
        </div>
      </div>`;
    plot(active,ref);
  }

  function refreshPrice() {
    const target=document.querySelector('#rd-body [data-rd-price]');
    if (!target || !active || !data) return;
    const status=data.reviewPrices?'ready':priceStatus();
    target.innerHTML=status==='error'?
      '<p>스크리너 가격을 받지 못했습니다. <button class="btn small" data-retry-scr>다시 받기</button></p>':
      status==='loading'?'<p role="status">가격을 확인하고 있습니다…</p>':desk.priceCard(data,active);
  }
  function evidence() {
    dialog('rd-evidence','재무·가격·공시',`<article id="rd-body">
      ${desk.card(data,active,selected())}</article>`,true);
    refreshPrice();
  }
  function choose(t) {
    const item=items.find(x=>x.ticker===t);
    if (!item) return;
    sector='';
    active=item;
    if (narrow.matches) {
      back={hash:location.hash,y:scrollY,ticker:t};
      location.hash='opportunities/review/'+encodeURIComponent(t);
      return;
    }
    $('od-missing').hidden=true;
    for (const b of by('firms').querySelectorAll('[data-rd-ticker]')) {
      const focus=b.dataset.rdTicker===t;
      b.setAttribute('aria-pressed',String(focus));
      b.tabIndex=focus?0:-1;
    }
    ensureVisible();
    renderDetail();
    announce(label()+' 검토 내용 표시');
  }
  function goBack() {
    if (back?.ticker===opened) history.back();
    else location.hash='opportunities/review';
  }
  function save() {
    const t=active.ticker;
    const result=changeBookmark(t);
    if (!result) {
      dialog('rd-error','북마크를 저장할 수 없습니다','<p>브라우저의 저장 공간과 사이트 설정을 확인해 주세요.</p>');
      return;
    }
    if (filters.only && !result.adding && narrow.matches) {goBack();return;}
    renderList(true);
    (by('detail').querySelector('.od-mark') || by('kept')).focus({preventScroll:true});
    announce(t+(result.adding?' 북마크 추가':' 북마크 해제'));
  }
  function identity() {
    const status=issuerStatus();
    const modal=dialog('rd-issuer','발행사 확인',status==='loading'?'<p>공시 접수번호와 발행사를 확인하고 있습니다.</p>':
      '<p>같은 기업의 같은 분기 공시인지 확인한 뒤 가설을 기록할 수 있습니다. 기존 기록은 내 기록에서 확인하세요.</p>'+
      (status==='error'?'<button class="btn" id="rd-retry-id">발행사 정보 다시 받기</button>':''));
    if (by('retry-id')) by('retry-id').onclick=()=>{modal.close();retryIssuer();};
  }
  const actions={
    filter:filterDialog, reset:()=>reset(), back:goBack, evidence, save, identity,
    kept:()=>{filters.only=!filters.only;renderList();},
    growth:()=>dialog('rd-growth','매출 전년비','<p>심사에 사용한 분기 매출을 전년 같은 분기와 비교한 증가율입니다. 기준 분기는 기업마다 다를 수 있습니다.</p><p>근거가 없으면 미확인으로 표시합니다.</p>'),
    criteria:()=>dialog('rd-criteria','검토 기준',`
      <p>재무 심사를 거친 기업의 사업과 가격을 검토하는 목록입니다. 여러 산업에서 심사한 기업은 한 번만 셉니다.</p>
      <p><b>정성 검토</b>는 경쟁우위와 가격을, <b>조건부 검토</b>는 실적 변동 원인과 회복 근거까지 확인합니다.</p>
      <p>이번 주 최종 선정은 별도 승인 절차를 거칩니다. 목록의 순서는 투자 순위가 아닙니다.</p>
      <p>북마크는 이 브라우저의 직접 탐색 보관함과 공유됩니다. 가설은 내 기록에서 확인할 수 있습니다.</p>
      ${paused()?'<p class="notice">최신 심사 자료 대기 중입니다. 이전 검토일과 분기 종료일을 확인하세요.</p>':''}`),
    retry:()=>plot(active,selected())
  };
  function click(event) {
    const b=event.target.closest('button');
    if (!b) return;
    if (b.dataset.rdTicker) choose(b.dataset.rdTicker);
    else if (b.hasAttribute('data-rd-stage')) {
      filters.stage=b.dataset.rdStage;
      renderList();
    } else if (b.dataset.rd) actions[b.dataset.rd]();
  }
  function keydown(e) {
    const b=e.target.closest('[data-rd-ticker]');
    if (!b || narrow.matches || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;
    const target={ArrowDown:b.nextElementSibling,ArrowUp:b.previousElementSibling,
      Home:by('firms').firstElementChild,End:by('firms').lastElementChild};
    if (!Object.hasOwn(target,e.key)) return;
    e.preventDefault();
    const next=target[e.key];
    if (next) {choose(next.dataset.rdTicker);next.focus({preventScroll:true});}
  }

  function readItems() {
    items=entries();
  }
  function refreshIdentity() {
    if (!by('firms')) return;
    by('issuer')?.close();
    const focused=current()===document.activeElement;
    readItems();
    renderList(true);
    if (focused) current()?.focus({preventScroll:true});
    if (by('body') && active) {
      // Keep expanded excerpts, prices and scroll position in the open report.
      const head=document.createElement('div');
      head.innerHTML=desk.card(data,active,selected());
      by('body').querySelector('.rd-title').replaceWith(head.querySelector('.rd-title'));
      const facts=by('body').querySelector('.rd-facts > section'), updated=head.querySelector('.rd-facts > section');
      if (facts && updated && facts.innerHTML!==updated.innerHTML) {
        const opened=new Set([...facts.querySelectorAll('details[open] > summary')].map(s=>s.textContent));
        for (const s of updated.querySelectorAll('details > summary'))
          if (opened.has(s.textContent)) s.parentElement.open=true;
        facts.replaceWith(updated);
      }
      refreshPrice();
    }
  }
  function leave() {
    opened='';
    back=null;
    data=null;
    items=[];
  }
  function mount(snapshot,ticker) {
    const root=$('review-desk');
    if (!root) {leave();return;}
    const previous=opened;
    opened=ticker || '';
    data=snapshot;
    if (!data.reviewPrices) filters.price='';
    readItems();
    if (opened && !items.some(x=>x.ticker===opened)) {
      opened='';
      clearRoute();
      $('od-missing').hidden=false;
    }
    if (opened) {
      nextFocus=opened;
      if (!model.filter(pricePool(),filters,bookmarks()).list.some(x=>x.ticker===opened)) {
        Object.assign(filters,defaults);
        sector='';
        by('query').value='';
      }
    }
    const reading=()=>{root.dataset.reading='';};
    if (opened || filters.sector || filters.price || filters.decision || filters.only || filters.stage || scrollTop) reading();
    root.addEventListener('focusin',reading);
    root.onclick=e=>{reading();click(e);};
    root.onkeydown=keydown;
    root.onchange=e=>{
      if (e.target.id!=='rd-ref') return;
      sector=e.target.value;
      renderDetail();
      by('ref')?.focus({preventScroll:true});
    };
    by('query').oninput=e=>{filters.query=e.target.value;renderList();};
    by('firms').onscroll=e=>{scrollTop=e.target.scrollTop;if (scrollTop) reading();};
    renderList(true);
    if (!narrow.matches) return;
    if (opened) {
      window.scrollTo(0,0);
      by('back')?.focus({preventScroll:true});
    } else if (previous) {
      const y=back?.hash===location.hash?back.y:null;
      current()?.focus({preventScroll:true});
      if (y!=null) window.scrollTo(0,y);
      else current()?.scrollIntoView({block:'nearest'});
      back=null;
    }
  }
  narrow.addEventListener('change',()=>{if (by('firms')) renderList(true);});
  window.addEventListener('storage',e=>{
    if (by('firms') && (!e.key || e.key==='scanSaved.v1')) renderList(true);
  });
  function visibleTicker() {
    return by('detail')?.childElementCount ? active?.ticker : null;
  }
  function refreshDecision() {
    if (by('firms') && filters.decision) renderList(true);
    else if (active && by('schedule')) by('schedule').innerHTML=schedule();
  }
  return {panel,mount,leave,reset,refreshPrice,refreshIdentity,updateNote,visibleTicker,refreshDecision};
}
