'use strict';
const MarketCompany=(()=>{
  const {base,link,num,count,percent,delta,points,times,iso,pick,baseCase,flags,moves,phases,reasons,statuses}=MarketScreen;
  const filings={'1.01':'주요 계약 체결','1.02':'주요 계약 종료','1.03':'파산·법정관리','2.01':'인수·매각 완료','2.02':'실적 발표',
    '2.03':'채무 발생','2.05':'구조조정','2.06':'중요 자산 손상','3.01':'상장 유지 통지','3.02':'미등록 증권 판매',
    '4.01':'감사인 변경','4.02':'재무제표 신뢰 철회','5.02':'임원·이사 변동','5.07':'주주총회 표결','7.01':'공정공시','8.01':'기타 사건',
    miss:'목표 미달 반복',orders:'계약 잔액 감소',shortfall:'1년 내 상환과 현금 부족 가능성',scope:'장비 투자 범위 미확인',discrepancy:'같은 공시의 재무 수치 불일치'};
  const fields={growth:'성장',value:'가격',industry:'산업',edge:'수익성·경쟁력',balance:'재무',capital:'자본 배분'};
  const price=v=>num(v)?(v<0?'−':'')+'$'+Math.abs(v).toLocaleString('ko-KR',{minimumFractionDigits:2,maximumFractionDigits:Math.abs(v)<1?4:2}):'–';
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
    if (r.discrepancy) return '<p>원공시에서 연결 전체 금액과 사업부별 금액, 중단 사업과 전년도 재작성 여부를 확인하세요.</p>';
    const msgs=[];
    if (r.attention?.length) msgs.push('공시부터 확인하세요. '+r.attention.map(k=>pick(filings,k,'추가 확인')).join(' · '));
    const historical=r.reference;
    if (!unsafe(r)&&num(historical?.assumed)&&historical.assumed*4<historical.known)
      msgs.push(`비슷한 과거 기업 ${count(historical.known)}곳 중 ${count(historical.assumed)}곳만 기준 가정만큼 이익을 키웠습니다. 무성장일 때도 확인하세요.`);
    if (num(r.dilution)&&r.dilution>5) msgs.push(`주식 수가 ${percent(r.dilution)} 늘었습니다.${num(r.perShare)?' 주당 '+title(r)+'은 '+delta(r.perShare)+' 변했습니다.':' 직전 발행 조건을 확인하세요.'}`);
    if (r.model?.peak) msgs.push('업황 또는 이익률이 높아진 시점입니다. 동종 기업과의 수익성 격차가 절반으로 줄어드는 경우를 반영했습니다.');
    if (cash(r)) {
      if (r.capital?.fcf<0 && r.fcf>0) msgs.push('최근 네 분기는 잉여현금이 남았지만 이전 3개 연도 합계는 '+dollars(r.capital.fcf)+'입니다. 이번 개선이 반복되는지 확인하세요.');
      if (r.capital?.buyback>Math.max(0,r.capital?.fcf)) msgs.push('3개년 매입액이 같은 기간의 잉여현금을 넘었습니다. 매입 재원과 차입 변화를 함께 보세요.');
      if (r.acceleration<-10) msgs.push('직전 분기와 비교해 매출 증가율이 '+percent(-r.acceleration)+'p 낮아졌습니다.');
      if (!r.partial && r.runway>=0 && r.runway<24) msgs.push('현재 잉여현금 적자가 이어지면 현금은 약 '+r.runway.toFixed(1)+'개월분입니다. 만기와 신규 조달은 별도입니다.');
      if (r.partial==='noSales') msgs.push('매출이 공시에서 별도로 분리됐는지 확인하세요. 다음 사업 목표의 비용과 자금 조달 조건도 함께 보세요.');
      if (r.partial==='annualQuarter') msgs.push('주식 분할 내역과 최근 분기 가중평균 주식 수를 원 공시와 대조해야 합니다.');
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
      ${r.modern?'':`<p>${reason}</p>`}${!r.modern&&r.status==='candidate'&&!num(r.reference?.reached)?note('충분히 비슷한 과거 사례가 없어 성장 가정의 난이도는 판단하기 어렵습니다.'):''}`;
  }
  function history(r,esc) {
    const h=r.reference;
    if (!h || unsafe(r)) return '';
    const sample=`${esc(String(h.first))}~${esc(String(h.last))}년 재무가 비슷했던 다른 회사 ${count(h.n)}곳 중 ${count(h.known)}곳의 3년 뒤 공시를 확인했습니다. 처음 ${count(h.n)}곳 중 업종 코드 앞 두 자리가 같은 곳은 ${count(h.industry)}곳입니다.`;
    if (h.grade==='short') return panel('과거 사례 대조 · 표본 부족',`<p>${sample}</p><p>결과 20건 이상, 확인 비중 60% 이상일 때만 비교합니다.</p>`);
    const b=baseCase(r);
    const thesis=num(h.reached)&&b?.mode==='profit';
    const label=thesis?`과거 ${count(h.known)}곳 중 ${count(h.reached)}곳이 필요 성장 달성`:
      r.net<=0?`과거 ${count(h.known)}곳 중 ${count(h.positive)}곳이 흑자 전환`:'과거 비슷한 기업의 실제 성장';
    const cases=h.examples?.length?table('과거 실적 사례',['기업 번호','첫 공시','결과 공시','매출 연 성장','순이익 연 성장','100달러당 이익'],
      h.examples.map(e=>[esc(String(e.cik)),outside(source(e.cik,e.initial),String(e.year)+'년',esc),
        outside(source(e.cik,e.final),String(e.year+3)+'년',esc),delta(e.sales),num(e.income)?delta(e.income):e.positive?'흑자 전환':'0 이하',price(e.scale)])):'';
    return panel(label,`<p>${sample}</p>
      ${thesis?`<p>이 회사에 필요한 연 ${percent(b.need)} 성장률을 달성한 곳은 ${count(h.reached)}곳, 기준으로 가정한 연 ${percent(b.growth)}에 도달한 곳은 ${count(h.assumed)}곳이었습니다.</p>
        <p>결과가 없는 ${count(h.n-h.known)}곳이 모두 미달하거나 모두 달성했다고 가정하면 필요 성장 달성 비율은 ${percent(100*h.reached/h.n)}~${percent(100*(h.reached+h.n-h.known)/h.n)}입니다.</p>`:''}
      ${cells([['마지막 흑자',count(h.positive)+'곳'],['순이익 연 성장 중앙값',percent(h.median)],['매출 연 성장 중앙값',percent(h.sales)]])}
      <h4>처음과 나중의 실제 공시</h4>${cases}
      ${note('흑자 출발은 3년 순이익 배수가 낮은 곳·중간·높은 곳을, 적자 출발은 흑자 전환 여부별 사례를 보여 줍니다. 업종이 달라도 성장률·이익률·규모·자본 구조가 비슷하면 함께 비교합니다. 금융은 별도로 봅니다.')}
      ${note('가장 가까운 기업당 한 시점만 사용하며 미확인은 분리합니다. 과거 비율을 앞으로의 성공 확률로 볼 수 없습니다.')}
      <a class="ui-link" href="${MarketScreen.study}">가정과 실제 결과 대조하기</a>`);
  }
  function unitProfit(r) {
    const s=r.reference?.scale;
    if (unsafe(r)||!s) return '';
    const unit=s.unit==='equity'?'자기자본':'매출';
    const met=num(s.reached);
    const needed=price(s.need);
    const title=`지금 ${unit} 100달러당 3년 뒤 순이익 ${needed} 필요`;
    const intro=`<p>현재 주가의 ${unit} 배수 ${times(s.start)}와 3년 후 PER ${times(s.multiple)}, 연간 주식 수 증가 ${percent(s.dilution)}로 계산했습니다. 연 15%를 얻으려면 3년 뒤 최근 1년 순이익이 지금 ${unit} 100달러당 ${needed}에 도달해야 합니다.</p>`;
    const extra=met?`<p>비슷했던 다른 기업 ${count(s.n)}곳 중 3년 뒤 순이익을 대조한 ${count(s.known)}곳에서 <b>${count(s.reached)}곳이 이 기준을 넘거나 맞췄습니다.</b> ${count(s.negative)}곳은 손익분기 이하였습니다.</p>
      ${cells([['하위 25% 지점',price(s.q1)],['과거 중앙값',price(s.median)],['상위 25% 지점',price(s.q3)]])}
      ${num(s.sector?.reached)?`<p>같은 산업 코드 앞 두 자리로 좁히면 ${count(s.sector.n)}곳 중 ${count(s.sector.known)}곳을 확인했습니다. ${count(s.sector.reached)}곳이 달성했고 중앙값은 ${price(s.sector.median)}입니다.</p>`:
        `<p class="mk-warning">같은 산업 코드 앞 두 자리로 좁히면 확인된 기업이 ${count(s.sector?.known)}곳으로 5곳에 못 미칩니다. 산업별 비용 구조 차이가 클 수 있습니다.</p>`}
      ${note('표의 100달러는 출발 당시 금액입니다. 유사 기업은 산업이 달라도 실적·규모가 비슷하면 포함됩니다. 실제 가치평가에는 해당 기업의 이익률과 공급 계약을 확인하세요.')}
      ${note('확인된 기업의 3분의 1 이상이 달성하고 미확인을 포함해도 4분의 1 이상이면 가격 조건을 통과합니다. '+(s.supported?'이 조건을 충족했습니다.':'이 조건에 미달했습니다.'))}`:
      note(`${count(s.n)}곳 중 ${count(s.known)}곳을 확인했습니다. 20곳 이상과 60% 이상 확인 조건에 미달해 가격 판단은 보류합니다.`);
    return panel(title,intro+extra+note('주식 수나 최종 PER이 달라지면 필요한 순이익도 달라집니다. 과거 달성률을 미래의 주가 상승 확률로 해석하지 마세요.'));
  }
  function sustained(r) {
    if (!r.step || unsafe(r)) return '';
    const s=r.reference?.scale;
    const verdict={pass:'연속 성장과 가격 조건 통과',cash:'현금·부채 자료 확인 전',price:'과거 사례에 비해 필요한 이익이 높음',
      risk:'유동성·부채·보상·현금 여력 점검',unknown:'과거 사례나 동종 가격 자료 부족'};
    const message=num(s?.reached)?`현재 ${s.unit==='equity'?'자기자본':'매출'} $100당 3년 뒤 순이익 ${price(s.need)}가 필요합니다. 과거 유사 기업 ${count(s.known)}곳 중 ${count(s.reached)}곳이 달성했습니다.`:'';
    return `<div class="mk-thesis"><h4>${pick(verdict,r.step)}</h4>
      <p>직전 분기 ${delta(r.prior)} → 최근 ${delta(r.growth)} · 주당 ${title(r)} ${delta(r.perShare)}. ${message}</p>
      ${note('별도 검증 중인 조건입니다. '+(r.net<=0?'과거 3년 가격 검증에서 이 조건을 통과한 적자 출발 표본은 없었습니다. 흑자 전환이 늦어지면 배수 가정이 무너질 수 있습니다.':'기존 저평가 선별의 등급을 바꾸지 않습니다.'))}</div>`;
  }
  function scenarios(r) {
    const z=r.model,b=baseCase(r);
    if (unsafe(r)||!b) return '';
    const why=`${title(r)} 증가율은 최근 분기·직전 분기·최근 4분기 전년비의 중앙값을 바탕으로, 동종 추세를 점차 반영했습니다. ${z.rates.map(percentValue=>percent(percentValue)).join(' → ')} 순입니다.`;
    const names=['보수','기준','낙관'];
    if (b.mode==='margin') {
      const margins=z.cases.map((s,i)=>[names[i],percent(s.growth),percent(s.dilution),times(s.multiple),percent(s.needMargin,2)]);
      const hard=num(r.gross)&&r.gross>0&&b.needMargin>r.gross;
      return panel('흑자 전환에 필요한 순이익률',`<p>${why}</p>
        <p>연 15% 수익을 내려면 3년 뒤 주가가 ${price(b.target)}여야 합니다. 현재 이익으로 PER을 계산할 수 없어 매출과 희석, 최종 PER에 따라 필요한 순이익률을 역산합니다.</p>
        ${cells([['최근 4분기 순이익률',percent(r.netMargin)],['동종 순이익률 중앙값',percent(r.peer?.netMargin)],['기준 가정 필요 순이익률',percent(b.needMargin,2)]])}
        ${hard?`<p class="mk-warning">필요한 순이익률이 최근 분기 매출총이익률 ${percent(r.gross)}보다 높습니다. 현재 원가 구조가 유지되면 달성이 어렵습니다.</p>`:''}
        ${table('연 15% 수익에 필요한 순이익률',['가정','매출 성장','주식 수','최종 PER','필요 순이익률'],margins)}
        ${note('이익률은 필요한 수준입니다. 흑자로 전환할 시점과 확률은 아직 모릅니다. 3년 후 순이익률에 직접 양수를 입력하면 해당 가정의 가격과 수익률이 나옵니다.')}
        ${ReturnBridge.form({...b,margin:0})}`);
    }
    const c=z.cases.map((s,i)=>[names[i],percent(s.growth),percent(s.dilution),times(s.multiple),price(s.exit),delta(s.annual)]);
    const extra=[['이익 그대로',0]];
    if (num(r.reference?.guard)&&r.reference.guard<b.growth) extra.push(['과거 중앙값',r.reference.guard]);
    for (const [label,growth] of extra) {
      const test=ReturnBridge.project({...b,growth});
      if (test) c.push([label,percent(growth),percent(b.dilution),times(b.multiple),price(test.exit),delta(test.annual)]);
    }
    return panel('3년 뒤 주당 가치와 손실 가능성',`<p>${why}</p>
      ${num(z.capitalCap)?`<p data-bs-cap>순이익 추세로 계산한 연 ${percent(z.beforeCap)}에 자본 성장 한도 ${percent(z.capitalCap)}를 적용해 기준 가정을 연 ${percent(b.growth)}로 잡았습니다. 최근 자기자본 증가율 ${percent(r.bookGrowth)}와 ROE ${percent(r.roe)} 중 낮은 쪽을 상한으로 봅니다.</p>
        ${note('ROE가 유지되고 이익을 모두 유보한다고 가정합니다. 배당이나 충당금이 늘면 여력은 줄어듭니다. 연체율·부실채권·규제자본은 별도 확인이 필요합니다.')}`:''}
      ${cash(r)?`<p>최근 순이익률 ${percent(r.netMargin)}에서 3년 뒤 ${percent(z.margin)}로 바뀌는 가정입니다. 영업이익률과 동종 수익성을 반영했습니다.</p>`:''}
      ${table('3년 가격 시나리오',['가정','이익 성장','주식 수','최종 PER','3년 뒤','연 환산'],c)}
      ${cells([['기준 가정의 시작 적정가',price(b.present)],['보수 가정의 3년 변동',delta(z.cases[0].total)],['기준 가정의 3년 변동',delta(b.total)]])}
      ${note('적정가는 가정한 3년 뒤 가격을 연 15%로 할인한 값입니다. 보수·낙관에서는 연 성장률을 기준에서 ±10%p, 주식 수 증가는 ∓2%p, 최종 PER은 ±25% 바꿨습니다. 추가 비교는 이익 성장만 바꿉니다. 손실 폭은 더 커질 수 있습니다. 배당·환율·세금·수수료를 제외했습니다.')}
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
      list.map(x=>[`<a class="ui-link" href="${link(x.t)}/${x.cik}${r.modern?'':'/sic'}">${esc(x.t)}</a>`,delta(x.growth),times(x.pe),times(financial(r)?x.pb:x.ps),percent(financial(r)?x.roe:x.opMargin)]))}`:'';
    return panel('가격과 동종 기업',`<p>${esc(p.code)} 분류에서 본인을 제외한 ${count(p.n)}곳을 기준으로 삼았습니다. 지표마다 확인 가능한 표본만 남깁니다.</p>${ratios}
      ${note('현재 PER은 최근 4분기 순이익을 씁니다. 선행 PER은 주가가 맞고 전망이 있는 경우에만 표시하며 순위에는 쓰지 않습니다. 배수는 낮을수록, 현금 수익률은 높을수록 유리합니다.')}
      ${note(r.forwardSource==='conflict'?'두 전망치의 차이가 10%를 넘어 선행 PER 비교를 보류했습니다.':
        (r.forwardSource==='daily'?'대시보드 시세와 발행사를 같은 날짜로 대조했습니다. ':'')+
        '선행 PER 보조 출처는 <a class="ui-link" href="https://github.com/fcesterbics/Data_Stock" target="_blank" rel="noopener noreferrer">Stock Screener PRO ↗</a>입니다. 종가·회사명·시가총액을 대조했지만 개별 전망의 수정 시각과 회계기간은 다를 수 있습니다.')}
      ${peers}${note('분기 가중평균 주식 수와 종가로 추산한 시가총액 '+dollars(r.cap)+
        (num(r.marketDiff)?' · 별도 시가총액과 차이 '+delta(r.marketDiff):' · 별도 시가총액 미확인')+
        (r.rechecked?' · 과거 단위 경고가 있어 최근 5분기 EPS와 시가총액을 다시 대조했습니다.':''))}`);
  }
  function reconciliation(r) {
    if (!r.discrepancy) return '';
    const titles={quarter:'분기 매출',base:'전년 동기 매출',sales:'4분기 매출',net:'4분기 순이익',op:'4분기 영업이익',
      ocf:'4분기 영업현금',capex:'4분기 설비투자',fcf:'4분기 잉여현금'};
    return panel('두 자료의 금액이 다른 항목',table('동일 공시의 재무 수치',['항목','전 산업 자료','가치·성장 자료'],
      Object.entries(r.discrepancy).map(([k,v])=>[pick(titles,k),dollars(r[k]),dollars(v)]))+
      note('같은 기업 번호·결산일·접수번호를 대조했습니다. 차이가 100만 달러와 큰 쪽 절댓값의 2.5%를 모두 넘었습니다. 이후 표와 CSV의 수치는 전 산업 자료 기준이며 범위를 확인하기 전까지 선별을 보류합니다.'),true);
  }
  function incomplete(r) {
    if (!r.partial || r.discrepancy) return '';
    const b=r.burn;
    if (r.partial==='annualQuarter') return note('연간 공시에서 가져온 마지막 분기의 손익과 현금흐름은 같은 결산연도 네 분기 합계와 맞는 항목만 남겼습니다. 연평균 주식 수를 분기 수치로 대신 쓰지 않습니다.');
    if (!b || !cash(r)) return '';
    const months=x=>num(x)?x.toLocaleString('ko-KR',{minimumFractionDigits:1,maximumFractionDigits:1})+'개월':'–';
    const basis=b.basis==='fcf'?'잉여현금':b.basis==='ocf'?'영업현금':'현금흐름';
    return `<div data-m-burn>
      <h3>매출과 별도로 확인한 자금 여력</h3>
      ${cells([['현금',dollars(b.cash)],['단기투자자산',dollars(b.investments)],['최근 4분기 연구개발비',dollars(b.research)],
        ['최근 4분기 '+basis,dollars(b.current)],['현금만 쓸 때',months(b.months)],['단기투자 포함',months(b.withInvestments)]])}
      ${num(b.months)?note(`최근 4분기의 ${basis} 적자가 같은 속도로 이어진다는 가정입니다. 단기투자 포함은 장부가 전액을 현금화한 경우입니다. 원금 상환·신규 조달·추가 사업비는 제외했습니다. ${b.basis==='ocf'?'설비투자 미반영으로 실제보다 길게 보일 수 있습니다.':''}`):
        note(!num(b.current)||!num(b.cash)?'현금 잔액과 4분기 현금흐름이 모두 확인돼야 기간을 계산합니다.':'현금흐름이 0 이상이라 소진 기간을 계산하지 않습니다.')}
      </div>`;
  }
  function funding(r) {
    if (r.discrepancy) return '';
    if (!cash(r)) return '';
    const z=r.funding || {};
    if (!num(z.near) && !num(z.service)) return note('1년 안에 갚을 원금과 이자 부담을 확인할 자료가 부족합니다.');
    const capable=num(z.base)&&num(z.stress);
    return `<div data-m-funding><h4>1년 안에 갚을 빚과 현금 여력</h4>${cells([
      ['확인한 상환 원금',dollars(z.near)],['현금 / 원금',times(z.cover)],['영업이익 / 이자비용',times(z.service)],
      ...(capable?[['원금 상환 직후 현금',dollars(z.available)],['1년 후 잔액 가정',dollars(z.base)],['현금 유입 악화 시',dollars(z.stress)]]:[])
    ])}${capable?`<p class="${z.base<0||z.stress<0?'mk-warning':'mk-caption'}">
      ${z.base<0?`최근 1년의 잉여현금이 반복되면 ${dollars(-z.base)}가 부족합니다. 만기 연장과 추가 자금 조달 여부를 확인하세요.`:
        z.stress<0?`기본 가정에서는 원금을 갚을 수 있지만 영업현금이 악화되면 ${dollars(-z.stress)}가 부족합니다.`:
        '두 가정 모두 계산상 현금이 남습니다. 상환 일정과 실제 가용 현금을 확인하세요.'}
      ${num(z.months)?`원금을 먼저 떼어 두면 최근의 현금 소진 속도로 약 ${z.months.toFixed(1)}개월분이 남습니다.`:''}</p>
      ${note(`현재 현금에 최근 4분기 잉여현금을 더하고 확인한 원금을 뺐습니다. 악화 가정은 설비투자를 유지하고 영업현금이 절댓값의 ${count(z.shock)}%만큼 줄어드는 경우입니다. 단기투자자산·배당·자사주 매입·추가 차입을 제외합니다.`)}
      ${num(z.withInvestments)?note(`단기투자자산 ${dollars(z.investments)}를 장부가로 전액 현금화할 경우 악화 가정의 잔액은 ${dollars(z.withInvestments)}입니다.`):''}`:
      note('상환 원금, 현금과 4분기 현금흐름이 모두 있어야 1년 후 잔액을 계산합니다.')}
      ${note(`단기 금융부채 ${num(z.current)?dollars(z.current):'미확인'} · 1년 내 만기 예정 원금 ${num(z.due)?dollars(z.due):'미확인'}. 두 항목은 겹칠 수 있어 확인한 값 중 큰 쪽을 씁니다. 실제 만기 금액이 더 클 수 있습니다.`)}</div>`;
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
      ])+funding(r)+`<h4>최근 분기별 실적</h4>${table('분기별 실적',['결산','매출',...(ops?['영업이익']:[]),'순이익',...(ops?['잉여현금']:[]),'희석주식 수'],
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

  function hypotheses(r,data,esc) {
    const names=new Set(r.evidence?.themes || []);
    const sectors=(data.sectors || []).filter(x=>names.has(x.name));
    return sectors.map(s=>{
      const group=data.sectorDemand?.day===data.reviewDay?data.sectorDemand?.groups?.[s.name]:null;
      const a=group?.breadth;
      const measured=num(a?.gap)?`<p>${iso(a.start)}~${iso(a.end)} 조사 기업 중 선수 대금을 대조한 ${count(a.advances)}곳에서 ${count(a.ahead)}곳은 선수 대금이 매출보다 빨리 늘었습니다. 증가율 차이 중앙값은 ${points(a.gap)}입니다.</p>`:'';
      return `<div class="mk-thesis"><h4>${esc(s.name)} · 산업 가설</h4>
        <p>${esc(s.demand)} <b>현재 병목</b>　${esc(s.now)}</p>
        ${measured}
        <p><b>확인할 점</b>　${esc(group?.test || s.study)}</p>
        <p><b>반대 근거</b>　${esc(group?.stop || s.risk)}</p>
        <a class="ui-link" href="#opportunities/explore/value/theme/${encodeURIComponent(s.name)}">관련 기업 비교 →</a></div>`;
    }).join('');
  }
  function pulse(r,book,esc,csvBtn) {
    const s=r.pulse?.peers;
    if (!s) return '';
    const {cycles,flowType,study}=MarketScreen;
    const peer=`<h4>같은 업종의 1년 실적 · ${pick(cycles,s.phase)}</h4>
      <p>자기 회사를 제외한 ${count(s.total)}곳 중 ${count(s.n)}곳을 비교했습니다. ${num(s.median)?
        `${count(s.growing)}곳의 ${title(r)}이 늘었고 증가율 중앙값은 ${delta(s.median)}입니다.`:'비교할 자료가 부족합니다.'}</p>
      ${note('업종 코드 앞 두 자리와 회계 유형이 같은 기업의 최근 4분기 합계를 그 전 4분기와 비교합니다. 금융은 직전 연간 순이익이 양수인 기업을 봅니다. 주가가 없는 기업도 포함합니다.')}`;
    const c=book.channels?.[r.pulse.driver];
    if (!c || c.phase!==r.pulse.phase) return peer;
    const field=flowType(c);
    const titleLine=`<h4 data-m-flow>구매 업종의 ${field} · ${pick(cycles,c.phase)}</h4>
      <p>${esc(c.source)} → ${esc(c.target)}</p>`;
    const caution=note(`업종 코드로 연결한 가설입니다. ${field} 증가를 이 회사의 수주로 보지 않습니다. <a class="ui-link" href="${study}/demand">과거에 통했는지 확인 →</a>`);
    if (!c.members?.length) return peer+titleLine+`<p>${count(c.total)}곳 중 ${count(c.n)}곳만 비교해 추세 판단을 보류했습니다.</p>`+caution;
    return peer+titleLine+buyerDetails(c,r,book,esc,csvBtn)+caution;
  }
  function buyerDetails(c,r,book,esc,csvBtn) {
    const field=MarketScreen.flowType(c),samples=c.members.slice(0,5);
    const exportRows=csvBtn('mk-flow',['기준일','구매 업종','지표','종목','CIK','결산일','접수일','최근 4분기 USD','이전 4분기 USD','증가율 %','공시'],
      c.members.map(x=>[book.asof,c.source,field,x.t,x.cik,x.end,x.filed,x.now,x.prior,x.growth,source(x.cik,x.acc)]),'buyer-industry-'+r.t);
    return cells([['비교 / 전체',count(c.n)+' / '+count(c.total)],['증가한 기업',count(c.growing)+'곳'],['기업별 증가율 중앙값',delta(c.median)],
        [field+' 합계 변화',delta(c.overall)],['직전 최대 기업 비중',percent(c.largest)],['자체 매출 4분기 변화',delta(r.annual)]])+
      `<p>${iso(c.first)}${c.first===c.last?'':'~'+iso(c.last)} 결산 합계 ${dollars(c.prior)} → ${dollars(c.amount)}. ${c.largest>=40?'한 회사의 비중이 커서 합계와 중앙값을 함께 보세요.':''}</p>
        <div class="mk-tools mk-count"><span>직전 ${field} 상위 ${count(samples.length)}곳</span>${exportRows}</div>`+
      table('구매 업종 기업별 근거',['공시','최근 4분기','직전 4분기','증가율','접수일'],samples.map(x=>[
        outside(source(x.cik,x.acc),x.t,esc),dollars(x.now),dollars(x.prior),delta(x.growth),iso(x.filed)]));
  }
  function industry(r,book,esc,data,csvBtn) {
    const e=r.evidence || {}, p=r.peer || {}, d=book.demand?.[r.industry];
    const order=r.modern&&!r.business.contract?null:e.order;
    const summary=r.modern?r.business.mix:e.division;
    const margin=cash(r);
    const current=r.modern?BusinessCompany.demand(r,book,esc,csvBtn):
      `<p>${esc(r.sic==='6199'?'혼합 업종':r.industry)} · SIC ${esc(r.sic)}${e.themes?.length?' · '+e.themes.map(esc).join(' / '):''}</p>`;
    const peerOk=!unsafe(r)&&!['broad','peers'].includes(r.reason)&&num(p.n);
    const peerFacts=peerOk?[['동종 '+title(r)+' 성장',delta(p.growth)],['동종 성장 기업 비율',percent(p.breadth)],['동종 성장률 변화',points(p.change)]]:[];
    if (margin) peerFacts.push(['재고 전년비',delta(r.inventory)],['매출채권 전년비',delta(r.receivables)],['연구개발비 4분기',dollars(r.research)]);
    const views=peerFacts.length?cells(peerFacts):'';
    const receipt=order?`<p>${iso(order.end)} 남은 계약 이행액 ${dollars(order.now)} · 전년비 ${delta(order.rate)}. ${outside(source(r.cik,order.acc),'공시',esc)}</p>`:
      '<p>이 기업의 남은 계약 이행액은 같은 기준으로 대조하지 못했습니다.</p>';
    const group=!r.modern&&d&&margin&&peerOk?`<p>${esc(r.industry)}의 별도 산업 조사에서 계약 자료가 있는 ${count(d.n)}곳 중 ${count(d.ahead)}곳의 계약 증가율이 매출 증가율을 앞섰습니다. 결산 ${iso(d.start)}~${iso(d.end)} 기준입니다.</p>`:'';
    const parts=summary?`<h4>${esc(summary.axis || '사업')} · 성장 기여</h4>${table('부문별 성장',['구분','매출 비중','성장','기여'],
      summary.lines.map(a=>[esc(a.name),percent(a.weight),delta(a.growth),points(a.points)]))}`:'';
    const issuer=SectorDemand.create({esc,csvBtn}).company({t:r.t,cik:r.cik},data);
    const themes=hypotheses(r,data,esc);
    return panel('산업 수요와 사업 경쟁력',current+issuer+views+(margin?receipt+group:'')+pulse(r,book,esc,csvBtn)+parts+themes+
      note('계약 잔액이 곧바로 매출이 되지는 않습니다. 성장과 수익성은 경쟁우위의 간접 근거입니다. 산업 가설은 해당 기업의 수주나 공급 관계를 입증하지 않습니다. 고객 집중도와 대체 기술은 원문에서 확인하세요.'));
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

  function mount(host,original,book,d,{esc,icon,saved,toggle,csvBtn,modern=false,back=base}) {
    const r=modern?BusinessCompany.view(original,book.business.catalog):original;
    const m=d.marketResearch, t=r.t;
    const tracked=d.watchResearch?.items?.[t];
    const watching=tracked?.ticker===t && tracked.cik===r.cik && tracked.market==='us' && !tracked.conflict;
    const action=watching?`<a class="ui-link" href="#stocks/${t}/research">관심기업 보고서 ${icon('right',14)}</a>`:
      tracked?'':`<a class="ui-link" href="#stocks/add/${t}">${icon('plus',15)} 관심기업 추가</a>`;
    const hold=unsafe(r);
    const entry=`<div class="mk-tools mk-back">
       <a class="ui-link" href="${back}">${icon('back',16)} 발굴 목록</a>
       <div class="mk-tools">${action}<button class="btn small" type="button" data-m-save></button></div></div>`;
    const state=modern?BusinessCompany.heading(r,book,esc):`<div class="mk-heading"><div><h2>${esc(t)} <span class="mk-name">${esc(r.name)}</span></h2>
      <p>${esc(r.sic==='6199'?'혼합 업종 · SIC 6199':r.industry)} · ${iso(r.end)} 결산 · ${iso(book.asof)} 종가</p></div>
      <b class="mk-badge">${pick(statuses,r.status)}${r.slot?' · 추적 '+r.slot:''}</b></div>`;
    const baseFigures=cells([['기준 종가',r.reason==='identity'?'대조 전':price(r.price)],[title(r)+' 전년비',r.discrepancy?'대조 전':delta(r.growth)],
      hold||modern&&!r.peer?['주식 수 변화',delta(r.dilution)]:['현재 / 동종 PER',times(r.pe)+' / '+times(r.peer?.pe)],
      cash(r)?['최근 4분기 잉여현금',r.discrepancy?'대조 전':dollars(r.fcf)]:['자기자본이익률',percent(r.roe)]]);
    const rows=(r.q||[]).map(v=>[r.t,r.cik,r.url,...v,r.discrepancy?'같은 공시의 금액 차이로 보류':pick(reasons,r.partial),...(v[0]===r.end&&!r.discrepancy?
      [r.equipment,r.cash,r.funding?.near,r.funding?.base,r.funding?.stress,r.funding?.shock,
        r.burn?.investments,r.burn?.research,r.burn?.basis,r.burn?.current,r.burn?.months,r.burn?.withInvestments]:Array(12).fill(null))]);
    const download=csvBtn('mk-company',['종목','CIK','최근 공시','결산','매출 USD','영업이익 USD','순이익 USD','잉여현금 USD','분기 희석주식 수',
      '재무 수치 점검','별도 장비 지출 포함 USD','보유 현금 USD','확인한 1년 내 원금 USD','1년 잔액 가정 USD','악화 가정 USD','영업현금 악화 폭 %',
      '단기투자자산 USD','4분기 연구개발비 USD','소진 기준','기준 현금흐름 USD','현금만 개월','단기투자 포함 개월'],rows,'financials-'+r.t);
    const detail=r.evidence?.acc===r.acc?`<a class="ui-link" href="#opportunities/explore/value/${t}">가치·성장 원자료 ${icon('right',15)}</a>`:'';
    const alternate=m.business?`<a class="ui-link" href="${link(t)}/${r.cik}${modern?'/sic':''}">${modern?'기존 SIC 기준으로 보기':'사업별 기준으로 보기'} →</a>`:'';
    host.innerHTML=`${entry}<div class="od-pane mk-block mk-issuer">${!modern&&m.business?'<p class="mk-caption">기존 선별 · SEC 업종코드 기준</p>':''}${state}
      ${m.failed||m.lag?'<p class="mk-warning">새 자료가 지연되어 마지막 가격일 기준으로 표시합니다.</p>':''}
      ${modern?BusinessCompany.disclosure(r,book,esc,outside):''}
      ${baseFigures}${num(r.equipment)?note(`최근 분기 별도 장비 지출 ${dollars(r.equipment)}를 설비투자에 포함했습니다. 금융부채는 대체 자료의 범위가 달라 표시를 보류합니다.`):''}
      ${r.equipmentPending?'<p class="mk-warning">장비 지출 범위를 대조하지 못해 설비투자·잉여현금과 금융부채 표시를 보류합니다.</p>':''}
      ${modern?BusinessCompany.checks(r):''}
      ${!modern||baseCase(r)?.mode==='profit'?`<div class="mk-signal">${verdict(r)}</div>`:''}${sustained(r)}${incomplete(r)}
      <h3>다음에 확인할 점</h3>${review(r)}
      <div class="mk-tools mk-actions">${outside(r.url,'SEC 공시 '+iso(r.filed),esc)}${detail}${download}${alternate}</div></div>
      ${modern?BusinessCompany.limited(r,book,esc):''}
      ${r.recovery?panel('흑자 전 점검과 실패 사례',MarketRecovery.conditions(r)+`<a class="ui-link" href="${MarketScreen.study}/recovery">같은 단계에서 상승·하락한 기업 보기 →</a>`):''}
      ${reconciliation(r)}${unitProfit(r)}${scenarios(r)}${history(r,esc)}${prices(r,book,esc)}${statements(r)}${industry(r,book,esc,d,csvBtn)}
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
  return {mount,review,source,verdict,table,cells,panel,note,price,filings,buyerDetails};
})();
if (typeof module!=='undefined') module.exports=MarketCompany;
