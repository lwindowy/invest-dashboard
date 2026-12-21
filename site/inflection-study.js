'use strict';
const InflectionStudy = (() => {
  const labels={narrow:'영업적자 축소',turn:'영업흑자 전환',leverage:'수익성 개선',scale:'고성장 유지',mix:'사업 전환'};
  // This cohort includes misses. Only series observed by the review date can
  // contribute, and the 3-year outcome stays hidden in both table and download.
  function forward(history,day) {
    const totals={both:0,growth:0,early:0,neither:0};
    let reviewed=0, later=0, due=0, known=0, doubled=0, initialWins=0, laterWins=0;
    const rows=[];
    const asOf=x=>x?.day<=day?x:null;
    for (const [cik,r] of Object.entries(history?.firstLook||{})) {
      if (!asOf(r)) continue;
      const id=r.growth?(r.signal?'both':'growth'):(r.signal?'early':'neither');
      totals[id]++;
      const revisit=id==='neither'?asOf(history.firstReturn?.[cik]):null;
      const next=revisit?asOf(history.firstDetection?.[cik]):null;
      if (revisit) reviewed++;
      if (next) later++;
      const ready=r.due<=day;
      if (ready) due++;
      const raw=ready?asOf(history.thirdYear?.[cik]):null;
      const after=Number.isFinite(raw?.op)&&Number.isFinite(raw?.sales)&&raw.sales>=0?raw:null;
      const hit=after&&after.sales>=2*r.sales&&after.op>0;
      if (after) known++;
      if (hit) {
        doubled++;
        if (id!=='neither') initialWins++;
        else if (next) laterWins++;
      }
      rows.push([cik,r.ticker,r.sic,r.day,r.end,r.tag,r.acc,r.sales,r.base,r.prior,r.op,r.old,
        +r.growth,labels[r.signal]||'없음',revisit?.day,revisit?.acc,next?.day,next?.ticker,next?.acc,
        next?+next.growth:null,labels[next?.signal],r.due,after?.day,after?.acc,after?.end,after?.sales,
        after?.op,!ready?'관찰 중':!after?'미확인':hit?'충족':'미달']);
    }
    return {totals,reviewed,later,due,known,doubled,initialWins,laterWins,rows};
  }

  function bind(root) {
    root.querySelectorAll('[data-path-study]').forEach(box=>{
      const pick=box.querySelector('[data-path-start]');
      const horizon=box.querySelector('[data-path-horizon]');
      function update() {
        const hasLong=!!box.querySelector(`[data-path-for="${pick.value}-156"]`);
        horizon.querySelector('[value="156"]').disabled=!hasLong;
        if (!hasLong) horizon.value='52';
        box.querySelectorAll('[data-path-for]').forEach(x=>{
          x.hidden=x.dataset.pathFor!==pick.value+'-'+horizon.value;
        });
      }
      pick.onchange=update;
      horizon.onchange=update;
      update();
    });
  }

  function render(g,history,{esc,fmt,pct,mult,usd,external,csvBtn}) {
    const s=g.replay;
    if (!s?.comparisons || !s.examples) return '';
    const doc=(r,acc,title)=>external(`https://www.sec.gov/Archives/edgar/data/${r.cik}/${acc.replace(/-/g,'')}/${acc}-index.html`,title);
    const rate=x=>x.covered?pct(100*x.wins/x.covered):'미확인';
    const head=cols=>`<thead><tr>${cols.map(c=>`<th scope="col">${c}</th>`).join('')}</tr></thead>`;
    const interval=x=>x.bounds?.low!=null?`${pct(x.bounds.low,'%p')}~${pct(x.bounds.high,'%p')}`:'미확인';
    function longStudy(study) {
      if (!study?.periods?.length) return '';
      const names=['전체','초기 변화','변화 없음','초기 변화 + 재무 8개','재무와 가격까지 충족'];
      const states={close:'종가',cash:'현금 인수 가정',cancel:'소각 가정',absent:'시세 없음',filing:'후속 공시 누락',basis:'주식 수 기준 불일치',identity:'종목 식별 불가',conflict:'처리 충돌',jump:'가격 급변',interrupted:'중간 종가 누락'};
      const periods=study.periods.map(p=>{
        const cases=p.rows.filter(r=>r.status==='cash'||r.status==='cancel');
        const signal=p.stats[1];
        const query=r=>'https://www.sec.gov/edgar/search/#/dateRange=custom&ciks='+String(r.cik).padStart(10,'0')+'&startdt='+p.start+'&enddt='+p.end+'&forms=8-K';
        const values=p.rows.map(r=>[p.start,p.end,r.t,r.cik,r.sic,r.acc,labels[r.signal]||'없음',+r.quality,+r.clue,r.entry,states[r.status],r.final,r.gain,p.spy,r.drawdown,r.stop,r.event,r.reason,r.chain?.join(' / '),r.event?query(r):'']);
        return `<section><h4>${esc(p.start)} → ${esc(p.end)} · SPY ${pct(p.spy)}</h4>
        <p>${p.pool}곳 중 시작 종가가 있는 ${p.stats[0].total}곳을 추적했습니다. 초기 변화 ${signal.total}곳 중 ${signal.known}곳의 결과를 계산했고, 이 중 ${signal.losses}곳은 손실입니다.</p>
        <table class="rb-data"><caption>156주 가격 수익률 · 중앙값 비교</caption>${head(['진입 조건','계산 / 전체','종가만','상폐 가정 포함','SPY 초과'])}
        <tbody>${p.stats.map((x,i)=>`<tr><th scope="row">${names[i]}</th><td>${x.known} / ${x.total}</td><td>${x.survivors==null?'—':pct(x.survivors)}</td><td>${x.median==null?'—':pct(x.median)}</td><td>${x.known?x.beats+'곳':'—'}</td></tr>`).join('')}</tbody></table>
        <p>초기 변화 기업에 상장 종료 ${signal.exits}건을 포함했습니다. 미확인 ${signal.total-signal.known}곳이 모두 SPY에 뒤지거나 모두 앞선다면 초과 비율은 ${pct(signal.low)} ~ ${pct(signal.high)}입니다.</p>
        <p>월별 관측 최대 낙폭의 중앙값은 초기 변화 기업 ${pct(signal.drawdown)}, 같은 기간 SPY의 최대 낙폭은 ${pct(p.spyDrawdown)}입니다.</p>
        <small>계산된 초기 변화 기업의 동일 금액 투자 평균 ${pct(signal.mean)} · 미확인 기업을 모두 전액 손실로 가정한 전체 평균 ${pct(signal.floor)}. 실측치와 가정을 구분하세요.</small>
        <p>전체 미확인 사유 · ${Object.entries(p.missing).map(([k,n])=>states[k]+' '+n+'곳').join(' · ')}</p>
        <details><summary>현금 인수와 소각 가정 ${cases.length}건</summary>
        <small>인수 대가와 소각은 수기 입력 가정입니다. 종목을 누르면 해당 기간 SEC 공시 검색이 열립니다. 실제 지급액과 분배금은 원문 대조가 필요합니다.</small>
        <table class="rb-data"><caption>주당 달러 · 초기 변화 여부와 정산 가정</caption>${head(['종목','초기 변화','진입','정산','수익률'])}
        <tbody>${cases.map(r=>`<tr><th scope="row">${external(query(r),r.t)}<br>${esc(r.reason)}</th><td>${esc(labels[r.signal]||'없음')}</td><td>${fmt(r.entry,3)}</td><td>${fmt(r.final,2)}</td><td>${pct(r.gain)}</td></tr>`).join('')}</tbody></table></details>
        <p>${external(study.source+'/'+p.start+'.json','시작 종가')} · ${external(study.source+'/'+p.end+'.json','종료 종가')}　${csvBtn('exits-'+p.start,['시작','종료','종목','CIK','업종','공시','초기 변화','재무 8개','가격 충족','진입가','처리','종가 또는 가정','등락률','SPY','월별 최대 낙폭','추적 중단일','처리일 가정','처리 내용','연도별 공시','처리 원문 검색'],values,'cohort-'+p.start)}</p></section>`;
      }).join('');
      return `<details id="rb-exits"><summary>3년 투자 성과 · 상장폐지와 인수까지 고려하면</summary>
      <p class="ig-warning">현금 인수와 주식 소각을 가정한 민감도 분석입니다. 두 기간은 겹치고, 최종 가격 조건까지 통과한 기업은 두 시점 모두 없습니다. 이 결과만으로 투자 전략의 우위를 판단할 수 없습니다.</p>
      <p>2023년 3월 종목 목록과 당시 공개된 분기보고서에서 기업을 먼저 정했습니다. 매년 같은 기업·종목과 전년 비교 주식 수가 일치하는지 확인했습니다. 현금 인수는 무이자 보유, 기존 주식 소각은 회수액 0달러로 가정합니다. 종가가 사라졌다는 이유만으로 전액 손실 처리하지 않습니다.</p>
      <small>배당·수수료·세금 제외. 회수액 0달러 가정 외에는 월별 관측 가격이 직전의 4배 이상 또는 ¼ 이하이거나 중간 가격이 빠지면 계산을 보류합니다. 실제 급등락도 빠질 수 있고 주식 교환, 종목 변경과 일부 분할은 남아 있습니다. 월중 저점은 반영하지 않습니다. 초기 변화 신호와 최종 가격 통과를 구분하고 미확인 비율을 함께 보세요.</small>
      ${periods}</details>`;
    }
    function capture(c) {
      if (!c?.groups || !c.later || !c.rechecked) return '';
      const keys=[['both','두 조건 모두'],['growth','기존만'],['early','초기만'],['neither','둘 다 없음']];
      const periods=[[c.groups,'전체'],[c.before2020,'~2019년'],[c.from2020,'2020년~']];
      const count=(g,k)=>keys.reduce((total,[id])=>total+g[id][k],0);
      const num=x=>fmt(x,0);
      const part=(n,total)=>total?pct(100*n/total):'미확인';
      const all=c.groups, found=count(all,'doubled'), seen=count(all,'known');
      const union=found-all.neither.doubled;
      const lines=[
        ['기존 성장',all.both.doubled+all.growth.doubled],
        ['초기 변화',all.both.doubled+all.early.doubled],
        ['둘 중 하나',union],
        ['1년 더 관찰',union+c.later.doubled]
      ];
      const bars=lines.map(([label,n])=>`<div><span>${label}</span>
        <span aria-hidden="true"><i style="width:${found?100*n/found:0}%"></i></span>
        <b>${num(n)}곳 · ${part(n,found)}</b></div>`).join('');
      const records=periods.flatMap(([g,name])=>keys.map(([key,label])=>{
        const r=g[key];
        return [name,label,r.n,r.known,r.n-r.known,r.doubled,r.declines];
      }));
      return `<details data-history-capture class="rb-sensitivity"><summary>3년 뒤 매출 두 배와 영업흑자를 달성한 기업을 얼마나 일찍 찾았나?</summary>
        <p>회사별로 두 검사를 처음 비교할 수 있는 분기를 골랐습니다. 3년 뒤 같은 분기의 <b>매출이 두 배 이상이고 영업흑자</b>인 ${num(found)}곳 중 첫 비교에서 어느 한 조건이라도 충족한 곳은 ${num(union)}곳입니다.</p>
        <div class="rb-capture">${bars}</div>
        <small>각 행은 ${num(found)}곳 중 포착한 비율입니다. 마지막 행에는 처음 놓친 ${num(all.neither.doubled)}곳 중 365일 안에 같은 매출 항목의 후속 공시로 찾은 ${num(c.later.doubled)}곳을 더했습니다.</small>
        <table class="rb-data"><caption>첫 비교 결과별로 3년 뒤 매출 두 배와 영업흑자를 달성한 비율</caption>
          ${head(['첫 비교','전체','추적','충족','충족률'])}
          <tbody>${keys.map(([id,label])=>{const x=all[id];return `<tr><th scope="row">${label}</th>
            <td>${num(x.n)}</td><td>${num(x.known)}</td><td>${num(x.doubled)}</td><td>${part(x.doubled,x.known)}</td></tr>`;}).join('')}</tbody></table>
        <p>처음 어느 조건도 충족하지 못한 ${num(all.neither.n)}곳 중 1년 내 후속 공시가 있는 곳은 ${num(c.rechecked.n)}곳입니다. 새로 신호가 뜬 ${num(c.later.n)}곳 중 ${num(c.later.known)}곳은 3년 뒤까지 추적했습니다. 이 중 ${num(c.later.doubled)}곳이 기준을 충족했고 ${num(c.later.declines)}곳은 처음보다 매출이 줄었습니다.</p>
        <small>${esc(c.through)}까지의 결산 중 두 기간 성장률과 영업손익이 확인된 첫 분기를 사용합니다. 총 ${num(count(all,'n'))}곳 중 ${num(seen)}곳을 추적했고 ${num(count(all,'n')-seen)}곳은 후속 수치가 없어 충족률에서 제외했습니다. 가격·경영진·제품 구성은 반영하지 않았습니다. 매출이 두 배가 돼도 투자 수익률은 다를 수 있습니다.</small>
        ${csvBtn('inflection-capture',['첫 비교 연도','첫 비교','기업 수','3년 추적','미확인','3년 뒤 매출 2배와 영업흑자','매출 감소'],records,'early-capture')}
        </details>`;
    }
    const additional=s.similar?.length?`<details class="rb-sensitivity"><summary>비교 조건을 바꿔도 결과가 같을까?</summary>
      <table class="rb-data"><caption>두 집단 모두 후속 실적이 있는 경우</caption>
        ${head(['비교','기간','추적 쌍','신호 충족률','비교 충족률'])}
        <tbody>${[['기본',s.comparisons],['유사 성장',s.similar],['재무 8개',s.quality||[]]].map(([label,data])=>data.map(x=>`<tr><th scope="row">${label}</th>
          <td>${x.years}년</td><td>${x.signal.covered}</td><td>${rate(x.signal)}</td><td>${rate(x.control)}</td></tr>`).join('')).join('')}</tbody></table>
      <p>유사 성장은 분기 성장률 차이 10%p 이내, 영업이익 흑자 여부 일치, 영업이익률 차이 15%p 이내를 추가했습니다.</p>
      ${s.quality?.length?`<p>재무 8개는 ${esc(s.cashStart)}~${esc(s.cashEnd)}에 추가로 구한 현금흐름 자료를 활용해 여덟 조건을 모두 충족한 첫 신호를 기본 비교 방식으로 대조했습니다. ${external(s.cashSource,'SEC 보완 자료')}의 기간과 기업이 달라 다른 행과 단순 비교하기 어렵습니다.</p>`:''}
      <table class="rb-data"><caption>기본 비교에서 첫 신호 시기를 나눠 검토</caption>
        ${head(['접수연도','기간','추적 쌍','신호 충족률','비교 충족률'])}
        <tbody>${s.comparisons.map(x=>[['~2019',x.before2020],['2020~',x.from2020]].map(([when,k])=>`<tr><th scope="row">${when}</th><td>${x.years}년</td><td>${k.signal.covered}</td><td>${rate(k.signal)}</td><td>${rate(k.control)}</td></tr>`).join('')).join('')}</tbody></table>
      <p>모든 짝에서 빠진 결과를 한쪽에 가장 유리하게, 반대쪽에 가장 불리하게 놓으면 충족률 차이는 1년 ${interval(s.comparisons[0])}, 3년 ${interval(s.comparisons[1])}입니다. 관측된 실적은 바꾸지 않았습니다.</p>
      <small>이는 누락이 미치는 영향을 알기 위한 최악·최선의 범위입니다. 통계적 신뢰구간이나 미래 수익률이 아닙니다.</small></details>`:'';
    function multiple(w) {
      if (!w?.rows?.length) return '';
      const all=w.all, first=w.first, strict=w.profitable;
      const passed=w.rows.filter(x=>x.clue);
      const tallies=[['가격 충족',all.passing],['미달',all.other],['한 곳 제외해도 유지',all.stable],
        ['첫 관측만 · 충족',first.passing],['첫 관측만 · 미달',first.other],
        ['흑자 비교사 · 충족',strict.passing],['흑자 비교사 · 미달',strict.other]];
      const result=v=>v.after?(v.after.success?'충족':'미달'):'미확인';
      const clue=x=>({stable:'한 곳 제외해도 유지',sensitive:'한 곳 제외 시 민감',small:'제외 표본 부족',below:'미달'})[x]||'미확인';
      const reasons={filing:'후속 공시 미확인',identity:'기업·코드 불일치',basis:'비교 주식 수 미일치',close:'종가 미확인'};
      const mark=v=>Number.isFinite(v)?pct(v):'—';
      const ms=w.markets;
      const prices=ms?`<p class="rb-study-note">52주 뒤 주가는 어떻게 됐을까요? 가격 조건을 충족하고 주가를 확인한 ${ms.passing.known}건 중 ${ms.passing.losses}건은 하락했고, ${ms.passing.beats}건은 같은 기간 S&amp;P 500을 추종하는 SPY를 앞섰습니다.</p>
        <table class="rb-data"><caption>가격 조건 통과 사례 · 52주 종가 변화</caption>
        ${head(['기업','시작가($)','종료가($)','주가 변화','SPY 변화'])}
        <tbody>${passed.map(({t,market:x})=>`<tr><th scope="row">${esc(t)}</th><td>${fmt(x.startPrice,2)}</td><td>${Number.isFinite(x.endPrice)?fmt(x.endPrice,2):'—'}</td><td>${mark(x.gain)}</td><td>${mark(x.spy)}</td></tr>`).join('')}</tbody></table>
        <table class="rb-data"><caption>52주 등락률 중앙값과 SPY를 앞선 횟수</caption>
        ${head(['구분','대상','추적','중앙값','SPY 상회'])}
        <tbody>${[['충족',ms.passing],['미달',ms.other],['같은 날 미달',ms.sameDate],['첫 관측 충족',ms.firstPassing],['첫 관측 미달',ms.firstOther]].map(([k,v])=>`<tr><th scope="row">${k}</th><td>${v.total}</td><td>${v.known}</td><td>${mark(v.median)}</td><td>${v.beats}</td></tr>`).join('')}</tbody></table>
        <p>‘같은 날 미달’은 충족 기업이 있는 날에 가격 조건을 충족하지 않은 기업입니다. ‘첫 관측’은 기업별로 가격을 처음 비교할 수 있었던 시점입니다. 성과를 보기 전에 정한 표본에서 누락도 함께 셉니다.</p>
        <small>후속 공시의 회사 번호와 종목 코드, 전년 비교 열의 기본 주식 수가 원래 공시와 일치하고 양쪽 종가가 있는 건만 계산합니다. 상장폐지·합병·분할 처리가 불완전하고 배당·비용·환율을 제외합니다. 표본이 반복되며 투자 전략의 수익률로 볼 수 없습니다. 미달 집단의 미확인 사유는 ${Object.entries(ms.other.missing).map(([k,n])=>`${reasons[k]} ${n}건`).join(', ')||'없음'}입니다.</small>`:'';
      const csv=w.rows.map(x=>[x.asof,x.quote,x.t,x.cik,x.end,x.filed,x.acc,x.annual,x.ps,x.peerPS,x.gap,x.cash,x.peerCash,
        x.owner,x.peers.join(' '),x.clue?clue(x.clue):'미달',x.profitable.join(' '),clue(x.strict),x.after?.rate,result(x),x.after?.filed,x.after?.acc,
        x.market?.end,x.market?.startPrice,x.market?.endPrice,x.market?.gain,x.market?.startSPY,x.market?.endSPY,
        x.market?.spy,x.market?.excess,reasons[x.market?.missing]]);
      return `<details class="rb-sensitivity" data-historical-price><summary>여러 시점의 가격과 1년 뒤 실적 · ${w.periods.length}회</summary>
        <p>당시 재무 8개를 충족하고 가격까지 비교할 수 있던 ${w.rows.length}건입니다. 가격 조건을 통과한 ${passed.length}건 중 1년 뒤 매출이 20% 이상 성장하고 영업흑자인 사례는 ${all.passing.success}건, 매출이 감소한 사례는 ${all.passing.declines}건입니다.</p>
        <table class="rb-data"><caption>가격 조건을 통과한 모든 사례 · 기업명은 당시 공시로 연결</caption>
        ${head(['기업','시세일','할인 폭','1년 뒤 성장','성장·흑자'])}
        <tbody>${passed.map(x=>`<tr><th scope="row">${doc(x,x.acc,x.t)}</th><td>${esc(x.quote)}</td><td>${pct(x.gap)}</td><td>${x.after?doc(x,x.after.acc,pct(x.after.rate)):'—'}</td><td>${result(x)}</td></tr>`).join('')}</tbody></table>
        ${prices}
        <table class="rb-data"><caption>반복 관측과 비교사 선택의 영향 · 단위 건</caption>
        ${head(['검사','표본','추적','충족','매출 감소'])}
        <tbody>${tallies.map(([k,x])=>`<tr><th scope="row">${k}</th><td>${x.total}</td><td>${x.known}</td><td>${x.success}</td><td>${x.declines}</td></tr>`).join('')}</tbody></table>
        <p>기업마다 처음 가격을 비교할 수 있었던 분기만 쓰면 가격 충족은 ${first.passing.total}건에 그칩니다. 흑자 비교사는 영업이익과 FCF가 양수인 동종 기업이 3곳 이상일 때입니다. 같은 기업이 반복되고 누락도 있어 가격 조건의 효과를 확정하기 어렵습니다.</p>
        <table class="rb-data"><caption>심사 시점별로 자료가 있는 범위 · 단위 기업</caption>
        ${head(['시세일','대상','신호','재무 8개','가격 비교','가격 충족'])}
        <tbody>${w.periods.map(x=>`<tr><th scope="row">${esc(x.quote)}</th><td>${fmt(x.population,0)}</td><td>${x.signals}</td><td>${x.clear}</td><td>${x.priced}</td><td>${x.passing}</td></tr>`).join('')}</tbody></table>
        <p>각 분기 마지막 달 첫 화요일까지 공시된 10-Q와 같은 주 금요일 종가를 썼습니다. ${external(w.early,'2023년 3월')}과 ${external(w.later,'2024년 12월')}에 공개된 회사 목록에서 회사 번호와 종목 코드가 하나씩이고, 당시 공시 파일명과 코드가 일치한 경우만 남겼습니다.</p>
        <small>거래소는 따로 제한하지 않았습니다. 최근 4분기 공시와 분기 가중평균 주식 수로 시가총액·배수를 근사했습니다. 상장 상태, 주식 분할과 결산 뒤 발행은 미확인입니다. 같은 SEC 업종 안에서도 사업이 다를 수 있습니다. 아래 2024년 단일 시점은 상장 시장과 코드 대조 기준이 달라 별도로 봅니다.</small>
        <p>${external(w.prices,'시세 자료')}　${csvBtn('inflection-quarters',['접수 마감','시세일','종목','CIK','분기 말','공시일','접수번호','연간 접수번호','추정 매출 배수','비교 매출 배수','할인(%)','FCF 수익률(%)','비교 FCF 수익률(%)','보상 차감 후 수익률(%)','비교사','가격 조건','영업·FCF 흑자 비교사','흑자 비교사 조건','1년 뒤 성장률(%)','성장·영업흑자','후속 접수일','후속 접수번호','52주 뒤 날짜','시작 종가','52주 종가','52주 등락(%)','SPY 시작 종가','SPY 52주 종가','SPY 등락(%)','SPY 대비(%p)','52주 미확인 사유'],csv,'inflection-quarters')}</p></details>`;
    }
    const a=s.panel;
    const cross=a?`<details class="rb-sensitivity"><summary>2024년 당시 가격까지 적용한 결과</summary>
      <p>${external(a.directory,esc(a.asof)+' 상장 목록')}에서 당일 확인할 수 있는 8~10월 결산 공시 ${fmt(a.population,0)}곳을 대조했습니다. 변화 신호 ${a.signals}곳 중 재무 8개를 충족한 곳은 ${a.clear}곳입니다. ${external(a.prices,esc(a.quote)+' 종가')}를 적용해 가격까지 비교한 곳은 ${a.priced}곳입니다.</p>
      <table class="rb-data"><caption>1년 뒤 매출 20% 성장과 영업흑자</caption>
      ${head(['재무 8개 충족','표본','추적','충족','매출 감소'])}
      <tbody>${[['가격 조건 충족',a.withPrice],['가격 조건 미달',a.controls]].map(([label,b])=>`<tr><th scope="row">${label}</th><td>${b.n}</td><td>${b.known}</td><td>${b.success}</td><td>${b.decline}</td></tr>`).join('')}</tbody></table>
      <p>같은 SEC 업종에서 매출 규모로 최대 8곳을 비교했습니다. 추산 매출 배수 20% 이상 할인, 영업흑자, FCF 수익률 양수이며 비교 중앙값 이상, 보상 차감 후 FCF 양수를 요구했습니다.</p>
      ${a.details.length?`<table class="rb-data"><caption>당시 가격 조건을 충족한 전체 기업</caption>
        ${head(['기업','매출 배수','중앙값','FCF 수익률','1년 뒤 성장'])}
        <tbody>${a.details.map(r=>`<tr><th scope="row">${doc(r,r.acc,r.t)}</th><td>${mult(r.ps)}</td><td>${mult(r.relative.ps.median)}</td><td>${pct(r.fcf)}</td><td>${pct(r.after?.rate)}</td></tr>`).join('')}</tbody></table>
      ${a.details.map(r=>`<p><b>${esc(r.t)}</b> · ${esc(r.relative.peers.join(' · '))} 대조. ${r.clue==='stable'?'한 곳씩 제외해도 유지됩니다.':r.clue==='sensitive'?'비교사를 한 곳 빼면 조건이 깨지는 경우가 있습니다.':'한 곳을 제외하고 검증할 표본이 부족합니다.'}
        ${r.after?.acc?doc(r,r.after.acc,'후속 분기 보고서'):''}</p>`).join('')}`:''}
      <small>한 시점의 소표본입니다. 한 회사에 여러 상장 증권이 있으면 제외했습니다. 종가에 분기 기본 가중평균 주식 수를 곱한 근사치로, 분할이나 증자에 따라 차이가 납니다. 가격 조건만의 효과나 투자 수익률은 확인할 수 없습니다.</small></details>`:'';
    const before=Object.entries(history?.signals||{});
    const matured=before.filter(([,x])=>{
      const due=String(+x.day.slice(0,4)+1)+(x.day.endsWith('-02-29')?'-02-28':x.day.slice(4));
      return String(g.day)>=due;
    });
    const available=matured.filter(([k])=>history.signalReviews?.[k]);
    const passed=available.filter(([k,x])=>history.signalReviews[k].sales>=1.2*x.sales && history.signalReviews[k].op>0);
    const outcomes=`<p><b>앞으로의 관찰</b>　정상 갱신일에 남긴 최초 신호 ${before.length}건 · 1년 경과 ${matured.length}건 · 후속 공시 ${available.length}건 · 성장과 흑자 충족 ${passed.length}건. 신규 관찰은 발행사·분기별 한 번만 기록합니다.</p>`;
    function liveCapture() {
      const x=forward(history,g.day), n=x.rows.length, m=x.totals.neither;
      const pctOfWins=v=>x.doubled?`${v}곳 (${pct(100*v/x.doubled)})`:'집계 대기';
      return `<details data-live-capture class="rb-sensitivity"><summary>실제 관찰 · 처음 놓친 회사의 3년 뒤 실적</summary>
        <p>첫 비교에서 어느 조건도 충족하지 못한 회사까지 기록합니다. 기준일은 대시보드에서 처음 두 검사를 할 수 있었던 정상 수집일입니다. 과거 재현과 별도 집계합니다.</p>
        ${!n?'<p>아직 실제 첫 관찰 기록이 없습니다. 이전 공시로 거슬러 채우지 않습니다.</p>':`
        <dl class="ig-dl"><div><dt>첫 비교 전체</dt><dd>${fmt(n,0)}곳</dd></div>
          <div><dt>첫 비교 미포착</dt><dd>${fmt(m,0)}곳</dd></div>
          <div><dt>미포착 중 365일 내 재확인</dt><dd>${fmt(x.reviewed,0)}곳</dd></div>
          <div><dt>그중 처음 신호가 뜬 기업</dt><dd>${fmt(x.later,0)}곳</dd></div></dl>
        <p>3년 경과 ${fmt(x.due,0)}곳 중 후속 실적 확인 ${fmt(x.known,0)}곳, 미확인 ${fmt(x.due-x.known,0)}곳입니다. ${x.known?`매출 두 배 이상과 영업흑자를 함께 달성한 기업은 ${fmt(x.doubled,0)}곳입니다.`:'아직 결과를 판단할 수 없습니다.'}</p>
        ${x.doubled?`<p>목표 달성 기업 중 첫 비교에서 ${pctOfWins(x.initialWins)}, 365일 안에 추가로 찾은 기업까지 합치면 ${pctOfWins(x.initialWins+x.laterWins)}입니다. 끝내 놓친 기업은 ${x.doubled-x.initialWins-x.laterWins}곳입니다.</p>`:''}
        <p>${csvBtn('industry-live-capture',['CIK','첫 종목','업종 코드','첫 관찰일','첫 분기 말','매출 항목','첫 접수번호','매출(달러)','전년 매출(달러)','직전 성장률(%)','영업손익(달러)','전년 영업손익(달러)','기존 성장 충족(1)','초기 변화','미포착 후 첫 재확인일','재확인 접수번호','추가 포착일','포착 종목','포착 접수번호','포착 시 기존 성장 충족(1)','포착 시 초기 변화','3년 경과일','실적 확인일','후속 접수번호','후속 분기 말','3년 뒤 매출(달러)','3년 뒤 영업손익(달러)','두 배와 영업흑자'],x.rows,'live-capture')}</p>`}
        <small>발행사별 최초 관찰을 고정합니다. 가격과 사업 구성은 제외합니다. 공시일과 수집일은 다를 수 있습니다. 이후 같은 매출 항목이 확인되지 않은 경우 미확인으로 남깁니다.</small>
        </details>`;
    }
    function trajectory(t,examples) {
      const rows=examples.filter(r=>r.returns?.periods?.[52]);
      if (!rows.length) return '';
      const choices=rows.map((r,i)=>`<option value="${i}">${esc(r.filed)} · ${esc(labels[r.signal]||'미포착')}</option>`);
      const plots=rows.flatMap((r,i)=>Object.entries(r.returns.periods).map(([n,v])=>{
        const data=r.returns.path.slice(0,+n+1);
        const ceiling=Math.max(...data);
        const x=j=>+(9+382*j/n).toFixed(2), y=amount=>+(135-124*amount/ceiling).toFixed(2);
        const pt=j=>x(j)+','+y(data[j]);
        const points=data.map((a,j)=>pt(j)).join(' ');
        const description=`${t} ${r.quoteDate} 기준 ${n}주간 주가 변동 ${pct(v.gain)}, 고점 대비 최대 하락 ${pct(v.drawdown)}`;
        return `<div data-path-for="${i}-${n}" hidden>
          <dl class="ig-dl"><div><dt>${n}주 주가 변화</dt><dd>${pct(v.gain)}</dd></div>
          <div><dt>고점 대비 최대 하락</dt><dd>${pct(v.drawdown)}</dd></div></dl>
          <svg viewBox="0 0 400 142" role="img" aria-label="${esc(description)}">
            <line x1="9" y1="${y(100)}" x2="391" y2="${y(100)}" stroke="var(--sub)" stroke-dasharray="4 4"/>
            <polyline points="${points}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round"/>
            <polyline points="${pt(v.peak)} ${pt(v.trough)}" fill="none" stroke="var(--warn-ink)" stroke-width="2" stroke-dasharray="5 3"/>
            ${[v.peak,v.trough].map(j=>`<circle cx="${x(j)}" cy="${y(data[j])}" r="4" fill="var(--warn-ink)"/>`).join('')}
            <circle cx="391" cy="${y(data[+n])}" r="4" fill="var(--accent)"/>
          </svg>
          <div class="rb-axis"><span>${esc(r.quoteDate)} · 100</span><span>${n}주 뒤 · ${fmt(data[+n])}</span></div>
          <p>시작가 ${usd(r.pricing.price)}에서 가장 낮았던 주간 종가까지 ${pct(v.bottom)}입니다. 최대 낙폭은 ${v.peak===0?'시작점':v.peak+'주차 고점'}부터 ${v.trough}주차 저점까지입니다.</p>
          ${!r.returns.periods[156]?'<small>분석 종료일까지 156주가 지나지 않았습니다.</small>':''}
        </div>`;
      }));
      return `<div class="rb-path" data-path-study>
        <h5>공시 시점을 바꿔 보기</h5>
        <div class="rb-path-select">
          <label>${esc(t)} 공시일<select data-path-start>${choices.join('')}</select></label>
          <label>관찰 기간<select data-path-horizon><option value="52">52주</option><option value="156">156주</option></select></label>
        </div>
        <div aria-live="polite">${plots.join('')}</div>
      </div>`;
    }
    function caseTable(t) {
      const rows=s.examples.filter(v=>v.pricing.t===t);
      if (!rows.length) return '';
      const selected=rows.map(r=>`<tr><th scope="row">${doc(r,r.acc,r.filed.slice(2))}</th><td>${esc(labels[r.signal]||'없음')}</td><td>${pct(r.growth)}</td><td>${pct(r.margin)}</td><td>${Number.isFinite(r.dilution)?pct(r.dilution):'—'}</td></tr>`).join('');
      const priced=rows.map(r=>`<tr><th scope="row">${esc(r.quoteDate.slice(2))}</th><td>${usd(r.pricing.price)}</td>
       <td>${mult(r.pricing.ps)}</td><td>${mult(r.psMedian)}</td><td>${r.after?pct(r.after.rate):'—'}</td></tr>`).join('');
      const explanation=t==='NVDA'?'2014년 5월에도 수익성 개선 신호가 있었지만 1년 뒤 매출 증가는 4%대에 그쳤습니다. 2016년 8월에는 성장과 수익성이 함께 좋아졌고, 매출 배수는 동종 비교보다 높았습니다. 2023년 5월 매출 감소 구간은 놓쳤습니다.':
        '2021년 11월에는 적자가 줄었지만 기본 주식 수가 두 배 이상으로 늘어 주당 실적 해석에 주의해야 합니다. 2022년 8월에는 매출 배수가 비교 중앙값보다 낮았습니다. 2023년 5월 영업흑자로 전환했을 때는 이미 비교 중앙값보다 높았습니다.';
      return `<section><h4>${t}</h4><p>${explanation}</p>${trajectory(t,rows)}
        <table class="rb-data"><caption>당시 알 수 있던 분기 실적 · 일자는 SEC 접수일</caption>${head(['접수일','관찰 이유','매출 증감','영업률','주식 증감'])}<tbody>${selected}</tbody></table>
        <table class="rb-data"><caption>다음 주 금요일 시세와 이후 실적 · 배수는 추정치</caption>${head(['시세일','종가','매출 배수','비교 중앙','1년 뒤 성장'])}<tbody>${priced}</tbody></table>
        <details><summary>그때도 재무 8개를 충족했을까?</summary>
          <table class="rb-data"><caption>공시일별 보조 검사 · 주당 매출은 전년 대비</caption>
          ${head(['접수일','충족','미달','미확인','주당 매출'])}
          <tbody>${rows.map(v=>`<tr><th scope="row">${esc(v.filed.slice(2))}</th><td>${v.clear}</td><td>${v.misses?.length??'—'}</td><td>${v.missing}</td><td>${pct(v.perShare)}</td></tr>`).join('')}</tbody></table>
          ${rows.map(v=>v.misses?.length?`<p>${esc(v.filed)} 미달 조건 · ${esc(v.misses.join(' / '))}</p>`:'').join('')}
          <p>${t==='PLTR'?'2022년 8월과 2023년 5월에는 주식보상 비중이 15%를 넘어 보조 검사 1개를 충족하지 못했습니다.':'2016년 8월에는 추정 후행 PER이 37.0배로 비교 중앙값 18.0배보다 높았습니다. 현금흐름 3개 조건은 자료가 없어 보류합니다.'}</p>
        </details></section>`;
    }
    const records=s.examples.flatMap(r=>[r.pricing,...r.peers].map(x=>[r.pricing.t,r.filed,labels[r.signal]||'없음',r.growth,r.margin,r.dilution,r.liquidity,r.quoteDate,x.t,x.cik,x.filed,x.acc,x.annualAcc,x.price,x.shares,x.sales,x.profit,x.ps,x.pe,
      r.psMedian,r.peMedian,r.after?.rate,r.third?.rate,r.after?.acc,r.third?.acc,r.clear,r.misses?.join(' / '),r.unknown?.join(' / '),r.perShare,r.priorAcc.join(' / '),
      r.returns?.periods?.[52]?.gain,r.returns?.periods?.[52]?.drawdown,r.returns?.periods?.[156]?.gain,r.returns?.periods?.[156]?.drawdown]));
    return `<details class="ig-rules rb-past" id="rb-past"><summary>과거 검증 · 팔란티어와 엔비디아는 언제 보였나</summary>
      ${longStudy(g.longStudy)}
      <p>${esc(s.start)} ~ ${esc(s.end)} · 분기 공시 ${fmt(s.filings,0)}건, 발행사 ${fmt(s.issuers,0)}곳입니다. 당시 공시로 영업 실적의 변화만 재현했습니다. 아래 충족률은 실적 기준입니다. 주가 변화는 시세와 공시를 따로 대조할 수 있는 일부 표본에서만 확인했습니다.</p>
      <div class="rb-comparisons">${s.comparisons.map(x=>`<section><h4>${x.years}년 뒤 매출 연 ${20}% 이상 성장과 영업흑자</h4>
        <dl class="ig-dl">${[['변화 신호',x.signal],['비교 집단',x.control]].map(([label,v])=>`<div><dt>${label} · ${v.wins} / ${v.covered}</dt><dd>${rate(v)}</dd></div>`).join('')}</dl>
        <p>신호가 있었지만 매출이 오히려 줄어든 곳은 ${x.signal.declines}곳입니다. 매출 성장 중앙값은 신호 ${pct(x.signal.median)}, 비교 ${pct(x.control.median)}입니다.</p>
        <small>첫 신호 ${fmt(x.signals,0)}곳 · 짝 구성 ${fmt(x.matched,0)}쌍 · 양쪽 추적 ${fmt(x.signal.covered,0)}쌍 · 한쪽 이상 누락 ${fmt(x.matched-x.signal.covered,0)}쌍</small></section>`).join('')}</div>
      <p>동일 업종 코드·매출 항목, 결산일 차이 31일 이내, 매출 규모 0.5~2배 중 그날까지 공시한 미포착 기업을 규모순으로 짝지었습니다. 첫 신호는 기업당 한 번이고, 가격·경영진·사업 전환은 이 검증에 포함하지 않습니다. 상장폐지·인수·항목 변경 등으로 사라진 표본 때문에 비율이 높아질 수 있습니다.</p>
      <table class="rb-data"><caption>유형별 첫 신호 · 1년 뒤 양쪽 추적 가능 기업만</caption>${head(['신호','추적 쌍','신호 충족률','비교 충족률'])}
        <tbody>${Object.entries(s.byRule).map(([k,x])=>`<tr><th scope="row">${esc(labels[k])}</th><td>${x.signal.covered}</td><td>${rate(x.signal)}</td><td>${rate(x.control)}</td></tr>`).join('')}</tbody></table>
      ${s.similar?.length?`<p class="rb-study-note"><b>조건을 좁히면 결과가 달라집니다.</b>　당시 성장률과 수익성까지 비슷한 ${s.similar[0].signal.covered}쌍의 1년 충족률은 변화 신호 ${rate(s.similar[0].signal)}, 비교 기업 ${rate(s.similar[0].control)}입니다. 초기 신호 하나로 미래 성장을 확정하기 어렵습니다.</p>`:''}
      ${capture(s.coverage)}${liveCapture()}${additional}${multiple(s.rolling)}${cross}
      <p>두 기업과 아래 시점은 결과를 아는 상태에서 고른 사례입니다. 실적이 좋아지기 전의 주가 저점이나 장래의 큰 수익을 예측했다는 뜻은 아닙니다.</p>
      ${s.examples.some(r=>r.returns)?`<p>아래 두 차트는 사례별 주가 경로입니다. 각 차트의 시작가는 100이고, 수평 점선은 시작가, 두 점을 연결한 점선은 최대 하락 구간입니다. 주간 종가 기준이라 주중 저점은 더 낮을 수 있습니다. 배당·환율·비용을 제외했습니다.</p>`:''}
      <div class="rb-cases">${caseTable('PLTR')}${caseTable('NVDA')}</div>
      <p>접수일 당시 제출된 실적을 사용하고 다음 주 금요일 종가를 적용했습니다. 매출 배수는 당시 기본 가중평균 주식 수 × 종가 ÷ 최근 12개월 매출로 추산했습니다. 당시 선행 PER 자료는 확보하지 못했습니다. 주식 분할, 회계기간, 사업 차이에 따른 오차가 있습니다.</p>
      <p>기업용 소프트웨어는 CRM·NOW·ADBE·ORCL, 반도체는 AMD·QCOM·TXN·INTC 중 당시 자료가 있는 3곳 이상의 중앙값입니다. 사례의 시세일과 주당 수치는 당시 기준입니다. 재현에 쓴 금액·비교사·공시번호는 CSV에서 확인하세요.</p>
      <p>${external(s.source,'SEC 공시 수치 보관본')} · ${external(s.prices.url,'일별 종가 자료')} · ${external(s.prices.weekly,'PLTR 주간 종가')} · ${external('https://finance.yahoo.com/quote/NVDA/history/','NVDA 최근 주간 종가')} · ${external(s.prices.split,'주식 분할 근거')}</p>
      ${csvBtn('inflection-prices',['사례','관찰 접수일','변화','매출 성장률','영업이익률','기본 주식 증가율','유동비율','가격 기준일','대상','CIK','공시일','분기 접수번호','연간 접수번호','당시 주가','평균 기본 주식','12개월 매출','12개월 순이익','추산 매출 배수','추산 후행 PER','비교 매출 배수','비교 후행 PER','사례 1년 뒤 매출 성장률','사례 3년 뒤 매출 연 성장률','1년 후 접수','3년 후 접수','재무 충족 수','재무 미달 항목','재무 미확인 항목','주당 매출 성장률','직전 분기 근거','사례 52주 등락(%)','사례 52주 최대 낙폭(%)','사례 156주 등락(%)','사례 156주 최대 낙폭(%)'],records,'early-cases')}
      ${outcomes}</details>`;
  }
  return {labels,render,bind,forward};
})();
if (typeof module!=='undefined') module.exports=InflectionStudy;
