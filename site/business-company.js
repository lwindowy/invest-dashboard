'use strict';
const BusinessCompany=(()=>{
  const {base,link,iso,num,delta,points,count,pick,times,percent,reasons,cycles,flowType}=MarketScreen;
  const {lanes,names,demandLabel,sourceLabel}=BusinessScreen;
  const stops={
    basis:'최근 공시에서 계산한 성장률의 기준이 이 사업에 맞지 않아 순위를 보류했습니다.',
    unclear:'세부 사업이 충분히 구분되지 않아 가격을 비교하지 않았습니다.',
    partial:'공시 일부만 복원된 기업입니다. 빠진 자료를 확인한 후 다시 비교합니다.',
    duration:'최근 4분기 중 3회 이상 성장하거나 연간 지표가 늘어난 근거가 부족합니다.',
    financialPeers:'같은 금융업 안에서 ROE와 PBR의 비교 표본이 부족합니다.',
    financialQuality:'자기자본 성장과 자본 여력, 상대 ROE와 PBR 조건을 모두 통과하지 못했습니다.',
    balance:'현금 여력, 부채, 희석 또는 재고·매출채권 위험을 더 확인해야 합니다.',
    cash:'영업현금이 순이익의 60% 이상인지 확인되지 않았습니다.',
    cycle:'업황 고점 가능성이 있고 이전 연간 흑자와 잉여현금을 모두 확인하지 못했습니다.',
    sizeLimit:'추정 시가총액이 초기 성장 기준인 100억 달러를 넘습니다.',
    nonOperating:'매출과 영업현금을 기준으로 보는 일반 기업만 검토합니다.',
    fast:'최근 매출 성장 25%, 직전 분기 15%, 주당 매출 15% 중 일부가 미달입니다.',
    progress:'분기 영업이익률이 −20% 이상이고 하락하지 않았는지 확인해야 합니다.',
    demand:'남은 계약, 구매 업종 확장, 연속 성장과 현금 증가 중 확인된 근거가 부족합니다.',
    profitable:'최근 4분기 순이익이 이미 흑자입니다.',
    nearProfit:'영업이익률 −10% 이상과 전년 대비 5%p 이상 개선을 함께 확인하지 못했습니다.',
    lossTrend:'최근 4분기 순손실률이 이전 4분기보다 줄었다는 근거가 부족합니다.',
    cashTrend:'잉여현금 적자가 줄고 있는지 확인하기 어렵습니다.',
    noBuyer:'주력 사업의 수요를 가늠할 구매 업종 지표가 없습니다. 수요 방향은 판단하지 않았습니다.',
    buyerSample:'구매 업종의 지출·매출을 비교할 기업이 부족합니다. 최소 5곳이면서 조사 대상의 3분의 1 이상이 필요합니다.',
    downstream:'구매 업종의 증가율 중앙값 10% 이상과 증가 기업 60% 이상을 함께 충족하지 못했습니다.',
    contracts:'최근 두 분기에서 전년과 비교 가능한 미이행 계약액이 없습니다.',
    orderLead:'계약 규모와 증가 속도가 매출을 충분히 앞서는지 확인해야 합니다.',
    capture:'자체 매출, 주당 성장, 영업이익률에서 수혜가 충분히 확인되지 않았습니다.'
  };
  function reason(why,k,b) {
    if (why==='peers') return `같은 사업의 다른 기업 ${count(b.n)}곳을 확인했습니다. 최소 5곳이 필요합니다.`;
    if (why==='trend'&&k==='turn') return '매출 10% 이상 성장과 직전 분기 성장, 주당 성장 5% 이상이 필요합니다.';
    return pick(stops,why,pick(reasons,why,'확인할 근거가 부족합니다.'));
  }
  // Use the common issuer panels only with their own recalculated inputs.
  // The legacy hurdle, analogs, ranking, SIC-based pulse and comparisons
  // remain available on a distinct route and cannot leak into this view.
  function view(original,catalog) {
    const b=original.business;
    const r={...original,modern:true,industry:catalog[b.id].sector,
      status:b.stop?'hold':b.lanes?.includes('value')?'candidate':'observe',
      reason:b.stop||b.checks?.value,peer:b.peer?{...b.peer,code:catalog[b.pool].industry}:null,
      comparables:b.peers||[]};
    for (const k of ['model','flags','score','coverage','marks','tags','gaps']) r[k]=b[k];
    for (const k of ['step','early','recovery','reference','pulse','slot','rank','case','scale']) delete r[k];
    return r;
  }
  function heading(r,book,esc) {
    const b=r.business,c=book.business.catalog,primary=c[b.id];
    return `<div class="mk-heading"><div><h2>${esc(r.t)} <span class="mk-name">${esc(r.name)}</span></h2>
      <p>${esc(primary.sector)} · ${esc(primary.industry)}</p></div>
      <span class="bs-tags">${b.lanes?.length?b.lanes.map(k=>`<span class="bs-tag bs-${k}">${lanes[k]}</span>`).join(''):
        `<span class="bs-tag">${b.stop?'판정 보류':'관찰'}</span>`}</span></div>
      <p class="mk-caption bs-stamp">${iso(r.end)} 결산 · ${iso(book.asof)} 종가</p>`;
  }
  function disclosure(r,book,esc,external) {
    const b=r.business,c=book.business.catalog;
    const path=id=>`<a href="${base}/line/${encodeURIComponent(id)}" class="ui-link">${esc(c[id].industry)}${num(b.weights?.[id])?' '+percent(b.weights[id]):''}</a>`;
    const shares=b.mix?.lines||[];
    const translations={'Space Systems':'우주 시스템','Launch Services':'발사 서비스','Commercial':'민간','Government':'정부',
      'Data Center':'데이터센터','Client and Gaming':'클라이언트·게임','Embedded':'임베디드'};
    const shown=shares.slice(0,shares.length>4?3:4);
    if (shares.length>4) shown.push({name:'나머지 '+count(shares.length-3)+'개',weight:shares.slice(3).reduce((s,v)=>s+v.weight,0)});
    const linked=new Set();
    const legend=v=>{
      const text=esc(pick(translations,v.name,v.name))+' '+percent(v.weight);
      if (!v.line || shares.filter(s=>s.line===v.line).length!==1 || !Object.hasOwn(c,v.line)) return text;
      linked.add(v.line);
      return `<a class="ui-link" href="${base}/line/${encodeURIComponent(v.line)}">${text}</a>`;
    };
    const chart=shares.length?`<div class="bs-mix" data-bs-mix><p class="mk-caption">${iso(r.end)} 매출 구성 · ${esc(b.mix.axis)}</p>
      <div aria-hidden="true">${shown.map(v=>`<i style="width:${v.weight}%"></i>`).join('')}</div>
      <ul>${shown.map(v=>`<li>${legend(v)}</li>`).join('')}</ul></div>`:'';
    const extra=[b.id,...(b.related||[])].filter(k=>!linked.has(k));
    const code=esc(String(r.sic));
    const version=b.profile?external(MarketCompany.source(r.cik,b.profile.acc),'기업 확인 공시 '+iso(b.profile.filed),esc):'';
    const quote=b.feed?`부가 업종표에서 ${esc(c[b.feed.id].industry)}로 분류했습니다. ${iso(b.feed.date)} 종가와 회사명을 대조했습니다.`:'';
    const source=pick(sourceLabel,b.source,'추가 대조');
    return `<section class="bs-context"><div class="bs-title"><h3>주력·관련 사업</h3><span>${source}</span></div>
       ${chart}
       ${extra.length?`<div class="bs-related">${extra.map(path).join('')}</div>`:''}
       <details class="bs-source"><summary>분류 근거와 원문</summary>
         <p>${b.source==='revenue'?'같은 공시에서 제품별 매출 비중을 합산해 과반인 사업을 먼저 표시했습니다. ':''}
         ${b.profile?'기업별 사업 분류는 편집 판단입니다. 공시 링크는 기업과 보고서를 확인하는 데 씁니다. ':''}${quote}
         기존 분류는 ${esc(book.rows[r.t].industry)}(SIC ${code})입니다.</p>
         <p>${shares.length?'비중은 최근 결산에서 매출 내역을 확인한 사업에만 붙입니다. 합계는 반올림으로 차이가 날 수 있습니다.':
           '관련 분야의 매출 비중은 추정하지 않습니다. 제품과 사업부별 공개 금액은 아래 산업 수요에서 확인할 수 있습니다.'}
           개발 중인 제품도 관련 분야에 포함될 수 있습니다.</p>
         <div class="mk-tools">${external(r.url,'최근 공시 '+iso(r.filed),esc)}${version}
           ${b.feed?'<a class="ui-link" target="_blank" rel="noopener noreferrer" href="https://github.com/iamping/us-stock-data/blob/main/data/us_rs_list.csv">업종 보조표 ↗</a>':''}</div>
       </details></section>`;
  }
  function passed(r,k,b) {
    if (k==='value') {
      const z=b.model.cases[1];
      const metric=b.priceMetric, fmt=metric==='cashYield'?percent:times;
      return `${BusinessScreen.priceLabels[metric]} ${fmt(r[metric])}, 동종 중앙값 ${fmt(b.peer[metric])}. 연 15% 수익에 필요한 순이익 성장률은 ${percent(z.need)}, 기준 가정은 ${percent(z.growth)}입니다.`;
    }
    if (k==='early') return `분기 매출 ${delta(r.growth)}, 주당 매출 ${delta(r.perShare)}. ${pick(demandLabel,b.demand)}를 확인했습니다.`;
    if (k==='turn') return `최근 4분기 순이익률 ${percent(r.prevMargin)} → ${percent(r.netMargin)}, 분기 영업이익률은 ${points(r.improvement)} 개선됐습니다. 흑자 시점은 미정입니다.`;
    return `구매 업종 확장과 함께 남은 계약 이행액이 ${delta(b.contract.rate)} 늘어 매출 증가율을 ${percent(b.contract.lead)}p 앞섰습니다. 공급 부족은 추가 확인이 필요합니다.`;
  }
  function checks(r) {
    const b=r.business;
    if (b.stop) return `<div class="mk-signal" data-bs-checks><h3>판정을 보류한 이유</h3>
      <p>${reason(b.stop,'',b)}</p></div>`;
    const ranked=b.lanes;
    return `<div class="bs-checks" data-bs-checks><h3>네 가지 기준으로 본 결과</h3>
      <dl>${[...ranked,...BusinessScreen.types.filter(k=>!ranked.includes(k))].map(k=>{
        const why=b.checks[k], pass=why==='pass';
        return `<div><dt>${names[k]} <span class="${pass?'bs-pass':''}">${pass?'통과 · 산업 내 '+b.ranks[k]+'위':why==='profitable'||why==='nonOperating'?'해당 없음':'보류'}</span></dt>
          <dd>${pass?passed(r,k,b):reason(why,k,b)}</dd></div>`;
      }).join('')}</dl>
      ${ranked.length&&!ranked.includes('value')?'<p class="mk-caption">관찰 대상입니다. 현재 가격이 저평가됐는지는 별도로 판단합니다.</p>':''}</div>`;
  }
  function limited(r,book,esc) {
    const b=r.business;
    if (b.stop||r.peer||!b.pool) return '';
    const list=(b.peers||[]).map(t=>book.rows[t]).filter(Boolean);
    const names=list.map(x=>`<a class="ui-link" href="${link(x.t)}/${x.cik}">${esc(x.t)}</a>`);
    const small=list.map(x=>[`<a class="ui-link" href="${link(x.t)}/${x.cik}">${esc(x.t)}</a>`, delta(x.growth),times(x.pe),
      r.family==='finance'?times(x.pb):times(x.ps)]);
    return MarketCompany.panel('동종 기업 · '+count(b.n)+'곳',`<p>${esc(book.business.catalog[b.pool].industry)} 기준으로 ${names.length?names.join(' · ')+'만 확인했습니다.':'기본 재무와 가격이 확인되는 다른 기업이 없습니다.'}
      다른 산업으로 넓히지 않고 상대 할인과 최종 PER 가정을 보류합니다.</p>`+
      (small.length?MarketCompany.table('동종 기업 수치',['기업',r.family==='finance'?'순이익 성장':'매출 성장','PER',r.family==='finance'?'PBR':'매출 배수'],small):''));
  }
  function demand(r,book,esc,csvBtn) {
    const b=r.business, line=book.business.catalog[b.id];
    const d=book.business.buyers[line.buyer];
    if (!d || r.family!=='business') return '';
    const field=flowType(d), title=`<h4>구매 업종 · ${esc(d.source)}</h4>`;
    if (!num(d.median)) return title+`<p>최근 실적이 있는 ${count(d.total)}곳 중 ${count(d.n)}곳에서 ${field} 수치를 대조했습니다. 최소 5곳이면서 전체의 3분의 1 이상이어야 방향을 판단합니다.</p>`;
    return title+`<p>최근 4분기와 이전 4분기의 ${field} 비교 결과는 ${pick(cycles,d.phase)} 구간입니다.</p>`+
      MarketCompany.buyerDetails(d,r,book,esc,csvBtn)+
      '<p class="mk-caption">사업별로 연결한 구매 분야의 전사 기준입니다. 회사별 실제 거래와 수주, 공급 부족은 입증되지 않았습니다.</p>';
  }
  return {view,heading,disclosure,checks,limited,demand,reason};
})();
if (typeof module!=='undefined') module.exports=BusinessCompany;
