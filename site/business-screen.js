'use strict';
// The union is a view of unique issuers. Adjacent business lines are searchable,
// but only one primary business contributes to ranks and sector totals.
const BusinessScreen=(()=>{
  const {base,study,count,num,percent,delta,points,pick,iso,link}=MarketScreen;
  const legacy=base+'/sic', research=study+'/business';
  const lanes={value:'저평가',early:'초기 성장',turn:'흑자 전환',supply:'병목 수혜'};
  const names={value:'저평가 우량 성장주',early:'고성장 초기 기업',turn:'흑자 전환 관찰',supply:'병목 수혜 단서'};
  const notes={
    value:'이익과 현금, 동종 가격, 3년간 연 15% 수익에 필요한 성장 조건을 통과했습니다.',
    early:'시총 100억 달러 이하에서 매출과 주당 매출이 빠르게 늘고 수요 근거가 있는 기업입니다.',
    turn:'최근 4분기 합산은 적자지만 순손실률과 분기 영업이익률이 개선됐습니다. 흑자 시점은 미정입니다.',
    supply:'구매 업종의 지출과 미이행 계약이 늘고 이익률을 지킨 기업입니다. 실제 공급 부족은 별도 확인이 필요합니다.'
  };
  const types=Object.keys(lanes);
  const sourceLabel={profile:'기업별 사업 분류',feed:'회사명·종가 대조',sic:'SEC 업종코드',hold:'분류 보류',revenue:'과반 매출 확인'};
  const demandLabel={order:'미이행 계약 증가',repeat:'4분기 성장·잉여현금 증가',buyer:'구매 업종 확장'};
  const priceLabels={pe:'PER',pb:'PBR',ps:'매출 배수',cashYield:'잉여현금 수익률'};
  const hurdles={
    absent:'이번 공시 목록에서 미확인',
    peers:'동종 기업 5곳 미만',exit:'동종 PER·3년 가정 부족',loss:'최근 4분기 적자 또는 손익분기',
    trend:'매출·이익 성장 미달',quality:'수익성·재무 위험',relative:'가격 할인 부족',hurdle:'필요 성장률 미달',
    score:'종합 점수 미달',evidence:'필수 수치 부족',financialQuality:'수익·자본 기준 미달',financialPeers:'동종 자본 지표 부족',
    cycle:'이익 고점 위험',duration:'성장 지속성 미달',cash:'이익 대비 현금 부족',nonOperating:'일반 기업 대상',
    sizeLimit:'초기 시가총액 상한 초과',fast:'매출 성장 미달',progress:'영업이익률 미달',demand:'수요 근거 부족',
    profitable:'이미 흑자',nearProfit:'영업이익률 개선 미달',lossTrend:'손실률 개선 미확인',cashTrend:'현금 소진 개선 미확인',
    noBuyer:'구매 업종 지표 없음',buyerSample:'구매 업종 표본 부족',downstream:'구매 업종 확장 기준 미달',
    contracts:'미이행 계약 대조 불가',orderLead:'계약 증가 조건 미달',
    capture:'자체 성장·수익성 미달',balance:'재무·자금 위험',unclear:'사업 구분 부족',reit:'리츠 평가 보류',
    basis:'회계 기준 차이',partial:'일부만 복원한 실적',discrepancy:'공시 금액 불일치',notice:'중대 공시 점검',
    shares:'주식 수 미확인',identity:'발행사 대조 필요',scale:'시가총액·희석 대조 필요',price:'같은 날 종가 미확인',
    capital:'자본·이익 자료 부족',filing:'최근 결산 대조 필요',base:'기준 매출 부족',history:'연속 실적 부족',
    size:'규모·유동성 미달',scope:'분석 대상 외',outlay:'투자 지출 대조 필요',noSales:'최근 매출 미확인',
    annualQuarter:'연간 수치로 복원한 실적'
  };
  const priceProof=(metric,gap)=>metric==='cashYield'?priceLabels.cashYield+' '+points(gap):
    pick(priceLabels,metric,'배수')+' '+percent(-gap,0)+' 낮음';
  const ranking=r=>r.business.ranks||{};
  const memberships=r=>types.filter(k=>num(ranking(r)[k]));
  const label=r=>memberships(r).map(k=>lanes[k]).join(' · ');
  const lineIds=r=>[r.business.id,...(r.business.related||[])];
  const number=(v,otherwise=-Infinity)=>num(v)?v:otherwise;
  const fresh=()=>({scope:'selected',lane:'',sector:'',line:'',query:'',sort:'',primary:false});
  function valid(book,m) {
    const c=book?.business?.catalog, summary=m?.business;
    if (summary?.version!==1 || book?.business?.version!==1 || !c || !book.rows || !summary.counts) return false;
    const positions=new Map(), counts=Object.fromEntries(types.map(k=>[k,0]));
    let selected=0, checked=0, comparable=0;
    for (const r of Object.values(book.rows)) {
      const b=r?.business;
      if (!b || b.related&&!Array.isArray(b.related) || lineIds(r).some(id=>!Object.hasOwn(c,id)) ||
          new Set(lineIds(r)).size!==lineIds(r).length || Object.keys(ranking(r)).some(k=>!types.includes(k))) return false;
      const keys=memberships(r);
      if (keys.length!==Object.keys(ranking(r)).length || b.stop&&keys.length) return false;
      if (b.checks&&types.some(k=>(b.checks[k]==='pass')!==keys.includes(k))) return false;
      if (keys.includes('value')&&(!Object.hasOwn(priceLabels,b.priceMetric)||!num(b.priceGap)||!num(b.gap)||!(b.n>=5))) return false;
      if (!b.stop) checked++;
      if (b.n>=5) comparable++;
      if (keys.length) selected++;
      for (const k of keys) {
        const id=k+'/'+c[b.id].sector, rank=ranking(r)[k], seen=positions.get(id)||new Set();
        if (!Number.isSafeInteger(rank)||rank<1||seen.has(rank)) return false;
        counts[k]++;
        positions.set(id,seen.add(rank));
      }
    }
    return selected===summary.selected && checked===summary.checked && comparable===summary.comparable &&
      types.every(k=>counts[k]===summary.counts[k]) && [...positions.values()].every(s=>[...s].every(i=>i<=s.size));
  }
  function textSearch(r,c,alias) {
    return [r.t,alias,r.name,r.sic,...lineIds(r).flatMap(k=>[c[k].sector,c[k].industry])]
      .join(' ').toLowerCase().replace(/[\s·-]+/g,'');
  }
  function prepare(book,aliases={}) {
    const c=book.business.catalog;
    return Object.values(book.rows).map(r=>({r,ids:lineIds(r),sector:c[r.business.id].sector,
      search:textSearch(r,c,aliases[r.t]),keys:memberships(r)}));
  }
  function matches(item,f,c) {
    const ids=f.primary?[item.ids[0]]:item.ids;
    return ids.some(id=>(!f.sector || c[id].sector===f.sector) && (!f.line || id===f.line));
  }
  function select(prepared,c,f,mine=new Set()) {
    const query=f.query.toLowerCase().replace(/[\s·-]+/g,'');
    const hits=prepared.filter(x=>matches(x,f,c)&&(!query||x.search.includes(query))&&
      (f.scope!=='saved'||mine.has(x.r.t)) &&
      (f.scope!=='selected'||x.keys.length) && (!f.lane||x.keys.includes(f.lane)));
    const order=x=>{
      const r=x.r, b=r.business;
      if (f.sort==='growth') return number(r.growth);
      if (f.sort==='score') return number(b.score);
      if (f.sort==='gap') return number(b.gap);
      if (f.sort==='ticker') return 0;
      return x.keys.length?1:0;
    };
    const compare=(x,y)=>{
      const first=Number(y.r.t.toLowerCase()===query)-Number(x.r.t.toLowerCase()===query);
      if (first) return first;
      const diff=order(y)-order(x);
      if (diff || f.sort) return diff||x.r.t.localeCompare(y.r.t);
      const k=f.lane||x.keys[0], j=f.lane||y.keys[0];
      return (types.indexOf(k)-types.indexOf(j)) ||
        number(ranking(x.r)[k],0)-number(ranking(y.r)[j],0) ||
        (k==='value'?number(y.r.business.score)-number(x.r.business.score):0) || x.r.t.localeCompare(y.r.t);
    };
    hits.sort(compare);
    if (f.sort || f.sector || f.line || query) return hits.map(x=>x.r);
    // Interleave one issuer per represented sector before displaying a
    // second. A sector with no qualifying name never supplies a placeholder.
    const used=new Map();
    const numbered=hits.map(x=>{
      const round=used.get(x.sector)||0;
      used.set(x.sector,round+1);
      return {x,round};
    });
    return numbered.sort((a,b)=>order(b.x)-order(a.x)||a.round-b.round||compare(a.x,b.x)).map(p=>p.x.r);
  }
  function coverage(prepared,c) {
    const totals=new Map();
    for (const s of Object.values(c)) {
      if (!totals.has(s.sector)) totals.set(s.sector,{sector:s.sector,total:0,peer:0,selected:0,value:0,early:0,turn:0,supply:0});
    }
    for (const item of prepared) {
      const g=totals.get(item.sector);
      g.total++;
      if (item.r.business.n>=5) g.peer++;
      if (item.keys.length) g.selected++;
      for (const k of item.keys) g[k]++;
    }
    return [...totals.values()];
  }
  function exclusions(prepared,c,filter) {
    const k=filter.lane||'value';
    const primary=prepared.filter(x=>matches(x,{...filter,primary:true},c));
    const reasons=new Map();
    let checked=0, comparable=0, passed=0;
    for (const {r} of primary) {
      const b=r.business;
      if (!b.stop) checked++;
      if (b.n>=5) comparable++;
      if (b.ranks?.[k]) {passed++;continue;}
      const reason=b.stop||b.checks?.[k];
      const label=pick(hurdles,reason,'추가 확인 필요');
      reasons.set(label,(reasons.get(label)||0)+1);
    }
    return {total:primary.length,checked,comparable,passed,reasons:[...reasons].sort((a,b)=>b[1]-a[1])};
  }
  function breakdown(prepared,c,f,esc) {
    if (!f.sector||f.scope==='saved'||f.query) return '';
    const k=f.lane||'value', title=esc(f.line?c[f.line].industry:f.sector);
    const a=exclusions(prepared,c,f);
    if (!a.total) return `<p class="mk-caption">주력 사업이 ${title}인 기업은 없습니다. ‘주력만’을 끄면 관련 사업도 검색할 수 있습니다.</p>`;
    return `<details class="bs-why"><summary>주력 ${count(a.total)}곳 중 ${lanes[k]} ${count(a.passed)}곳 · 이유 보기</summary>
      <p>주력 사업이 ${title}인 기업 ${count(a.total)}곳 중 ${count(a.checked)}곳의 기초 자료를 확인했습니다.
        ${k==='value'?`이 중 ${count(a.comparable)}곳은 같은 사업의 비교 기업을 5곳 이상 확보했습니다.`:''}</p>
      ${a.reasons.length?`<ul>${a.reasons.map(([reason,n])=>`<li>${reason}<b>${count(n)}곳</b></li>`).join('')}</ul>`:''}
      <p>${names[k]}에서 처음 걸린 조건을 한 곳에 하나씩 집계했습니다. 다른 유형에 선정될 수 있습니다.</p></details>`;
  }
  function explanation(r,lane) {
    const b=r.business;
    if (lane==='value') return [priceProof(b.priceMetric,b.priceGap),'성장 여유 '+points(b.gap)];
    if (lane==='early') return ['주당 매출 '+delta(r.perShare),pick(demandLabel,b.demand)];
    if (lane==='turn') return ['영업이익률 '+points(r.improvement),'최근 4분기 적자'];
    if (lane==='supply') return ['계약 잔액 '+delta(b.order),'매출 증가율 대비 '+points(b.lead)];
    if (b.stop) return [pick(hurdles,b.stop,'자료 대조 필요'),''];
    return [pick(hurdles,b.checks?.value,'조건 미충족'),'비교사 '+count(b.n)+'곳'];
  }
  function switcher(active) {
    return `<div class="bs-switch" aria-label="발굴 기준"><a href="${base}" ${active?'aria-current="page"':''}>사업별 발굴</a>
      <a href="${legacy}" ${active?'':'aria-current="page"'}>기존 기준</a></div>`;
  }
  function rules(m,book) {
    const b=m.business;
    return `<details class="od-pane mk-block mk-sheet bs-guide"><summary>사업과 후보를 나눈 기준</summary><div>
      <p>기업 ${count(m.total)}곳 중 ${count(b.classified)}곳의 주력 사업을 분류했습니다. ${count(m.total-b.classified)}곳은 확인이 더 필요하거나 펀드·특수목적법인 등입니다.</p>
      <p>같은 공시에서 검증된 제품 매출이 절반을 넘으면 그 부문을 우선합니다. 다음은 기업별 사업 분류, 회사명과 종가가 일치한 업종표, SEC 업종코드 순입니다. 관련 사업은 검색에 쓰고, 비교와 집계는 주력 사업 한 곳에서만 합니다.</p>
      <p>기본 재무와 가격을 확인한 ${count(m.comparable)}곳 중 사업과 회계 기준이 맞는 ${count(b.checked)}곳을 검토했습니다. 동종 기업이 본인 외 5곳 이상인 곳은 ${count(b.comparable)}곳입니다. 지표마다 5곳 이상일 때만 중앙값을 씁니다.</p>
      <h4>저평가 우량 성장주</h4>
      <p>최근 분기 성장 8% 이상, 직전 분기 역성장 없음, 주당 성장 5% 이상, 최근 4분기 중 3회 이상 성장과 연간 증가를 봅니다. 흑자, 상대 할인, 연 15% 수익에 필요한 3년 이익 성장과 재무 점검을 통과해야 합니다. 선행 PER은 참고용입니다.</p>
      <p>PER이 동종 중앙값보다 10% 이상 낮거나, 중앙값의 1.1배 이내이면서 다른 지표에서 할인이 있어야 합니다. 일반 기업은 매출 배수가 15% 이상 낮거나 잉여현금 수익률이 1%p 이상 높은 경우, 금융사는 PBR이 15% 이상 낮은 경우입니다.</p>
      <p>일반 기업은 영업이익과 잉여현금이 양수이고 영업현금이 순이익의 60% 이상이어야 합니다. 은행 등은 순이익과 자본을 봅니다. 자기자본 성장 5% 이상, ROE 10% 이상이면서 동종 중앙값 이상, 자본 비중 6% 이상, PBR은 중앙값의 1.1배 이하입니다.</p>
      <p>금융사 기준을 적용하는 기업은 ROE와 최근 자기자본 증가율 중 낮은 값을 기준 이익 성장의 상한으로 둡니다. 금융 정보·결제처럼 일반 기업 회계를 쓰는 회사는 매출과 현금 기준을 따릅니다.</p>
      <h4>초기 성장</h4>
      <p>시총 100억 달러 이하, 최근과 직전 매출 성장 25%·15% 이상, 주당 매출 성장 15% 이상, 영업이익률이 전년보다 낮아지지 않은 기업을 봅니다. 계약 증가, 구매 업종 확장, 또는 4분기 모두 성장하고 연 매출이 20% 이상 늘며 흑자 잉여현금이 증가한 근거가 필요합니다.</p>
      <h4>흑자 전환 관찰</h4>
      <p>최근 4분기 순손실률이 전년보다 개선되고, 분기 매출 10% 이상 성장과 영업이익률 5%p 이상 개선을 확인합니다. 영업이익률이 −10% 이상이고, 잉여현금 적자라면 적자 축소와 18개월 이상의 현금 여력을 확인합니다.</p>
      <h4>병목 수혜 단서</h4>
      <p>구매 분야의 지출 또는 매출 증가율 중앙값이 10% 이상이고 60% 이상의 기업이 늘어난 경우입니다. 해당 기업의 남은 계약 이행액이 최근 4분기 매출의 10% 이상이며 증가율 15% 이상, 같은 분기 매출 증가율보다 5%p 이상 앞서야 합니다. 영업이익률과 잉여현금도 확인합니다.</p>
      <p>지난 계약 잔액은 210일 이내이면서 최근 결산과 한 분기 안에서 대조합니다. 공급 부족과 납기, 거래처는 개별 확인이 필요합니다. 실제 수익과 흑자 전환을 보장하지 않습니다.</p>
      <div class="mk-tools"><a href="${research}" class="ui-link">검증 범위와 실전 기록 →</a>
      <a href="https://github.com/iamping/us-stock-data/blob/main/data/us_rs_list.csv" target="_blank" rel="noopener noreferrer" class="ui-link">업종 보조 자료 ↗</a></div>
      <p class="mk-caption">종가 ${iso(book.asof)} · 공시 묶음 ${iso(book.accounts)} · 자체 가정이며 배당과 세금은 제외합니다.</p>
    </div></details>`;
  }

  function create({esc,icon,saved,csvBtn}) {
    let filter=fresh(), offset=0, backTo='', route='';
    const page=16;
    function distribution(groups,book) {
      const csv=csvBtn('bs-sectors',['종가일','주력 산업','기업','동종 비교','저평가','초기 성장','흑자 전환 관찰','병목 수혜 단서','중복 제외'],
        groups.map(g=>[book.asof,g.sector,g.total,g.peer,...types.map(k=>g[k]),g.selected]),'business-sectors');
      return `<details class="bs-dist"><summary>산업별 분포</summary>
        <div class="bs-dist-body">
          <div class="mk-tools"><span data-bs-distribution></span>${csv}</div>
          <div class="bs-sector-grid"></div>
          <p>주력 사업만 집계한 전체 시장 분포입니다. 산업을 누르면 해당 산업의 기업을 볼 수 있습니다.</p>
        </div></details>`;
    }
    function line(r,c,mine) {
      const b=r.business, k=filter.lane||memberships(r)[0];
      const extra=filter.line||lineIds(r).find(id=>c[id].sector===filter.sector);
      const subtitle=c[b.id].industry;
      const text=explanation(r,k);
      if (filter.sort==='score') text[1]=num(b.score)?'정량 '+count(b.score)+'점':'점수 보류';
      if (filter.sort==='gap') text[1]=num(b.gap)?'성장 여유 '+points(b.gap):'성장 여유 미확인';
      const detail=link(r.t)+'/'+r.cik;
      const growth=r.reason==='discrepancy'?null:r.growth;
      const other=extra&&extra!==b.id?' · 관련 '+c[extra].industry:'';
      return `<a href="${detail}" class="bs-row" data-bs-company="${esc(r.t)}">
        <span class="bs-name"><span><b>${esc(r.t)}</b>${mine.has(r.t)?icon('star',14):''}
        <span>${esc(r.name.replace(/\s+\/(?:[A-Z]{2}|DEL)\/?$/,''))}</span></span><small>${esc(c[b.id].sector)} · ${esc(subtitle+other)}</small></span>
        <span class="bs-tags">${k?memberships(r).map(key=>`<span class="bs-tag bs-${key}">${lanes[key]}</span>`).join(''):
          `<span class="bs-tag">${b.stop?'보류':'관찰'}</span>`}</span>
        <span class="bs-growth"><b>${delta(growth)}</b><small>${r.family==='business'?'매출':'순이익'}</small></span>
        <span class="bs-proof">${text[0]}${text[1]?`<small>${text[1]}</small>`:''}</span>${icon('right',16)}</a>`;
    }
    function tableCsv(rows,book,c) {
      return csvBtn('bs-rows',['가격일','종목','CIK','기업','주력 산업','주력 사업','관련 사업','선정 목록','저평가 산업 내 순위','초기 성장 산업 내 순위','전환 산업 내 순위','병목 산업 내 순위','동종 표본','성장 기준','분기 전년비 %','PER','동종 PER 대비 %','저평가 판정 지표','동종 대비 배수 차이 %','동종 대비 수익률 차이 %p','연 성장 여유 %p','확인할 점','공시 접수번호'],
        rows.map(r=>{const b=r.business;
          return [book.asof,r.t,r.cik,r.name,c[b.id].sector,c[b.id].industry,(b.related||[]).map(id=>c[id].industry).join(' / '),
            label(r),...types.map(k=>ranking(r)[k]),b.n,r.family==='business'?'매출':'순이익',r.growth,b.stop?null:r.pe,b.discount,
            pick(priceLabels,b.priceMetric),b.priceMetric!=='cashYield'?b.priceGap:null,b.priceMetric==='cashYield'?b.priceGap:null,b.gap,
            explanation(r,filter.lane||memberships(r)[0]).filter(Boolean).join(' · '),r.acc];}),'business-screen');
    }
    function mount(host,book,data,requested='') {
      const m=data.marketResearch,c=book.business.catalog,summary=m.business;
      if (requested!==route) {
        filter=fresh();offset=0;backTo='';
        route=Object.hasOwn(c,requested)?requested:'';
        if (route) Object.assign(filter,{line:route,sector:c[route].sector,scope:'all'});
      }
      const codes=new Set([...saved(),...(data.watchlist?.us||[]).map(x=>x.ticker)]);
      const mine=MarketAccess.matched(book,data,codes);
      const aliases={};
      for (const g of data.sectors||[]) for (const row of g.firms||[]) if (row.t&&row.name) aliases[row.t]=row.name;
      const prepared=prepare(book,aliases),groups=coverage(prepared,c);
      const allLines=new Set(prepared.flatMap(x=>x.ids));
      const options=(values,value)=>values.map(([key,label])=>`<option value="${esc(key)}" ${key===value?'selected':''}>${esc(label)}</option>`).join('');
      const fields=[['','산업 고르게'],['growth','성장률순'],['gap','성장 여유순'],['score','정량 점수순'],['ticker','종목 코드순']];
      host.innerHTML=`<div class="mk-tools mk-back"><a class="ui-link" href="#opportunities/review">${icon('back',16)} 기업 검토</a>${switcher(true)}</div>
        <section class="od-pane mk-block bs-board">
          <div class="bs-title"><div><h2>산업별 성장주 발굴</h2>
            <p>${count(summary.sectors)}개 산업 · 주력 사업 ${count(summary.industries)}개 · ${count(m.total)}곳</p></div>
            <div class="bs-date"><span>${iso(book.asof)} 종가</span>${m.failed||m.lag?'<span class="bs-lag">갱신 대기</span>':''}</div>
          </div>
          <div class="bs-lanes" role="group" aria-label="기업 발굴 유형">${types.map(k=>`<button type="button" data-bs-lane="${k}" aria-pressed="false">
            <span>${lanes[k]}</span><b>${count(summary.counts[k])}</b></button>`).join('')}</div>
          <p data-bs-note></p>
          <div class="bs-fields">
            <label class="od-search">${icon('search',16)}<input type="search" autocomplete="off" data-bs-field="query" aria-label="기업이나 사업 검색" placeholder="종목 · 기업명 · 세부 사업"></label>
            <select aria-label="주력 또는 관련 산업" data-bs-field="sector">${options([['','모든 산업'],...groups.map(g=>[g.sector,g.sector])],filter.sector)}</select>
            <select aria-label="세부 사업" data-bs-field="line"></select>
          </div>
          <div class="bs-sub"><div class="bs-scope" role="group" aria-label="검색 범위">
             <button type="button" data-bs-scope="selected">후보</button><button type="button" data-bs-scope="all">전체</button><button type="button" data-bs-scope="saved">관심·보관</button></div>
             <label><input type="checkbox" data-bs-primary> 주력만</label>
          </div>
          ${distribution(groups,book)}
          <div data-bs-why></div>
          <div class="bs-actions"><strong data-bs-count role="status"></strong>
            <button class="ui-link" type="button" data-bs-reset>초기화</button>
            <select aria-label="기업 정렬" data-bs-field="sort">${options(fields,filter.sort)}</select>
            <span data-bs-export></span></div>
          <div data-bs-rows></div>
          <p class="mk-caption" data-bs-footer></p>
        </section>
        <div class="bs-after mk-tools"><a class="ui-link" href="${research}">사업별 검증·추적 ${icon('right',15)}</a>
          <a class="ui-link" href="${legacy}">기존 저평가·전환·연속 성장 →</a></div>${rules(m,book)}`;
      const get=s=>host.querySelector(s), region=get('[data-bs-rows]'), lineField=get('[data-bs-field="line"]');
      let chartKey,reasonKey;
      function paint() {
        const rows=select(prepared,c,filter,mine);
        if (offset>=rows.length) offset=0;
        const n=rows.length, end=Math.min(offset+page,n);
        const lane=filter.lane;
        const metric=lane||'selected';
        const lookup=[metric,filter.sector,filter.line,filter.scope==='saved',!!filter.query].join('|');
        if (reasonKey!==lookup) {
          get('[data-bs-why]').innerHTML=breakdown(prepared,c,filter,esc);
          reasonKey=lookup;
        }
        if (chartKey!==metric) {
          chartKey=metric;
          const max=Math.max(1,...groups.map(g=>g[metric]));
          get('[data-bs-distribution]').textContent=(lane?lanes[lane]:'후보 합계')+' / 산업별 전체';
          get('.bs-sector-grid').innerHTML=groups.map((g,i)=>`<button type="button" data-bs-sector="${i}">
            <span>${esc(g.sector)}</span><span class="bs-track"><i style="width:${100*g[metric]/max}%"></i></span>
            <span><b>${g[metric]}</b> / ${count(g.total)}</span></button>`).join('');
        }
        const totalName=lane?lanes[lane]:filter.scope==='all'?'전체':filter.scope==='saved'?'관심·보관':'후보';
        get('[data-bs-note]').textContent=lane?notes[lane]:'저평가 외 세 유형은 관찰 대상입니다. 중복을 빼면 '+count(summary.selected)+'곳입니다.';
        const related=filter.sector||filter.line?rows.filter(r=>filter.line?r.business.id!==filter.line:c[r.business.id].sector!==filter.sector).length:0;
        get('[data-bs-count]').innerHTML=totalName+' '+count(n)+'곳'+(related?`<small>주력 ${count(n-related)} · 관련 ${count(related)}</small>`:'');
        get('[data-bs-export]').innerHTML=n?tableCsv(rows,book,c):'';
        get('[data-bs-reset]').hidden=!(lane||filter.sector||filter.line||filter.query||filter.primary||filter.sort||filter.scope!=='selected');
        const isEmpty=filter.scope==='selected'||!!lane;
        const more=!n&&isEmpty?select(prepared,c,{...filter,lane:'',scope:'all'},mine).length:0;
        const missing=MarketAccess.missing(book,data,{...filter,mode:filter.scope,type:lane||filter.line},codes,!n,esc);
        region.innerHTML=missing+(n?`<div class="bs-row bs-head"><span>기업 · 주력 사업</span><span>유형</span><span>분기 전년비</span><span>판단 근거</span></div>
          ${rows.slice(offset,end).map(r=>line(r,c,mine)).join('')}
          ${n>page?`<div class="mk-pager"><button class="btn small" type="button" data-bs-page="-1" ${!offset?'disabled':''}>이전</button>
            <span>${count(offset+1)}–${count(end)} / ${count(n)}</span>
            <button class="btn small" type="button" data-bs-page="1" ${end>=n?'disabled':''}>다음</button></div>`:''}`:
          `<div class="mk-empty"><p>${more?'현재 기준을 통과한 기업이 없습니다.':'조건에 맞는 기업이 없습니다.'}</p>
            <button class="ui-link" type="button" data-bs-widen>${more?'보류 포함 '+count(more)+'곳 보기':'전체에서 다시 찾기'}</button></div>`);
        get('[data-bs-footer]').textContent=(!filter.sort&&!filter.sector&&!filter.query&&!filter.line?
          '한 산업에서 한 곳씩 번갈아 보여 줍니다. ':'')+'매출 또는 순이익은 전년 동기 대비입니다. 성장 여유는 3년간의 가정과 필요한 연 이익 성장률의 차이입니다.';
      }
      function sync() {
        const ids=[...allLines].filter(id=>!filter.sector||c[id].sector===filter.sector)
          .sort((a,b)=>c[a].industry.localeCompare(c[b].industry,'ko'));
        lineField.innerHTML=options([['','모든 세부 사업'],...ids.map(id=>[id,c[id].industry])],filter.line);
        host.querySelectorAll('[data-bs-field]').forEach(el=>{const v=filter[el.dataset.bsField];if(el.value!==v)el.value=v;});
        get('[data-bs-primary]').checked=filter.primary;
        for (const el of host.querySelectorAll('[data-bs-scope]')) el.setAttribute('aria-pressed',el.dataset.bsScope===filter.scope);
        for (const el of host.querySelectorAll('[data-bs-lane]')) el.setAttribute('aria-pressed',el.dataset.bsLane===filter.lane);
        paint();
      }
      host.oninput=e=>{
        if (e.target.dataset.bsField!=='query') return;
        filter.query=e.target.value;
        if (filter.query.trim() && filter.scope==='selected'&&!filter.lane) filter.scope='all';
        offset=0;
        sync();
      };
      host.onchange=e=>{
        const k=e.target.dataset.bsField;
        if (k==='query') return;
        if (e.target.hasAttribute('data-bs-primary')) filter.primary=e.target.checked;
        else if (['sort','sector','line'].includes(k)) {
          filter[k]=e.target.value;
          if (k==='sector') filter.line='';
          if (k==='line' && filter.line) filter.sector=c[filter.line].sector;
        } else return;
        offset=0;
        sync();
      };
      host.onclick=e=>{
        const a=e.target.closest('[data-bs-company]');
        if (a) {backTo=a.dataset.bsCompany;return;}
        const el=e.target.closest('button');
        if (!el) return;
        const q=el.dataset;
        if (q.bsPage) {
          offset+=Number(q.bsPage)*page;
          paint();
          region.querySelector('[data-bs-company]')?.focus({preventScroll:true});
          region.scrollIntoView({block:'start'});
          return;
        }
        if (q.bsLane) Object.assign(filter,{lane:q.bsLane===filter.lane?'':q.bsLane,scope:'selected',query:''});
        else if (q.bsScope) Object.assign(filter,{scope:q.bsScope,lane:'',query:''});
        else if (q.bsSector!==undefined) {
          filter={...fresh(),scope:filter.lane?'selected':'all',lane:filter.lane,sector:groups[Number(q.bsSector)].sector,primary:true};
          el.closest('details').open=false;
        } else if (q.bsReset!==undefined) filter=fresh();
        else if (q.bsWiden!==undefined) {
          if (select(prepared,c,{...filter,scope:'all',lane:''},mine).length) Object.assign(filter,{scope:'all',lane:''});
          else filter={...fresh(),scope:'all'};
        } else return;
        offset=0;
        sync();
        if (q.bsSector!==undefined || q.bsReset!==undefined || q.bsWiden!==undefined)
          get(q.bsSector!==undefined?'[data-bs-field=sector]':'input[type=search]').focus({preventScroll:true});
      };
      sync();
      if (MarketScreen.valid(backTo)) {
        const a=get('[data-bs-company="'+backTo+'"]');
        if (a) {a.focus({preventScroll:true});a.scrollIntoView({block:'nearest'});}
        backTo='';
      }
    }
    return {mount,back:()=>route?base+'/line/'+route:base};
  }
  return {valid,legacy,research,lanes,names,notes,types,hurdles,sourceLabel,demandLabel,priceLabels,priceProof,memberships,label,
    prepare,select,fresh,coverage,exclusions,create,switcher};
})();
if (typeof module!=='undefined') module.exports=BusinessScreen;
