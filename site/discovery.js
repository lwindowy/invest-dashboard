// Routes remain plain hash links so an analysis can be opened or bookmarked directly.
'use strict';
function createDiscovery({esc,fmt,today,weekRange,weeklyCompanies,weeklyPicks,entries,studyBoard}) {
  const {icon}=DashboardUI;
  // Spanning hidden columns would reserve space for them and split percentages.
  const narrow=matchMedia('(max-width:820px)');
  const columnsFor=kind=>narrow.matches?4:kind==='scan'?6:5;
  narrow.addEventListener('change',()=>{
    const table=document.querySelector('.od-market-table');
    if (!table) return;
    const count=columnsFor(table.matches('.od-scan')?'scan':'discover');
    table.querySelectorAll('.od-stock-more>td').forEach(cell=>{cell.colSpan=count;});
  });
  const views=[['review','list','기업 검토'],['explore','compass','직접 탐색'],['saved','book','보관함'],['history','history','검증 기록']];
  const scopes=[['sectors','산업별'],['value','가치·성장'],['screener','스크리너'],['new','S&P 500'],['hidden','미국 상장사'],['old','업종 비교']];
  const md=iso=>esc(iso.slice(5).replace('-','.'));
  const current=(k,key)=>k===key?' aria-current="page"':'';
  function status(d) {
    const r=d.dailyReview;
    const b=d.sourceHealth?.sec?.backup;
    if (r?.paused && String(r.paused).includes('SEC') && d.reviewDay===today() &&
        (b?.updated || (b?.quarters && !b.unavailable))) return '대체 자료 사용';
    if (r?.paused) return String(r.paused).includes('SEC')?'SEC 자료 대기':'심사 일시정지';
    if (!r || r.date!==today() || !r.results?.length) return '심사 자료 대기';
    if (r.results.some(x=>!['보류','조건부 검토','정성 검토','자료 부족'].includes(x.status))) return '심사 미완료';
    return d.errors?.length || Object.values(d.series).some(s=>s.stale || s.value==null)?'일부 자료 지연':'';
  }
  function intro(d,view,tools) {
    const w=weekRange(), warning=status(d), approved=weeklyPicks(w,today());
    const gate=WeeklyStudy.publicState(d,today());
    const selected=approved.length?'공개 선정 '+approved.length+'곳':gate==='disconnected'?'선정 목록 미연결':
      gate!=='complete'?'공개 심사 대기':'공개 선정 없음';
    return `<header class="od-intro">
      <div><div class="od-heading"><h1>기회 발굴</h1>
        ${view==='review'?'<a class="ui-link od-research" href="#opportunities/explore/value/view/brief">기업 분석 →</a>':''}
        <button type="button" class="ui-link od-tools" id="od-tools" aria-haspopup="dialog">${icon('tools',16)}종목 도구</button></div>
        <div class="od-data-status"><span class="od-weekRange">${md(w.start)} – ${md(w.end)}</span>
          <button class="od-flat" id="od-picks" aria-haspopup="dialog">${selected}${approved.length?icon('down',14):''}</button>
          <button class="od-flat od-delay${warning?'':' od-ready'}" data-sync-open aria-haspopup="dialog">${warning?'<i></i>'+warning:'자료 상태'} ${icon('info',15)}</button>
        </div>
      </div>
      <nav class="od-views" aria-label="기회 발굴">${views.map(([k,s,title])=>
        `<a href="#opportunities/${k}" data-od-view="${k}"${current(k,view)}>${icon(s,17)}${title}</a>`).join('')}</nav>
      <dialog class="ui-dialog narrow" id="od-picker" aria-labelledby="od-picker-title">
        <div class="ui-head"><h2 id="od-picker-title">종목 도구</h2><button class="icon-btn" data-ui-close aria-label="닫기">${icon('close',20)}</button></div>
        <div class="ui-body"><p class="notice" id="od-tool-notice" hidden></p>${tools}</div>
      </dialog>
    </header>
    <p class="notice" id="od-missing" hidden>이 기업은 현재 검토 대기 목록에 없습니다. 목록을 다시 확인해 주세요.</p>
    ${approved.length && view==='review'?`<div class="od-pane od-approved"><b>이번 주 선정</b>
      <button class="ui-link" data-od-picks>${approved.map(x=>esc(x.ticker)).join(' · ')} · 근거 보기 ${icon('right',16)}</button></div>`:''}`;
  }
  function nav(scope,d,hidden) {
    const count={sectors:d.sectors?.length,hidden:hidden?.rows.length};
    return `<nav class="od-scope" aria-label="탐색 범위">${scopes.map(([k,title])=>
      `<a href="#opportunities/explore${k==='sectors'?'':'/'+k}" data-scan-view="${k}"${current(k,scope)}>${esc(title)}<span id="od-size-${k}">${count[k]?fmt(count[k]):''}</span></a>`).join('')}</nav>`;
  }
  let selectedTool='';
  function mount(visibleTicker) {
    const button=document.getElementById('od-tools');
    if (!button) return;
    marketConditions();
    const ticker=document.getElementById('pick45');
    if (ticker) {
      if ([...ticker.options].some(x=>x.value===selectedTool)) ticker.value=selectedTool;
      ticker.onchange=()=>{selectedTool=ticker.value;};
    }
    button.onclick=()=>{
      const selected=visibleTicker(), notice=document.getElementById('od-tool-notice');
      const available=selected && ticker && [...ticker.options].some(o=>o.value===selected);
      if (available) ticker.value=selectedTool=selected;
      notice.hidden=!selected || available;
      notice.textContent=notice.hidden?'':selected+'은 관심 목록 밖입니다. 아래 도구는 선택한 관심 종목에만 적용됩니다.';
      document.getElementById('od-picker').showModal();
    };
    const jump=document.querySelector('[data-od-weeks]');
    if (jump) jump.onclick=()=>{
      const panel=document.getElementById('weekly-audit');
      panel.open=true;
      panel.querySelector('summary').focus();
      panel.scrollIntoView({block:'start'});
    };
    const picks=()=>DashboardUI.dialog('od-week','이번 주 선정 내역',weeklyCompanies(weekRange(),today()));
    document.querySelectorAll('#od-picks,[data-od-picks]').forEach(b=>{b.onclick=picks;});
  }
  function fold(title,html,kind='') {
    if (!html) return '';
    return `<details class="od-fold"${kind?' id="od-'+kind+'"':''}>
      <summary>${esc(title)}${icon('down',17)}</summary>${html}</details>`;
  }
  function sectors(d,index,content) {
    const list=d.sectors;
    if (!list?.length) return '<div class="od-market">산업 자료가 없습니다.</div>';
    const r=d.dailyReview;
    return `<section class="od-browse-layout sector-board">
      <div class="od-industries">
        <h2>산업별 조사</h2>
        <label class="od-industry-select ui-field"><select id="od-sector" aria-label="산업 선택">
          ${list.map((s,i)=>`<option value="${i}"${i===index?' selected':''}>${esc(s.name)}</option>`).join('')}</select></label>
        <div class="od-industry-options">${list.map((s,i)=>
          `<button class="od-flat" data-focus-sector="${i}" aria-pressed="${i===index}">${esc(s.name)}${icon('right',15)}</button>`).join('')}</div>
        ${r?.sector && list[r.index]?`<div class="od-rotation">
          <button class="ui-link" data-od-rotation="${r.index}">${r.date===today()&&!r.paused?'오늘':'최근'} 점검 · ${esc(r.sector)}</button>
          <span>다음 · ${esc(list[(r.index+1)%list.length]?.name)}</span></div>`:''}
      </div>
      <article id="sector-content" class="od-sector-detail">${content}</article></section>`;
  }
  function sector(s,last,details,demand='') {
    const members=entries().filter(x=>x.refs.some(r=>r.name===s.name));
    const point=(name,value)=>`<div><dt>${name}</dt><dd>${esc(value || '미확인')}</dd></div>`;
    const n=members.length;
    return `<div class="od-between"><h2>${esc(s.name)}</h2><span class="od-source">${last?.date?md(last.date)+' 검토':'심사 전'}</span></div>
      <p>${esc(s.demand)} <a class="ui-link" href="#opportunities/explore/value/theme/${encodeURIComponent(s.name)}">이 산업의 가치·성장 비교 ${icon('arrow',16)}</a></p>
      <dl class="od-points">${point('현재 병목',s.now)}${point('다음 병목',s.next)}
        ${point('수혜 가설',s.value)}${point('반론',s.risk)}</dl>
      ${demand}
      <div class="od-between"><h3>검토 대기 ${n}곳</h3>
        ${n?`<a href="#opportunities/review" class="ui-link" data-od-sector-list>목록에서 보기 ${icon('arrow',16)}</a>`:''}</div>
      ${n?`<div class="od-chips">${members.map(x=>
        `<a class="btn small" href="#opportunities/review/${encodeURIComponent(x.ticker)}" data-od-sector-list="${esc(x.ticker)}">${esc(x.ticker)}${icon('right',13)}</a>`).join('')}</div>`:
        '<p class="od-none">이 산업에 연결된 검토 대기 기업이 없습니다.</p>'}
      ${details}`;
  }
  function days(week,record,now) {
    return Array.from('월화수목금토일',(weekday,i)=>{
      const day=new Date(Date.parse(week)+i*86400000).toISOString().slice(0,10);
      const kind=record?.days?.includes(day)?'확인':record?.incomplete?.includes(day)?'불완전':
        day>now?'예정':day===now?'대기':'미확인';
      return {day,weekday,kind};
    });
  }
  function history(d,details) {
    const w=weekRange(), now=today(), record=d.weeklyAudit?.[w.start];
    const week=days(w.start,record,now), batches=record?.batches || {}, picks=record?.picks || [];
    const observed=week.filter(({day})=>batches[day]);
    const review=d.dailyReview;
    const description=review?.paused?esc(review.paused)+(review.date?' · '+esc(review.date)+'까지의 기업 목록을 표시합니다.':''):
      '심사 자료와 승인 내역이 모두 있는 날만 확인으로 표시합니다.';
    return `<section class="od-audit od-pane" id="od-history">
      <div class="od-between"><h2>이번 주 심사 기록</h2><span class="od-source">${w.start.slice(0,4)} · ${md(w.start)} – ${md(w.end)}</span></div>
      <p>${description}</p>
      <div class="od-days">${week.map(({day,weekday,kind})=>
        `<div${day===now?' class="od-today" aria-current="date"':''}><span>${weekday}<span>요일</span></span>
          <strong>${Number(day.slice(-2))}</strong><small>${kind}</small></div>`).join('')}</div>
      <div class="od-week-info">
        <div><h3>주간 선정</h3>${picks.length?
          `<button class="ui-link" data-od-weeks>${picks.map(x=>esc(x.ticker)).join(' · ')} 근거 보기 ${icon('down',15)}</button>`:
          week.every(x=>x.kind==='확인')?'<p>7일 심사 완료 · 최종 선정 0곳</p>':
          week.some(x=>x.kind==='확인')?'<p>확인한 날에 선정 없음 · 주간 결과 미확정</p>':'<p>정상 심사 기록 대기</p>'}
          <p>매주 최대 세 곳까지 직접 선정합니다. 대기 목록은 여러 날에 걸친 검토 대상입니다.</p></div>
        <div><h3>주간 기록이 있는 날</h3>
          ${observed.length?observed.map(({day,kind})=>`<p>${md(day)} · ${esc(batches[day].sector)} · ${kind}</p>`).join(''):
            '<p>이번 주에 저장된 일별 집계가 없습니다.</p>'}
          <p>기록이 빠진 날에는 심사 결과를 추정하지 않습니다.</p></div>
      </div>
      <h3 class="od-audit-more">검증 자료</h3>
      <div class="od-records">${details}</div>
    </section>`;
  }
  function marketTop(kind,title,source,query,scope,options,open) {
    const sec=kind==='discover';
    return `<div class="od-market-top">
      <div><h2>${title}</h2><p>${source}</p></div>
      <label class="od-search">${icon('search',17)}
        <input type="search" id="${kind}-query" autocomplete="off" aria-label="결과 내 검색"
          value="${esc(query)}" placeholder="${sec?'기업명 또는 종목 코드 검색':'기업명, 종목 코드, 업종 검색'}"></label>
      </div>
      <div class="od-filter-bar">
        ${scope}
        <button class="btn small" data-od-filters aria-controls="od-options" aria-describedby="od-conditions" aria-expanded="${open}">${icon('sliders',16)}필터</button>
        <button class="ui-link" data-od-all>조건 해제</button>
      </div>
      <div id="od-options"${open?'':' hidden'}>${options}</div>
      <p id="od-conditions"></p>
      <div id="${kind}-status" role="status"></div>`;
  }
  function marketConditions() {
    const form=document.getElementById('od-options');
    if (!form) return;
    const labels=[];
    const theme=form.querySelector('[data-scan-theme][aria-pressed=true]');
    if (theme && theme.dataset.scanTheme!=='0') labels.push(theme.textContent);
    for (const field of form.querySelectorAll('select')) {
      if (!field.value || field.value==='all' || field.value==='month') continue;
      const title=field.dataset.discover==='base'?'전년 동기 매출 ':'';
      labels.push(title+field.selectedOptions[0].textContent);
    }
    document.getElementById('od-conditions').textContent=labels.join(' · ');
  }
  function marketRow(kind,index,row,values,kept,details,review) {
    const t=esc(row.t),name=esc(row.n || row.name),id=kind+'-row-'+index;
    const link=review?`<a class="ui-link" href="#opportunities/review/${encodeURIComponent(row.t)}" data-od-company="${t}">검토 내용 보기 ${icon('arrow',15)}</a>`:'';
    const caution=row.tag==='partial'?'일부 매출':row.tag==='combined'?'준비금 포함':'';
    return `<tr class="od-stock" data-od-row="${t}">
      <th scope="row"><button class="od-flat od-stock-link" aria-expanded="false" aria-controls="${id}">
        <span>${t}${icon('down',13)}</span><small>${name}</small>${caution?`<small class="od-caution">${caution}</small>`:''}
      </button></th>
      ${values.map(v=>`<td>${v}</td>`).join('')}
      <td><button type="button" class="icon-btn" data-${kind}-save="${t}" aria-label="${t} 후보 보관" title="보관함" aria-pressed="${kept}">${icon('book',17,kept)}</button></td>
      </tr><tr id="${id}" class="od-stock-more" hidden><td colspan="${columnsFor(kind)}">${details}${link}</td></tr>`;
  }
  const peerColumns=['기업','세부 업종','위험 등급','매출 성장','3개월','업종 대비','선행 PER','필요 EPS 성장률'];
  function peerRow(company,values,detail) {
    const {symbol,name,stale}=company;
    return `<details class="peer-row" data-peer="${esc(symbol)}">
      <summary class="peer-cols">
        <span><b>${esc(symbol)}</b>${stale?'<em>이전 값</em>':''}<small>${esc(name || symbol)}</small></span>
        ${values.map((v,i)=>`<span><span class="sr-only">${peerColumns[i+1]} </span>${v}</span>`).join('')}
        ${icon('down',16)}
      </summary>
      ${detail}
    </details>`;
  }
  function peerTable(rows) {
    if (!rows) return '<p class="empty">해당 후보가 없습니다. <button class="btn small" type="button" data-op-reset>조건 초기화</button></p>';
    return `<div class="peer-table">
      <div class="peer-cols peer-head" aria-hidden="true">${peerColumns.map(label=>`<span>${label}</span>`).join('')}</div>
      ${rows}</div>`;
  }
  // Keep the user's open comparisons as the financial rows arrive or filters change.
  function refreshPeers(box,draw) {
    if (!box) return;
    const key=d=>d.id || d.closest('[data-peer]')?.dataset.peer+':'+(d.dataset.peerPart || 'row');
    const open=new Set([...box.querySelectorAll('details[open]')].map(key));
    const active=document.activeElement;
    const summary=box.contains(active) && active.matches('summary')?key(active.parentElement):null;
    box.innerHTML=draw();
    for (const d of box.querySelectorAll('details')) {
      if (open.has(key(d))) d.open=true;
      if (summary===key(d)) d.querySelector('summary').focus({preventScroll:true});
    }
  }
  function pager(kind,total,start,limit,size) {
    if (total<=size) return '';
    const end=Math.min(total,start+limit);
    const more=end<total?`<button class="btn small" data-${kind}-more>${Math.min(size,total-end)}개 더 보기</button>`:'';
    return `<div class="od-pager">
      ${more}
      <nav aria-label="검색 결과 페이지">
        <button class="icon-btn" aria-label="이전 페이지" data-od-start="${Math.max(0,start-size)}"${start?'':' disabled'}>${icon('left')}</button>
        <span>${fmt(start+1)}–${fmt(end)} / ${fmt(total)}</span>
        <button class="icon-btn" aria-label="다음 페이지" data-od-start="${end}"${end<total?'':' disabled'}>${icon('right')}</button>
      </nav></div>`;
  }
  function marketTable(kind,rows) {
    const map=kind==='scan';
    const columns=map?['분야','1주','1개월','연초 대비']:['분기 말','매출 증가율','영업이익률'];
    return rows?`<table class="od-market-table od-${kind}" aria-label="${map?'S&P 500 수익률':'미국 상장사 매출 비교'}">
      <thead><tr><th scope="col">기업</th>${columns.map(x=>`<th scope="col">${x}</th>`).join('')}
        <th scope="col"><span class="od-sr">보관</span></th></tr></thead><tbody>${rows}</tbody></table>`:
      '<div class="od-blank">조건에 맞는 기업이 없습니다. 검색어와 필터를 확인하세요.<button class="ui-link" data-od-all>조건 해제</button></div>';
  }
  function toggleRow(row,open) {
    const button=row.querySelector('button[aria-controls]');
    row.nextElementSibling.hidden=!open;
    button.setAttribute('aria-expanded',String(open));
  }
  function saved(tickers) {
    return `<section class="od-pane od-saved"><div class="od-headrow"><h2>보관한 기업 <span>${tickers.length}곳</span></h2>
      <a class="ui-link" href="#opportunities/explore">직접 탐색 ${icon('right',15)}</a></div>
      <div data-study-summary>${studyBoard.summary()}</div>
      <p class="hint">이 브라우저에 보관한 전체 목록입니다. 기업 번호와 분기 공시가 확인되면 주간 결정을 남길 수 있습니다.</p>
      <p id="saved-message" role="status"></p><div id="saved-companies"></div></section>`;
  }
  function savedRows(d, tickers, map, hidden, screen) {
    if (!tickers.length) return '<div class="od-blank">아직 보관한 기업이 없습니다. 기업 검토나 직접 탐색에서 북마크를 누르세요.</div>';
    const reviews=new Map(entries().map(x=>[x.ticker,x]));
    const listed=new Map((hidden?.rows || []).map(x=>[x.t,x.name]));
    const sp=new Map((map?.rows || []).map(r=>[r[map.fields.indexOf('t')],r[map.fields.indexOf('n')]]));
    const scr=new Map((screen?.rows || []).map(r=>[r.ticker,r.name]));
    return tickers.map(t=>{
      const r=reviews.get(t), watch=Object.hasOwn(d.stocks,t), url=encodeURIComponent(t);
      const name=watch?d.stocks[t].name:r?.name || sp.get(t) || listed.get(t) || scr.get(t);
      const areas=[r && (r.key==='queue'?'정성 검토':'조건부 검토'),watch && '관심 종목',sp.has(t) && 'S&amp;P 500',
        listed.has(t) && '미국 상장사',scr.has(t) && '스크리너'].filter(Boolean);
      return `<article class="od-save-row"><div><b>${esc(t)}</b> ${esc(name || '')}
        <small>${areas.join(' · ') || '현재 자료에서 기업 확인 필요'}</small></div>
        <div>${r?`<a class="ui-link" href="#opportunities/review/${url}">검토 보기</a>`:''}
        ${watch?`<a class="ui-link" href="#stocks/${url}">종목 분석</a>`:
          `<a class="ui-link" href="https://finance.yahoo.com/quote/${url}" target="_blank" rel="noopener noreferrer">시세 ↗</a>`}
        ${listed.has(t)?`<a class="ui-link" href="#opportunities/explore/value/${url}">가치·성장</a>`:''}
        ${d.marketResearch?.digest && /^[A-Z]{1,5}$/.test(t)?`<a class="ui-link" href="#opportunities/review/market/company/${url}">전 산업 대조</a>`:''}
        ${studyBoard.control(studyBoard.find(t))}
        <button type="button" class="btn small" data-unsave="${esc(t)}" aria-label="${esc(t)} 보관 해제">보관 해제</button></div></article>`;
    }).join('');
  }
  return {intro,nav,mount,saved,savedRows,fold,sectors,sector,days,history,marketTop,marketRow,marketTable,marketConditions,toggleRow,pager,peerRow,peerTable,refreshPeers};
}
