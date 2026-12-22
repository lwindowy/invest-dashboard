'use strict';
// Both the aggregate report and the row audit come from the same frozen decisions.
const MarketValidation=(()=>{
  const {study,base,num,count,percent,delta,points,times,iso,pick,reasons,statuses,moves,phases,valid}=MarketScreen;
  const {cells,panel,table,note,source,price}=MarketCompany;
  const {cycles,flowType}=MarketScreen;
  const lengths={6:'6개월',12:'1년',36:'3년',60:'5년'};
  const original={basket:'분산 선정',candidate:'저평가 전체',all:'비교 대상 전체'};
  const secondary={discountTurn:'전환과 가격',early:'실적 전환 전체',room:'연속 성장과 가격',sustained:'연속 성장 전체',union:'세 목록 합산'};
  const groups={...original,simple:'단순 성장',discount:'PER 할인',turn:'회복 관찰',...secondary};
  const paths={close:'종가 확인',cash:'현금 인수',cancel:'주식 소각',reported:'현금 인수 추정',entry:'진입가 미확인',
    absent:'시세 공백',identity:'발행사 미확인',break:'급등락 미해결',split:'분할 미해결',terms:'정산 미확인',conflict:'시세·정산 충돌',
    basis:'당시 가격 단위 불일치',unlinked:'두 시세 자료 연결 불가'};
  const kinds={loss:'선정 후 하락',hit:'선정 후 상승',miss:'놓친 급등',risk:'거른 급락',exit:'상장 종료',turnLoss:'전환 후 하락',turnHit:'전환 후 상승',roomLoss:'연속 성장 후 하락',roomHit:'연속 성장 후 상승'};
  const events={entered:'분산 편입',left:'분산 제외',report:'새 재무 공시',candidate:'저평가 신규',lost:'저평가 이탈',turn:'전환 신규',turnLost:'전환 이탈',caution:'주의 근거 추가',growth:'연속 성장 신규',growthLost:'연속 성장 이탈'};
  const stops={identity:'종목 변경',late:'시세 지연',basis:'분할·급등락 확인',entry:'시작가 미확인'};
  const pairs=(a,b)=>count(a)+' / '+count(b);
  const rate=(a,b)=>b>0&&num(a)?percent(100*a/b):'–';
  const options=(map,k,esc)=>Object.entries(map).map(([v,label])=>
    `<option value="${esc(v)}" ${String(k)===v?'selected':''}>${esc(label)}</option>`).join('');
  const filing=(row,label='SEC 공시')=>{
    const url=source(row.cik,row.acc);
    return url?`<a class="ui-link" href="${url}" target="_blank" rel="noopener noreferrer">${label} ↗</a>`:'공시 확인 대기';
  };
  const action=(key,label,pressed)=>`<button class="mk-pick" data-m-horizon="${key}" type="button" aria-pressed="${pressed}">${label}</button>`;
  const citation=()=>note(`상장폐지 내역은 <a class="ui-link" href="https://www.quotelinks.com/delisted-stocks-report.html" target="_blank" rel="noopener noreferrer">Quotelinks ↗</a>
    <a class="ui-link" href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">CC BY 4.0 ↗</a> 자료에서 발행사와 Form 25를 대조하고 단일 달러 현금 계약을 추려 재계산했습니다. 직접 확인한 계약과 구분합니다.`);
  const screens={overview:'과거 검증',portfolio:'분기 운용',records:'종목별 기록',follow:'실전 추적'};
  const route=(mode,older)=>study+({overview:older?'/vintage':'',portfolio:'/portfolio',records:older?'/vintage-records':'/records',follow:'/follow'})[mode];
  const switcher=(view,older,icon)=>`<a class="ui-link mk-era" data-m-switch href="${route(view,!older)}">${older?'최근 표본':'이전 표본 5년'} ${icon('right',14)}</a>`;
  const nav=(mode,m,icon,older)=>`<div class="mk-tools mk-back">
    <a href="#opportunities/history" class="ui-link">${icon('back',15)} 검증 기록</a>
    ${m.business?`<a class="ui-link" href="${BusinessScreen.research}">사업별 검증</a>`:''}
    ${m.digest?`<a href="${m.business?BusinessScreen.legacy:base}" class="ui-link">오늘의 후보 ${icon('right',15)}</a>`:''}</div>
    ${m.business?'<h2 class="bs-legacy">기존 업종코드 기준 검증</h2>':''}
    <nav class="mk-nav" aria-label="전 산업 검증">${Object.entries(screens).map(([v,s])=>
      `<a href="${route(v,older)}" ${v===mode?'aria-current="page"':''}>${s}</a>`).join('')}</nav>`;
  function headline(h,key,months) {
    const a=h.groups[key],full=h.groups.all;
    const gap=a.excess;
    const winning=gap>0;
    const text=!num(gap)?'확인된 성과가 없습니다.':Math.abs(gap)<.05?'SPY와 비슷했습니다.':
      `SPY보다 ${percent(Math.abs(gap))}p ${winning?'높았습니다.':'낮았습니다.'}`;
    const part=Object.hasOwn(secondary,key);
    return `<div class="mk-signal" role="status">
      <p class="mk-kicker">${groups[key]} · ${lengths[months]} 누적 가격 수익률</p>
      <h3>${num(a.mean)?'평균 '+delta(a.mean)+'로 ':''}${text}</h3>
      <p>${count(a.n)}건 중 ${count(a.known)}건의 결과를 확인했습니다. ${count(a.loss)}건은 손실, ${count(a.half)}건은 절반 이상 하락했습니다.</p>
      ${key==='union'?'<p>같은 날 저평가 전체·전환과 가격·연속 성장과 가격 중 하나 이상을 통과한 기업을 한 번만 셌습니다.</p>':''}
      ${part?'<p class="mk-warning">과거 결과를 본 뒤 추가한 조건입니다. 앞으로의 관측으로 다시 검증해야 합니다.</p>':''}
    </div>
    ${cells([['수익률 중앙값',delta(a.median)],['QQQ 대비',points(a.tech)],['SPY 초과 비율',rate(a.wins,a.known)],
      ['두 배 이상',count(a.twice)+'건'],['다섯 배 이상',pairs(a.five,full.five)+'건'],['열 배 이상',pairs(a.ten,full.ten)+'건']])}
    <p>다섯 배·열 배는 해당 조건에 든 건수와 비교 대상 전체 건수입니다. 같은 기업도 판단 시점이 다르면 따로 셉니다.</p>
    <p class="mk-caption">${count(a.issuers)}개 기업 · ${count(a.months)}개 분기 · 미확인 ${count(a.n-a.known)}건을 모두 전액 손실로 두면 평균 ${delta(a.floor)}, SPY 대비 ${points(a.floorExcess)}입니다. 배당·환율·세금을 제외했고 관측 기간이 서로 겹칩니다.</p>`;
  }
  const profitChange={profit:'흑자 유지',negative:'적자·손익분기 지속',loss:'적자·손익분기 전환',turn:'흑자 전환'};
  function outcomeDetails(r,n) {
    if (!['36','60'].includes(String(n))) return '';
    const o=r.observed;
    if (!o) return note('비교할 수 있는 3년 뒤 공시가 없습니다.');
    const status=pick(profitChange,o.status);
    return `<h4>3년 뒤 실제 실적</h4>
      <p>${status}${num(o.income)?' · 순이익 연 '+delta(o.income):''}${num(o.sales)?' · 매출 연 '+delta(o.sales):''}
      ${num(o.margin)?' · 영업이익률 변화 '+points(o.margin):''}</p>
      ${num(o.needed)?`<p>당시 필요했던 연 ${percent(o.needed)} 순이익 성장률을 ${o.enough?'달성했습니다.':'달성하지 못했습니다.'}</p>`:''}
      <p>${iso(o.end)} 결산 · ${filing({cik:r.cik,acc:o.acc},'결과 공시 '+iso(o.filed))}</p>`;
  }
  function checkup(h,key) {
    const a=h.checkup?.[key];
    if (!a) return '';
    const n=a.comparable;
    const errors=h.guard?.[key];
    const verdict=n?`<p>순이익을 비교할 수 있는 <b>${count(n)}건 중 ${count(a.reached)}건</b>이 연 15% 수익에 필요한 이익 성장을 달성했습니다. ${count(a.assumed)}건은 기준 시나리오에서 가정한 이익을 달성했습니다.</p>`:'';
    return panel('이익이 예상대로 늘었나요',`${verdict}
      ${cells([['결과 공시 / 전체',pairs(a.linked,a.n)],['마지막 흑자',count(a.positive)+'건'],['흑자 전환 / 출발 시 적자',pairs(a.becamePositive,a.unprofitable)],
        ['기업 매출 연 성장 중앙값',delta(a.sales)],['영업이익률 변화 중앙값',points(a.margin)],['잉여현금 흑자 / 확인',pairs(a.cashPositive,a.cash)]])}
      ${n?`<p>비교한 ${count(n)}건 중 ${count(a.negative)}건이 순이익 0 이하로 돌아섰습니다. 흑자를 유지한 ${count(a.same)}건의 연 순이익 성장률 중앙값은 가정 ${percent(a.forecast)}, 실제 ${percent(a.actual)}입니다.</p>`:''}
      ${a.both?`<h4>이익과 주가를 모두 확인한 ${count(a.both)}건</h4>
        ${table('성장과 가격 목표 동시 달성',['순이익 성장','주가 연 15% 이상','주가 연 15% 미만'],[
          ['필요 이상',count(a.bothYes),count(a.onlyEarnings)],['필요 미달',count(a.onlyStock),count(a.neither)]])}`:''}
      ${note('3년 뒤 같은 회사·회계 분기의 최근 4분기 합계를 비교합니다. 보유 기간 내에 접수된 공시만 쓰고 적자 출발에는 순이익 성장률을 붙이지 않습니다. 매출·마진·잉여현금은 일반 기업만 포함합니다. 주가는 주식 수와 평가 배수 등에 따라 이익과 다르게 움직일 수 있습니다.')}
      ${errors?.count?`<h4>성장 가정은 얼마나 빗나갔나요</h4>
        <p>출발 이익을 100원으로 두고 3년 뒤 이익과 실제 차이의 중앙값을 비교합니다. 차이가 작을수록 실제와 가깝습니다.</p>
        ${cells([['실적 기반 가정',(100*errors.base).toFixed(1)+'원'],['과거 중앙값으로 제한',(100*errors.guard).toFixed(1)+'원'],['이익 그대로',(100*errors.flat).toFixed(1)+'원']])}
        <p>같은 ${count(errors.count)}건을 비교했습니다. 과거 중앙값으로 가정을 제한했을 때 ${count(errors.better)}건에서 차이가 줄고 ${count(errors.worse)}건에서 늘었습니다.</p>
        ${note('앞선 결과를 보고 추가한 검증입니다. 각 판단일에 이미 3년이 지난 다른 기업 중 재무가 비슷한 곳을 골라 순이익 배수의 중앙값을 상한으로 썼습니다.')}`:''}`);
  }
  function scaleAtDate(x,n) {
    const s=x.scale||x.reference?.scale;
    if (!x.step) return '';
    const actual=String(n)==='36'?x.observed?.scale:null;
    return `<p><b>연속 성장</b>　${pick(MarketScreen.steps,x.step)}
      ${num(s?.need)?`· 당시 ${s.unit==='equity'?'자기자본':'매출'} 100달러당 필요 순이익 ${price(s.need)}${num(actual)?' · 실제 '+price(actual):''}
      ${num(s.reached)?' · 당시 과거 달성 '+pairs(s.reached,s.known)+'곳':''}`:''}</p>`;
  }
  function growthStudy(h,months,key) {
    const details=h.priceCheck;
    if (!details) return '';
    const a=details.passed,st=details.stages;
    const names={passed:'연속 성장과 가격',losses:'그중 적자·손익분기 출발',other:'필요 이익 조건만 미달',increment:'기존 두 목록 밖 추가',union:'세 목록 중복 제외'};
    const mat=String(months)==='36';
    return panel('연속 성장으로 추가로 찾은 기업',
      `<p>두 분기 연속 성장과 주당 성장, 수익성 조건을 통과한 ${count(h.groups.sustained.n)}건에서 자금과 가격을 다시 확인했습니다. 기초 선별 후 결과에 맞춰 개발한 별도 가설입니다.</p>
      ${table('연속 성장 가격 비교',['구분','확인 / 전체','중앙값','SPY 대비 평균','5배 이상','−50% 이하',...(mat?['필요 이익 달성 / 확인']:[])],
        Object.entries(names).map(([k,name])=>{const item=details[k],s=item.prices;
          return [name,pairs(s.known,s.n),delta(s.median),points(s.excess),count(s.five),count(s.half),...(mat?[pairs(item.hit,item.linked)]:[])];}))}
      <p>재무 위험 ${count(st.risk||0)}건, 현금·부채 확인 부족 ${count(st.cash||0)}건, 비교 근거 부족 ${count(st.unknown||0)}건, 가격 조건 미달 ${count(st.price||0)}건입니다.</p>
      ${mat?`<p>이익과 주가를 모두 확인한 ${count(a.joint)}건 중 ${count(a.both)}건에서 필요한 순이익과 연 15% 주가 상승을 동시에 달성했습니다. 이익만 달성 ${count(a.onlyIncome)}건, 주가만 달성 ${count(a.onlyPrice)}건, 둘 다 미달 ${count(a.neither)}건입니다.</p>`:''}
      ${details.losses.prices.known<20?'<p class="mk-warning">출발 당시 적자 또는 손익분기인 사례가 부족합니다. 적자 기업의 성과는 판단을 유보합니다.</p>':''}
      ${note('기존 두 목록은 저평가 전체와 가격 조건까지 통과한 실적 전환입니다. 필요한 순이익은 출발 매출 또는 금융 자기자본 100달러당 3년 뒤 이익으로 비교합니다. 현금이나 배수를 확인하지 못하면 가격 조건을 통과할 수 없습니다.')}`,
      key==='room'||key==='sustained');
  }
  function comparison(h,months,u) {
    const keys=Object.keys(groups);
    const rows=keys.map(k=>[groups[k],h.groups[k]]);
    const header=['조건','확인 / 전체','평균','중앙값','SPY 대비','QQQ 대비','손실','−50% 이하','2배','5배','10배'];
    return `<div class="od-pane mk-block mk-sheet">
      <div class="mk-tools mk-count"><h3>같은 기간의 다른 기준</h3>
        ${u.csvBtn('mk-results',['조건','확인','전체','평균 %','중앙값 %','SPY 대비 %p','QQQ 대비 %p',...header.slice(6),'미확인 전액 손실 %'],
          rows.map(([k,a])=>[k,a.known,a.n,a.mean,a.median,a.excess,a.tech,a.loss,a.half,a.twice,a.five,a.ten,a.floor]),'market-'+months+'m')}</div>
      ${table('조건별 가격 변화',header,rows.map(([k,a])=>[k,pairs(a.known,a.n),delta(a.mean),delta(a.median),points(a.excess),points(a.tech),
        ...[a.loss,a.half,a.twice,a.five,a.ten].map(count)]))}
      ${note('분산 선정은 분기마다 저평가 후보 중 상위 20곳까지, 한 산업군에 최대 2곳을 담았습니다. 단순 성장은 최근·직전 분기에 각각 전년 대비 15%·10% 이상, PER 할인은 동종 대비 15% 이상 저렴한 경우입니다. 실적 전환과 그중 가격·현금 기준을 통과한 목록은 결과 확인 후 추가했습니다. 목록은 서로 겹칩니다.')}
      ${note('선정 다음 거래일 종가부터 각각 같은 기간의 SPY·QQQ와 비교합니다. 확인된 관측마다 같은 비중을 둡니다. 2배·5배·10배는 모두 해당 배수 이상입니다.')}
    </div>`;
  }
  function sensitivity(h,key,fee) {
    const a=h.groups[key];
    return panel('큰 수익 한두 건을 빼도 괜찮았나요',`
      ${cells([['최고 수익 기업 제외',delta(a.trim)],['기업별 첫 판단만',delta(a.first)],['매매 비용 적용',delta(a.net)],
        ['분기별 동일 비중 vs SPY',points(a.equalDateExcess)],['SPY보다 높았던 분기',pairs(a.dateWins,a.dateN)],['최대 낙폭 중앙값',percent(a.drawdown)]])}
      <p>수익이 가장 큰 관측의 기업을 전부 빼거나, 기업별 최초 판단 중 결과를 확인한 ${count(a.firstN)}건만 남겼습니다. 매매 비용은 진입·청산에 각각 ${percent(fee,2)}를 가정했습니다.</p>
      <p>가격 경로를 확인한 ${count(a.paths)}건 중 가장 큰 고점 대비 하락은 ${percent(a.worst)}입니다. 매수 후 중간에 크게 하락하고도 마지막에 회복할 수 있습니다.</p>
      ${['basket','candidate'].includes(key)?`<p>같은 분기와 산업군에서 저평가 후보에 들지 않은 기업이 5곳 이상인 ${count(a.matchedN)}건의 평균 차이는 ${points(a.matched)}입니다.</p>`:''}
      <p>종가로 끝난 사례만 보면 평균 ${delta(a.closeOnly)}입니다. 정산을 반영한 건수는 ${count(a.exits)}건, 주식 분할을 반영한 건수는 ${count(a.splits)}건입니다. 미확인 건이 전부 SPY에 지거나 앞서면 초과 비율은 ${percent(a.lower)}~${percent(a.upper)}입니다.</p>`);
  }
  function cases(h,kind,{esc}) {
    const block=x=>{
      const z=x.z;
      const tag=x.slot?'분산 선정 '+count(x.slot):pick(statuses,x.status,'검토');
      const change=x.early?' · '+pick(moves,x.early.code)+' · '+pick(phases,x.early.stage):'';
      const why=x.flags?.map(k=>pick(MarketScreen.flags,k)).filter(Boolean).join(' · ');
      const e=z.event, url=e?.url;
      const form=typeof url==='string' && /^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\/\d+\/\d{18}\/$/.test(url)?
        `<a class="ui-link" href="${esc(url)}" target="_blank" rel="noopener noreferrer">상장 종료 공시 ↗</a>`:'';
      return `<details class="mk-case"><summary><span>${esc(x.t)} <small>${iso(x.day)} · ${tag}</small></span><b>${delta(z.gain)}</b></summary>
        <p><strong>${esc(x.name)}</strong> · ${esc(x.industry)}${change}</p>
        <p>${pick(reasons,x.reason)} ${why?'추가 확인 · '+why:''}</p>
        ${cells([[x.family==='finance'?'순이익 전년비':'매출 전년비',delta(x.growth)],['직전 분기 전년비',delta(x.prior)],['주식 수 전년비',delta(x.dilution)],
          ['당시 PER / 동종',times(x.pe)+' / '+times(x.peer)],['SPY 수익률',delta(x.SPY)],['최대 낙폭',percent(z.drawdown)]])}
        ${num(x.estimate)&&num(x.need)?`<p>당시 가정한 순이익 성장률은 연 ${percent(x.estimate)}, 연 15% 수익에 필요했던 성장률은 ${percent(x.need)}입니다.</p>`:''}
        <p>추적 시작가 ${price(x.entry)} · ${pick(paths,z.status)} ${e?' · '+iso(e.date)+' '+price(e.amount):''}</p>
        ${scaleAtDate(x,months)}${outcomeDetails(x,months)}
        <div class="mk-tools">${filing(x,'당시 공시 '+iso(x.filed))}${form}
          <a class="ui-link" href="${route('records',isOlder(h))}/${esc(String(x.cik))}">다른 시점 보기</a></div></details>`;
    };
    return h.examples.filter(x=>x.kind===kind).map(block).join('') || '<p>해당 기간에 확인된 사례가 없습니다.</p>';
  }
  function splits(h,key,{esc}) {
    const values=x=>[pairs(x.known,x.n),delta(x.mean),points(x.excess),count(x.loss),count(x.twice),percent(x.drawdown)];
    const cols=['확인 / 전체','평균','SPY 대비','손실','2배 이상','최대 낙폭 중앙값'];
    const ranges=h.series.map(r=>[iso(r.day),...values(r.sets[key]),iso(r.start),iso(r.end),delta(r.benchmarks.SPY.gain)]);
    const sectors=Object.entries(h.sectors).map(([s,r])=>[esc(s),...values(r[key]),count(r.all.known)]);
    const era=Object.entries(h.eras).map(([part,set])=>[part==='early'?'2022~23년':'2024~25년',...values(set[key])]);
    return panel('어느 시기와 산업에서 달랐나요',
      `<p>${groups[key]} 기준입니다. 표본이 작은 산업이나 한두 분기의 차이를 반복 가능한 수익으로 해석하기 어렵습니다.</p>
       ${isOlder(h)?'':table('판단 시기별', ['판단 시기',...cols],era)}
       ${table('분기별', ['판단일',...cols,'진입일','종료일','SPY'],ranges)}
       ${table('산업별', ['산업군',...cols,'전체 확인'],sectors)}`);
  }
  function misses(h) {
    const n=h.groups.all.five,got=h.groups.candidate.five;
    const why=Object.entries(h.fiveReasons).filter(([k])=>k!=='passed').sort((a,b)=>b[1]-a[1]);
    return panel('다섯 배 이상 오른 기업을 왜 놓쳤나요',
      `<p>확인된 ${count(n)}건 중 저평가 후보는 ${count(got)}건이었습니다. 실적 전환과 가격 조건에는 ${count(h.groups.discountTurn.five)}건, 연속 성장과 가격 조건에는 ${count(h.groups.room.five)}건이 들었습니다. 세 목록에서 중복을 빼면 ${count(h.priceCheck.union.prices.five)}건입니다.</p>
        <ul class="mk-list">${why.map(([k,v])=>`<li>${count(v)}건 · ${pick(reasons,k)}</li>`).join('')}</ul>
        ${note('기업별로 처음 걸린 조건을 한 가지만 세었습니다. 관측 대상에 들어오지 않은 기업은 계산할 수 없습니다.')}`);
  }
  function longTerm(report) {
    const b=report.business;
    const labels={all:'전체',simple:'단순 성장',early:'전환 전체',...moves};
    const sections=[5,3,1].map(n=>{
      const set=b.periods[n].sets;
      const rows=Object.keys(labels).filter(k=>set[k]).map(k=>{
        const a=set[k];
        return [labels[k],pairs(a.known,a.n),count(a.success),rate(a.success,a.known),count(a.fail),rate(a.fail,a.known),delta(a.median)];
      });
      return `<h4>${n}년 뒤 사업 실적</h4>${table(n+'년 뒤 사업 실적',['판단','확인 / 전체','성공','비율','실패','비율','성장 중앙값'],rows)}`;
    });
    const archive=report.archive?.periods?.['5'];
    return panel('2015년부터 본 장기 사업 실적과 과거 주가',
      `<p>매년 6월 당시 공개된 자료에서 실적 전환을 찾고 ${iso(b.asof)}까지 같은 기업의 실적을 대조했습니다. ${count(b.issuers)}개 기업을 한 번 이상 관찰했습니다.</p>
      <p>일반 기업은 매출이 연 15% 이상 성장하고 마지막에 영업흑자여야 성공입니다. 금융사는 순이익으로 봅니다. 30% 이상 줄거나 감소와 적자가 겹치면 실패, 나머지는 중간입니다. 표의 성장 중앙값은 기간 전체 기준입니다.</p>
      ${sections.join('')}
      ${archive?`<h4>2015~2021년 각 6월부터 5년 동안의 주가</h4>
        <p class="mk-warning">전체 ${count(archive.all.n)}건 중 ${count(archive.all.n-archive.all.known)}건은 결과를 확인하지 못했습니다. 살아남은 기업의 성과가 과대 반영될 수 있어 주 검증과 합산하지 않았습니다.</p>
        ${table('과거 5년 가격 표본',['선별','확인 / 전체','평균','중앙값','SPY 대비','5배 이상','−50% 이하','미확인 전액 손실'],
          ['all','simple','early'].map(k=>{const a=archive[k];return [labels[k],pairs(a.known,a.n),delta(a.mean),delta(a.median),points(a.excess),count(a.five),count(a.half),delta(a.floor)];}))}
        <h4>실적 전환 기업의 출발 연도별 결과</h4>
        ${table('전환 기업의 연도별 5년 수익률',['시작','확인 / 전체','중앙값','SPY 대비 평균','5배 이상','−50% 이하'],
          Object.entries(report.archive.yearly||{}).map(([y,v])=>{const a=v.early;return [String(Number(y)),pairs(a.known,a.n),delta(a.median),points(a.excess),count(a.five),count(a.half)];}))}
        ${note('당시 공시에서 실적 변화를 찾은 별도 표본입니다. 현재의 가격·현금 기준은 적용하지 않았습니다. 2022년 3월 이전 자료는 공시와 종목 코드의 연속성을 확인하고, 그 이후까지 이어지는 경우는 두 시세 자료의 겹치는 기간과 전환일 가격 단위도 대조했습니다.')}
        ${note(`확인한 상장 종료 ${count(archive.all.exits)}건을 포함합니다. 2022년 3월 이전에 사라진 주식의 정산액은 추정하지 않았습니다.`)}
        ${citation()}`:''}`);
  }
  function limits(h,coverage) {
    const obs=Object.entries(paths).filter(([k])=>h.outcomes[k]);
    return panel('가격이 사라졌거나 상장폐지된 경우',
      `<p>현금 인수와 주식 소각은 확인된 금액을 정산한 후 현금으로 보유한다고 가정합니다. 주식 교환, 조건부 대금, 가격·발행사 식별이 불명확한 경우는 미확인으로 남깁니다.</p>
      ${table('가격 확인 결과',['처리','비교 대상 건수'],obs.map(([k,v])=>[v,count(h.outcomes[k])]))}
      ${months===(isOlder(h)?'60':'36')?'<div data-m-transitions>코드 변경과 인수 주식을 별도로 대조 중입니다.</div>':''}
      ${citation()}
      <h4>선별 전 자료 범위</h4>
      ${table('시점별 범위',['판단일','종목 명부','명부 기업','공시 연결','가격·실적 확인'],
        coverage.filter(a=>h.series.some(s=>s.day===a.day)).map(a=>[iso(a.day),iso(a.registry),count(a.listed),count(a.paired),count(a.paired-Object.values(a.waits).reduce((n,x)=>n+x,0))]))}
      ${isOlder(h)?note('2020년 12월부터 2021년 8월까지 각 분기에 한 번, 당시 나스닥 자료의 주가·거래량·시가총액을 사용했습니다. 이후 주가는 2022년 3월 10일을 기준으로 두 시세 자료를 연결했습니다. 시작가는 판단일 주식 단위로 환산한 다음 거래일 종가입니다.'):note('2024년 2월 이전 가격에는 분할 조정분이 포함될 수 있습니다. 과거 보존 자료와 공시로 주식 수 기준을 대조했습니다. 추적 시작가는 가격 자료의 단위라 당시 거래소 표기와 다를 수 있습니다.')}
      <p>SEC 공시 가공 자료와 당시 확보 가능한 종목 연결 정보, 일별 종가를 사용했습니다. 자료 부족과 생존 편향이 남아 있습니다. 매매가 가능한 실제 수익, 미래 수익 또는 모든 미국 상장사의 통계로 볼 수 없습니다.</p>
      <a class="ui-link" href="https://github.com/lwindowy/invest-dashboard/blob/main/docs/market-validation.md" target="_blank" rel="noopener noreferrer">자료와 계산 방법 ↗</a>`);
  }
  const demandSets={buyers:'공급 분야 전체',slower:'자체 매출 성장 10% 미만',selected:'세 목록 중 한 곳 이상 선정',peers:'동종 실적 흐름'};
  const demandOptions=map=>({...demandSets,...Object.fromEntries(Object.entries(map||{}).map(([k,c])=>[k,c.source+' · '+flowType(c)]))});
  const demandGroup=(p,r,k)=>k==='buyers'?!!p?.driver:k==='peers'?!!p?.peers:k==='slower'?p?.slower:
    k==='selected'?p?.driver&&(r.rank||r.step==='pass'||r.stage==='relative'):p?.driver===k;
  function demandStudy(h,n,map,pickGroup,esc) {
    const data=h.demandStudy;
    if (!data) return '';
    const c=pick(map,pickGroup,null),g=pick(data.sets,pickGroup)||pick(data.branches,pickGroup,{});
    const list=Object.keys(cycles).filter(k=>g[k]?.n);
    const entries=list.map(k=>{
      const x=g[k];
      const link=`<a class="ui-link" href="${study}/records/${esc(pickGroup)}/${k}/${n}">${cycles[k]} →</a>`;
      return [link,rate(x.met,x.verified),points(x.excess),pairs(x.met,x.verified),pairs(x.known,x.n),count(x.issuers),
        delta(x.mean),delta(x.median),count(x.loss),count(x.half),count(x.five),points(x.tech),delta(x.floor),
        delta(x.trim),pairs(x.dateWins,x.dateN),points(x.equalDateExcess)];
    });
    const peers=pickGroup==='peers',a=g.expanding;
    return `<div class="mk-tools mk-count"><b>${lengths[n]} 뒤 실적과 주가</b>
      <select aria-label="업종 신호 대조" data-m-group>${options(demandOptions(map),pickGroup,esc)}</select></div>
      <p>${peers?'같은 업종에서 본인을 제외한 나머지 기업의 연간 실적 변화를 봅니다.':c?
        esc(c.source)+'의 '+flowType(c)+' 흐름과 '+esc(c.target)+' 분야를 연결했습니다.':
        '구매 업종의 설비투자나 매출이 늘면 관련 공급 기업도 성장했는지 봅니다.'}</p>
      ${a?.n?`<p>확장기 ${count(a.n)}건에서 실적을 확인한 ${count(a.verified)}건 중 ${count(a.met)}건이 기준을 넘었습니다. ${a.known?
        `주가를 확인한 ${count(a.known)}건의 수익률은 SPY 대비 ${points(a.excess)}였습니다.`:'주가 대조 자료가 없습니다.'}</p>`:''}
      ${entries.length?table('수요와 후속 실적',['구분','달성률','SPY 대비','달성 / 실적 확인','주가 확인 / 전체','기업 수',
        '평균','중앙값','손실','절반 하락','5배 이상','QQQ 대비','누락 전손 시','최고 기업 제외','우위 / 시점','시점별 동일 비중 차이'],entries):'<p>이 기간에 해당하는 관측이 없습니다.</p>'}
      ${note('구분을 누르면 당시 판단과 후속 공시를 확인할 수 있습니다. 실적 달성은 4분기 매출이 연 10% 이상 늘고 영업흑자일 때입니다. 금융은 흑자에서 순이익이 연 10% 이상 성장한 경우입니다. 실적과 주가가 확인된 표본은 서로 다를 수 있습니다.')}
      ${note('중앙값 10% 이상에 60% 이상 증가하면 확장, 중앙값 음수에 증가 기업 40% 이하면 위축입니다. 5곳 또는 전체의 3분의 1 미만은 근거 부족입니다. 흐름이 전혀 없는 구간은 표시하지 않습니다.')}
      ${note('과거 결과를 확인한 뒤 별도로 세운 가설입니다. 위의 검증 대상 선택과 독립적입니다. 한 기업이 여러 번 나오고 동일 시기와 업종에 같은 신호가 부여됩니다. 업종 차이도 섞여 있어 예측력으로 단정할 수 없습니다.')}`;
  }
  const isOlder=h=>h.series[0].day<'2022';
  const periods={main:'36',vintage:'60'};
  let months='36',key='basket',kind='loss';
  function overview(el,report,u,direct=false,losses=false) {
    const {esc,icon}=u;
    const older=!!report.vintage;
    let pickGroup='slower',expanded=direct;
    el.innerHTML=`<div class="od-pane mk-block mk-issuer mk-report">
      <div class="mk-heading"><div><h2>저평가 성장주 검증</h2>
        <p>${older?'2020~21년 네 시점':'2022~25년 분기별 판단'} · ${iso(report.asof)}까지 추적</p></div>
        <select aria-label="검증 대상" data-m-cohort>${options({...original,...secondary},key,esc)}</select></div>
      <div class="mk-modes mk-terms">${Object.keys(report.horizons).map(n=>action(n,lengths[n]+' 후',months===n)).join('')}${switcher('overview',older,icon)}</div>
      ${older?'<p class="mk-caption mk-vintage">당시 주가와 거래량이 남은 네 시점에 같은 조건을 적용했습니다. 2022년 3월 이전에 사라진 종목은 일부 정산을 확인하지 못했습니다. 최근 표본과 따로 봅니다.</p>':''}
      <div data-m-stats></div></div><div data-m-breakdown></div>`;
    function render(){
      const h=report.horizons[months];
      const last=el.querySelector('.mk-flow');
      if (last) expanded=last.open;
      const before=el.querySelector('[data-m-recovery-study]')?.closest('details').open??losses;
      el.querySelector('[data-m-stats]').innerHTML=headline(h,key,months);
      el.querySelector('[data-m-breakdown]').innerHTML=`
        <div class="od-pane mk-block mk-sheet">
          <div class="mk-heading"><h3>성공과 실패를 함께 보기</h3>
            <select aria-label="검증 사례" data-m-kind>${options(kinds,kind,esc)}</select></div>
          <p class="mk-caption">유형별로 수익 또는 손실이 큰 사례를 최대 네 곳씩 골랐습니다. 저평가 선정에는 분산 한도 밖의 후보도 포함됩니다.</p>
          <div data-m-examples>${cases(h,kind,u)}</div>
          <a class="ui-link mk-audit-link" href="${route('records',older)}">${lengths[months]} 관측 ${count(h.groups.all.n)}건 검색 ${icon('right',15)}</a>
        </div>
        ${MarketComparison.summary(h,key,months,route('records',older))}
        ${MarketRecovery.summary(h,months,route('records',older))}
        ${growthStudy(h,months,key)}${checkup(h,key)}${comparison(h,months,u)}
        ${h.demandStudy?`<details class="mk-block od-pane mk-sheet mk-flow" ${expanded?'open':''}>
          <summary>구매 업종이 커지면 공급사도 성장했나요</summary>
          <div data-m-demand-study>${demandStudy(h,months,report.demandMap,pickGroup,esc)}</div></details>`:''}
        ${sensitivity(h,key,report.fee)}${splits(h,key,u)}${misses(h)}${older?'':longTerm(report)}${limits(h,report.coverage)}`;
      const opened=el.querySelector('[data-m-recovery-study]')?.closest('details');
      MarketContinuity.bind(el,h,months,u);
      if (opened) opened.open=before;
      el.querySelectorAll('[data-m-horizon]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.mHorizon===months));
    }
    el.onclick=e=>{
      const b=e.target.closest('[data-m-horizon]');
      if (b) {months=b.dataset.mHorizon;periods[older?'vintage':'main']=months;render();}
    };
    el.onchange=e=>{
      if (e.target.hasAttribute('data-m-group')) {
        pickGroup=e.target.value;
        el.querySelector('[data-m-demand-study]').innerHTML=demandStudy(report.horizons[months],months,report.demandMap,pickGroup,esc);
        el.querySelector('[data-m-group]').focus({preventScroll:true});
      }
      if (e.target.hasAttribute('data-m-cohort')) {key=e.target.value;render();}
      if (e.target.hasAttribute('data-m-kind')) {
        kind=e.target.value;
        el.querySelector('[data-m-examples]').innerHTML=cases(report.horizons[months],kind,u);
      }
    };
    render();
    if (direct) requestAnimationFrame(()=>el.querySelector('.mk-flow')?.scrollIntoView({block:'start'}));
    if (losses) requestAnimationFrame(()=>el.querySelector('[data-m-recovery-study]')?.closest('details').scrollIntoView({block:'start'}));
  }
  const growthRate=(x,cutoff)=>num(x)&&x!==cutoff&&Math.abs(x-cutoff)<.051?'+'+percent(x,4):delta(x);
  const scopes={all:'전체',union:'세 목록 합산',basket:'분산 선정',candidate:'저평가 전체',simple:'단순 성장',...secondary,...MarketRecovery.groups,
    spend:'투자 지출 추가 검사',extra:'투자 지출 확인 후 추가 통과',combined:'세 목록과 추가 통과 합계'};
  const results={all:'모든 결과',double:'2배 이상',five:'5배 이상',ten:'10배 이상',loss:'손실',half:'절반 이상 하락',
    missed:'저평가가 놓친 5배',outside:'세 목록이 놓친 5배',exit:'상장 종료 반영',missing:'확인 불가',
    'later-turn':'3년 뒤 흑자 전환','later-negative':'3년 뒤에도 순이익 0 이하','later-unknown':'3년 뒤 실적 미확인'};
  function expand(raw,report) {
    const cols=raw?.columns;
    const periods=Object.keys(report.horizons);
    if (raw?.version!==report.version || raw.asof!==report.asof || !Array.isArray(cols) ||
      report.vintage!==raw.vintage || report.signals!==raw.signals || report.controls!==raw.controls || !periods.length || !Array.isArray(raw.rows) ||
      report.spendVersion!==raw.spendVersion || (!!raw.spendData!==!!raw.spendVersion) ||
      (raw.signals && (!cols.includes('pulse')||!Array.isArray(raw.pulse)||!report.demandMap)) ||
      raw.rows.length!==report.horizons[periods[0]].groups.all.n ||
      !['day','cik','acc','t',...periods.map(n=>'m'+n)].every(k=>cols.includes(k))) throw Error('검증 기록 불일치');
    const seen=new Set();
    const rows=raw.rows.map(v=>{
      const r=Object.fromEntries(cols.map((c,i)=>[c,v[i]]));
      if (r.pulse) {
        if (!Array.isArray(r.pulse)||!raw.signals||r.pulse.length!==raw.pulse.length) throw Error('업종 기록 불일치');
        r.pulse=Object.fromEntries(raw.pulse.map((key,j)=>[key,r.pulse[j]]));
        if (!Object.hasOwn(cycles,r.pulse.peers)||r.pulse.driver&&(!Object.hasOwn(report.demandMap,r.pulse.driver)||
          !Object.hasOwn(cycles,r.pulse.phase))) throw Error('업종 분류 불일치');
      }
      const k=r.day+'/'+r.cik;
      if (!valid(r.t)||!source(r.cik,r.acc)||iso(r.day)==='미확인'||v.length!==cols.length||seen.has(k)) throw Error('검증 행 불일치');
      seen.add(k);
      return r;
    });
    if (raw.controls) MarketComparison.connect(rows,raw.matches,raw.spendData);
    MarketRecovery.connect(rows,raw,report);
    for (const [n,h] of Object.entries(report.horizons)) {
      const due=rows.filter(r=>r['m'+n]!=null),closed=due.filter(r=>num(r['m'+n][0]));
      const dates=new Map(h.series.map(s=>[s.day,s.end]));
      if (due.length!==h.groups.all.n || closed.length!==h.groups.all.known || due.some(r=>!dates.has(r.day))) throw Error('검증 기간 불일치');
      if (h.spending && (h.spending.changed.n!==due.filter(r=>r.spend).length||
          h.spending.changed.added!==due.filter(r=>r.spend?.after).length)) throw Error('투자 지출 표본 불일치');
      if (h.demandStudy) for (const r of due) {
        const next=r.pulse?.['report'+n],met=r.pulse?.['operating'+n];
        if (!!next!==(typeof met==='boolean')||next&&(!source(r.cik,next[0])||next[1]<=r.day||next[1]>dates.get(r.day)))
          throw Error('업종 결과 공시 불일치');
      }
    }
    return rows;
  }
  function filter(rows,f) {
    const q=f.q.trim().toUpperCase(),out='m'+f.months;
    return MarketComparison.initial(rows,f).filter(r=>{
      if (q && !(r.t.includes(q) || String(r.cik)===q || String(r.sic).startsWith(q))) return false;
      if (f.industry && f.industry!==r.industry) return false;
      if (f.flow && !demandGroup(r.pulse,r,f.flow)) return false;
      if (f.cycle && (f.flow==='peers'?r.pulse?.peers:r.pulse?.phase)!==f.cycle) return false;
      const item=r[out],gain=item?.[0];
      if (item==null || !MarketComparison.member(r,f.scope||'all')) return false;
      if (f.result==='all') return true;
      if (f.result?.startsWith('later-')) return Number(f.months)>=36 && (r.observed?.status||'unknown')===f.result.slice(6);
      if (f.result==='missing') return !num(gain);
      if (!num(gain)) return false;
      return (f.result==='double' && gain>=100) || (f.result==='five' && gain>=400) ||
        (f.result==='ten' && gain>=900) || (f.result==='loss' && gain<0) ||
        (f.result==='half' && gain<=-50) || (f.result==='missed' && !r.rank && gain>=400) ||
        (f.result==='outside' && !MarketComparison.member(r,'union') && gain>=400) ||
        (f.result==='exit' && item.length>2);
    }).sort((a,b)=>{
      const x=a[out][0],y=b[out][0];
      if (f.sort!=='date' && num(x)!==num(y)) return num(x)?-1:1;
      if (f.sort!=='date' && num(x) && x!==y) return f.sort==='high'?y-x:x-y;
      return b.day.localeCompare(a.day) || a.t.localeCompare(b.t);
    });
  }
  function demandProof(r,n,esc,map) {
    const p=r.pulse;
    if (!p) return '';
    const c=map?.[p.driver],proof=p['report'+n];
    const condition=`동종 실적 ${pick(cycles,p.peers)}${c?' · '+esc(c.source)+' '+flowType(c)+' '+pick(cycles,p.phase):''}${p.slower?' · 자체 4분기 매출 성장 10% 미만':''}`;
    if (!proof) return note(condition+(['12','36'].includes(n)?' · 후속 실적 미확인':''));
    const [acc,filed,key,from,to,op]=proof;
    const pace=to>=0?delta(100*((to/from)**(12/Number(n))-1)):'적자 전환';
    return note(condition)+`<p>${lengths[n]} 실적 ${p['operating'+n]?'달성':'미달'} · ${key==='net'?'순이익':'매출'} 연평균 ${pace}${num(op)?op>0?' · 영업흑자':' · 영업이익 0 이하':''} · ${filing({cik:r.cik,acc},'결과 공시 '+iso(filed))}</p>`;
  }
  function record(r,point,n,esc,map) {
    const z=r['m'+n],got=num(z[0]);
    const outcome=got?pick(paths,z[2]||'close'):pick(paths,z,'확인 불가');
    const tag=r.slot?'분산 선정 '+count(r.slot):pick(statuses,r.status,'검토');
    const stats=Object.keys(point).map(m=>[lengths[m],r['m'+m]==null?'미도래':
      num(r['m'+m][0])?delta(r['m'+m][0]):'미확인']);
    const p=point[n][r.day];
    return `<details class="mk-case" data-m-record="${esc(r.t)}">
      <summary><span>${esc(r.t)} <small>${iso(r.day)} · ${tag}</small></span><b>${got?delta(z[0]):outcome}</b></summary>
      <p>${esc(r.industry||'')} SIC ${esc(String(r.sic))} · CIK ${String(r.cik)} · ${filing(r,'당시 공시 '+iso(r.filed))}</p>
      <p>${pick(reasons,r.reason,'추가 확인')} ${r.change?'실적 전환 · '+pick(moves,r.change)+' · '+pick(phases,r.stage):''}</p>
      ${cells([['전년비',growthRate(r.growth,15)],['직전 분기 전년비',growthRate(r.prior,10)],['주식 수 전년비',delta(r.dilution)],
        ['당시 PER',times(r.pe)],['매출 배수',times(r.ps)],['당시 점수',count(r.score)],...stats])}
      <p>${iso(p.start)}~${iso(p.end)} · ${outcome} · SPY ${delta(p.benchmarks.SPY.gain)} · QQQ ${delta(p.benchmarks.QQQ.gain)}${got&&num(z[1])?' · 최대 낙폭 '+percent(z[1]):''}</p>
      ${MarketRecovery.conditions(r)}${MarketComparison.proof(r,n,esc)}${demandProof(r,n,esc,map)}${scaleAtDate(r,n)}${outcomeDetails(r,n)}
    </details>`;
  }
  function records(el,raw,report,{esc,icon,csvBtn}) {
    const rows=expand(raw,report);
    const older=!!report.vintage;
    const dates=Object.fromEntries(Object.entries(report.horizons).map(([n,h])=>[n,Object.fromEntries(h.series.map(x=>[x.day,x]))]));
    const [code,phase,period,result]=location.hash.split('/').slice(4);
    const flows=report.demandMap?demandOptions(report.demandMap):{};
    const flow=Object.hasOwn(flows,code)?code:'';
    const timing=Object.hasOwn(MarketComparison.times,code)?code:'';
    if ((timing||flow) && Object.hasOwn(dates,period)) periods[older?'vintage':'main']=months=period;
    const f={months,q:/^\d{1,10}$/.test(code)?code:'',scope:timing&&Object.hasOwn(scopes,phase)?phase:'all',
      result:timing&&Object.hasOwn(results,result)?result:'all',industry:'',sort:'date',timing,flow,cycle:flow&&Object.hasOwn(cycles,phase)?phase:''};
    const sectors=[...new Set(rows.map(x=>x.industry).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'ko'));
    const select=(k,label,values)=>`<select aria-label="${label}" data-m-filter="${k}">${options(values,f[k],esc)}</select>`;
    el.innerHTML=`<section class="od-pane mk-block mk-sheet mk-archive">
      <div class="mk-tools mk-count"><h2>종목별 판단 기록</h2>${switcher('records',older,icon)}</div>
      <p class="mk-vintage">${older?'2020~21년 네 시점 · 3년과 5년':'2022~25년 분기별 판단 · 6개월부터 3년'}</p>
      <p class="mk-caption">판단일에 공개된 공시를 대조합니다. 금융사의 전년비는 순이익, 그 외는 매출입니다. 아직 기간이 차지 않은 판단은 제외합니다.</p>
      <div class="mk-controls">
        <label class="od-search">${icon('search',17)}<input type="search" data-m-filter="q" aria-label="당시 종목 코드, CIK 또는 SIC" placeholder="종목·CIK·SIC" value="${f.q}"></label>
        ${select('months','보유 기간',Object.fromEntries(Object.keys(dates).map(n=>[n,lengths[n]])))}
        ${select('scope','선별 조건',scopes)}${select('result','결과',results)}
        ${sectors.length?select('industry','당시 산업',{'':'모든 산업',...Object.fromEntries(sectors.map(k=>[k,k]))}):''}
        ${select('sort','기록 정렬',{date:'최근 판단순',high:'수익 높은 순',low:'손실 큰 순'})}
      </div>
      <details class="mk-refine" ${timing||flow?'open':''}><summary>최초 판단${report.demandMap?'과 업종 신호':''} 조건</summary>
        <div class="mk-controls">
        ${select('timing','기업별 판단 시점',MarketComparison.times)}
        ${report.demandMap?select('flow','업종 신호 구분',{'':'모든 업종 신호',...flows})+
          select('cycle','업종 신호 단계',{'':'모든 단계',...cycles}):''}
        </div>
        ${note('최초 비교는 기업이 자료에 처음 등장한 날, 조건에 든 첫 시점은 선택한 선별 조건을 처음 통과한 날입니다. 이후 결과나 검색 조건으로 최초 날짜를 바꾸지 않습니다.')}
      </details>
      <div data-m-list></div>${citation()}</section>`;
    const list=el.querySelector('[data-m-list]');
    let offset=0;
    const size=18;
    function paint() {
      const items=filter(rows,f), n=f.months;
      const choice=el.querySelector('[data-m-filter=result]');
      for (const option of choice.options) if (option.value.startsWith('later-')) option.disabled=Number(n)<36;
      const csv=items.length?csvBtn('mk-records',['판단일','종목','CIK','SIC','산업','공시 접수번호','판정','판정 근거','저평가 순위','분산 순위','전환','가격 조건','전년비 %','직전 전년비 %','주식 수 %','PER','매출 배수','개월','진입일','종료일','결과','수익률 %','최대 낙폭 %','SPY %','QQQ %','연속 성장','항목','100달러당 필요 이익','유사 기업 달성','유사 기업 확인','3년 실제 이익','결과 공시','동종 실적','구매 업종 가설','구매 흐름','자체 매출 성장 10% 미만 확인','후속 실적 기준','실적 공시','접수일','대상 항목','시작 USD','종료 USD','종료 영업이익 USD',...MarketComparison.headers,...MarketRecovery.headers,'3년 뒤 순이익 상태'],
        items.map(r=>{
          const p=dates[n][r.day],v=r['m'+n],known=num(v[0]);
          return [r.day,r.t,r.cik,r.sic,r.industry,r.acc,pick(statuses,r.status),pick(reasons,r.reason),r.rank,r.slot,pick(moves,r.change),pick(phases,r.stage),
            r.growth,r.prior,r.dilution,r.pe,r.ps,n,p.start,p.end,pick(paths,known?v[2]||'close':v),known?v[0]:null,known?v[1]:null,p.benchmarks.SPY.gain,p.benchmarks.QQQ.gain,
            pick(MarketScreen.steps,r.step),r.scale?.unit,r.scale?.need,r.scale?.reached,r.scale?.known,
            Number(n)>=36&&r.scale?.unit?r.observed?.scale:null,Number(n)>=36?r.observed?.acc:null,
            pick(cycles,r.pulse?.peers),report.demandMap?.[r.pulse?.driver]?.source,pick(cycles,r.pulse?.phase),r.pulse?.slower?'해당':'',
            r.pulse?.['operating'+n]==null?'':r.pulse['operating'+n]?'달성':'미달',...(r.pulse?.['report'+n]||Array(6).fill(null)),
            ...MarketComparison.csv(r,n),...MarketRecovery.csv(r),Number(n)>=36?pick(profitChange,r.observed?.status,'미확인'):null];
        }),(older?'market-vintage-records-':'market-records-')+n+'m'):'';
      const end=Math.min(offset+size,items.length);
      list.innerHTML=`<div class="mk-tools mk-count"><strong role="status">${count(items.length)}건 · ${lengths[n]} 후</strong>${csv}</div>
        ${items.length?items.slice(offset,end).map(x=>record(x,dates,n,esc,report.demandMap)).join(''):'<p>이 기간과 조건에 해당하는 관측이 없습니다.</p>'}
        ${items.length>size?`<div class="mk-pager">
          <button type="button" class="btn small" data-m-step="-1" ${offset===0?'disabled':''}>이전</button>
          <span>${count(offset+1)}–${count(end)} / ${count(items.length)}</span>
          <button type="button" class="btn small" data-m-step="1" ${end>=items.length?'disabled':''}>다음</button></div>`:''}`;
    }
    function update(e) {
      const k=e.target.dataset.mFilter;
      if (!k||!Object.hasOwn(f,k)) return;
      f[k]=e.target.value;
      if (k==='months' && Number(f.months)<36 && f.result.startsWith('later-')) {
        f.result='all';
        el.querySelector('[data-m-filter=result]').value=f.result;
      }
      if (k==='timing' && f.timing==='paired' && f.scope==='all') {
        f.scope='union';
        el.querySelector('[data-m-filter=scope]').value='union';
      } else if (k==='scope' && f.scope==='all' && f.timing==='paired') {
        f.timing='first';
        el.querySelector('[data-m-filter=timing]').value='first';
      }
      if (k==='cycle' && f.cycle && !f.flow) {
        f.flow='buyers';
        el.querySelector('[data-m-filter=flow]').value=f.flow;
      } else if (k==='flow' && !f.flow) {
        f.cycle='';
        el.querySelector('[data-m-filter=cycle]').value='';
      }
      months=f.months;
      periods[older?'vintage':'main']=months;
      offset=0;
      paint();
    }
    el.oninput=e=>{if(e.target.type==='search') update(e);};
    el.onchange=e=>{if(e.target.type!=='search') update(e);};
    el.onclick=e=>{
      const step=e.target.closest('[data-m-step]');
      if (!step) return;
      offset+=Number(step.dataset.mStep)*size;
      paint();
      list.querySelector('summary')?.focus({preventScroll:true});
      list.scrollIntoView({block:'start'});
    };
    paint();
  }
  // The read receipt stays on this device and is set only by the reader.
  const markKey='marketChangesSeen-v1';
  function unseen(m,store) {
    const items=m.events||[];
    const last=store?.get(markKey,'');
    const i=last?items.findIndex(x=>JSON.stringify(x)===last):-1;
    return items.length-i-1;
  }
  function alert(m,store) {
    const n=unseen(m,store);
    return n?`<div class="alert"><span class="mk-badge">성장주</span><div class="what">
      <b><a href="${study}/follow">${m.business?'기존 기준 · ':''}후보와 공시 변경 ${count(n)}건 보기</a></b><span>최근 ${iso(m.events.at(-1).day)} · 이 기기에서 읽지 않은 항목</span></div></div>`:'';
  }
  function currentLink(x,m,esc) {
    return valid(x.t)&&Number.isSafeInteger(x.cik)&&x.cik>0&&m.digest&&x.reason!=='absent'?
      `<a class="ui-link" href="${MarketScreen.link(x.t)}/${x.cik}${m.business?'/sic':''}">${esc(x.t)}</a>`:esc(x.t);
  }
  function eventList(m,{esc,store}) {
    const items=m.events || [],n=unseen(m,store);
    const detail=x=>{
      if (x.kind==='left' && x.reason==='passed') return '저평가 조건 유지 · 순위나 산업별 한도로 분산 목록에서 제외';
      if (x.kind==='caution' && x.added?.length) return x.added.map(k=>pick(MarketCompany.filings,k,'추가 확인')).join(' · ');
      if (x.kind==='report') return '새 분기 또는 연간 공시로 재평가했습니다.';
      if (x.kind==='growth'||x.kind==='growthLost') {
        if (x.step) return pick(MarketScreen.steps,x.step,'성장 조건 확인');
        if (!['absent','notice'].includes(x.reason)) return '연속 성장·주당 성장·재무 조건을 다시 확인하세요.';
      }
      if (x.kind==='turn' || x.kind==='turnLost') {
        if (x.stage) return pick(moves,x.signal,'실적 변화')+' · '+pick(MarketScreen.phases,x.stage,'확인 필요');
        if (x.reason!=='absent' && x.reason!=='notice') return '전환과 가격 조건을 동시에 확인하지 못했습니다.';
      }
      return pick(reasons,x.reason,'확인 필요');
    };
    return `<div class="od-pane mk-block mk-sheet">
      <div class="mk-tools mk-count"><h3>후보와 공시 변경 ${n?`<span class="mk-badge">새 항목 ${count(n)}</span>`:''}</h3>
      ${n?'<button type="button" class="btn small" data-m-read>모두 읽음</button>':''}</div>
      ${items.length?table('최근 변경 내역',['종목','변경일','구분','당시 사유'],items.slice().reverse().map((x,i)=>
        [currentLink(x,m,esc),iso(x.day),pick(events,x.kind,'변경')+(i<n?' · 새 항목':''),detail(x)])):
        '<p>첫 자료를 기준으로 다음 갱신부터 달라진 내용이 쌓입니다.</p>'}
      ${note('최근 90일 내 최대 600건입니다. 읽음 표시는 이 브라우저에만 저장됩니다. 외부로 알림을 보내지 않습니다.')}
      <p role="status" data-m-notice></p></div>`;
  }
  function performance(cohort) {
    const positions=cohort.positions;
    const pick=cohort.selected.map(r=>positions[r.t]||{});
    const mean=x=>x.length?x.reduce((s,y)=>s+y,0)/x.length:null;
    return ['now',...Object.keys(lengths)].map(h=>{
      const gain=p=>h==='now'?p&&!p.stop&&!p.pending?p.gain:null:p?.marks?.[h]?.gain;
      const gains=pick.map(gain).filter(num), spy=gain(positions.SPY),qqq=gain(positions.QQQ);
      const average=mean(gains);
      const vs=b=>num(average)&&num(b)?average-b:null;
      const floor=pick.length?(gains.reduce((s,y)=>s+y,0)-100*(pick.length-gains.length))/pick.length:null;
      return {h,known:gains.length,total:pick.length,average,spy,qqq,sp:vs(spy),q:vs(qqq),floor};
    });
  }
  function tracking(m,cohort,{csvBtn,esc},mode) {
    const growth=mode==='growthLedger', experimental=mode!=='ledger';
    const {positions,observed,reference,selected}=cohort;
    const results=performance(cohort),s=results[0];
    const fmt=p=>p?.stop?pick(stops,p.stop,'확인 필요'):p?.pending?'시세 확인 중':num(p?.gain)?delta(p.gain):'시작 전';
    const attribution=selected.map(x=>{
      const p=positions[x.t]||{};
      return [currentLink(x,m,esc),fmt(p),num(p.entry)?price(p.entry):'–',percent(p.drawdown),pairs(p.observations,p.gaps),count(x.score),delta(x.growth),
        ...(growth?[price(x.scale?.need),price(x.scale?.median),pairs(x.scale?.reached,x.scale?.known)]:
          [percent(x.hurdle),points(x.gap),num(x.reference?.reached)?pairs(x.reference.reached,x.reference.known):'–']),filing(x,'근거')];
    });
    const gapped=selected.filter(x=>positions[x.t]?.gaps>0).length;
    const csv=csvBtn('mk-forward',['판단일','기준 종가일','종목','CIK','당시 종가','순위','점수','요구 성장 %','여유 %p','공시','추적 시작','진입가','확인일','수익률 %','중단·보류','6개월 %','1년 %','3년 %','5년 %','비교 기준','100달러당 필요 이익','당시 가정 PER','당시 가정 희석 %','과거 달성','과거 확인',
      '지정 시작일','종가 확인 일수','중간 공백 일수',...Object.values(lengths).map(h=>h+' 평가일 또는 미확인')],
      [...selected,{t:'SPY'},{t:'QQQ'}].map(x=>{
        const p=positions[x.t]||{};
        return [observed,reference,x.t,x.cik,x.quote,x.slot,x.score,x.hurdle,x.gap,x.acc,p.start,p.entry,p.asof,
          p.pending||p.stop?null:p.gain,p.stop||p.pending,...Object.keys(lengths).map(h=>p.marks?.[h]?.gain),
          x.scale?.unit,x.scale?.need,x.scale?.multiple,x.scale?.dilution,x.scale?.reached,x.scale?.known,
          cohort.expected,p.observations,p.gaps,...Object.keys(lengths).map(h=>p.marks?.[h]?.day||(p.marks?.[h]?.stop?'해당일 미확인':''))];
      }),'market-'+(growth?'growth':experimental?'turn':'follow')+'-'+observed);
    return `<div class="mk-signal">
      <p class="mk-kicker">${iso(observed)} 선정 · ${iso(reference)} 기준 종가</p>
      <h3>${count(s.total)}곳 ${positions.SPY?.start?iso(positions.SPY.start)+'부터 추적':positions.SPY?.stop?'진입가 미확인':'선정 후 첫 종가 대기'}</h3>
      <p>${positions.SPY?.start?'최근 평가일 '+iso(cohort.marked)+' · 가격을 확인한 '+count(s.known)+'곳의 평균 '+delta(s.average):
        positions.SPY?.stop?iso(cohort.expected)+' 지정일 가격을 확인하지 못해 수익률을 계산하지 않습니다.':
          '선정한 미국 날짜 다음 거래일'+(cohort.expected?'('+iso(cohort.expected)+')':'')+' 종가부터 계산합니다. 지금은 수익률을 매기지 않습니다.'}</p>
      ${gapped?`<p class="mk-warning">${count(gapped)}곳은 종가 공백이 있어 실제 낙폭이 더 컸을 수 있습니다.</p>`:''}
    </div>
    ${positions.SPY?.start?table('기간별 실제 추적',['기간','확인 / 전체','평균','SPY 대비','QQQ 대비','미확인 전액 손실','평가일'],
      results.map(r=>{
        const mark=positions.SPY.marks?.[r.h];
        const stamp=r.h==='now'?iso(cohort.marked):mark?.day?iso(mark.day):mark?.stop?'확인 불가':'미도래';
        return [r.h==='now'?'현재':lengths[r.h],stamp==='미도래'?stamp:pairs(r.known,r.total),delta(r.average),points(r.sp),points(r.q),num(r.spy)?delta(r.floor):'–',stamp];
      })):''}
    <div class="mk-tools mk-count"><h3>처음 선정한 기업</h3>${csv}</div>
    ${table('처음 선정한 기업',['종목','현재 변화','진입가','최대 낙폭','확인 / 공백 일수','점수','전년비',...(growth?['필요 이익','과거 중앙값']:['필요 성장','성장 여유']),'과거 달성 / 확인','당시 공시'],attribution)}
    ${note((growth?'당시 연속 성장과 가격 조건을 통과한 기업입니다. 필요 이익은 매출 또는 금융 자기자본 100달러당 3년 뒤 순이익입니다.':
        experimental?'당시 실적 전환과 가격·현금 조건에 든 전체 기업입니다.':'당시 저평가 순서대로 최대 20곳, 같은 산업군당 최대 2곳입니다.')+
        (experimental?' 과거 성과를 보고 만든 별도 기준입니다.':'')+' 종목을 누르면 지금의 분석을 엽니다. 과거 달성은 당시 이익 조건을 충족한 다른 회사 수입니다. 명단과 처음 근거는 바뀌지 않습니다.')}
    ${note('배당·비용·세금·환율을 제외한 달러 가격입니다. 만기가 휴장일이면 다음 거래일 종가를 씁니다. 수집 누락은 해당 날짜만 다시 확인하고 다른 날의 가격을 대신 쓰지 않습니다. 낙폭은 마지막 확인일까지 관측한 종가 기준입니다. 종목 연결이나 분할이 불명확하면 평가를 멈추고 확인 불가 건도 분모에 남깁니다.')}`;
  }
  function follow(el,m,u) {
    const keys=['ledger','turnLedger','growthLedger'];
    const tags=[...new Set(keys.flatMap(k=>Object.keys(m[k]||{})))].filter(k=>/^\d{4}-\d\d$/.test(k)).sort().reverse();
    let mode=keys.find(k=>m[k]?.[tags[0]])||'ledger';
    el.innerHTML=`<div class="od-pane mk-block mk-sheet">
      <div class="mk-heading"><div><h2>선정 후 실전 추적</h2><p>매월 첫 선정 결과를 고정하고 6개월·1년·3년·5년 뒤를 봅니다.</p></div>
      ${tags.length?`<select data-m-run aria-label="선정 월">${options(Object.fromEntries(tags.map(x=>[x,x])),tags[0],u.esc)}</select>`:''}</div>
      ${m.failed||m.lag?'<p class="mk-warning">새 가격 또는 공시 자료가 늦어져 기존 기록을 그대로 표시합니다.</p>':''}
      <div class="mk-modes" role="group" aria-label="선정 기준">
        <button type="button" class="mk-pick" data-m-strategy="ledger">분산 선정</button>
        <button type="button" class="mk-pick" data-m-strategy="turnLedger">전환과 가격</button>
        <button type="button" class="mk-pick" data-m-strategy="growthLedger">연속 성장과 가격</button>
      </div>
      <div data-m-track></div>
      </div><div data-m-initial></div><div data-m-events>${eventList(m,u)}</div>`;
    MarketFirst.mount(el.querySelector('[data-m-initial]'),m,u,currentLink);
    function render() {
      el.querySelectorAll('[data-m-strategy]').forEach(b=>b.setAttribute('aria-pressed',mode===b.dataset.mStrategy));
      const month=el.querySelector('[data-m-run]')?.value;
      const cohort=month&&m[mode]?.[month];
      el.querySelector('[data-m-track]').innerHTML=cohort?tracking(m,cohort,u,mode):'<p>이 기준으로 선정된 기록이 아직 없습니다.</p>';
    }
    render();
    el.onchange=e=>{
      if (e.target.hasAttribute('data-m-run')&&tags.includes(e.target.value))
        render();
    };
    el.onclick=e=>{
      const button=e.target.closest('[data-m-strategy]');
      if (button) {mode=button.dataset.mStrategy;render();return;}
      if (!e.target.closest('[data-m-read]')) return;
      u.store.set(markKey,JSON.stringify(m.events.at(-1)));
      el.querySelector('[data-m-events]').innerHTML=eventList(m,u);
      el.querySelector('[data-m-notice]').textContent=unseen(m,u.store)?'이 기기에 저장하지 못했습니다.':'읽음 처리했습니다.';
    };
  }
  async function mount(host,m,part,u) {
    const older=part==='vintage'||part==='vintage-records';
    const mode=part==='vintage-records'?'records':Object.hasOwn(screens,part)?part:'overview';
    host.innerHTML=nav(mode,m,u.icon,older)+'<div data-m-lab><p class="mk-loading" role="status">검증 기록을 대조하고 있습니다.</p></div>';
    const el=host.querySelector('[data-m-lab]');
    if (mode==='follow') {follow(el,m,u);return;}
    if (mode==='portfolio') {
      const archive=await u.request('studies/market-portfolio.json');
      if (el.isConnected) MarketPortfolio.mount(el,archive,u,paths,citation);
      return;
    }
    const [report,raw]=await Promise.all([u.request(older?'studies/market-vintages.json':'studies/market-validation.json'),
      mode==='records'?u.request(older?'studies/market-vintage-records.json':'studies/market-records.json'):null]);
    if (!el.isConnected) return;
    months=periods[older?'vintage':'main'];
    if (part==='union') {key='union';periods.main=months='36';}
    if (part==='demand' && months==='6') periods.main=months='36';
    if (part==='recovery') periods.main=months='36';
    if (report?.version!==1 || !!report.vintage!==older || !report.horizons?.[months]?.groups?.basket) throw Error('검증 자료 확인 필요');
    if (mode==='records') records(el,raw,report,u);
    else overview(el,report,u,part==='demand',part==='recovery');
  }
  return {mount,filter,expand,alert,unseen,performance,citation,paths,lengths,stops};
})();
if (typeof module!=='undefined') module.exports=MarketValidation;
