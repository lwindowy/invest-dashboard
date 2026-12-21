'use strict';
const MarketCompany=(()=>{
  const {base,link,num,count,percent,delta,points,times,iso,pick,baseCase,flags,moves,phases,reasons,statuses}=MarketScreen;
  const filings={'1.01':'주요 계약 체결','1.02':'주요 계약 종료','1.03':'파산·법정관리','2.01':'인수·매각 완료','2.02':'실적 발표',
    '2.03':'채무 발생','2.05':'구조조정','2.06':'중요 자산 손상','3.01':'상장 유지 통지','3.02':'미등록 증권 판매',
    '4.01':'감사인 변경','4.02':'재무제표 신뢰 철회','5.02':'임원·이사 변동','5.07':'주주총회 표결','7.01':'공정공시','8.01':'기타 사건',
    miss:'목표 미달 반복',orders:'계약 잔액 감소'};
  const fields={growth:'성장',value:'가격',industry:'산업',edge:'수익성·경쟁력',balance:'재무',capital:'자본 배분'};
  const price=v=>num(v)?'$'+v.toLocaleString('ko-KR',{minimumFractionDigits:2,maximumFractionDigits:v<1?4:2}):'–';
  const dollars=v=>!num(v)?'–':v===0?'$0':(v<0?'−':'')+'$'+(Math.abs(v)>=1e8?
    (Math.abs(v)/1e8).toLocaleString('ko-KR',{maximumFractionDigits:2})+'억':Math.abs(v)>=1e4?
    (Math.abs(v)/1e4).toLocaleString('ko-KR',{maximumFractionDigits:1})+'만':Math.round(Math.abs(v)).toLocaleString('ko-KR'));
  const raw=n=>num(n)?n.toFixed(2):'–';
  const cash=f=>f.family==='business';
  const financial=f=>f.family==='finance';
  const {unsafe}=MarketScreen;
  function source(cik,acc) {
    return Number.isSafeInteger(cik)&&cik>0&&/^\d{10}-\d\d-\d{6}$/.test(acc)?
      'https://www.sec.gov/Archives/edgar/data/'+cik+'/'+acc.replaceAll('-','')+'/'+acc+'-index.html':'';
  }
  const note=body=>`<p class="mk-caption">${body}</p>`;
  const panel=(title,body,open=false)=>`<details class="mk-block od-pane mk-sheet" ${open?'open':''}><summary>${title}</summary><div>${body}</div></details>`;
  const cells=items=>`<dl class="mk-numbers">${items.map(([k,v])=>`<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}</dl>`;
  const table=(label,columns,rows)=>`<div class="mk-table" role="region" aria-label="${label}" tabindex="0">
    <table><thead><tr>${columns.map(h=>`<th scope="col">${h}</th>`).join('')}</tr></thead>
    <tbody>${rows.map(([k,...values])=>`<tr><th scope="row">${k}</th>${values.map(v=>`<td>${v}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  function outside(url,name,esc) {
    if (typeof url!=='string' || !/^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\/\d+\/\d{18}\/[\w.-]+$/.test(url)) return '';
    return `<a class="ui-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(name)} ↗</a>`;
  }
  const title=(r)=>cash(r)?'매출':'순이익';
  function review(r) {
    const msgs=[];
    if (r.attention?.length) msgs.push('공시부터 확인하세요. '+r.attention.map(k=>pick(filings,k,'추가 확인')).join(' · '));
    if (num(r.dilution)&&r.dilution>5) msgs.push(`주식 수가 ${percent(r.dilution)} 늘었습니다. 주당 ${title(r)}은 ${delta(r.perShare)} 변했습니다.`);
    if (r.model?.peak) msgs.push('업황 또는 이익률이 높아진 시점입니다. 동종 기업과의 수익성 격차가 절반으로 줄어드는 경우를 반영했습니다.');
    if (cash(r)) {
      if (r.capital?.fcf<0 && r.fcf>0) msgs.push('최근 네 분기는 잉여현금이 남았지만 이전 3개 연도 합계는 '+dollars(r.capital.fcf)+'입니다. 이번 개선이 반복되는지 확인하세요.');
      if (r.capital?.buyback>Math.max(0,r.capital?.fcf)) msgs.push('3개년 매입액이 같은 기간의 잉여현금을 넘었습니다. 매입 재원과 차입 변화를 함께 보세요.');
      if (r.acceleration<-10) msgs.push('직전 분기와 비교해 매출 증가율이 '+percent(-r.acceleration)+'p 낮아졌습니다.');
      if (r.runway>=0 && r.runway<24) msgs.push('현재 잉여현금 적자가 이어지면 현금은 약 '+r.runway.toFixed(1)+'개월분입니다. 만기와 신규 조달은 별도입니다.');
      if (r.sbcRate>10) msgs.push('주식보상이 매출의 '+percent(r.sbcRate)+'입니다. 현금흐름과 주당 수익을 구분해 보세요.');
      if (r.net>0 && r.op<=0 && num(r.op)) msgs.push('영업손익과 순이익의 부호가 다릅니다. 자산 매각 등 영업 외 이익을 점검하세요.');
    } else if (financial(r)) msgs.push('자본 비중은 회계상 자기자본을 총자산으로 나눈 값입니다. 대출 부실과 보험 손해율, 규제 자본은 별도 검토가 필요합니다.');
    if (!unsafe(r)&&r.pe>0 && r.peer?.pe>0 && r.pe<.5*r.peer.pe) msgs.push('PER이 동종 중앙값의 절반보다 낮습니다. 일회성 이익과 업황 고점 가능성을 확인하세요.');
    if (r.flags?.length) msgs.push('함께 볼 위험은 '+r.flags.map(k=>pick(flags,k,'추가 확인')).join(' · ')+'입니다.');
    if (!msgs.length) msgs.push('다음 공시에서 주당 성장률이 유지되는지, 이익이 현금으로 이어지는지 확인하세요.');
    return '<ul class="mk-list">'+msgs.map(t=>'<li>'+t+'</li>').join('')+'</ul>';
  }
  function bar(label,n,min,max,type='') {
    const position=v=>100*(v-min)/(max-min);
    return `<div class="mk-compare ${type}"><span>${label}</span><span class="mk-axis" aria-hidden="true">
      <i style="margin-left:${position(Math.min(0,n)).toFixed(2)}%;width:${(100*Math.abs(n)/(max-min)).toFixed(2)}%"></i>
      ${min<0?`<i class="mk-zero" style="left:${position(0).toFixed(2)}%"></i>`:''}</span><b>${percent(n)}</b></div>`;
  }
  function verdict(r) {
    const b=baseCase(r),ready=!unsafe(r) && b?.mode==='profit';
    const lead=r.early?`<p class="mk-kicker">${pick(moves,r.early.code)} · ${pick(phases,r.early.stage)}</p>`:'';
    const reason=pick(reasons,r.reason,'데이터 대조가 필요합니다.');
    if (!ready) return lead+`<h3>${pick(statuses,r.status)}</h3><p>${reason}</p>`;
    const gap=Math.abs(b.gap),low=Math.min(b.need,b.growth,0),top=Math.max(b.need,b.growth,1);
    const message=gap<.05?'가정과 필요한 성장률이 비슷합니다':`필요한 성장보다 연 ${gap.toFixed(1)}%p ${b.gap>0?'높은':'낮은'} 가정`;
    return lead+`<h3>${message}</h3>
      <p>연 15% 수익을 얻으려면 3년 뒤 ${price(b.target)}가 필요합니다. 최종 PER ${times(b.multiple)}, 연 주식 수 증가 ${percent(b.dilution)}를 가정했습니다.</p>
      <div class="mk-bars">${bar('필요 순이익 성장',b.need,low,top)}${bar('실적 기반 가정',b.growth,low,top,'mk-main')}</div>
      <p>${reason}</p>`;
  }
  function scenarios(r) {
    const z=r.model,b=baseCase(r);
    if (unsafe(r)||!b) return '';
    const sales=b.mode==='margin';
    const c=z.cases.map((s,i)=>[["보수","기준","낙관"][i],percent(s.growth),
      ...(sales?[percent(s.margin)]:[]),percent(s.dilution),times(s.multiple),price(s.exit),delta(s.annual)]);
    const why=`${title(r)} 증가율은 최근 분기·직전 분기·최근 4분기 전년비의 중앙값을 바탕으로, 동종 추세를 점차 반영했습니다. ${z.rates.map(percentValue=>percent(percentValue)).join(' → ')} 순입니다.`;
    return panel('3년 뒤 주당 가치와 손실 가능성',`<p>${why}</p>
      ${sales?`<p>흑자 전환을 가정한 예시입니다. 매출이 연 ${percent(b.growth)}씩 늘 때 필요한 순이익률은 ${percent(b.needMargin)}입니다. 적자면 PER로 가격을 환산하지 않습니다.</p>`:
        cash(r)?`<p>최근 순이익률 ${percent(r.netMargin)}에서 3년 뒤 ${percent(z.margin)}로 바뀌는 가정입니다. 영업이익률과 동종 수익성을 반영했습니다.</p>`:''}
      ${table('3년 가격 시나리오',['가정',sales?'매출 성장':'이익 성장',...(sales?['이익률']:[]),'주식 수','최종 PER','3년 뒤','연 환산'],c)}
      ${cells([['기준 가정의 시작 적정가',price(b.present)],['보수 가정의 3년 변동',delta(z.cases[0].total)],['기준 가정의 3년 변동',delta(b.total)]])}
      ${note('적정가는 가정한 3년 뒤 가격을 연 15%로 할인한 값입니다. 연 성장률은 기준에서 ±10%p, 주식 수 증가는 ∓2%p, 최종 PER은 ±25% 바꿨습니다. 손실 폭은 더 커질 수 있습니다. 배당·환율·세금·수수료를 제외했습니다.')}
      ${ReturnBridge.form(b)}`);
  }

  function prices(r,book,esc) {
    if (unsafe(r) || !r.peer) return '';
    const p=r.peer;
    const metrics=financial(r)?[['pe','PER'],['pb','PBR'],['forward','선행 PER']]:
      [['pe','PER'],['ps','매출 배수'],['cashYield','잉여현금 수익률'],['forward','선행 PER']];
    const data=metrics.map(([k,label])=>{
      const fmt=k==='cashYield'?percent:times;
      return [label,fmt(r[k]),fmt(p[k]),k==='cashYield'?points(r.gaps?.[k]):delta(r.gaps?.[k]),count(p[k+'N'])];
    });
    const list=(r.comparables||[]).map(t=>book.rows[t]).filter(Boolean);
    const ratios=table('동종 가치 비교',['지표','기업','중앙값','차이','표본'],data);
    const peers=list.length?`<h4>규모가 가까운 동종 기업</h4>${table('기업별 비교',['기업',title(r)+' 전년비','PER',financial(r)?'PBR':'매출 배수',financial(r)?'ROE':'영업이익률'],
      list.map(x=>[`<a class="ui-link" href="${link(x.t)}">${esc(x.t)}</a>`,delta(x.growth),times(x.pe),times(financial(r)?x.pb:x.ps),percent(financial(r)?x.roe:x.opMargin)]))}`:'';
    return panel('가격과 동종 기업',`<p>${esc(p.code)} 분류에서 본인을 제외한 ${count(p.n)}곳을 기준으로 삼았습니다. 지표마다 확인 가능한 표본만 남깁니다.</p>${ratios}
      ${note('현재 PER은 최근 4분기 순이익을 씁니다. 선행 PER은 같은 날 확인한 별도 시세 자료이며 순위에는 쓰지 않습니다. 배수는 낮을수록, 현금 수익률은 높을수록 유리합니다.')}
      ${peers}${note('분기 가중평균 주식 수와 종가로 추산한 시가총액 '+dollars(r.cap)+
        (num(r.marketDiff)?' · 별도 시가총액과 차이 '+delta(r.marketDiff):' · 별도 시가총액 미확인')+
        (r.rechecked?' · 과거 단위 경고가 있어 최근 5분기 EPS와 시가총액을 다시 대조했습니다.':''))}`);
  }
  function statements(r) {
    const label=title(r);
    const recent=(r.q||[]).slice().reverse();
    const ops=cash(r);
    return panel('성장 지속성과 재무 상태',cells([
        ['분기 '+label+' 전년비',delta(r.growth)],['직전 분기 전년비',delta(r.prior)],['성장률 변화',points(r.acceleration)],
        ['최근 4분기 전년비',delta(r.annual)],['주당 '+label+' 전년비',delta(r.perShare)],['희석주식 수 변화',delta(r.dilution)],
        ['최근 4분기 순이익',dollars(r.net)],['보유 현금',dollars(r.cash)],['총부채 / 자산',percent(r.liabilities)],
        ...(ops?[['영업이익률',percent(r.opMargin)],['이익률 전년차',points(r.improvement)],['유동비율',times(r.liquidity)],
          ['금융부채',dollars(r.debt)],['순차입금',dollars(r.netDebt)],['영업현금 / 순이익',percent(r.conversion)]]:
          [['자기자본이익률',percent(r.roe)],['자기자본 / 총자산',percent(r.capitalRatio)],['자본 비중 전년차',points(r.capitalShift)]])
      ])+`<h4>최근 분기별 실적</h4>${table('분기별 실적',['결산','매출',...(ops?['영업이익']:[]),'순이익',...(ops?['잉여현금']:[]),'희석주식 수'],
        recent.map(([d,s,o,n,f,q])=>[iso(d),dollars(s),...(ops?[dollars(o)]:[]),dollars(n),...(ops?[dollars(f)]:[]),count(q)]))}
        ${note('전년비는 같은 결산 분기를 대조합니다. 최근 네 분기에 모두 확인한 항목만 합산합니다. 단위는 달러와 주이며 –는 자료 미확인 또는 적용 제외입니다.')}`);
  }
  function capital(r) {
    const cap=r.capital || {},years=(r.years || []).slice().reverse();
    const data=cash(r)?[['3년 영업현금',dollars(cap.ocf)],['3년 설비투자',dollars(cap.capex)],['3년 잉여현금',dollars(cap.fcf)],
      ['최근 4분기 잉여현금',dollars(r.fcf)],['주식보상 차감 후',dollars(r.afterSbc)],['보상 / 매출',percent(r.sbcRate)]]:[];
    return panel('3개년 자본 배분과 희석',cells([...data,['3년 자사주 매입',dollars(cap.buyback)],['3년 배당',dollars(cap.dividends)],['3년 주식보상',dollars(cap.sbc)]])+
      (years.length?table('연간 현금 사용',['결산',...(cash(r)?['영업현금','설비투자']:[]),'매입','주식보상','배당','주식 수'],
        years.map(([d,o,c,b,s,v,q])=>[iso(d),...(cash(r)?[dollars(o),dollars(c)]:[]),dollars(b),dollars(s),dollars(v),count(q)])):'')+
      note('3개 연속 회계연도 중 하나라도 빠진 항목은 합산하지 않습니다. '+(cash(r)?'주식보상은 현금 지출과 달라서 잉여현금 차감액은 참고 지표로만 사용합니다.':'금융·리츠에는 일반 기업의 잉여현금 기준을 적용하지 않습니다.')));
  }

  function industry(r,book,esc) {
    const e=r.evidence || {}, p=r.peer || {}, d=book.demand?.[r.industry];
    const order=e.order;
    const summary=e.division;
    const margin=cash(r);
    const current=`<p>${esc(r.industry)} · SIC ${esc(r.sic)}${e.themes?.length?' · '+e.themes.map(esc).join(' / '):''}</p>`;
    const views=cells([['동종 '+title(r)+' 성장',delta(p.growth)],['동종 성장 기업 비율',percent(p.breadth)],['동종 성장률 변화',points(p.change)],
      ...(margin?[['재고 전년비',delta(r.inventory)],['매출채권 전년비',delta(r.receivables)],['연구개발비 4분기',dollars(r.research)]]:[])]);
    const receipt=order?`<p>${iso(order.end)} 남은 계약 이행액 ${dollars(order.now)} · 전년비 ${delta(order.rate)}. ${outside(source(r.cik,order.acc),'공시',esc)}</p>`:
      '<p>이 기업의 남은 계약 이행액은 같은 기준으로 대조하지 못했습니다.</p>';
    const group=d&&margin?`<p>${esc(r.industry)}의 별도 산업 조사에서 계약 자료가 있는 ${count(d.n)}곳 중 ${count(d.ahead)}곳의 계약 증가율이 매출 증가율을 앞섰습니다. 결산 ${iso(d.start)}~${iso(d.end)} 기준입니다.</p>`:'';
    const parts=summary?`<h4>${esc(summary.axis || '사업')}별 성장 기여</h4>${table('부문별 성장',['구분','매출 비중','성장','기여'],
      summary.lines.map(a=>[esc(a.name),percent(a.weight),delta(a.growth),points(a.points)]))}`:'';
    return panel('산업 수요와 사업 경쟁력',current+views+(margin?receipt+group:'')+parts+note('계약 잔액이 곧바로 매출이 되지는 않습니다. 성장과 수익성은 경쟁우위의 간접 근거입니다. 고객 집중도, 공급 병목, 대체 기술은 원문에서 확인하세요.'));
  }
  function management(r,esc) {
    const e=r.evidence || {},goals=e.goals || {},pay=e.pay;
    const guide=Object.entries(goals).map(([k,v])=>`<p>${k==='quarter'?'분기':'연간'} 목표를 확인한 ${count(v.n)}건 중 ${count(v.above+v.inside)}건이 제시한 하단 이상입니다.
        <b>달성률 ${percent(100*(v.above+v.inside)/v.n)}</b> · 초과 ${count(v.above)}건 · 범위 안 ${count(v.inside)}건 · 미달 ${count(v.below)}건.</p>
        ${note('최근 결산 '+iso(v.last)+' · 하향 조정 '+count(v.cuts)+'건 · 대기 '+count(v.pending)+'건 · 미확인 '+count(v.missing)+'건. 대기와 미확인은 분모에서 제외했습니다.')}`).join('');
    const samples=e.tradeExamples || [];
    const transactions=samples.length?table('내부자 거래 예시',['공시','관계','거래','금액','계획 언급'],
      samples.map(x=>[outside(source(r.cik,x.acc),iso(x.date),esc),esc(x.role || '임원 등'),x.code==='P'?'매수':'매도',dollars(x.value),x.mentionsPlan?'있음':'미확인'])):'';
    const notices=(r.events || []).map(x=>`<li>${outside(x.url,iso(x.date),esc)} ${x.codes.map(k=>pick(filings,k,esc(k))).join(' · ')}</li>`).join('');
    return panel('경영진과 공시 점검',`<h4>목표 달성 기록</h4>
      ${guide || '<p>기존 목표와 실제 결과를 같은 기준으로 대조할 표본이 없습니다. 달성률은 미확인입니다.</p>'}
      <h4>보상과 내부자 거래</h4>
      ${pay?`<p>${esc(pay.name || '경영진')} · ${iso(pay.end)} 보상 ${dollars(pay.total)} · 주식 관련 ${dollars(pay.equity)} ${outside(source(r.cik,pay.acc),'보상 근거',esc)}</p>`:
        `<p>보상액 대조 전입니다. ${e.proxy?outside(source(r.cik,e.proxy.acc),'주주총회 자료 '+iso(e.proxy.date),esc):''}</p>`}
      ${e.trades?`<p>${iso(e.tradesDate)} 수집분에서 매수 ${count(e.trades.buy)}건, 매도 ${count(e.trades.sell)}건을 확인했습니다.</p>`:''}
      ${transactions || (!e.trades?'<p>내부자 거래 표본이 부족합니다.</p>':'')}
      ${note('거래 사례는 일부 공시만 포함할 수 있습니다. 매도 목적이나 계획 매매 여부는 거래 금액만으로 판단하기 어렵습니다.')}
      <h4>최근 180일 공시 항목</h4>${notices?`<ul class="mk-events">${notices}</ul>`:'<p>대조된 주요 변동 공시가 없습니다. 변동이 없다는 뜻으로 해석하지 마세요.</p>'}`);
  }
  function score(r) {
    if (!num(r.score)||unsafe(r)) return '';
    return panel('정량 점수와 확인 범위',`<p><b>${r.score.toFixed(1)}점</b> · 자료 확인 비중 ${percent(r.coverage,0)}</p>
      ${cells(Object.entries(fields).map(([k,v])=>[v,num(r.marks[k])?r.marks[k].toFixed(1)+'점':'–']))}
      ${note('확인한 항목으로 계산한 상대적 검토 순서입니다. 경영진과 계약, 개별 공시는 별도 검토합니다. 높은 점수도 주가 상승 확률을 의미하지 않습니다.')}`);
  }

  function mount(host,r,book,d,{esc,icon,saved,toggle,csvBtn}) {
    const m=d.marketResearch, t=r.t;
    const tracked=d.watchResearch?.items?.[t];
    const watching=tracked?.cik===r.cik && tracked.market==='us' && !tracked.conflict;
    const action=watching?`<a class="ui-link" href="#stocks/${t}/research">관심기업 보고서 ${icon('right',14)}</a>`:
      tracked?'':`<a class="ui-link" href="#stocks/add/${t}">${icon('plus',15)} 관심기업 추가</a>`;
    const hold=unsafe(r);
    const entry=`<div class="mk-tools mk-back">
       <a class="ui-link" href="${base}">${icon('back',16)} 발굴 목록</a>
       <div class="mk-tools">${action}<button class="btn small" type="button" data-m-save></button></div></div>`;
    const state=`<div class="mk-heading"><div><h2>${esc(t)} <span class="mk-name">${esc(r.name)}</span></h2>
      <p>${esc(r.sic==='6199'?'혼합 업종 · SIC 6199':r.industry)} · ${iso(r.end)} 결산 · ${iso(book.asof)} 종가</p></div>
      <b class="mk-badge">${pick(statuses,r.status)}${r.slot?' · 추적 '+r.slot:''}</b></div>`;
    const baseFigures=cells([['기준 종가',r.reason==='identity'?'대조 전':price(r.price)],[title(r)+' 전년비',delta(r.growth)],
      hold?['주식 수 변화',delta(r.dilution)]:['현재 / 동종 PER',times(r.pe)+' / '+times(r.peer?.pe)],
      cash(r)?['최근 4분기 잉여현금',dollars(r.fcf)]:['자기자본이익률',percent(r.roe)]]);
    const rows=(r.q||[]).map(v=>[r.t,r.cik,r.url,...v]);
    const download=csvBtn('mk-company',['종목','CIK','최근 공시','결산','매출 USD','영업이익 USD','순이익 USD','잉여현금 USD','분기 희석주식 수'],rows,'financials-'+r.t);
    const detail=r.evidence?.acc===r.acc?`<a class="ui-link" href="#opportunities/explore/value/${t}">가치·성장 원자료 ${icon('right',15)}</a>`:'';
    host.innerHTML=`${entry}<div class="od-pane mk-block mk-issuer">${state}
      ${m.failed||m.lag?'<p class="mk-warning">새 자료가 지연되어 마지막 가격일 기준으로 표시합니다.</p>':''}
      ${baseFigures}<div class="mk-signal">${verdict(r)}</div>
      <h3>다음에 확인할 점</h3>${review(r)}
      <div class="mk-tools mk-actions">${outside(r.url,'SEC 공시 '+iso(r.filed),esc)}${detail}${download}</div></div>
      ${scenarios(r)}${prices(r,book,esc)}${statements(r)}${industry(r,book,esc)}
      ${management(r,esc)}${capital(r)}${score(r)}
      <p class="mk-caption">공시 재가공 자료 ${iso(book.accounts)} · 현재 주가와 다를 수 있습니다. 표의 금액은 미국 달러입니다.</p>
      <p class="mk-caption" role="status" id="mk-action-result"></p>`;
    ReturnBridge.mount(host);
    const btn=host.querySelector('[data-m-save]');
    const refresh=()=>{
      const kept=saved().includes(t);
      btn.setAttribute('aria-pressed',kept);
      btn.innerHTML=icon('book',14,kept)+(kept?'보관 중':'보관');
    };
    btn.onclick=()=>{
      const result=toggle(t);
      host.querySelector('#mk-action-result').textContent=result?(result.adding?'보관함에 담았습니다.':'보관을 해제했습니다.'):'이 브라우저에 저장할 수 없습니다.';
      refresh();
    };
    refresh();
  }
  return {mount,review,source,verdict,table,cells,panel,note,price};
})();
if (typeof module!=='undefined') module.exports=MarketCompany;
