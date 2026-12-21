'use strict';
// Auxiliary statements stay outside the filter/sort logic and approval state.
const FilingBackup = (() => {
  const names={'1.03':'파산·법정관리','3.01':'상장유지 관련 통지','4.01':'감사인 변경','4.02':'기존 재무제표 신뢰 철회',
    '5.02':'임원·이사 변동 또는 보상','2.03':'중대한 채무 부담','3.02':'미등록 증권 판매','5.07':'주주총회 표결 결과'};
  const fields={sales:'매출',op:'영업이익',fcf:'잉여현금흐름'};
  const source='https://github.com/loosygoosie/sec-dataset';
  const url=(cik,acc)=>`https://www.sec.gov/Archives/edgar/data/${cik}/${acc.replaceAll('-','')}/${acc}-index.html`;
  function create({esc,fmt,pct,external,today}) {
    const money=x=>Number.isFinite(x)?fmt(x/1e6,2):'미확인';
    const note=q=>q.retained || q.fetched!==today()?'보관':'수집';
    const jump=t=>`#opportunities/explore/value/${encodeURIComponent(t)}`;
    function yahoo(t,q) {
      const other=q.official, matched=['near','same'].includes(other?.period);
      const compare=matched?`<small>SEC 보관 재무 ${esc(other.end)} 종료 · ${esc(other.fetched)} 수집${other.period==='near'?' · 야후가 표시한 월말과 결산일이 달라 근접 분기로만 비교합니다.':''}</small>`:
        `<small>${other?`SEC 보관 재무는 ${esc(other.end)} 종료 분기입니다.`:'같은 분기의 SEC 재무를 확인하지 못했습니다.'} 두 출처 간 차이를 계산하지 않았습니다.</small>`;
      const different=other?.different || [];
      return `<p>${external('https://finance.yahoo.com/quote/'+encodeURIComponent(t)+'/financials/','Yahoo Finance')} · ${esc(q.end)} 종료 · ${esc(q.fetched)} ${note(q)}</p>
        <p>전년 동기 매출 증가율 <b>${pct(q.growth)}</b> · 영업이익률 <b>${pct(q.margin)}</b>${Number.isFinite(q.change)?' · 전년 대비 '+pct(q.change,'%p'):''}</p>
        ${compare}
        <table><caption>분기 금액 · 백만 달러</caption><thead><tr><th scope="col">항목</th><th scope="col">야후</th>${matched?'<th scope="col">SEC</th>':''}</tr></thead>
        <tbody>${Object.entries(fields).map(([key,label])=>`<tr><th scope="row">${label}${different.includes(key)?' *':''}</th><td>${money(q[key])}</td>${matched?`<td>${money(other[key])}</td>`:''}</tr>`).join('')}</tbody></table>
        ${different.length?`<p class="ig-warning">* ${different.map(k=>fields[k]).join('·')} 금액이 다릅니다. 비용 분류와 투자 지출의 포함 범위를 원문에서 확인하세요.</p>`:''}
        <small>야후 기업 요약의 현금 ${money(q.cash)} · 부채 ${money(q.debt)}백만 달러. 분기 결산일과 기준이 다를 수 있습니다.</small>`;
    }
    function report(record,asof) {
      const {new:n,quarter:q}=record;
      return `<p>${external(url(record.cik,n.acc),n.date+' '+n.form)} · ${esc(n.end)} 종료</p>
        ${n.withdrawal?'<p>기존 재무제표 신뢰 철회 공시가 있습니다. 대상 기간을 확인하기 전까지 수치 비교를 보류합니다.</p>':
          n.amended?'<p>같은 분기에 정정 또는 복수 공시가 있어 수치 비교를 보류합니다.</p>':q?
          `<p>매출 <b>${money(q.sales)}백만 달러</b> · 전년 동기 대비 ${pct(q.growth)}<br>영업이익률 <b>${pct(q.margin)}</b> · 전년 대비 ${pct(q.change,'%p')}</p>`:
          '<p>보고서 접수만 확인했습니다. 분기 수치는 대조 대기 중입니다.</p>'}
        <small>${external(source,'공개 재가공 자료')} · 목록 ${esc(asof)} 기준${record.checked?' · 수치 조회 '+esc(record.checked):''}. 기존 분기 비교와 순위는 유지합니다.</small>`;
    }
    function overview(d,rows=[],force=false) {
      const b=d.filingBackup;
      if (!b) return '';
      const at=b.index, issuers=new Map(rows.map(r=>[r.t,r]));
      const watch=Object.entries(b.watch || {});
      const reports=Object.entries(at?.records || {}).filter(([t,v])=>{
        const r=issuers.get(t);
        return v.new && ((force && !rows.length) || (r?.cik===v.cik && r.acc===v.anchor));
      }).sort(([a],[b])=>a.localeCompare(b));
      if (!watch.length && !reports.length && !at?.asof) return '';
      const title=[watch.length?'관심 '+watch.length+'곳':'',reports.length?'새 공시 '+reports.length+'곳':''].filter(Boolean).join(' · ');
      const link=t=>issuers.has(t)?`<a class="ui-link" href="${jump(t)}">${esc(t)} 분석 →</a>`:
        `<a class="ui-link" href="#stocks/${encodeURIComponent(t)}">${esc(t)} 종목 →</a>`;
      const fresh=reports.length?`<h4>비교표보다 새로 나온 보고서</h4>
        <table class="fb-links rb-data"><caption>분기 매출은 전년 동기 대비 · 종목을 누르면 ${force?'공시 원문':'기업 분석'}이 열립니다.</caption>
          <thead><tr><th scope="col">종목</th><th scope="col">결산일</th><th scope="col">매출 증가율</th><th scope="col">영업이익률</th></tr></thead>
          <tbody>${reports.map(([t,x])=>`<tr>
            <th scope="row">${force?external(url(x.cik,x.new.acc),t):`<a class="ui-link" href="${jump(t)}">${esc(t)} →</a>`}</th>
            <td>${esc(x.new.end)}</td>${x.new.withdrawal || x.new.amended?'<td colspan="2">정정·철회 확인</td>':
              !x.quarter?'<td colspan="2">원문 대조 대기</td>':`<td>${pct(x.quarter.growth)}</td><td>${pct(x.quarter.margin)}</td>`}
          </tr>`).join('')}</tbody></table>`:'';
      return `<details class="fb-board"${force?' open':''}><summary>${at?'대체 자료':'재무 대조'} <span>${title || '공시 목록'}</span></summary>
        <p>참고용입니다. 신규 선정과 알림에는 반영하지 않습니다.</p>
        ${at?.asof?`<small>${external(source,'공개 공시 목록')} ${esc(at.asof)} 기준 · ${fmt(at.total,0)}곳 중 ${fmt(at.matched,0)}곳 연결${at.unavailable?' · 수집 실패로 보관본 표시':''}. 목록에 없는 공시는 있을 수 있습니다.</small>`:
          at?.unavailable?'<small>보조 공시 목록도 확인하지 못했습니다.</small>':''}
        ${fresh}
        ${watch.length?`<h4>관심 종목 분기 실적</h4><small>야후 자료 · 각 종목을 열면 출처별 금액을 볼 수 있습니다.</small>
          <div class="fb-pairs">${watch.map(([t,q])=>`<details><summary>${esc(t)} <span>${q.official?.different?.length?'금액 차이 · ':''}${esc(q.end)}</span></summary>
            ${yahoo(t,q)}<p>${link(t)}</p></details>`).join('')}</div>`:''}</details>`;
    }
    function entry(r,d) {
      const x=d.filingBackup?.index?.records?.[r.t];
      return x?.cik===r.cik && x.anchor===r.acc?x:null;
    }
    function detail(r,d) {
      const q=d.filingBackup?.watch?.[r.t], x=entry(r,d);
      const show=q?.cik===r.cik;
      if (!show && !x?.new) return '';
      const hint=[x?.new?'새 공시 '+x.new.end:'',show && q.official?.different?.length?'금액 차이 확인':''].filter(Boolean).join(' · ');
      return `<details data-ig-brief class="fb-compare${hint?' ig-caution':''}"><summary>재무 대조 <span>${esc(hint || '야후 분기 실적')}</span></summary>
        ${x?.new?report(x,d.filingBackup.index.asof):''}${show?yahoo(r.t,q):''}
        <p><small>대체 자료는 참고용입니다. 선별, 시나리오 입력과 신규 승인에 사용하지 않습니다.</small></p></details>`;
    }
    function earnings(r,d) {
      const x=entry(r,d), e=x?.earnings;
      if (!e) return '';
      const verified=[...r.outlooks||[],...r.annualOutlooks||[]].flatMap(a=>[a,...a.revisions||[]]).filter(a=>a.linked);
      if (!verified.length || verified.some(a=>a.issued>=e.date)) return '';
      return `<p class="ig-warning fb-result">${external(url(x.cik,e.acc),e.date+' '+e.form+' 실적 발표')} · 대조한 전망보다 새 공시입니다. 전망 제시 여부와 금액은 아직 확인하지 못했습니다.
        <br><small>${external(source,'보조 공시 목록')} ${esc(d.filingBackup.index.asof)} 기준</small></p>`;
    }
    function events(r,d) {
      const x=entry(r,d);
      if (!x) return '';
      const seen=[...r.management?.events||[],...r.book?.events||[]];
      const extra=(x.events||[]).filter(([,acc,,codes])=>!seen.some(y=>y.acc===acc && codes.every(c=>y.codes?.includes(c))));
      if (!extra.length) return '';
      return `<h4>보조 목록에서 확인한 공시</h4>
        <small>${external(source,'공개 공시 목록')} ${esc(d.filingBackup.index.asof)} 기준 · 일부 정정과 주요 항목만 표시합니다. 접수 사실만으로 경영진 문제로 판단할 수 없습니다.</small>
        ${extra.map(([filed,acc,form,codes])=>`<p>${external(url(x.cik,acc),filed+' '+form)} · ${codes.length?codes.map(c=>esc(c)+' '+esc(names[c])).join(' / '):'보고서 정정'}</p>`).join('')}`;
    }
    return {overview,detail,events,earnings};
  }
  return {create};
})();
if (typeof module!=='undefined') module.exports=FilingBackup;
