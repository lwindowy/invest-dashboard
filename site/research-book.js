'use strict';
const ResearchBook = (() => {
  const numeric=Number.isFinite;
  // Questions specific to the product economics, not assertions about a company.
  const industries=[
    [/^283/, '의약품·바이오','제품별 처방량·실제 판매단가·보험 보장 범위를 매출과 대조하세요.',
      '인허가, 임상 일정, 위탁 생산 수율 중 어느 제약이 공급을 막는지 봅니다.',
      '특허 만료일과 대체 치료제의 효능·부작용·가격을 비교하세요. 일시 기술료를 뺀 매출도 확인하세요.'],
    [/^3572/,'저장장치','출하 용량과 용량당 가격을 나눠 가격 상승만으로 커진 이익을 가려냅니다.',
      '라인 전환·수율·증설 시간과 완제품 재고의 변화를 대조하세요.',
      '대체 저장 매체의 총소유비용과 고객 인증 기간을 비교하고, 가격이 정상화될 때 현금이 남는지 확인하세요.'],
    [/^(3674|3559|382[359])/,'반도체·정밀 장비','고객의 설비투자와 주문, 출하, 검수 사이의 시차를 확인하세요.',
      '파운드리·패키징 공급 능력과 부품 납기를 대조하세요. 공급 확대 뒤의 가격도 봅니다.',
      '고객의 복수 공급처 채택, 자체 설계, 공정 전환 때 재인증 기간을 비교하세요.'],
    [/^(737[012349]|3577)/,'소프트웨어·네트워크','순매출 유지율, 신규 계약과 갱신, 남은 계약의 매출 전환을 구분하세요.',
      '구축 인력과 인프라 비용 중 고객 증가의 병목이 무엇인지 봅니다.',
      '기존 서비스에 기능이 묶일 때도 재계약하는지, 데이터 이전과 재학습에 드는 비용이 얼마나 큰지 확인하세요.'],
    [/^807/,'검사 서비스','검사 건수와 보험에서 인정하는 건당 단가를 나눠 보세요.',
      '인증 설비와 검사 인력의 처리량, 실제 대금 회수 기간을 확인하세요.',
      '대체 검사법의 정확도와 비용, 보험 기준 변경과 재검사율을 대조하세요.'],
    [/^80/,'의료 서비스','환자 수와 건당 단가, 보험 구성 변화가 매출에 미친 영향을 분리하세요.',
      '전문 인력·허가·가동률·보험 청구 중 무엇이 성장을 제한하는지 봅니다.',
      '보험사가 대체 공급처를 선택할 때도 유지되는 계약과 지역별 접근성을 확인하세요.'],
    [/^(13|29)/,'에너지','생산량과 원자재 가격, 헤지 효과를 나눠 봅니다.',
      '채굴 비용과 운송·저장 여력, 유지 투자비를 확인하세요.',
      '저가 생산자나 대체 에너지원이 늘어도 자본 비용을 넘는 현금이 남는지 보세요.'],
    [/^49/,'전력·공공 서비스','사용량과 요금 인상, 계약한 수요와 실제 연결량을 나눠 봅니다.',
      '전력망 연결·인허가·장비 조달 중 어느 일정이 매출을 제한하는지 확인하세요.',
      '고객의 자체 발전과 지역 간 이전, 투자비의 요금 전가 여부를 대조하세요.'],
    [/^5[2-9]/,'소매·외식','기존점 매출과 신규점 효과를 나누고 방문객과 객단가 변화를 봅니다.',
      '인건비·재고 회전·신규점 투자 회수 기간을 대조하세요.',
      '가격을 올렸을 때 이탈하는 고객과 대체 브랜드의 판촉비를 확인하세요.'],
    [/^3[0-9]/,'제조','수주가 출하로 전환되는 속도와 물량·가격 효과를 구분하세요.',
      '가동률과 납기, 핵심 공급처 수와 신규 설비가 양산되기까지 걸리는 시간을 봅니다.',
      '고객의 복수 공급처 인증과 대체재 가격을 비교해 높은 이익률이 지속될 수 있는지 확인하세요.'],
    [/^73/,'기업 서비스','고객 수, 계약 단가, 갱신율 중 성장의 원천을 나눠 봅니다.',
      '데이터 수집·인력·영업비용이 매출과 함께 증가하는지 확인하세요.',
      '직접 구축 비용과 경쟁 서비스의 데이터 범위·계약 해지율을 비교하세요.']
  ];
  const prompts=r=>industries.find(([re])=>re.test(r.sic||''));
  // A live item may supersede only one code of a multi-item archived filing.
  function afterQuarter(r) {
    const byReceipt=new Map();
    for (const event of [...(r.management?.events||[]),...(r.book?.events||[])]) {
      if (!event.acc || !event.form || !(event.date>r.end) ||
          !event.codes?.some(k=>['2.03','3.02','4.01','4.02','1.03','3.01'].includes(k))) continue;
      const old=byReceipt.get(event.acc);
      byReceipt.set(event.acc,{...event,codes:[...new Set([...(old?.codes||[]),...event.codes])],
        names:[...new Set([...(old?.names||[]),...(event.names||event.items)])]});
    }
    return [...byReceipt.values()].sort((a,b)=>b.date.localeCompare(a.date));
  }
  function assessment(r) {
    const b=r.book||{}, c=b.current||{}, f=r.financial||{}, x=b.ttm||{}, a=b.relative||{}, v=r.value||{};
    const one=n=>Number(n.toFixed(1)).toLocaleString('ko-KR');
    const pct=n=>one(n)+'%';
    const count=r.book?.checks?.clear?.length;
    const cash=x.fcf, perShare=f.perShare??c.perShare;
    const sector=prompts(r);
    let why='', concern='', next='';
    if (b.clue) {
      why=`매출 배수는 비교 중앙값보다 ${pct(a.ps.gap)} 낮고, FCF 수익률은 ${one(a.cashYield.gap)}%p 높습니다. `+
        (b.clue==='stable'?'비교사를 하나씩 빼도 두 조건이 유지됩니다.':b.clue==='small'?'비교사가 적어 제외 검증은 보류했습니다.':'비교사를 한 곳만 빼도 판정이 달라집니다.');
    } else if (numeric(a.ps?.gap)) {
      why=`매출 배수는 비교 중앙값보다 ${pct(Math.abs(a.ps.gap))} ${a.ps.gap>=0?'낮':'높'}습니다. `+
        (numeric(x.cashYield)?`최근 4분기 잉여현금흐름 수익률은 ${pct(x.cashYield)}입니다.`:'잉여현금흐름을 같은 기준으로 더 확인해야 합니다.');
    } else if (numeric(x.ps)) {
      why=`최근 4분기 매출의 ${one(x.ps)}배입니다. 같은 기간과 가격으로 비교할 기업이 3곳 미만입니다.`;
    } else if (count===8 && !numeric(v.gap)) {
      why='재무 조건을 충족했지만 같은 시점의 주가와 비교 기업 자료가 부족합니다. 저평가 여부는 보류합니다.';
    }
    if (numeric(perShare) && r.growth>0 && perShare<=0) {
      concern=`매출은 늘었지만 주당 매출은 ${pct(perShare)} 변했습니다. 증자·전환과 인수에 따른 주식 수 변화를 확인하세요.`;
    } else if (numeric(cash) && cash<=0) {
      concern=`최근 4분기는 투자비를 뺀 뒤 현금이 남지 않습니다. ${b.ytd?.fcf>0?'올해 누적 흑자만으로 안정성을 판단하기 이릅니다.':'증설이 늦어지면 외부 조달 부담이 커질 수 있습니다.'}`;
    } else if (cash>0 && numeric(x.afterSbc) && x.afterSbc<=0) {
      concern='최근 4분기 FCF는 흑자지만 주식보상 비용을 차감하면 남지 않습니다. 주주가 부담하는 희석을 따로 확인하세요.';
    } else if (numeric(c.receivablesGrowth) && c.receivablesGrowth-r.growth>=10) {
      concern=`매출채권이 ${pct(c.receivablesGrowth)} 늘어 매출보다 ${one(c.receivablesGrowth-r.growth)}%p 빨리 증가했습니다. 대금 회수와 고객 집중도를 살펴보세요.`;
    } else if (numeric(c.inventoryGrowth) && c.inventoryGrowth-r.growth>=10) {
      concern=`재고가 ${pct(c.inventoryGrowth)} 늘어 매출보다 ${one(c.inventoryGrowth-r.growth)}%p 더 빠르게 증가했습니다. 선제적 비축인지 수요 둔화인지 확인하세요.`;
    } else if (a.ps?.gap>=20 && a.pe?.gap<0) {
      concern=`매출 기준으로는 싸지만 후행 PER은 비교 중앙값보다 ${pct(-a.pe.gap)} 높습니다. 낮은 이익률이나 일회성 비용이 차이를 설명하는지 확인하세요.`;
    } else if (sector && b.trigger) {
      concern=sector[4];
    }
    if (sector) next=sector[2];
    const material=afterQuarter(r);
    if (material.length) {
      const first=material[0];
      next=`결산 뒤 ${material.length}건의 공시가 있습니다. ${first.date} 제출한 ${first.form}의 ${first.names.join('·')} 내용을 확인하세요. `+
        (first.codes.includes('2.03')?'차입 규모와 만기, 금리, 담보를 분기 말 부채와 대조하세요.':'이미 계산된 비율이 달라지는지 재검토하세요.');
    }
    return {why,concern,next};
  }

  function create(tools) {
    const {esc,fmt,pct,mult,usd,li,external}=tools;
    const models=ResearchScenarios.create(tools);
    const sectors=SectorDemand.create(tools);
    const dollars=x=>!numeric(x)?'미확인':Math.abs(x)>=1e8?fmt(x/1e8,2)+'억 달러':
      Math.abs(x)>=1e6?fmt(x/1e6,2)+'백만 달러':usd(x);
    const short=x=>numeric(x)?fmt(x/1e6,1):'—';
    const ratio=(n,d)=>numeric(n) && d>0 && numeric(d)?100*n/d:null;
    const per=x=>numeric(x) && x>0?mult(x):'—';
    const doc=(cik,acc,title)=>external('https://www.sec.gov/Archives/edgar/data/'+cik+'/'+String(acc).replace(/-/g,'')+'/'+acc+'-index.html',title);
    const columns=(caption,heads,rows,cls='')=>`<table class="rb-data ${cls}"><caption>${esc(caption)}</caption>
        <thead><tr>${heads.map(k=>`<th scope="col">${esc(k)}</th>`).join('')}</tr></thead>
        <tbody>${rows.map(([first,...rest])=>`<tr><th scope="row">${first}</th>${rest.map(x=>`<td>${x}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
    const step=(n,title,hint,body)=>`<details class="rb-step" data-lens="${n}"><summary>${n}　${esc(title)} <span>${esc(hint)}</span></summary>${body}</details>`;
    const stamp=b=>b.archive?`공시 보관 자료 · ${esc(b.archive.filed)} 제출 · 원문 재확인 전`:
      b.snapshot?`${esc(b.snapshot)} ${b.retained?'장기 재무 보관 자료 · 새 판정에서 제외':'재무 자료'}`:
      b.checked?`${esc(b.checked)} 확인한 분기 자료`:'일부 추가 항목 미확인';
    const companyLink=(r,form,label)=>external('https://www.sec.gov/edgar/browse/?CIK='+r.cik+'&owner=include&action=getcompany&type='+encodeURIComponent(form),label);
    function summary(r,hasStudy) {
      const b=r.book||{},e=b.evidence,f=r.financial,w=b.current||{},m=b.mix;
      let text='', tag='';
      if (m) {
        text=`${m.archived?'공시 보관 자료 · ':''}${esc(m.name)} 비중 ${pct(m.start)} → ${pct(m.end)}. ${numeric(w.perShare)?'같은 기간 주당 매출 변화는 '+pct(w.perShare)+'입니다.':'주당 성장 확인이 필요합니다.'}`;
      } else if (b.trigger) {
        text=`전년 동기 대비 영업이익률 ${pct(f.improvement,'%p')} 변화${numeric(w.perShare??f.perShare)?', 주당 매출 '+pct(w.perShare??f.perShare):''}.`;
      }
      if (b.checks) tag=`<span class="rb-state">보조 재무 검사　충족 ${b.checks.clear.length} · 미달 ${b.checks.fail.length} · 미확인 ${b.checks.missing.length}${b.archive||b.retained?'　보관 자료 포함':''}</span>`;
      const actions=`<div class="rb-jump"><button type="button" data-rb-open="4">사업 근거</button><button type="button" data-rb-open="7">3년 계산</button>${hasStudy?'<button type="button" data-rb-open="past">과거 검증</button>':''}<button type="button" data-rb-report title="현재 시나리오가 담긴 HTML 보고서">보고서 저장</button></div><small role="status" data-report-state></small>`;
      return `${text?`<div class="rb-thesis"><b>${esc(b.trigger)}</b>　${text}${tag}</div>`:''}
        ${e?.previous?'<p class="ig-warning">이전 발표를 보존한 기록입니다. 최근 결산과 발표 시점이 다릅니다.</p>':''}
        ${actions}`;
    }
    function growth(r) {
      const b=r.book||{},f=r.financial,cur=b.current||{},checks=b.checks,trend=b.trend||[],m=b.mix;
      const history=trend.length?`<h4>분기별 실적</h4><small>${stamp(b)}. 연속 확인 가능한 ${fmt(b.known,0)}개 분기 중 최근 ${fmt(b.streak,0)}개 분기가 전년 대비 10% 이상 성장했습니다.</small>
        ${columns('매출은 백만 달러 · 증감률은 전년 동기 대비',['분기 말','매출','증가율','영업률','주당 매출 증감'],
          trend.slice().reverse().map(t=>[t.acc?doc(r.cik,t.acc,t.end.slice(2,7)):esc(t.end.slice(2,7)),short(t.revenue),
            numeric(t.yoy)?pct(t.yoy):'—',numeric(t.margin)?pct(t.margin):'—',numeric(t.perShare)?pct(t.perShare):'—']))}
        <small>분기별 금액은 반올림했습니다. 중간 분기가 빠지면 연속 기간을 처음부터 셉니다.</small>
        ${trend.some(x=>x.nineMonths)?`<p>4분기는 연간 실적에서 9개월 누계를 뺐습니다. 평균 주식 수는 차감할 수 없어 이 분기 주당 증가율을 비워 두었습니다. ${trend.filter(x=>x.nineMonths).map(x=>doc(r.cik,x.nineMonths,x.end.slice(0,4)+'년 9개월 공시')).join(' · ')}</p>`:''}`:'';
      const mix=m?`<div class="rb-box"><b>${esc(m.name)} 비중 변화</b><p>${dollars(m.before)} → ${dollars(m.after)}. 두 기간의 부문 합계가 전체 매출과 1% 이내로 일치합니다.</p>
        ${[m.start,m.end].map((n,i)=>`<div class="rb-bar"><span>${i?'최근':'전년'}</span><div><i style="width:${Math.min(100,n)}%"></i></div><b>${pct(n)}</b></div>`).join('')}
        ${m.archived?doc(r.cik,r.acc,m.filed+' 공시 비교표')+'<p>인수·분리나 매출 분류 변경의 영향일 수 있습니다. 다음 공시에서 기존 사업 기준의 매출과 마진을 대조하세요.</p>':external(m.oldUrl,'전년 자료')+'　'+external(m.url,'최근 자료')}</div>`:'';
      const verification=checks?`<h4>초기 관찰 조건</h4><p>${stamp(b)}. 계산 가능한 조건만 대조합니다. 매출과 수익성의 변화가 관찰 대상에 들어온 이유입니다.</p>
        ${[['fail','미달'],['missing','미확인'],['clear','충족']].map(([k,name])=>checks[k].length?`<p><b>${name}</b>　${esc(checks[k].join(' · '))}</p>`:'').join('')}
        <small>분기 공시의 현금·주식보상은 회계연도 누계가 우선입니다. 해당 값이 없으면 같은 결산일의 보관 분기 실적을 참고합니다. 각 조건은 서로 상쇄되지 않습니다.</small>`:'';
      const body=`<dl class="ig-dl">${li('분기 매출',dollars(r.sales))}${li('전년 동기 매출',dollars(r.base))}
        ${li(numeric(b.referencePrior)?'직전 성장률 · 참고':'직전 분기 증가율',pct(r.prior??b.referencePrior))}${li('주당 매출 증가율',pct(f.perShare??cur.perShare))}
        ${li('영업이익률 변화',pct(f.improvement,'%p'))}${li('총이익률 변화',pct(f.margin??cur.grossChange,'%p'))}</dl>
        <small>주당 매출은 기본 가중평균 주식 수로 추산합니다. 분할·전환·자본 구조 변경은 주석도 확인하세요.</small>
        ${numeric(b.referencePrior)?'<p>직전 성장률은 보관한 두 해의 분기 실적으로 계산했습니다. 기존 성장 판정에는 넣지 않았습니다.</p>':''}
        ${b.reconciliation?.segment?`<p>공시 매출 중 ${dollars(b.reconciliation.segment)}는 AI 부문입니다. 전사 성장률은 채굴 등 다른 부문을 합친 ${dollars(b.reconciliation.total)}로 계산합니다. ${doc(r.cik,r.acc,'손익계산서')}</p>`:''}
        ${mix}${history}${verification}`;
      return step(1,'성장 지속성과 수익성',b.trigger||'분기 매출 '+pct(r.growth),body);
    }

    function market(r,q,g) {
      const v=r.value,b=r.book||{},peers=v.dated||[],x=b.ttm||{};
      let body=`<p>${esc(v.group||'비교군 미확인')} · ${esc(v.basis||'분류 대기')}. ${q.asof?esc(q.asof)+' 종가 '+usd(q.price)+' · '+esc(q.source):'최근 7일 안의 시세 미확인'}</p>`;
      const tests=b.priceChecks;
      if (tests) body+=`<div class="rb-box"><b>재무 8개 충족 후 가격 조건</b>　${tests.missing.length?'비교 대기':tests.fail.length?'조건 미달':'5개 모두 충족'}
        ${[['missing','미확인'],['fail','미달'],['clear','충족']].map(([k,label])=>tests[k].length?`<p><b>${label}</b>　${esc(tests[k].join(' · '))}</p>`:'').join('')}
        </div>`;
      if (q.reference) body+=`<p>보관 시가총액 · ${external('https://github.com/iamping/us-stock-data/tree/412da9d30dbbff3f9f53e08dba77ea16f4f7fe8e/data','종가와 시가총액')} 및 ${external('https://github.com/thecaliskan/stock-data/blob/3488ce2b766ec9611cf9e0b9273ac7f9cd56c131/stock/2026-12-18.json','일별 종가')}를 대조했습니다. 신규 판정에서 제외합니다.</p>`;
      if (q.asof && [q.fpe,q.ps,q.fcf_yield].some(numeric)) {
        body+=columns('동일한 날짜의 시세 제공처 자료',['기업','선행 PER','매출 배수','FCF 수익률'],
          [r.t,...peers].map(t=>[esc(t),per(g.quotes[t]?.fpe),per(g.quotes[t]?.ps),numeric(g.quotes[t]?.fcf_yield)?pct(g.quotes[t].fcf_yield):'—'])
          .concat([['중앙값',per(v.median),per(v.salesBasis?.median),v.cashBasis?pct(v.cashBasis.median):'—']]),'rb-market');
        body+=`<small>각 열은 본인을 제외하고 유효한 비교사 3곳 이상이 필요합니다. PER·매출 배수는 양수, FCF 수익률은 음수도 포함합니다. 매출 배수는 최근 12개월 기준입니다.</small>`;
        if (v.salesBasis || v.cashBasis) body+=`<dl class="ig-dl">${li('매출 배수 할인 · '+(v.salesBasis?.count??0)+'곳',pct(v.salesBasis?.gap))}${li('FCF 수익률 차이 · '+(v.cashBasis?.count??0)+'곳',pct(v.cashBasis?.gap,'%p'))}</dl>`;
        if (numeric(v.medianYield)) body+=`<p>양수 선행 PER 비교사만 남기면 FCF 수익률 중앙값은 ${pct(v.medianYield)}입니다. 기존 성장·할인 검사는 이 집단을 씁니다.</p>`;
      }
      if (numeric(x.ps)) body+=`<h4>공시 숫자로 다시 계산</h4><small>${b.ttmChecked?esc(b.ttmChecked)+' SEC 연차·분기 대조':stamp(b)} · 시가총액 ${dollars(q.market_cap)}</small>
        <dl class="ig-dl">${li('최근 4분기 매출 배수',mult(x.ps))}${li('순차입금 반영 매출 배수',mult(b.evSales))}
        ${li('최근 4분기 FCF 수익률',pct(x.cashYield))}${li('주식 보상 차감 시',pct(x.ownerYield))}
        ${li('후행 이익 배수',numeric(x.pe)?mult(x.pe):'양수 이익 미확인')}${li('매출 대비 순이익',pct(x.netMargin))}</dl>
        <p>${numeric(b.evSales)?'시가총액에 순차입금을 더한 값은 기업가치의 근사치입니다. ':''}${b.evidence?.bridge?'금융리스는 포함하고 제한 현금은 차감하지 않았습니다. ':''}현금흐름은 영업현금에서 설비투자를 뺐습니다. 시세 제공처와 기간·비용 범위가 다를 수 있습니다.</p>
        <small>보상 차감은 비현금 비용의 경제적 부담을 가정한 감도 분석입니다. 희석을 반영한 주당 가치에서 같은 비용을 다시 빼지 않습니다.</small>`;
      const norm=b.margins;
      if (norm) {
        body+=`<div class="rb-box"><b>최근 매출에 3개년 이익률을 적용하면</b>
          ${columns('매출과 시가총액은 그대로 두고 이익과 현금 창출력이 바뀌는 경우',
            ['구분','순이익률','이익 배수','FCF 마진','FCF 수익률'],[
              ['최근 4분기',pct(x.netMargin),per(x.pe),pct(ratio(x.fcf,x.revenue)),pct(x.cashYield)],
              ['3개년 적용',pct(norm.netMargin),per(norm.pe),pct(norm.fcfMargin),pct(norm.cashYield)]])}
          <small>FCF 마진은 매출 대비 잉여현금입니다. ${esc(b.years[0].end.slice(0,4))}~${esc(b.years[2].end.slice(0,4))} 회계연도 합계로 비율을 구해 적용했습니다. 순이익이 양수가 아니면 배수를 비웁니다. 사업 구성 변화에 따라 과거 이익률과 달라질 수 있습니다.</small></div>`;
      } else if (b.clue) {
        body+='<p>3개 연속 회계연도의 매출·순이익·FCF를 모두 대조할 수 없어 과거 이익률을 적용한 계산은 보류합니다.</p>';
      }
      const ref=b.relative;
      if (ref) {
        const find=t=>g.rows.find(item=>item.t===t)?.book?.ttm||{};
        const num=n=>numeric(n)?pct(n):'—';
        const cols=v=>[per(v.ps),per(v.pe),num(v.cashYield),num(v.ownerYield)];
        body+=`<h4>같은 기간의 공시로 대조</h4>
          ${columns('종가 '+x.asof+' · 결산일 차이 31일 이내',['기업','매출 배수','후행 PER','FCF 수익률','보상 차감 시'],
            [[esc(r.t),...cols(x)],...ref.peers.map(t=>[esc(t),...cols(find(t))]),
              ['중앙값',...cols(Object.fromEntries(Object.entries(ref).map(([k,o])=>[k,o.median]))) ]],'rb-market')}
          <dl class="ig-dl">${li('매출 배수 할인',pct(ref.ps?.gap))}${li('FCF 수익률 차이',pct(ref.cashYield?.gap,'%p'))}
            ${li('후행 PER 할인',pct(ref.pe?.gap))}${li('보상 차감 후 수익률 차이',pct(ref.ownerYield?.gap,'%p'))}</dl>
          ${numeric(ref.ps?.low)?`<p>한 곳씩 제외하면 매출 배수 할인은 ${pct(ref.ps.low)}~${pct(ref.ps.high)}입니다. ${numeric(ref.cashYield?.low)?`FCF 수익률 차이는 ${pct(ref.cashYield.low,'%p')}~${pct(ref.cashYield.high,'%p')}입니다.`:'같은 방식으로 FCF를 비교할 곳은 부족합니다.'}</p>`:''}
          <small>자기 자신을 제외한 유효한 기업이 지표별 3곳 이상일 때 중앙값을 냅니다. 주가 제공처의 선행 PER과 별개로 공시한 12개월 실적을 씁니다. 할인 폭이 음수이면 비교사보다 비쌉니다.</small>
          ${v.basis?.startsWith('SEC')?'<p>매출 규모가 비슷한 같은 SEC 업종의 비교입니다. 제품 구성과 성장 단계가 달라 할인 폭이 커 보일 수 있습니다.</p>':''}`;
        const profit=ref.profitable;
        if (profit) {
          const names=profit.peers.map(esc);
          const usable=profit.ps && profit.cashYield;
          body+=`<div class="rb-box"><b>영업이익과 FCF가 모두 양수인 비교사만 남기면</b>
            <p>${names.length?names.join(' · ')+' ('+names.length+'곳)':'해당 비교사 없음'}</p>
            ${usable?`<dl class="ig-dl">${li('매출 배수 중앙값',mult(profit.ps.median))}${li('대비 할인 폭',pct(profit.ps.gap))}
            ${li('FCF 수익률 중앙값',pct(profit.cashYield.median))}${li('수익률 차이',pct(profit.cashYield.gap,'%p'))}</dl>
            <p>매출 배수 20% 할인과 FCF 수익률 중앙값 이상을 ${profit.ps.gap>=20 && profit.cashYield.gap>=0?'모두 충족합니다.':'함께 충족하지 못합니다.'}</p>`:
              '<p>같은 기준의 비교사 3곳과 대상 기업 수치를 모두 확보할 때까지 추가 비교를 보류합니다.</p>'}
            ${usable?`<p>${numeric(profit.cashYield.low)?`이 중 한 곳씩 제외할 때 할인 폭은 최소 ${pct(profit.ps.low)}, FCF 수익률 차이는 최소 ${pct(profit.cashYield.low,'%p')}입니다.`:'3곳만 남아 한 곳씩 제외하는 검사는 보류합니다.'}</p>`:''}
            <small>같은 업종에 적자 기업이 섞여 할인 폭이 커 보이는지 확인합니다. 이 추가 비교는 선별 조건에 넣지 않습니다.</small></div>`;
        }
      }
      const history=(g.replay?.rolling?.rows||[]).filter(item=>item.cik===r.cik && item.t===r.t && item.quote<=g.day);
      if (history.length) {
        const followed=history.filter(v=>v.market?.end<=g.day && numeric(v.market.gain));
        body+=`<h4>과거 같은 기업을 다시 대조</h4>
          ${columns('발표 당시 자료를 이용한 사후 재현',['당시 종가일','할인 폭','가격 조건','1년 뒤 매출','성장·흑자'],
            history.map(v=>{
              const later=v.after && v.after.filed<=g.day?v.after:null;
              return [doc(v.cik,v.acc,v.quote),pct(v.gap),v.clue?'충족':'미달',later?doc(v.cik,later.acc,pct(later.rate)):'—',
                later?(later.success?'충족':'미달'):'미확인'];
            }))}
          ${followed.length?columns('같은 기간의 종가 등락 · 배당·비용·환율 제외',['시작일','52주 뒤','기업','SPY','SPY 대비'],
            followed.map(({quote, market:v})=>[esc(quote),esc(v.end),pct(v.gain),pct(v.spy),pct(v.excess,'%p')]))+
            '<small>양쪽 종가와 후속 공시의 기업·코드·주식 수 기준이 일치한 '+followed.length+'건입니다. 전체 표본과 누락 사유는 과거 검증에서 확인하세요.</small>':''}
          <small>재무 8개를 충족하고 과거 가격까지 비교할 수 있던 분기만 표시합니다. 같은 SEC 업종과 당시 주식 수로 추산해 지금의 비교군·시가총액과 다를 수 있습니다. 1년 뒤 매출이 20% 이상 늘고 영업흑자였는지 대조했습니다.</small>`;
      }
      return body;
    }

    function finance(r,q,filing) {
      const b=r.book||{},c=b.current||{},bal=b.balance||{},f=r.financial,e=b.evidence?.bridge, x=b.ttm||{};
      const current=f.liquidity??c.liquidity;
      const debt=bal.debt??c.debt, cash=f.cashBalance??c.cash;
      const rows=`<dl class="ig-dl">${li('유동비율',mult(current))}${li('부채총계 / 자산',pct(f.liabilitiesPct??c.liabilitiesPct))}
        ${li('현금 및 현금성 자산',dollars(cash))}${li('현금 / 유동부채',mult(c.cashCover))}
        ${li('차입금',dollars(debt))}${li('자본총계',dollars(f.equity??c.equity))}
        ${li('누적 영업현금흐름',dollars(f.cash??b.ytd?.ocf))}${li('누적 잉여현금흐름',dollars(f.fcf??b.ytd?.fcf))}
        ${li('영업현금 / 순이익',pct(f.conversion??b.ytd?.conversion))}${li('제공처 FCF 수익률',pct(q.fcf_yield))}</dl>`;
      const bridge=e?`<h4>손익과 현금이 갈리는 이유</h4>
       ${columns('분기 현금 유입과 지출 · 백만 달러',['현금 항목','금액'],[
         ['영업현금흐름',short(c.ocf)],['그중 이연매출 증가',short(e.deferral)],
         ['이연매출 변동 제외¹',numeric(c.ocf)?short(c.ocf-e.deferral):'—'],
         ['설비 지출',short(c.capex)],['그중 장비 지출',short(b.reconciliation?.hardware)],['잉여현금흐름',short(c.fcf)]])}
       <small>¹ 고객 선급금 등 이연매출 증가 효과를 제거한 단순 민감도입니다. 회계상 조정 지표나 정상 현금 창출력 추정치는 아닙니다.</small>
       <h4>실제로 쓸 수 있는 현금</h4>
       <p>금융리스 ${dollars(e.financeLease)}를 더한 차입금은 ${dollars(e.debtExLease+e.financeLease)}입니다. 일반 현금 ${dollars(e.cash)}만 빼면 순차입금 ${dollars(e.debtExLease+e.financeLease-e.cash)}입니다.</p>
       <p>제한 현금 ${dollars(e.restricted)}까지 차감하면 회사의 순부채 계산인 ${dollars(e.debtExLease+e.financeLease-e.cash-e.restricted)}가 됩니다. 인출 제약이 있는 금액을 일반 운영비로 쓰는 가정은 하지 않습니다.</p>
       <p>분기 감가상각비 ${dollars(e.depreciation)}, 금융비용 ${dollars(e.financeCost)}입니다. 영업손실 상태에서는 이자보상 여력을 따로 확인해야 합니다.</p>`:'';
      const w=b.archive?`<h4>대조한 현금흐름</h4><small>${stamp(b)} · ${esc(b.archive.span)}까지 누적</small><dl class="ig-dl">${li("4분기 합산 영업현금",dollars(x.ocf))}${li("4분기 합산 FCF",dollars(x.fcf))}
        ${li('재고 전년 대비',pct(c.inventoryGrowth))}${li('매출채권 전년 대비',pct(c.receivablesGrowth))}</dl>
        ${c.priorBalAcc?doc(r.cik,c.priorBalAcc,'전년 재무상태표')+'　':''}${x.acc?doc(r.cik,x.acc,"합산에 쓴 연차보고서"):""}`:Object.keys(c).length?`<h4>분기 및 최근 4분기</h4><small>${stamp(b)}</small>
        <dl class="ig-dl">${li('분기 영업현금',dollars(c.ocf))}${li('분기 FCF',dollars(c.fcf))}
        ${li('재고 전년 대비',pct(c.inventoryGrowth))}${li('매출채권 전년 대비',pct(c.receivablesGrowth))}
        ${li('4분기 합산 영업현금',dollars(x.ocf))}${li('4분기 합산 FCF',dollars(x.fcf))}</dl>${x.acc?doc(r.cik,x.acc,'합산에 쓴 연차보고서'):''}`:'';
      const changes=afterQuarter(r);
      const updates=changes.length?`<div class="rb-box"><b>결산일 이후 공시</b><p>분기 재무표를 읽을 때 아래 사건도 함께 확인하세요. 공시 제목만으로 부채나 주식 수를 바꾸지 않았습니다.</p>
        ${changes.map(e=>`<p>${doc(r.cik,e.acc,e.date+' '+e.form)}　${esc(e.names.join(' · '))}</p>`).join('')}</div>`:'';
      return step(3,'재무 건전성과 현금',changes.length?'결산 뒤 공시 '+changes.length+'건':numeric(current)?'유동비율 '+mult(current):'공시 확인',updates+rows+
        `<small>누적은 회계연도 시작일부터 분기 말까지입니다. ${esc(bal.debtBasis||(e?'차입금은 아래 금융리스를 별도로 더하기 전입니다.':c.leaseDue!=null && c.leaseLong!=null?'차입금은 유동·비유동 장기 금융부채와 금융리스를 포함합니다.':'차입금과 부채총계의 범위가 다릅니다.'))} 자료가 없는 값은 0으로 보지 않습니다.</small>${w}${bridge}
        <p>${external(filing(r),'SEC 분기 근거')} · CIK ${esc(r.cik)}</p>`);
    }

    function drivers(r) {
      const d=r.book?.drivers;
      if (!d?.lines?.length) return '';
      const label=x=>esc(x.replace(/ net product sales$/i,'').replace(/^Other revenues$/,'기타 매출'));
      const largest=d.lines[0];
      const stress=d.leading?`<p>가장 많이 늘어난 <b>${label(d.leading)}</b>의 성장 기여도는 ${pct(d.lift,'%p')}입니다. 이 항목만 전년 수준이었다면 전체 매출 증감률은 ${pct(r.growth)}에서 <b>${pct(d.flat)}</b>로 바뀝니다.</p>`:'';
      return `<h4>무엇이 매출을 움직였나</h4>
        <p>${label(largest.name)} 비중이 전년 동기 ${pct(largest.before)}에서 ${pct(largest.weight)}로 바뀌었습니다.</p>
        ${columns(d.axis+' · 분기 매출은 백만 달러', ['매출 구분','전년','최근','비중','기여도'],
          d.lines.map(x=>[label(x.name),short(x.prior),short(x.now),pct(x.weight),pct(x.points,'%p')]),'rb-products')}
        <div class="rb-box">${stress}<p>전체 매출의 전년 대비 증가율을 항목별로 나눴습니다. 가격·판매량·인수 효과는 분리되지 않습니다.</p></div>
        <small>${doc(r.cik,r.acc,d.filed+' 분기보고서')} · ${d.residual?'그 외 매출은 연결 매출에서 표의 두 공시 항목을 뺀 잔액입니다. 개별 제품의 공시 매출로 볼 수 없습니다.':'보관 수치로 두 분기의 합계를 대조했습니다.'} ${r.book?.mix?'이 표는 최근 공시에 다시 적힌 비교 금액을 써서 당시 실적 발표와 반올림 차이가 있습니다.':''}</small>`;
    }

    function demand(r,market,study) {
      const x=r.demand, group=market?.groups?.[r.industry];
      const cloud=r.value?.group==='AI 클라우드 인프라'||['3674','3571','3577'].includes(r.sic);
      const buyers=cloud?market?.buyers?.filter(v=>v.cik!==r.cik):null;
      if (!x&&!group&&!buyers?.length) return '';
      return `<div class="rb-box rb-demand"><h4>매출보다 먼저 확인할 수요</h4>
      ${x?`<p><b>${x.tag==='DeferredRevenueCurrent'?'유동이연매출':'유동계약부채'} 증가율 ${pct(x.rate)}</b> · 매출 증가율 ${pct(r.growth)}와의 차이는 ${pct(x.gap,'%p')}입니다.</p>
      <dl class="ig-dl">${li(doc(r.cik,x.previousAcc,x.previous),dollars(x.old))}${li(doc(r.cik,r.acc,r.end),dollars(x.amount))}</dl>
      <small>${x.live?'SEC 수집':'공시 보관본'} · ${esc(x.filed)} 제출. 선결제 조건이 바뀌거나 납품이 늦어져도 잔액이 커집니다. 다음 분기 매출과 영업현금흐름으로 확인하세요.</small>`:
      '<p>같은 항목으로 비교할 수 있는 전년 동기 선수 대금이 없습니다.</p>'}
      ${group?`<p>${esc(r.industry)} ${group.total}곳 중 ${group.n}곳 대조 · 선수 대금 증가율 중앙값 ${pct(group.rate)}, 매출 증가율 중앙값 ${pct(group.sales)}입니다. ${group.positive}곳에서 선수 대금이 늘었고, ${group.ahead}곳은 매출 증가율보다 높았습니다.</p>
      <small>${esc(group.start)} ~ ${esc(group.end)} 결산 · SEC 업종 분류로 묶은 참고 자료입니다.</small>`:''}
      ${study?`<p><b>같은 업종의 과거 실적</b>　2022~2025년 공시에서 다음 분기 매출 성장률이 높아진 비율은 선수 대금 증가율이 매출을 앞선 집단에서 ${pct(100*study.halves[0].faster/study.halves[0].n)}(${study.halves[0].n}건), 나머지는 ${pct(100*study.halves[1].faster/study.halves[1].n)}(${study.halves[1].n}건)였습니다. 동일 기업의 여러 분기를 포함한 관찰 결과입니다.</p>`:''}
      ${buyers?.length?`<h4>클라우드 기업의 설비투자</h4>${columns('유형자산 취득액 · 백만 달러 · 회사별 회계연도 누적',['결산과 기간','전년','이번','증감'],buyers.map(v=>[doc(v.cik,v.acc,v.t)+'<br>'+esc(v.end)+' · '+v.months+'개월',fmt(v.old,0),fmt(v.amount,0),pct(v.rate)]))}
      <small>클라우드 사업자의 투자 여력을 가늠하는 보조 지표입니다. 토지와 일반 설비도 포함하며 특정 반도체·데이터센터 주문액으로 환산할 수 없습니다. 자체 설비 확대는 외부 임차 수요를 줄일 수도 있습니다.</small>`:''}</div>`;
    }

    function outlooks(r) {
      const rows=r.outlooks;
      if (!rows?.length) return '<small>비교할 분기 매출 전망과 실적 쌍이 없습니다. 가동 일정이나 계약 금액으로 매출 달성률을 추정하지 않습니다.</small>';
      const labels={above:'상단 초과',inside:'범위 안',below:'하단 미달',pending:'기한 전',unknown:'실적 대기'};
      const group=(items,linked)=>{
        if (!items.length) return '';
        const done=items.filter(x=>numeric(x.actual)),n=done.length;
        const count=k=>done.filter(x=>x.state===k).length;
        const avg=f=>done.reduce((a,x)=>a+f(x.error),0)/n;
        return `<h4>${linked?'발표 원문 연결':'과거 전망 참고 계산 · 원문 재대조 전'}</h4>
        ${!linked?'<p class="ig-warning">수기로 입력한 과거 범위입니다. 발표일의 공시 검색으로 연결되며 원문을 확인한 집계에서는 제외했습니다.</p>':''}
        ${n?`<p><b>하단 이상 ${n-count('below')} / ${n}건 · ${pct(100*(n-count('below'))/n)}</b>　범위 안 ${count('inside')}건, 상단 초과 ${count('above')}건, 하단 미달 ${count('below')}건</p>
        <p>중간값 대비 평균 차이 ${pct(avg(v=>v))} · 평균 절대 오차 ${pct(avg(Math.abs))}</p>`:''}
        ${columns('분기 매출 · 백만 달러 · 발표일 링크',['분기 말 / 발표','목표 범위','실적','판정 / 차이'],[...items].reverse().map(x=>[esc(x.end)+'<br>'+external(x.url,x.issued),fmt(x.low,2)+' ~ '+fmt(x.high,2),numeric(x.actual)?fmt(x.actual,3):'—',labels[x.state]+(numeric(x.error)?'<br>'+pct(x.error):'')]))}`;
      };
      return `<div class="rb-box rb-outlooks"><h4>경영진이 제시한 매출과 실제 실적</h4>
      <small>등록한 최초 전망과 같은 분기의 연결 매출을 비교합니다. 기한 전·결측은 분모에서 뺐습니다. 중간값이 낮게 설정되면 달성률이 높아집니다. 일부 분기 표본이며 경영진 개인의 평가와 구분하세요.</small>
      ${group(rows.filter(x=>x.linked),true)}${group(rows.filter(x=>!x.linked),false)}
      ${companyLink(r,'10-','실적 원문 대조')}</div>`;
    }
    function business(r,d,market,study,sectorEvidence,extra) {
      const b=r.book||{},e=b.evidence,p=b.peers,m=e?.bridge,profile=d.sec?.companies?.[r.t]?.cik===r.cik?d.stocks?.[r.t]?.profile:null;
      const strength=profile?.strengths?.[0];
      const source=strength?.src?.map(i=>profile.sources?.[i-1]).find(x=>x?.url);
      const count=p?.tickers.length;
      const comparison=p?`<h4>동종 기업도 함께 성장하나</h4>
        <p>${esc(r.value.group)} 비교사 ${count}곳 중 매출이 늘어난 곳은 ${p.growing}곳, 영업흑자는 ${p.profitable}곳입니다. 전체 산업의 수요를 대신하는 지표로 쓰기에는 표본이 작습니다.</p>
        <dl class="ig-dl">${li('비교사 매출 성장 중앙값',pct(p.medianGrowth))}${li('비교사 영업이익률 중앙값',pct(p.medianMargin))}
        ${li('성장률이 더 낮은 곳',fmt(p.aboveGrowth,0,'곳'))}${li('영업이익률이 더 낮은 곳',fmt(p.aboveMargin,0,'곳'))}</dl>
        <small>${esc(p.tickers.join(' · '))} · 결산일 차이 31일 이내. 수익성에는 제품 구성과 경기 차이도 반영됩니다.</small>`:'';
      const proof=e?`<div class="rb-proof"><p>${external(e.url,e.date+(e.kind==='statement'?' 분기 공시 보관 수치로 분석 · SEC 원문':' 회사 실적 발표'))} · ${esc(e.end)} 결산</p>
        ${e.proof.map(([title,line])=>`<p><b>${esc(title)}</b>　${esc(line)}</p>`).join('')}</div>`:'';
      const bridge=m?`<h4>계약에서 실제 매출까지</h4>
        ${columns('기간과 정의가 다른 수치입니다. 합산하지 않습니다.',['기준','금액'],[
          ['분기 AI 서비스',dollars(m.service)],['분기 AI 리스',dollars(m.lease)],['분기 채굴',dollars(m.mining)],
          ['가동 중 연환산 매출',dollars(m.operatingARR)],['계약 목표 하한',dollars(m.contractFloor)],['다년 수주 잔고',dollars(m.backlog)]])}
        <p>가동 중 연환산 매출은 목표 하한의 ${pct(ratio(m.operatingARR,m.contractFloor))}입니다. ARR은 가동 장비 단가와 연 8,760시간 등을 적용한 지표라 실제 청구 매출과 차이가 납니다.</p>
        <p>목표 하한을 해당 프로그램 IT 용량 ${fmt(m.catchmentMW,0)}MW로 나누면 연간 MW당 약 ${dollars(m.contractFloor/m.catchmentMW)}입니다. 전체 확보 전력에 같은 단가를 적용하면 냉각·전력 변환·미계약분을 무시하게 됩니다.</p>`:'';
      const opposition=e?`<div class="rb-box"><b>가설을 뒤집을 수 있는 조건</b><p>${esc(e.counter)}</p><p>${esc(e.break)}</p>${e.kind==='statement'?'<small>다음에 확인할 가설입니다. 회사가 제시한 실적 목표는 별도로 확인해야 합니다.</small>':''}</div>`:'';
      const advantage=strength?.text && source?`<p><b>경쟁우위 가설</b>　${esc(strength.text)} · ${external(source.url,'출처')}</p>`:'';
      const questions=prompts(r);
      const specific=!e && questions?`<h4>${esc(questions[1])}에서 확인할 세 가지</h4>
        <p><b>수요</b>　${esc(questions[2])}</p><p><b>공급 제약</b>　${esc(questions[3])}</p>
        <p><b>대체 가능성</b>　${esc(questions[4])}</p>
        <small>SEC 업종 코드 ${esc(r.sic)}를 토대로 정한 질문입니다. 해당 기업에서 확인된 사실은 따로 대조해야 합니다.</small>`:'';
      const sparse=!e && !specific && !advantage && !extra?'<p>이 기업의 계약·고객 유지·납기 자료는 아직 확인하지 못했습니다. 수요 증가가 실제 수주로 이어지는지, 고객이 직접 생산하거나 다른 공급처로 바꿀 수 있는지 원문에서 확인하세요.</p>':'';
      return step(4,'수요와 경쟁우위',e?'사업 근거와 반론':r.obligations?.length?'계약 잔액 '+r.obligations.length+'분기':b.drivers?'매출 구성 '+b.drivers.lines.length+'개':p?count+'곳 대조':'추가 조사',sectors.company(r,d)+demand(r,market,study)+drivers(r)+proof+bridge+advantage+comparison+extra+specific+opposition+sparse+sectorEvidence);
    }

    function management(r,d) {
      const b=r.book||{},e=b.evidence,x=b.insiders,p=b.pay,history=d.sec?.companies?.[r.t]?.cik===r.cik?d.stocks?.[r.t]?.thesis:null;
      const timeline=history?.guidance?.filter(v=>!e || v.date<=e.date)||[];
      const milestones=history?.milestones||[];
      const delivered=milestones.length?`<details><summary>약속한 일정과 실행 내역 <span>${milestones.length}건</span></summary>
        <small>투자 논리 점검판 ${esc(history.updated)} 기준입니다. 이후 상황은 새 공시로 확인하세요.</small>
        ${milestones.map(y=>`<p><b>${esc(y.what)} · ${esc(y.status)}</b><br>${esc(y.when)}　${esc(y.note||'')}
          ${(y.src||[]).map(i=>history.sources?.[i-1]).filter(s=>s?.url).map(s=>external(s.url,s.date)).join(' ')}</p>`).join('')}</details>`:'';
      const promises=e?.goal?`<h4>목표와 실제 실행</h4><p>${esc(e.execution)}</p>
        <p>${external(e.url,e.date+' 발표')} · ${esc(e.goal.name)} · ${esc(e.goal.due||e.goal.end)}${e.goal.extended?' (최장 '+esc(e.goal.extended)+')':''}</p>
        <p><b>${esc(e.state)}</b>　${numeric(e.result)?esc(e.resultEnd)+' 매출 '+dollars(e.result):e.goal.type==='operating'?'가동 ARR은 실제 가동 공시를 확인해야 합니다. 매출액으로 달성 여부를 추측하지 않습니다.':'같은 회계기간의 매출 공시가 들어오면 제시 범위와 대조합니다.'}</p>`:'';
      const record=timeline.length?`<details><summary>실적 전망과 변경 이력 <span>${timeline.length}건</span></summary><div class="rb-record">${timeline.map(x=>{
        const src=history.sources?.[(x.src?.[0]||0)-1];
        return `<p>${src?.url?external(src.url,x.date):esc(x.date)}　<b>${esc(x.kind)}</b>　${esc(x.text)}</p>`;
      }).join('')}</div></details>`:'';
      const receipt=b.proxyReceipt;
      const source=receipt?`<p>${doc(r.cik,receipt.acc,receipt.date+(receipt.form==='DEF 14A/A'?' 정정 위임장':' 위임장'))} · 보관 자료입니다. 최신 위임장과 정정 여부를 확인하세요.</p>
        <small>보상표에서 현금·주식·옵션의 비중, 성과급 목표와 실제 달성도, 주식을 받을 수 있는 조건을 확인하세요. 주당 실적이 줄어도 보상이 늘었는지 살펴보세요.</small>`:'';
      const vote=[...(r.management?.events||[]),...(b.events||[])].some(x=>x.codes?.includes('5.07'))?
        '<p><b>주주총회 결과 확인</b>　5.07 원문에서 이사 선임, 임원 보상, 감사인 관련 안건이 있었는지 확인하세요. 안건별 표결 수와 전년 대비 변화는 직접 대조해야 합니다.</p>':'';
      const pay=p?`<h4>최고경영자 보상</h4><p>${esc(p.name||'최고경영자')} · ${esc(p.end)} 회계연도 · ${doc(r.cik,p.acc,p.filed+' 위임장')}</p>
        <dl class="ig-dl">${li('보상표 총액',dollars(p.total))}${li('SEC 가치 변동 반영액',dollars(p.adjusted))}</dl>
        ${numeric(p.equity)?`<p>보상표 중 주식·옵션 부여액은 ${dollars(p.equity)}로 총액의 ${pct(ratio(p.equity,p.total))}입니다. 전사 주식보상 비용과 인식 시점이 다를 수 있습니다.</p>`:''}
        <p>보상표는 부여 시점의 주식·옵션 가치를 포함합니다. SEC의 성과 대비 보상 수치는 과거 부여분의 평가 변동까지 반영하므로 실제 현금 수령액으로 읽으면 안 됩니다.</p>
        <small>${p.metric?'기업이 선정한 성과 지표 · '+esc(p.metric)+'. ':''}${p.direct?'SEC 전자 공시 수치':'SEC 위임장 공개 추출 자료를 대조한 값'} · 재임 기간과 보상 조건을 확인하세요.</small>`:
        `<p><b>임원 개인 보상 미확인</b>　전사 주식보상과 구분합니다. ${companyLink(r,'DEF 14A','위임장 찾기')}</p>${source}`;
      const samples=b.tradeExamples?.length?`<h4>임원·이사의 매수·매도 공시 사례</h4>
        <small>${esc(b.tradeDay)}까지의 보관 자료 · 최근 90일 내 직접 보유 보통주 매수와 매도 각각 최대 두 사례입니다. 전체 거래나 순매매 규모는 알 수 없습니다.</small>
        ${b.tradeExamples.map(t=>`<p>${doc(r.cik,t.acc,t.filed+' 신고')} · ${esc(t.role)}<br>
          ${esc(t.date)}　${t.code==='P'?'매수':'매도'} ${fmt(t.shares,2)}주 · 약 ${dollars(t.value)}${t.lines>1?' ('+t.lines+'개 항목 합산)':''}
          <br>${t.mentionsPlan?'각주에 10b5-1 관련 문구 있음':'사전 계획 여부 미확인'}${t.mixed?' · 같은 신고에 다른 유형의 거래도 있음':''}</p>`).join('')}
        <small>공개시장 또는 사적 거래 신고입니다. 주식 지급·증여·원천징수는 제외했습니다. 각주 언급만으로 이 거래가 사전 계획에 따랐는지는 판단하기 어렵습니다. ${companyLink(r,'4','SEC 원문 목록')}</small>`:'';
      const insiders=x?`<h4>내부자 매수·매도 신고</h4><small>최근 90일 · ${esc(x.fetched)}까지 수집한 Form 4 일부. ${x.examined?`목록 ${x.available}건 중 ${x.examined}건 확인. `:''}거래일과 신고일을 모두 대조했습니다.</small>
        ${x.trades.length?columns('계획 표시는 신고서 기준 · 금액은 신고 가치',['구분','건수','인원','금액'],[
          ['매수',x.buys],['매도 · 계획 표시',x.plannedSales],['매도 · 표시 없음',x.otherSales]
        ].map(([name,o])=>[name,fmt(o.count,0),fmt(o.persons,0),o.count?dollars(o.value):'—']))+
        x.trades.slice(0,4).map(t=>`<p>${doc(r.cik,t.acc,t.date)}　${esc(t.owner||t.role)} · ${t.code==='P'?'매수':'매도'} ${dollars(t.value)}${t.planned?' · 계획 표시':''}</p>`).join(''):
        '<p>수집한 범위에 표시할 매수·매도가 없습니다. 거래가 없었다고 확정할 수 없습니다.</p>'}
        <small>계획 표시가 없더라도 재량 매도라고 단정할 수 없습니다. 옵션 행사나 원천징수 거래는 이 집계에서 뺐습니다.</small>`:
        samples || `<p><b>내부자 거래 미확인</b>　${b.amended?'정정 신고가 있어 금액을 합산하지 않습니다. ':''}${companyLink(r,'4','Form 4 확인')}</p>`;
      const events=b.events?.length?`<h4>확인할 8-K 공시</h4>
        <small>${esc(b.eventsAsOf)}까지의 보관 목록 · 제출 항목만 대조했습니다. 변동 사유나 승인 조건은 원문에서 확인하세요.</small>
        ${b.events.map(d=>`<p>${doc(r.cik,d.acc,d.date+' '+d.form)}　${d.codes.map((k,i)=>esc(k+' '+d.names[i])).join(' · ')}</p>`).join('')}
        ${b.events.some(d=>d.codes.includes('5.02'))?'<small>5.02에는 임원 선임·사임과 보상 약정 변경이 함께 들어갑니다.</small>':''}`:'';
      return outlooks(r)+events+promises+record+delivered+pay+vote+insiders;
    }

    function capital(r,track) {
      const b=r.book||{},c=b.current||{},f=r.financial,m=b.evidence?.bridge,years=b.years||[];
      const history=years.length?`<h4>현금의 사용처</h4>
        ${columns('회계연도별 백만 달러 · — 는 미확인',['회계연도',...years.map(v=>v.end.slice(0,7))],
        [['영업현금','ocf'],['설비투자','capex'],['잉여현금','fcf'],['자사주 매입','buyback'],['주식보상','sbc'],['FCF − 보상','afterSbc'],['현금배당','dividends']].map(([name,k])=>[name,...years.map(v=>short(v[k]))]))}
        <small>${stamp(b)}. ${years.map(v=>v.acc?doc(r.cik,v.acc,v.end.slice(0,4)+' 보고서'):'').join('　')}</small>
        <p>자사주 매입이 있어도 순발행 주식 수가 늘면 보상이나 인수에 따른 희석이 더 클 수 있습니다. 주식보상 차감액은 비용 부담을 보기 위한 보조 수치입니다.</p>`:'';
      const current=`<dl class="ig-dl">${li('기본 주식 수 변화',pct(f.dilution??c.dilution))}${li('희석 주식 수 변화',pct(f.dilutedChange??c.shares_dilutedGrowth))}
        ${li('주식보상 / 매출',pct(f.sbcPct??b.ytd?.sbcPct??c.sbcPct))}${li('주당 매출 증가율',pct(f.perShare??c.perShare))}</dl>
        <small>전년 같은 분기와 비교합니다. 주식보상은 회계연도 누계 우선, 보관 분기 자료는 보조입니다. 적자 분기에는 희석 주식 수에서 잠재 주식이 빠질 수 있습니다.</small>`;
      const s=b.shares;
      const signed=n=>(n>0?'+':'')+fmt(n,0);
      const moves=s?`<h4>실제 주식 수는 왜 바뀌었나</h4>
        <p>${esc(s.prevEnd)} 말 ${fmt(s.start,0)}주 → ${esc(r.end)} 말 ${fmt(s.end,0)}주</p>
        ${columns('분기 말 주식 수 대조 · 단위 주',['변동 사유','증감 주식 수','기초 대비'],
          [...s.moves.map(x=>[esc(x.label),signed(x.shares),fmt(x.pct,2,'%')]),
            ['<b>순변화</b>',signed(s.net),fmt(s.pct,2,'%')]])}
        <small>${doc(r.cik,s.prevAcc,'직전 분기 말')}　${doc(r.cik,s.acc,s.filed+' 자본변동표')}
        · 공시 단위로 반올림된 수치가 포함됩니다. 위의 전년 대비 가중평균 주식 수와 기간 및 기준이 다릅니다. 보상 관련 발행은 임원 개인이 받은 금액과 구분하세요.</small>`:'';
      const plan=m?`<div class="rb-box"><b>남은 증설 자금</b>
        <p>설비투자 계획 ${dollars(m.capexPlan)} 중 현금·확정 금융·선급금 ${dollars(m.committed)}, 추가 조달 목표 ${dollars(m.capexPlan-m.committed)}입니다.</p>
        <p>확보 재원에는 인출 제한 현금과 아직 받지 않은 약정액도 들어갑니다. 사용 가능한 현금을 다시 더하면 중복 계산입니다.</p>
        <button type="button" class="ui-link" data-rb-open="7">증자와 차입 비교 →</button></div>`:'';
      return step(6,'자본 배분과 주식 희석',years.length?'3년 현금흐름':'투자와 환원',current+moves+plan+history+track);
    }
    function bind(host,r,q) {
      models.bind(host,r,q);
      host.querySelectorAll('[data-rb-open]').forEach(button=>{
        button.onclick=()=>{
          const n=button.dataset.rbOpen;
          const block=n==='past'?document.getElementById('rb-past'):host.querySelector(n==='7'?'[data-rs-model]':`[data-lens="${n}"]`);
          if (!block) return;
          block.open=true;
          const heading=block.querySelector('summary');
          heading.focus({preventScroll:true});
          heading.scrollIntoView({block:'start'});
        };
      });
    }
    return {summary,growth,market,finance,business,management,capital,bind,scenario:models.render};
  }
  return {create,assessment};
})();
if (typeof module!=='undefined') module.exports=ResearchBook;
