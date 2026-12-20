// A selected day narrows the side panel only. Month filters determine the list and .ics.
'use strict';
function Agenda({esc,md,weekday,pad,kinds,icon}) {
  function event(e,today) {
    return `<div class="event${e.date<today?' past':''}">
      <div class="date${e.date===today?' today':''}"><b>${md(e.date)}</b><span>${weekday(e.date)}</span></div>
      <div class="what"><b>${esc(e.title)}${e.timing?` <small>${esc(e.timing)}</small>`:''}</b>
        <span>${esc(e.kind)}${e.local?' · '+esc(e.local):''} · ${esc(e.source || '')}${e.stale?' · 이전 자료':''}</span></div>
      ${e.personal?`<button type="button" class="btn small" data-milestone="${esc(e.id)}">수정</button>`:''}
    </div>`;
  }
  function summary(rows,today,ym,day) {
    const upcoming=rows.filter(e=>e.date>=today);
    const items=day?rows.filter(e=>e.date===day):upcoming.length?upcoming:rows;
    const title=day?md(day)+' ('+weekday(day)+') 일정':upcoming.length && ym===today.slice(0,7)?'남은 일정':Number(ym.slice(-2))+'월 일정';
    return `<div class="agenda-head"><h2>${title} <small>${items.length}건</small></h2>
      ${day?`<button class="ui-link" type="button" data-cal-clear>날짜 해제 ${icon('close',14)}</button>`:''}</div>
      <div class="agenda-rows">${items.length?(day?items:items.slice(0,5)).map(e=>event(e,today)).join(''):'<p class="empty">표시할 일정이 없습니다. 월과 종류를 확인해 주세요.</p>'}</div>
      <button type="button" class="ui-link" data-cal-list>월 전체 목록 · 내보내기 ${icon('arrow',16)}</button>`;
  }
  function layout(rows,today,ym,hidden) {
    const [y,m]=ym.split('-').map(Number);
    function shift(step) {
      const d=new Date(y,m-1+step,1);
      return d.getFullYear()+'-'+pad(d.getMonth()+1);
    }
    const byDay=new Map();
    for (const e of rows) {
      if (!byDay.has(e.date)) byDay.set(e.date,[]);
      byDay.get(e.date).push(e);
    }
    const start=new Date(y,m-1,1).getDay(), end=new Date(y,m,0).getDate();
    let cells='<span class="day off"></span>'.repeat(start);
    for (let n=1;n<=end;n++) {
      const iso=ym+'-'+pad(n), list=byDay.get(iso) || [];
      const cls='day'+(iso===today?' today':iso<today?' past':'');
      const date=`<span class="n"${iso===today?' aria-current="date"':''}>${n}</span>`;
      if (!list.length) {
        cells+=`<span class="${cls}">${date}</span>`;
        continue;
      }
      const label=`${m}월 ${n}일 ${weekday(iso)}요일${iso===today?' 오늘':''} · ${list.length}건 · ${list.map(e=>e.title).join(', ')}`;
      const lines=list.slice(0,2).map(e=>`<span class="chip k${kinds.indexOf(e.kind)}">${esc(e.title.replace(' 발표',''))}</span>`).join('');
      cells+=`<button type="button" class="${cls}" data-cal-day="${iso}" aria-controls="cal-agenda" aria-pressed="false"
        title="${esc(label)}">${date}<span class="day-events">${lines}${list.length>2?`<small>+${list.length-2}</small>`:''}</span>
        <span class="sr-only">${m}월 ${n}일 ${weekday(iso)}요일${iso===today?' 오늘':''} · ${list.length}건</span></button>`;
    }
    const active=kinds.filter(k=>!hidden[k]).length;
    return `<div class="card month">
      <div class="agenda-head">
        <div class="month-title">
          <button type="button" class="icon-btn" data-month="${shift(-1)}" data-step="prev" aria-label="이전 달">${icon('left')}</button>
          <h2 aria-live="polite">${y}년 ${m}월</h2>
          <button type="button" class="btn small" data-month="${today.slice(0,7)}" data-step="today">이번 달</button>
          <button type="button" class="icon-btn" data-month="${shift(1)}" data-step="next" aria-label="다음 달">${icon('right')}</button>
        </div>
        <button type="button" id="cal-filter" aria-controls="cal-kinds" aria-expanded="false" class="btn small">
          ${icon('sliders',15)}종류 <b>${active===kinds.length?'전체':active+'/'+kinds.length}</b></button>
      </div>
      <div id="cal-kinds" hidden>${kinds.map(k=>`<button type="button" class="btn small" data-kind="${esc(k)}" aria-pressed="${!hidden[k]}">${esc(k)}</button>`).join('')}
        <button type="button" class="ui-link" data-cal-reset>모두 선택</button>
      </div>
      <div class="cal" role="group" aria-label="${m}월 달력">
        <div class="dow" aria-hidden="true">${Array.from('일월화수목금토',w=>`<span>${w}</span>`).join('')}</div>
        <div class="days">${cells}</div>
      </div>
      <p class="src">실적·발사는 한국 시간, 미국 지표·FOMC는 미국 날짜입니다. 날짜를 누르면 해당 일정을 봅니다.</p>
    </div>
    <section class="card" id="cal-agenda" aria-live="polite">${summary(rows,today,ym,'')}</section>`;
  }
  function mount({openCatalysts,rows,today,ym}) {
    const board=document.getElementById('calendar-board'), side=document.getElementById('cal-agenda');
    const filter=document.getElementById('cal-filter'), choices=document.getElementById('cal-kinds');
    const create=document.querySelector('.milestones [data-milestone=""]');
    DashboardUI.heading('캘린더',Number(ym.slice(5))+'월 '+rows.length+'건',
      create?`<button type="button" class="btn primary" id="cal-create">${icon('plus',16)}일정 등록</button>`:'');
    if (create) document.getElementById('cal-create').onclick=()=>create.click();
    DashboardUI.outline('캘린더 항목',[
      ['월간 달력', board],['촉매 추적','#catalysts'],['실적 발표','#cal-earn'],['직접 등록','.milestones'],['일정 목록','#month-list']
    ]);
    filter.onclick=()=>{
      choices.hidden=!choices.hidden;
      filter.setAttribute('aria-expanded',String(!choices.hidden));
    };
    board.onclick=e=>{
      const selected=board.querySelector('[data-cal-day][aria-pressed=true]');
      const next=e.target.closest('[data-cal-day]');
      if (e.target.closest('[data-cal-list]')) {
        DashboardUI.jump(document.getElementById('month-list'));
        return;
      }
      const clear=e.target.closest('[data-cal-clear]');
      if (!next && !clear) return;
      const day=next && next!==selected?next.dataset.calDay:'';
      selected?.setAttribute('aria-pressed','false');
      if (day) next.setAttribute('aria-pressed','true');
      side.innerHTML=summary(rows,today,ym,day);
      if (clear) selected?.focus();
      else if (day && side.getBoundingClientRect().top>=board.querySelector('.month').getBoundingClientRect().bottom) {
        side.scrollIntoView({block:'nearest'});
      }
    };
    if (openCatalysts) DashboardUI.jump(document.getElementById('catalysts'));
  }
  return {event,layout,mount};
}
