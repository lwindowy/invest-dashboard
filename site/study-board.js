// Personal weekly study choices are kept independent of public research approvals and hypotheses.
'use strict';
function createStudyBoard({esc,fmt,today,data,entries,listed,desk,changed}) {
  const W=WeeklyStudy, {dialog,icon}=DashboardUI;
  const md=date=>date.slice(5).replace('-','.');
  const range=start=>md(start)+' – '+md(W.plus(start,6));
  const current=()=>W.summary(W.read().events,today());
  const onFile=x=>entries().find(r=>r.ticker===x.ticker && r.cik===x.cik);
  const link=x=>`https://www.sec.gov/Archives/edgar/data/${x.cik}/${x.acc.replace(/-/g,'')}/${x.acc}-index.htm`;
  const original=x=>`<a class="ui-link" href="${link(x)}" target="_blank" rel="noopener noreferrer">분기 공시 ↗</a>`;
  const option=(v,name,active)=>`<option value="${esc(v)}"${active===v?' selected':''}>${esc(name)}</option>`;
  const issue=e=>({
    limit:'공부할 기업은 한 주에 최대 3곳입니다. 기존 기업을 보류하거나 점검을 마친 뒤 다시 시도하세요.',
    occupied:'먼저 이번 주 공부 목록을 확인하세요.',
    changed:'다른 창에서 기록을 바꿨습니다. 작성한 내용을 복사한 뒤 다시 열어 주세요.',
    format:'기업 번호, 날짜와 입력 내용을 확인하세요.'
  }[e.message] || '저장하지 못했습니다. 브라우저의 권한과 저장 공간을 확인하세요.');
  function find(t) {
    const item=entries().find(x=>x.ticker===t);
    if (item) return item;
    const records=listed()?.rows?.filter(r=>r.t===t);
    if (records?.length!==1) return null;
    const row=records[0];
    return {ticker:t,cik:row.cik,end:row.end,acc:row.acc,name:row.name || t};
  }
  function control(item) {
    if (!W.identity(item)) return '';
    const saved=current().items.find(x=>x.cik===item.cik);
    const title=saved?W.types[saved.kind]+' · 수정':'공부·보류 결정';
    return `<button class="btn small study-choose" type="button" data-study-edit="${esc(item.ticker)}" aria-haspopup="dialog">${title}</button>`;
  }
  function summary() {
    const snap=W.read(), now=today(), state=W.summary(snap.events,now);
    const selected=state.study.map(x=>x.ticker).join(' · ');
    const title=snap.error?'기기 기록 확인 필요':state.zero?'이번 주 공부 0곳으로 기록':
      selected?`내 공부 ${state.study.length}/3 · ${selected}`:'이번 주 공부 미결정';
    const subtitle=snap.error?'브라우저 저장 권한과 기록을 확인하세요.':
      `보류 ${state.held.length}곳 · 재점검할 기업 ${state.due.length}곳`;
    return `<div class="study-line"><div><strong>${esc(title)}</strong><small>${subtitle}</small></div>
      <button type="button" class="ui-link" data-study-open aria-haspopup="dialog">주간 결정 ${icon('right',15)}</button></div>`;
  }
  function refresh() {
    for (const box of document.querySelectorAll('[data-study-summary]')) box.innerHTML=summary();
    const state=current();
    for (const b of document.querySelectorAll('[data-study-edit]')) {
      const x=find(b.dataset.studyEdit);
      const saved=state.items.find(i=>i.cik===x?.cik);
      b.textContent=saved?W.types[saved.kind]+' · 수정':'공부·보류 결정';
    }
    const board=document.getElementById('study-board');
    if (board?.open) render(board);
    changed();
  }
  function store(event,snap,modal) {
    try {
      if (event.date!==today()) throw Error('changed');
      W.append(event,snap);
    } catch (e) {
      modal.querySelector('[role=status]').textContent=issue(e);
      return;
    }
    modal.close();
    refresh();
  }
  function choose(item,fromHistory=false) {
    if (!W.identity(item)) return;
    const now=today(), start=W.week(now), snap=W.read();
    const prior=W.latest(snap.events).find(x=>x.cik===item.cik);
    const same=W.exact(item,prior);
    const currentChoice=prior && W.week(prior.date)===start?prior.kind:'';
    const next=data().stocks[item.ticker]?.fund?.earnings?.next;
    const {due,source}=W.schedule(now,fromHistory?null:next,prior?.due);
    const ref=item.refs?.[0];
    const q=ref?ReviewModel.question(item,ref):null;
    const snapshot=fromHistory?null:desk.prices(data(),item);
    const hasQuote=snapshot && Number.isFinite(snapshot.own.price) && snapshot.own.price>0;
    const question=same?prior.question:q?.next || '';
    const name=item.label || item.name;
    const modal=dialog('study-editor',item.ticker+' · 이번 주 결정',`<form class="study-form">
      <div><b>${esc(name)}</b> · ${range(start)} <br><small>${esc(item.end)} 종료 분기 · ${original(item)}</small></div>
      ${fromHistory?'<p class="notice">현재 검토 목록에서 찾지 못해 저장 당시의 공시로 기록합니다.</p>':
        W.publicState(data(),now)!=='complete'?'<p class="notice">오늘 심사가 끝나지 않았습니다. 공시 기준일을 확인하세요.</p>':''}
      ${prior && !same?`<p class="notice">이전 결정과 공시가 다릅니다. ${esc(prior.date)}에 남긴 질문은 ${esc(prior.question)}</p>`:''}
      <label class="ui-field">내 결정<select name="kind" required>${option('','선택하세요',currentChoice)}
        ${Object.entries(W.types).map(([v,label])=>option(v,label,currentChoice)).join('')}</select></label>
      <label class="ui-field">결정 이유<textarea name="reason" rows="2" maxlength="600" required placeholder="확인한 근거 또는 보류 이유">${esc(same && currentChoice?prior.reason:'')}</textarea></label>
      <label class="ui-field"><span data-question-label>남은 질문</span><textarea name="question" rows="3" maxlength="600" required placeholder="다음에 무엇을 확인할까요?">${esc(question)}</textarea></label>
      <div data-due><label class="ui-field">다시 볼 날짜<input name="due" type="date" min="${now}" value="${due}" required></label>
        <small>${source==='prior'?'지난번에 정한 날짜입니다.':source==='earnings'?'실적 발표 예정일입니다. 바뀔 수 있습니다.':'다음 월요일을 제안했습니다. 날짜를 바꿀 수 있습니다.'}</small></div>
      <small>이 브라우저에만 저장합니다. 공개 최종 선정과 알림에는 반영되지 않습니다.</small>
      <p role="status"></p><div class="ui-actions"><button type="button" class="btn" data-ui-close>취소</button>
        <button type="submit" class="btn primary">결정 저장</button></div></form>`);
    const form=modal.querySelector('form'), f=form.elements;
    const toggle=()=>{
      const done=f.kind.value==='done';
      form.querySelector('[data-due]').hidden=done;
      f.due.disabled=done;
      form.querySelector('[data-question-label]').textContent=done?'점검한 질문과 결론':'남은 질문';
    };
    const hint=form.querySelector('[data-due] small'), initial=hint.textContent;
    f.due.oninput=()=>{hint.textContent=f.due.value===due?initial:'직접 정한 재점검 날짜입니다.';};
    toggle();
    f.kind.onchange=toggle;
    form.onsubmit=e=>{
      e.preventDefault();
      const event={date:now,ticker:item.ticker,name,cik:item.cik,acc:item.acc,end:item.end,
        kind:f.kind.value,reason:f.reason.value.trim(),question:f.question.value.trim(),
        due:f.kind.value==='done'?null:f.due.value};
      if (hasQuote) {
        event.asof=snapshot.own.asof;
        event.price=snapshot.own.price;
        if (snapshot.own.fpe>0) event.fpe=snapshot.own.fpe;
        if (snapshot.median>0) event.median=snapshot.median;
      }
      store(event,snap,modal);
    };
  }
  function none() {
    const now=today(), snap=W.read();
    if (W.publicState(data(),now)!=='complete' || W.summary(snap.events,now).study.length) return;
    const modal=dialog('study-zero','이번 주 공부 0곳으로 기록',`<form class="study-form">
      <p>${range(W.week(now))} · 오늘 자동 심사를 마쳤습니다. 개인 공부 목록만 기록합니다.</p>
      <label class="ui-field">선택하지 않은 이유<textarea name="reason" rows="3" required maxlength="600"></textarea></label>
      <p role="status"></p><div class="ui-actions"><button type="button" class="btn" data-ui-close>취소</button>
        <button type="submit" class="btn primary">0곳으로 기록</button></div></form>`);
    modal.querySelector('form').onsubmit=e=>{
      e.preventDefault();
      if (W.publicState(data(),today())!=='complete') return;
      store({kind:'none',date:now,reason:e.target.elements.reason.value.trim()},snap,modal);
    };
  }

  function render(modal) {
    const snap=W.read(), events=snap.events, now=today(), start=W.week(now);
    const state=W.summary(events,now), select=modal.querySelector('select');
    const weeks=[...new Set([start,...events.map(e=>W.week(e.date))])].sort().reverse();
    const active=select.value || start;
    select.innerHTML=option(start,'이번 주 · '+range(start),active)+option('due','재점검할 기업 · '+state.due.length+'곳',active)+
      option('next','전체 예정 · '+state.next.length+'곳',active)+
      option('all','모든 결정 기록 · '+events.length+'건',active)+
      weeks.filter(k=>k!==start).map(k=>option(k,k+' 시작',active)).join('');
    const query=modal.querySelector('[type=search]').value.trim().toLowerCase();
    const selected=select.value, isWeek=W.validDay(selected), view=isWeek?W.summary(events,selected):state;
    const history=selected==='all';
    const all=history?[...events].reverse():isWeek?view.items:selected==='due'?view.due:view.next;
    const contains=e=>[e.ticker,e.name,e.date,e.kind==='none'?'공부 0곳':W.types[e.kind],e.reason,e.question].join(' ').toLowerCase().includes(query);
    const past=e=>history?[]:events.slice(0,events.indexOf(e)).filter(x=>x.cik===e.cik).reverse();
    const matches=all.filter(e=>!query || contains(e) || past(e).some(contains));
    function card(e) {
      if (e.kind==='none') return `<article class="study-choice"><div class="study-line">
        <strong>공부 0곳</strong><span>${e.date}</span></div><p><b>이유</b> ${esc(e.reason)}</p></article>`;
      const t=esc(e.ticker), i=events.indexOf(e), latest=onFile(e);
      const older=past(e);
      const value=e.price?`<p class="hint">기록 당시 주가 $${fmt(e.price,2)} · ${e.asof}
        ${e.fpe?' · 선행 PER '+fmt(e.fpe,1)+'배':''}${e.median?' · 비교 중앙값 '+fmt(e.median,1)+'배':''}</p>`:'';
      return `<article class="study-choice"><div class="study-line"><strong>${t} · ${W.types[e.kind]}</strong>
        ${e.due?`<span class="${e.due<=now?'study-due':''}">${e.due} 재점검</span>`:'<span>'+e.date+'</span>'}</div>
        <p><b>이유</b> ${esc(e.reason)}</p><p><b>${e.kind==='done'?'점검':'질문'}</b> ${esc(e.question)}</p>
        <details${query && !contains(e)?' open':''}><summary>${e.date} 기록${older.length?'과 과거 판단 '+older.length+'건':''}</summary>
          <p>${esc(e.name)} · ${e.end} 종료 분기 · ${original(e)}</p>${value}
          ${older.map(r=>`<p>${r.date} · ${W.types[r.kind]} · ${esc(r.reason)}<br>${esc(r.question)} · ${original(r)}</p>`).join('')}
        </details>
        <div class="ui-actions">
          ${latest?`<a class="ui-link" href="#opportunities/review/${encodeURIComponent(e.ticker)}">${W.exact(latest,e)?'기업 검토':'새 공시 검토'} ${icon('right',14)}</a>`:''}
          <button class="btn small" data-study-again="${i}" aria-haspopup="dialog">이번 주에 다시 판단</button>
        </div></article>`;
    }
    let result=snap.error?'<p class="notice">기록을 읽지 못했습니다. 저장 권한과 파일을 확인하세요.</p>':'';
    if (isWeek && !snap.error) {
      result+=`<p class="study-count">${view.zero?'공부 0곳으로 결정':view.study.length?'공부 '+view.study.length+' / 3곳':'공부 미결정'} · 보류 ${view.held.length}곳 · 점검 완료 ${view.items.filter(e=>e.kind==='done').length}곳</p>`;
      if (view.zero && (!query || contains(view.zero))) result+=`<p>${view.zero.date} · ${esc(view.zero.reason)}</p>`;
      if (selected===start && !snap.error && !view.study.length && !view.zero) {
        result+=W.publicState(data(),now)==='complete'?
          '<button class="ui-link" data-study-zero aria-haspopup="dialog">이번 주 공부 0곳으로 기록</button>':
          '<p class="hint">자동 심사를 정상적으로 마친 날에는 공부할 기업이 없다는 판단도 남길 수 있습니다.</p>';
      }
    }
    if (!snap.error && !(isWeek && view.zero && !matches.length && (!query || contains(view.zero))))
      result+=matches.map(card).join('') || (query?'<p>검색 결과가 없습니다.</p>':
      (isWeek || history)?'<p class="hint">기업 검토나 보관함에서 공부·보류 결정을 남길 수 있습니다.</p>':'<p>해당하는 재점검 일정이 없습니다.</p>');
    const holder=modal.querySelector('[data-study-results]');
    holder.innerHTML=result;
    holder.onclick=e=>{
      const again=e.target.closest('[data-study-again]');
      if (again) {
        const old=events[Number(again.dataset.studyAgain)], live=onFile(old);
        choose(live || old,!live);
      }
      if (e.target.closest('[data-study-zero]')) none();
    };
  }
  function transfer(modal) {
    const input=modal.querySelector('[type=file]'), restore=modal.querySelector('[data-study-restore]');
    const status=modal.querySelector('[role=status]');
    let pending=null;
    modal.querySelector('[data-study-export]').onclick=()=>{
      try {
        const txt=W.backup(W.read()), a=document.createElement('a');
        const url=URL.createObjectURL(new Blob([txt],{type:'application/json'}));
        a.href=url;
        a.download='weekly-study-'+today()+'.json';
        a.click();
        setTimeout(()=>URL.revokeObjectURL(url),2000);
        status.textContent='파일에 개인 메모가 담깁니다. 공유에 주의하세요.';
      } catch {status.textContent='백업할 기록과 저장 권한을 확인하세요.';}
    };
    input.onchange=async()=>{
      restore.disabled=true;
      pending=null;
      status.textContent='';
      const file=input.files[0];
      if (!file) return;
      try {
        if (file.size>16*1024*1024) throw Error();
        const raw=await file.text();
        if (file!==input.files[0] || !input.isConnected) return;
        const snap=W.read(), parsed=W.merge(raw,snap,today());
        pending={...parsed,original:snap.raw};
        status.textContent=`추가 ${pending.added}건 · 이미 기록한 주의 결정 ${pending.skipped}건 제외`;
        restore.disabled=!pending.added;
      } catch {status.textContent='읽을 수 없는 주간 결정 백업입니다. 날짜와 파일 형식, 16MB 제한을 확인하세요.';}
    };
    restore.onclick=()=>{
      if (!pending) return;
      try {
        W.write(pending.events,pending.original);
        status.textContent=`${pending.added}건 복원 · 기존 기록 유지`;
        refresh();
      } catch(e) {status.textContent=issue(e);}
      pending=null;
      input.value='';
      restore.disabled=true;
    };
  }
  function open() {
    const modal=dialog('study-board','내 주간 결정',`<p class="hint">한국 시간 월요일부터 공부할 기업을 최대 3곳까지 고르세요. 보류와 재점검은 다음 주에도 남습니다.</p>
      <div class="study-filters"><label class="ui-field">기간과 상태<select aria-label="기간과 상태"></select></label>
        <label class="ui-field">결정 검색<input type="search" placeholder="기업·이유·질문"></label></div>
      <div data-study-results></div>
      <div class="ui-actions"><a href="#opportunities/review" class="ui-link">기업 검토 ${icon('right',14)}</a>
        <a href="#opportunities/saved" class="ui-link">보관함 ${icon('right',14)}</a></div>
      <details class="study-transfer"><summary>주간 결정 백업과 복원</summary>
        <p>이 브라우저에만 저장한 개인 기록입니다. 브라우저 데이터를 지우면 사라집니다. JSON 파일은 암호화되지 않으며 이미 기록이 있는 주는 건너뜁니다.</p>
        <button class="btn small" data-study-export>주간 결정 백업 받기</button>
        <label class="ui-field">주간 결정 파일 선택<input type="file" accept=".json,application/json"></label>
        <button class="btn small" data-study-restore disabled>빈 주만 복원</button><p role="status"></p>
      </details>`);
    render(modal);
    modal.querySelector('select').onchange=modal.querySelector('[type=search]').oninput=()=>render(modal);
    modal.addEventListener('click',e=>{if (e.target.closest('a[href^="#"]')) modal.close();});
    transfer(modal);
  }
  document.addEventListener('click',e=>{
    if (e.target.closest('[data-study-open]')) open();
    const choice=e.target.closest('[data-study-edit]');
    if (choice) choose(find(choice.dataset.studyEdit));
  });
  window.addEventListener('storage',e=>{if (data() && (!e.key || e.key===W.key)) refresh();});
  return {control,summary,find,current};
}
