'use strict';
// Theme indicators never drive the stock selector. Dates refer to the underlying reporting period.
const SectorDemand = (() => {
  const num=(v,n=1)=>Number.isFinite(v)?v.toLocaleString('ko-KR',{maximumFractionDigits:n}):'—';
  const pct=(v,s='%')=>Number.isFinite(v)?num(v)+s:'미확인';
  const amount=x=>num(x/1e8,2)+'억 달러';
  const movement=v=>!Number.isFinite(v)?'증감 미확인':v===0?'변동 없음':pct(Math.abs(v))+(v>0?' 증가':' 감소');
  const sec=(cik,acc)=>`https://www.sec.gov/Archives/edgar/data/${cik}/${acc.replaceAll('-','')}/${acc}-index.html`;
  const cloudGroups=['AI 반도체·메모리·네트워크','AI 데이터센터·전력·냉각'];
  function create({esc,csvBtn}) {
    const external=(url,label)=>url.startsWith('https://www.sec.gov/Archives/edgar/data/')?
      `<a class="ui-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`:esc(label);
    const profile=t=>`#opportunities/explore/value/${encodeURIComponent(t)}`;
    const roughly=/(^| )약$/;
    const metric=([,,x,u,label])=>(roughly.test(label)?'약 ':'')+num(x,3)+esc(u)+(label==='초과'?' 초과':'');
    const basis=label=>label && label!=='초과'?label.replace(roughly,''):'';
    function evidence(item,withLink) {
      const future=item.next;
      return `<div class="sd-company">
        <p class="sd-title"><b>${esc(item.t)}</b> <small>${esc(item.end)} 종료${item.archived?' · 과거 자료':''}</small>
          ${withLink && item.available?`<a class="ui-link" href="${profile(item.t)}">기업 분석 →</a>`:''}</p>
        <dl class="sd-metrics">${item.metrics.map(m=>`<div><dt><span>${esc(m[0])}</span> ${esc(m[1])}</dt><dd>
          <b>${metric(m)}</b>${basis(m[4])?`<small>${esc(basis(m[4]))}</small>`:''}</dd></div>`).join('')}</dl>
        ${future?`<p class="sd-follow"><b>후속 실적</b> ${external(sec(item.cik,future.acc),future.end)} 전사 매출 전년 동기 대비 ${movement(future.growth)}</p>`:''}
        <p>${esc(item.note)}</p><small>${external(item.url,item.issued+' 공시 원문')}</small></div>`;
    }
    function cloudPanel(x) {
      if (!x) return '';
      return `<details class="sd-cloud"><summary>클라우드 5곳의 투자액 비교</summary>
        <p>${esc(x.period)} 분기 합계 <b>${amount(x.total)}</b> · 전년 동기 ${amount(x.base)}</p>
        <dl class="sd-metrics">${x.rows.map(v=>`<div><dt>${esc(v.ticker)}</dt><dd><b>${amount(v.now)}</b><small>전년 대비 ${pct(v.growth)}</small></dd></div>`).join('')}</dl>
        <small>Yahoo Finance · ${esc(x.fetched)} 수집. 각 회사의 결산월을 달력 분기에 맞췄습니다. 전사 지출에는 토지 등도 포함됩니다. 개별 공급사의 주문액으로 환산하지 않습니다.</small></details>`;
    }
    function theme(d,s) {
      const data=d.sectorDemand, x=data?.groups?.[s.name];
      if (!x || data.day!==d.reviewDay) return '';
      const b=x.breadth, item=x.items[0], first=item?.metrics[0];
      const cloud=cloudGroups.includes(s.name) && data.cloud;
      const lead=cloud?`${esc(cloud.period)} 분기 · 클라우드 5곳 설비투자 전년 대비 ${movement(cloud.growth)}`:
        first?`${item.archived?'과거 자료 · ':''}${esc(item.t)} · ${esc(item.end)} · ${esc(first[1])} ${metric(first)}`:'개별 회사 지표 갱신 대기';
      return `<details class="sd-theme"><summary><span class="sd-heading">수요 점검</span>
        <b>${esc(x.question)}</b><span>${lead}</span></summary>
        <div class="sd-body"><p>${esc(x.test)}</p>
        ${cloudPanel(cloud)}
        ${x.items.map(y=>evidence(y,true)).join('')}
        <p class="sd-stop"><b>반대로 볼 근거</b>　${esc(x.stop)}</p>
        <div class="sd-context"><b>조사 목록 ${x.pool}곳의 실적</b>
          ${Number.isFinite(b.growth)?`<p>전년 동기 매출 1천만 달러 이상인 ${b.n}곳 중 ${b.growing}곳에서 매출이 늘었습니다. 증가율 중앙값은 ${pct(b.growth)}입니다.</p>`:'<p>매출 증가율을 비교할 수 있는 곳이 5곳 미만입니다.</p>'}
          ${Number.isFinite(b.gap)?`<p>선수 대금까지 비교한 ${b.advances}곳 중 ${b.ahead}곳은 선수 대금이 매출보다 빠르게 늘었습니다. 증가율 차이의 중앙값은 ${pct(b.gap,'%p')}입니다.</p>`:''}
          <small>${b.start?esc(b.start)+' ~ '+esc(b.end)+' 결산 · ':''}공시 대조 ${b.total}곳. 여러 산업에 걸친 회사의 전사 실적을 포함하므로 산업 전체 수요와 다를 수 있습니다.</small>
        </div></div></details>`;
    }

    function company(r,d) {
      const groups=d.sectorDemand?.day===d.reviewDay?Object.values(d.sectorDemand?.groups || {}):[];
      const items=groups.flatMap(x=>x.items.filter(y=>y.t===r.t && y.cik===r.cik));
      const records=[...r.obligations || []].reverse(), a=records[0];
      const lead=items.length?`<div class="rb-box"><h4>회사가 발표한 수요와 실적</h4>
        ${items.map(y=>evidence(y,false)).join('')}</div>`:'';
      if (!a) return lead;
      const doc=(ac,label)=>external(sec(r.cik,ac),label);
      const answer=Number.isFinite(a.change)?`<p><b>후속 실적</b>　${doc(a.nextAcc,a.nextEnd)} 매출 증가율은 ${pct(a.nextGrowth)}로 ${a.change===0?'같았습니다':pct(Math.abs(a.change),'%p')+(a.change>0?' 높아졌습니다':' 낮아졌습니다')}.</p>`:
        '<small>같은 매출 항목과 전년 수치로 대조할 후속 실적을 확인하지 못했습니다.</small>';
      return lead+`<div class="rb-box sd-rpo"><h4>계약 잔액이 매출보다 빠르게 늘었나</h4>
        <p>${esc(a.end)} 기준 미이행 계약액(RPO) <b>${amount(a.now)}</b> · 전년 대비 ${movement(a.rate)}.
        ${Number.isFinite(a.gap)?`같은 분기 매출 증가율은 ${pct(a.growth)}입니다.`:'분기 매출 증가율과의 차이는 미확인입니다.'}</p>
        ${answer}
        <small>${doc(a.oldAcc,a.previous)} ${amount(a.before)} → ${doc(a.acc,a.end)} ${amount(a.now)} · ${esc(a.filed)} 제출${a.live?'':' · 보관 공시'}</small>
        <p>계약한 금액 중 아직 이행하지 않은 부분입니다. 단기 계약이 빠질 수 있고, 여러 해에 걸쳐 매출로 인식될 수도 있습니다. 계약 기간 연장만으로도 잔액은 늘어납니다.</p>
        ${records.length>1?`<details><summary>계약과 매출 추이 · ${records.length}개 분기</summary>
        <table class="rb-data"><caption>전년 동기 대비 증가율 · 분기 말 링크는 해당 공시</caption>
        <thead><tr><th scope="col">분기 말</th><th scope="col">계약 잔액</th><th scope="col">매출</th><th scope="col">다음 매출</th></tr></thead>
        <tbody>${records.map(v=>`<tr><th scope="row">${doc(v.acc,v.end)}</th><td>${pct(v.rate)}</td><td>${pct(v.growth)}</td>
          <td>${v.nextAcc?doc(v.nextAcc,pct(v.nextGrowth)):'미확인'}</td></tr>`).join('')}</tbody></table></details>`:''}</div>`;
    }
    function comparison(g) {
      const v=g.demand?.contractPeers;
      if (!v?.pairs?.length) return '';
      const byAcc=new Map(g.rows.flatMap(r=>(r.obligations || []).map(p=>[p.acc,[r.t,r.sic,p.end,p.filed,p.acc,p.growth,p.gap,p.change]])));
      const pairs=v.pairs.filter(([a,b])=>byAcc.has(a) && byAcc.has(b))
        .map(([a,b,delta])=>[...byAcc.get(a),...byAcc.get(b),delta]);
      const keys=['종목','업종 코드','결산','제출','공시 접수번호','매출 증가율 %','계약 증가율과의 차이(계약−매출) %p','다음 분기 증가율 변화 %p'];
      const names=['계약 증가율 우위','대조'].flatMap(k=>keys.map(x=>k+' '+x));
      return `<h4>같은 업종과 비슷한 성장률로 좁히면</h4>
        ${v.n?`<p>계약 증가율이 매출 증가율을 웃돈 쪽에서 다음 분기 매출 성장률이 더 개선된 경우는 <b>${v.ahead} / ${v.n}쌍</b>입니다. 변화폭 차이의 중앙값은 ${pct(v.median,'%p')}입니다.${v.ties?' 동률 '+v.ties+'쌍은 우세로 세지 않았습니다.':''}</p>`:'<p>두 기업의 후속 실적까지 확인한 쌍이 없습니다.</p>'}
        <small>업종 코드 네 자리가 같고 결산일·제출일이 각각 31일 이내, 매출 증가율 차이가 5%p 이내인 다른 기업을 연결했습니다. 후속 실적을 보기 전 ${v.pairs.length}쌍을 정했고 비교 불가 ${v.pairs.length-v.n}쌍은 결과에서 뺐습니다. 표본이 작고 같은 기업이 여러 분기에 들어갈 수 있습니다.</small>
        ${pairs.length===v.pairs.length?`<p>${csvBtn('contract-pairs',[...names,'두 기업의 변화폭 차이 %p'],pairs,'contract-pairs')}</p>`:''}`;
    }
    function study(g) {
      const results=g.demand?.contracts;
      const pairs=g.rows.flatMap(r=>(r.obligations || []).map(v=>[r.t,r.cik,v.end,v.filed,v.acc,v.previous,v.oldFiled,v.oldAcc,v.before,v.now,
        v.rate,v.growth,v.gap,v.nextEnd,v.nextFiled,v.nextAcc,v.nextOldAcc,v.nextGrowth,v.change]));
      if (!results?.length || !pairs.length) return '';
      return `<details class="sd-study"><summary>미이행 계약이 늘고 다음 분기 매출도 빨라졌나</summary>
        <p>계약 잔액과 매출의 전년 동기 대비 증가율을 비교했습니다. 후속 분기에 매출 증가율이 높아졌는지 확인한 결과입니다.</p>
        <table class="rb-data"><caption>미이행 계약액(RPO) 증가율과 매출 증가율 비교</caption>
        <thead><tr><th scope="col">계약 잔액</th><th scope="col">기업</th><th scope="col">성장 가속</th><th scope="col">변화 중앙값</th></tr></thead>
        <tbody>${results.map((r,i)=>`<tr><th scope="row">${i?'매출 이하':'매출 초과'}</th><td>${r.companies}곳</td>
          <td>${r.n?pct(100*r.faster/r.n):'미확인'}<br>${r.faster} / ${r.n}건</td><td>${pct(r.median,'%p')}</td></tr>`).join('')}</tbody></table>
        <small>후속 실적 미확인 ${results.map(x=>x.total-x.n).join('건 / ')}건은 비율에서 제외했습니다. 단일 분기 매출 항목과 전년 보고 금액이 같을 때만 대조합니다. 현재 조사 기업의 과거 공시 표본으로 한 회사가 여러 분기와 두 집단에 포함될 수 있습니다. 인과관계나 주가 수익률을 검증한 결과는 아닙니다.</small>
        <p>${csvBtn('contract-growth',['종목','CIK','결산','제출','접수번호','전년 결산','전년 제출','전년 접수번호','전년 계약액 USD','계약액 USD','계약 증가율','매출 증가율','차이 %p','후속 결산','후속 제출','후속 접수번호','후속 전년 접수번호','후속 매출 증가율','매출 증가율 변화 %p'],pairs,'contract-growth')}</p>
        ${comparison(g)}</details>`;
    }
    return {theme,company,study};
  }
  return {create};
})();
if (typeof module!=='undefined') module.exports=SectorDemand;
