// Weekly overview. Selection and eligibility still come from the same functions as
// the review workspace. No scores, price estimates or extra data requests here.
'use strict';
const Overview = (() => {
  const {icon}=DashboardUI;
  const date=iso=>/^\d{4}-\d\d-\d\d$/.test(iso)?iso.slice(5).replace('-','.'):'';
  function header(week) {
    DashboardUI.heading('이번 주 요약',date(week.start)+' – '+date(week.end),
      `<a href="#market" class="ui-link">${icon('chart',17)}전체 시장 ${icon('right',15)}</a>`);
  }
  function marketHeader(section) {
    const views=[['home','전체 시장'],['macro','거시경제'],['flows','큰손·유동성'],['industry','산업 지도']];
    DashboardUI.heading(views.find(([k])=>k===section)[1],'',
      `<nav class="page-switch market-switch" aria-label="시장 화면">${views.map(([id,label])=>
        `<a href="#market${id==='home'?'':'/'+id}"${id===section?' aria-current="page"':''}>${label}</a>`).join('')}</nav>`);
  }
  function indicators(series,{esc,value,change,sparkline}) {
    const tiles=['sp500','nasdaq','kospi','usdkrw'].map(key=>{
      const s=series?.[key];
      if (!s) return '';
      const ok=!s.error && Number.isFinite(s.value);
      const trend=ok?change(s):{text:'',d:'flat'};
      const when=ok?(date(s.asof) || '기준일 미확인')+(s.stale?' 이전 값':''):'값 없음';
      const chart=ok && s.chart;
      const tag=chart?'button':'div';
      return `<${tag} class="week-quote"${chart?` type="button" data-chart="${key}" aria-haspopup="dialog" aria-description="차트 보기"`:''}>
        <span class="quote-name">${esc(s.name)}<small${!ok || s.stale?' class="delayed"':''}>${when}</small></span>
        <strong>${ok?value(s):'–'}</strong>
        <span class="quote-change ${trend.d}">${trend.text}</span>
        ${ok?sparkline(s.spark,trend.d,96,36):''}
        <span class="sr-only">${esc(s.source)}${s.error_note?' · '+esc(s.error_note):''}</span>
      </${tag}>`;
    }).join('');
    return tiles?`<section class="card week-quotes" aria-label="주요 지수와 환율 · 직전 값 대비, 약 3개월 추이">${tiles}</section>`:'';
  }
  function agenda(data,today,week,{esc,md,weekday}) {
    const events=(data.events_all?.length?data.events_all:data.events || [])
      .filter(e=>!e.minor && !e.reported && e.date>=today && e.date<=week.ahead)
      .sort((a,b)=>a.date.localeCompare(b.date));
    const days=Array.from({length:7},(_,i)=>{
      const iso=new Date(Date.parse(today)+i*86400000).toISOString().slice(0,10);
      const count=events.filter(e=>e.date===iso).length;
      return `<span class="${i?'':'today'}${count?' scheduled':''}">${weekday(iso)}<b>${Number(iso.slice(8))}</b></span>`;
    });
    const list=events.slice(0,4).map(e=>
      `<div class="week-event"><time datetime="${e.date}">${md(e.date)} ${weekday(e.date)}</time><span>${esc(e.title)}</span></div>`).join('');
    return `<div class="week-days" aria-hidden="true">${days.join('')}</div>
      <div class="week-events">${list || '<p>등록된 주요 일정이 없습니다.</p>'}
      ${events.length>4?`<a class="ui-link" href="#calendar">외 ${events.length-4}건 확인 ${icon('right',15)}</a>`:''}</div>`;
  }
  function discoveries(data,today,week,helpers) {
    const {esc,weeklyCompanies,weeklyPicks,reviewEntries,researchDigest,reviewStatus}=helpers;
    const review=data.dailyReview;
    const list=reviewEntries(), main=list.filter(x=>x.key==='queue').length;
    const picks=weeklyPicks(week,today);
    const state=WeeklyStudy.publicState(data,today);
    const picked=picks.length?`<div class="week-approved"><strong>공개 최종 선정 ${picks.length}곳</strong>${weeklyCompanies(week,today)}</div>`:
      state==='complete' || state==='disconnected'?weeklyCompanies(week,today):'';
    const delay=state==='paused'?'자동 심사 일시정지 · '+review.paused:
      state==='partial'?'일부 기업 심사 미완료':state==='waiting'?'오늘 심사 자료 대기':'';
    const prior=review?.date && review.date<week.start;
    const status=delay?`<span class="week-delay">${icon('info',15)} ${esc(delay)}${date(review?.date)?' · '+date(review.date)+' 목록 유지':''}</span>`:'';
    const queue=list.length?`<div class="week-queue">
      <div><div class="queue-title">${prior?'전주까지 누적':'검토 대기'} <strong>${list.length}곳</strong></div>
        <div class="queue-breakdown">정성 검토 ${main}곳 <span>조건부 ${list.length-main}곳</span>
        ${date(review?.date)?`<span>${date(review.date)} 기준</span>`:''}</div>
      </div>
      <a class="btn primary rd-home" href="#opportunities/review">공시·반론·가격 확인 ${icon('arrow',16)}</a>
    </div>`:'';
    return status+queue+(picked?`<div class="week-result">${picked}</div>`:'')+`
      <div data-study-summary>${helpers.studyBoard.summary()}</div>`+researchDigest()+(review?.paused?'':reviewStatus());
  }
  function render(data,today,week,helpers) {
    const {esc,weekHypotheses,weekIndustry,focusSector,lessons}=helpers;
    const count=data.sectors?.length || 0;
    const pos=count?((week.index%count)+count)%count:0;
    const theme=data.sectors?.[pos];
    const round=Math.floor(week.index/(count||1));
    const firms=theme?.firms || [];
    const firm=firms[((round%firms.length)+firms.length)%firms.length];
    const i=((week.index%lessons.length)+lessons.length)%lessons.length, lesson=lessons[i];
    function panel(key,title,link,body,extra='') {
      return `<section class="card week-panel ${extra}">
        <div class="card-head"><h2>${icon(key,19)}${title}</h2>${link}</div>${body}</section>`;
    }
    const link=(href,label)=>`<a class="ui-link" href="#${href}">${label}${icon('right',16)}</a>`;
    const task=round%2===0 || !firm?theme?.study:firm.t+' · '+firm.test+'에서 어떤 결과가 나오면 가설을 바꿔야 할까요?';
    const study=theme?panel('book','이번 주 공부 · '+esc(theme.name),`<small>${pos+1} / ${count}</small>`,
      `<div class="study-question"><strong>${esc(task)}</strong>
      <button class="ui-link" data-week-sector data-focus-sector="${pos}">기업 사례 비교하기 ${icon('arrow',16)}</button></div>
      <details><summary>수요 가설과 병목 살펴보기 ${icon('down',16)}</summary>${focusSector(theme,true)}</details>`,'week-study'):
      panel('book','이번 주 공부',`<small>기초 · ${i+1} / ${lessons.length}</small>`,
        `<strong>${lesson[0]}</strong><p>${lesson[1]}</p><p>${lesson[2]}</p>
        <button type="button" class="ui-link" data-business="${lesson[3]}">${lesson[3]} 사례로 확인하기 ${icon('arrow',16)}</button>`,'week-study');
    return indicators(data.series,helpers)+`<div class="week-grid">`+
      panel('compass','이번 주 발견 기업',link('opportunities','기회 발굴'),discoveries(data,today,week,helpers),'week-discoveries')+
      panel('day','주요 일정 · 오늘부터 7일',link('calendar','달력'),agenda(data,today,week,helpers),'week-agenda')+
      panel('chart','산업 변화',link('market/industry','산업 지도'),weekIndustry(today),'week-industry')+
      panel('pen','관심 기업 가설 변화',link('journal','내 기록'),`<div id="week-hyp">${weekHypotheses()}</div>`)+
      study+'</div>';
  }
  return {header,marketHeader,render};
})();
