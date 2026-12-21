'use strict';
// Compare the earliest documented range per period with its revisions and reported sales.
const ManagementReview = (() => {
  const labels={above:'상단 초과',inside:'범위 안',below:'하단 미달',pending:'기한 전',unknown:'실적 미확인'};
  const fields=[['quarter','outlooks','분기'],['year','annualOutlooks','연간']];
  const origins={filing:'분기 공시',archive:'보관 공시',difference:'연간에서 9개월 차감',statement:'보관 재무'};
  const numeric=Number.isFinite;
  const sec=(cik,acc)=>`https://www.sec.gov/Archives/edgar/data/${cik}/${acc.replaceAll('-','')}/${acc}-index.html`;
  const hit=x=>x?.n?`${x.n-x.below} / ${x.n}`:'—';
  function exportData(rows) {
    const table=[];
    for (const r of rows) for (const [,record,title] of fields) {
      for (const a of r[record]||[]) {
        [a,...a.revisions||[]].forEach((x,i)=>{
          const observed=numeric(a.actual);
          table.push([r.t,r.cik,title,a.end,x.issued,i?'후속':'첫 관측',x.low,x.high,x.delta,x.linked?'원문':'미대조',
            x.url,a.actual,a.filed,a.acc,a.nine,origins[a.source],labels[x.state||a.state],x.error,
            !i && a.linked && observed?'포함':'제외']);
        });
      }
    }
    return table;
  }
  function create({esc,fmt,pct,external,csvBtn,li}) {
    const range=x=>`${fmt(x.low,3)} ~ ${fmt(x.high,3)}`;
    const dollars=x=>numeric(x)?fmt(x/1e8,2)+'억 달러':'미확인';
    const source=(r,x)=>x.acc?external(sec(r.cik,x.acc),x.filed):'';
    function table(r,items,linked) {
      const hasFourth=items.some(x=>x.nine);
      return `<table class="rb-data mr-history"><caption>매출 · 백만 달러 · 오차는 첫 전망 중간값 대비</caption>
        <thead><tr><th scope="col">결산<br>전망 공시</th><th scope="col">첫 범위</th><th scope="col">실적<br>실적 공시</th><th scope="col">결과<br>오차</th></tr></thead><tbody>
        ${items.map(x=>`<tr><th scope="row">${esc(x.end)}<br>${external(x.url,x.issued)}</th>
          <td data-label="첫 전망 범위">${range(x)}</td><td data-label="실제 매출">${numeric(x.actual)?fmt(x.actual,3):'—'}<br>${source(r,x)}
          ${x.nine?`<br>${external(sec(r.cik,x.nine),'9개월 누적')}`:x.source==='statement'?'보관 재무':''}</td>
          <td data-label="결과와 오차">${x.conflict?'수치 상충':labels[x.state]}${numeric(x.error)?'<br>'+pct(x.error):''}</td></tr>`).join('')}
        </tbody></table>
        ${hasFourth?'<small>9개월 누적 링크가 있는 분기의 실적은 같은 회계연도, 같은 매출 항목의 연간 금액에서 9개월 누적액을 뺐습니다.</small>':''}
        ${!linked?'<small>입력한 과거 전망의 원문을 대조하지 못했습니다. 날짜는 해당일 공시 검색으로 연결되며 집계에서 제외했습니다.</small>':''}`;
    }
    function revisions(items) {
      const changed=items.filter(x=>x.revisions?.length);
      if (!changed.length) return '';
      return `<details class="mr-revisions"><summary>전망 발표 이력 · ${changed.length}개 기간</summary>
        <small>중간값 변동 · 백만 달러. 뒤에 발표한 목표로 이전 판정을 바꾸지 않습니다.</small>
        ${changed.map(x=>`<h4>${esc(x.end)} 종료${numeric(x.actual)?' · 실제 '+fmt(x.actual,3):''}</h4>
          <table class="rb-data"><thead><tr><th scope="col">발표일</th><th scope="col">전망 범위</th><th scope="col">변동</th><th scope="col">결과</th></tr></thead>
          <tbody>${[x,...x.revisions].map((v,i)=>`<tr><th scope="row">${external(v.url,v.issued)}</th><td>${range(v)}</td>
            <td>${i?(v.delta>0?'+':'')+fmt(v.delta,3):'첫 관측'}</td><td>${labels[v.state||x.state]}</td></tr>`).join('')}</tbody></table>`).join('')}
        </details>`;
    }
    function period(r,kind,field,title) {
      const summary=r.execution?.[kind];
      const rows=[...r[field] || []].reverse(), linked=rows.filter(x=>x.linked);
      if (!linked.length) return '';
      const n=summary?.n || 0;
      const last=linked[0], revision=last.revisions?.at(-1);
      const original=last.revisions?.length?` · 첫 관측 ${range(last)}`:'';
      const cuts=summary?.cuts?`<p>전망 중간값을 낮춘 기간은 ${summary.cuts}건입니다.${summary.rescued?` 처음 제시한 하단에는 못 미쳤지만 마지막 하단을 충족한 경우가 ${summary.rescued}건입니다.`:''}</p>`:'';
      return `<div class="mr-section"><h4>${title} 매출 전망</h4>
        ${n?`<div class="mr-result"><b>첫 전망 하단 충족　${hit(summary)}건 · ${pct(100*(n-summary.below)/n)}</b>
          <p>범위 안 ${summary.inside}건　상단 초과 ${summary.above}건　하단 미달 ${summary.below}건</p>
          <dl class="ig-dl">${li('오차 중앙값',pct(summary.bias))}${li('평균 절대 오차',pct(summary.mae))}</dl>
          ${summary.above>n/2?'<small>절반 넘게 상단을 초과했습니다. 보수적인 전망을 제시했을 가능성도 있습니다.</small>':''}</div>`:'<p>실적을 확인한 기간이 없습니다.</p>'}
        ${cuts}
        <p>${esc(last.end)} 종료 · ${external((revision||last).url,(revision||last).issued+' 전망')}<br><b>${range(revision||last)}백만 달러</b>${original}<br>
          ${numeric(last.actual)?`실제 ${fmt(last.actual,3)}백만 달러 · ${labels[last.state]} (첫 범위 기준)`:
             last.conflict?'공시 수치가 달라 판정을 보류합니다.':labels[last.state]}</p>
        ${revisions(linked)}
        <details class="mr-details"><summary>${kind==='year'?'연도':'분기'}별 전망과 실적 원문 · ${linked.length}건</summary>
          <small>기한 전 ${summary?.pending||0}건 · 실적 미확인 ${summary?.missing||0}건은 달성률 계산에서 뺐습니다.</small>
          ${table(r,linked,true)}</details></div>`;
    }
    function outlooks(r) {
      const parts=fields.map(args=>period(r,...args)).join('');
      const unverified=[...r.outlooks || []].reverse().filter(x=>!x.linked);
      if (!parts && !unverified.length) return '<small>검증 가능한 매출 전망 이력이 없습니다. 가동 일정이나 계약액으로 매출 달성률을 추정하지 않습니다.</small>';
      return `<div class="rb-box rb-outlooks"><h4>경영진이 제시한 매출과 실제 실적</h4>
        <small>기간별로 가장 먼저 확인한 공시를 한 번만 집계합니다. 하단을 자주 충족해도 전망이 정확하다고 단정하기 어렵습니다. 오차는 전망 중간값 대비 실제 매출 차이입니다.</small>
        ${parts}
        ${unverified.length?`<details class="mr-tentative"><summary>과거 전망 참고 · 원문 미대조 ${unverified.length}건</summary>
          ${table(r,unverified,false)}</details>`:''}
        <small>발표 당시 경영진, 인수·매각과 회계 기준 변경을 별도로 확인하세요. 일부 기간만 포함할 수 있습니다.</small></div>`;
    }
    const filters=[
      ['all','전체 기업',()=>true],
      ['miss','첫 전망 하단 미달',r=>Object.values(r.execution).some(x=>x.below)],
      ['cut','전망 중간값 하향',r=>Object.values(r.execution).some(x=>x.cuts)],
      ['annual','연간 목표 대조',r=>r.execution.year?.n],
      ['missing','실적 확인 대기',r=>Object.values(r.execution).some(x=>x.missing)]
    ];
    function forecastRows(g,key='all') {
      const selected=filters.find(x=>x[0]===key) || filters[0];
      return g.rows.filter(r=>r.execution && selected[2](r)).sort((a,b)=>a.t.localeCompare(b.t));
    }
    function results(rows) {
      const count=k=>rows.reduce((v,r)=>v+(r.execution[k]?.n||0),0);
      const path=t=>'#opportunities/explore/value/'+encodeURIComponent(t)+'/execution';
      const columns=['종목','CIK','단위 기간','결산','발표 공시일','순서','하단 백만 USD','상단 백만 USD','중간값 변화 백만 USD',
        '원문 대조','전망 출처','실적 백만 USD','실적 공시일','실적 접수번호','9개월 접수번호','산출 기준','판정','오차 %','첫 전망 집계'];
      const flags=r=>[Object.values(r.execution).some(x=>x.below)?'미달':'',
        Object.values(r.execution).some(x=>x.cuts)?'하향':''].filter(Boolean).join(' · ');
      return `<p role="status">선택한 ${rows.length}곳에서 실적과 대조한 분기 ${count('quarter')}건 · 연간 ${count('year')}건입니다.</p>
        <table class="rb-data"><caption>처음 확인한 전망 하단 이상 / 대조 건수</caption>
          <thead><tr><th scope="col">종목</th><th scope="col">분기</th><th scope="col">연간</th><th scope="col">분기 평균<br>절대 오차</th></tr></thead>
          <tbody>${rows.map(r=>`<tr><th scope="row"><a class="ui-link" href="${path(r.t)}">${esc(r.t)} →</a>${flags(r)?`<small>${flags(r)}</small>`:''}</th>
            <td>${hit(r.execution.quarter)}</td><td>${hit(r.execution.year)}</td><td>${pct(r.execution.quarter?.mae)}</td></tr>`).join('')}</tbody></table>
        <small>전사 매출의 상·하단을 발표한 일부 기업입니다. 기간과 전망 기준이 다르므로 기업 순위로 해석하지 마세요. — 표시는 대조 자료가 없는 경우입니다.</small>
        <p>${csvBtn('management-guidance',columns,exportData(rows),'management-guidance')}　선택한 기업의 전체 전망 이력</p>`;
    }
    function board(g) {
      const rows=forecastRows(g);
      if (!rows.length) return '';
      const options=filters.map(([key,name,include])=>{
        const n=rows.filter(include).length;
        return n?`<option value="${key}">${name} · ${n}곳</option>`:'';
      });
      return `<details id="mr-board"><summary>경영진의 매출 전망 · ${rows.length}곳</summary>
        <p>종목을 누르면 목표가 바뀐 과정과 실적 공시를 볼 수 있습니다. 미달과 하향은 관찰 기간에 한 번이라도 있었던 경우입니다.</p>
        <select id="mr-filter" aria-label="매출 전망 비교 대상">${options.join('')}</select>
        <div id="mr-results">${results(rows)}</div></details>`;
    }
    function capital(r) {
      const b=r.book,o=b?.owner;
      if (!o || b.years?.length!==3) return '';
      const first=b.years[0].end, last=b.years[2].end;
      const uses=numeric(o.afterPayout)?`<p>배당과 자사주 매입을 뺀 잔액은 <b>${dollars(o.afterPayout)}</b>입니다.</p>`:'';
      const share=numeric(o.perShare)?`<p>첫해 대비 마지막 해에 전사 매출은 <b>${pct(o.salesGrowth)}</b>, 희석 가중평균 주식 수는 ${pct(o.sharesGrowth)}, 주당 매출은 <b>${pct(o.perShare)}</b> 변했습니다.</p>
        ${o.cashPerShare?`<p>주당 잉여현금흐름(달러)　<b>${o.cashPerShare.map(x=>fmt(x,3)).join(' → ')}</b></p>`:''}
        <small>주식분할을 보정한 희석 가중평균 주식 수 기준입니다. 적자일 때는 잠재 주식이 제외될 수 있습니다.</small>`:'';
      return `<div class="rb-box mr-owner"><h4>3개년 현금 창출과 주주 몫</h4><small>${esc(first)} ~ ${esc(last)} 결산 · 합계는 세 해의 값이 모두 있을 때만 계산합니다.</small>
        ${numeric(o.fcf)?`<p>잉여현금흐름이 양수인 해는 <b>${o.positive} / 3년</b>입니다. ${o.fcf<0?'이 기간에는 영업활동으로 벌어들인 현금만으로 설비투자를 충당하지 못했습니다.':''}</p>`:''}
        <dl class="ig-dl">${li('누적 잉여현금흐름',dollars(o.fcf))}${li('주식보상 / 매출',pct(o.expense))}
          ${li('누적 자사주 매입',dollars(o.buyback))}${li('잉여현금 − 주식보상',dollars(o.afterSbc))}</dl>
        ${uses}${share}
        <small>주식보상 차감은 주주 부담을 가늠하는 보조 계산입니다. 현금이 실제로 그만큼 빠져나간 것은 아닙니다.</small></div>`;
    }
    function ownership(r) {
      const f=r.financial || {};
      const {perShare:per,dilution}=numeric(f.perShare) && numeric(f.dilution)?f:r.book?.current || {};
      if (!numeric(per) || !numeric(dilution) || !numeric(r.growth)) return '';
      const gap=per-r.growth;
      const note=Math.abs(gap)<.05?'두 성장률이 비슷했습니다.':
        gap<0 && dilution>0?'주식 수 증가로 주당 성장률이 전체 매출 성장률보다 낮았습니다.':
        gap>0 && dilution<0?'주식 수 감소로 주당 성장률이 전체 매출 성장률보다 높았습니다.':'주식 수와 매출의 비교 기준을 확인하세요.';
      return `<div class="mr-ownership"><h4>같은 기간 주주에게 돌아온 성장</h4>
        <p>${esc(r.end)} 분기 전년 대비 · 매출 <b>${pct(r.growth)}</b> · 기본 주당 매출 <b>${pct(per)}</b></p>
        <p>기본 가중평균 주식 수 변화 ${pct(dilution)}. ${note}</p>
        <button type="button" class="ui-link" data-rb-open="6">현금흐름과 희석 확인 →</button></div>`;
    }
    return {board,capital,outlooks,ownership,filter:(g,key)=>results(forecastRows(g,key))};
  }
  return {create,exportData};
})();
if (typeof module!=='undefined') module.exports=ManagementReview;
