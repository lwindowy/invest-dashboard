'use strict';
// First comparable observation and first selection have different denominators.
// Never drop an issuer's first observation because the eventual price is unknown.
const MarketComparison=(()=>{
  const {num,delta,count,points,iso,percent}=MarketScreen;
  const {note,panel,table,cells,source}=MarketCompany;
  const names={union:'세 목록 합산',basket:'분산 선정',candidate:'저평가 전체',discountTurn:'전환과 가격',room:'연속 성장과 가격'};
  const times={'':'전체 시점',first:'조건에 든 첫 시점',initial:'최초 비교 시점',paired:'첫 선정 · 동종 대조 완료'};
  const codes={basket:1,candidate:2,discountTurn:4,room:8,union:15};
  const bits=r=>Number(!!r.slot)+2*!!r.rank+4*(r.stage==='relative')+8*(r.step==='pass');
  const member=(r,key)=>key==='all'||(key==='early'&&r.change)||(key==='sustained'&&r.step)||!!(bits(r)&codes[key]);
  const pair=(x,y)=>count(x)+' / '+count(y);
  const dollar=n=>num(n)?'$'+(n/1e8).toLocaleString('ko-KR',{maximumFractionDigits:2})+'억':'–';
  function connect(rows,list) {
    const byKey=new Map(rows.map(r=>[r.day+'/'+r.cik,r]));
    for (const [day,candidates] of Object.entries(list)) {
      for (const [cik,flag,cap,others] of candidates) {
        const r=byKey.get(day+'/'+cik);
        if (!r||r.match||!num(cap)||cap<=0||!flag||flag!==bits(r)||![0,3].includes(others.length)||
            new Set(others.map(x=>x[0])).size!==others.length) throw Error('대조 기업 수 불일치');
        r.match={cap,others:others.map(([id,size])=>{
          const item=byKey.get(day+'/'+id);
          if (!item||bits(item)||!num(size)||size<=0||Math.max(cap,size)>4*Math.min(cap,size)+4||
              item.sic.slice(0,2)!==r.sic.slice(0,2)) throw Error('대조 기준 불일치');
          return {item,size};
        })};
      }
    }
    if (rows.some(r=>!!bits(r)!==!!r.match)) throw Error('최초 선정 검증 누락');
  }
  function difference(r,n) {
    const selected=r['m'+n]?.[0],v=r.match?.others.map(x=>x.item['m'+n]?.[0]);
    return num(selected)&&v?.length===3&&v.every(num)?selected-v.reduce((sum,x)=>sum+x,0)/3:null;
  }
  function initial(rows,f) {
    if (!f.timing) return rows;
    const seen=new Map();
    for (const r of rows) {
      if (r['m'+f.months]==null || (f.timing!=='initial'&&!member(r,f.scope))) continue;
      const prior=seen.get(r.cik);
      if (!prior || prior.day>r.day) seen.set(r.cik,r);
    }
    const all=[...seen.values()];
    return f.timing==='paired'?all.filter(r=>num(difference(r,f.months))):all;
  }
  function summary(h,key,months,href) {
    if (!h.issuerStudy) return '';
    const {baseline,lanes}=h.issuerStudy;
    const focus=Object.hasOwn(names,key)?key:'union';
    const {signal,eligible,matched}=lanes[focus];
    const link=(k,t,label,result='all')=>`<a class="ui-link" href="${href}/${t}/${k}/${months}/${result}">${label} →</a>`;
    const records=Object.keys(names).map(k=>{
      const {signal:s,matched:m,eligible:e}=lanes[k];
      return [link(k,'first',names[k]),pair(s.known,s.total),points(s.excess),points(s.medianExcess),
        points(s.lessThree),points(s.lower),count(s.five),count(s.half),points(m.gap),pair(m.wins,m.complete),count(e.five)];
    });
    return panel('같은 회사를 한 번만 세면 어땠나요',`<div data-m-first>
      <h4>${names[focus]} · 기업별 첫 선정</h4>
      <p>처음 조건에 든 ${count(signal.total)}곳 가운데 ${count(signal.known)}곳의 주가를 확인했습니다. 그중 ${count(signal.five)}곳은 5배 이상 올랐고 ${count(signal.half)}곳은 절반 이상 하락했습니다.</p>
      ${cells([['SPY 대비 평균',points(signal.excess)],['SPY 대비 중앙값',points(signal.medianExcess)],['상위 3곳 제외',points(signal.lessThree)],
        ['SPY보다 높은 비중',signal.known?percent(signal.wins*100/signal.known):'–']])}
      ${note('시장 대비 수익이 가장 높았던 세 기업을 빼고 평균 차이를 다시 계산했습니다. 첫 결과를 모르는 기업은 나중 결과로 교체하지 않습니다.')}
      <h4>비슷한 회사보다 좋았나요</h4>
      <p>${count(matched.placed)}곳에 대조 기업을 연결했고 모두의 주가를 확인한 ${count(matched.complete)}곳 중 ${count(matched.wins)}곳이 대조 기업 평균을 앞섰습니다.</p>
      ${cells([['대조군 대비 평균',points(matched.gap)],['차이의 중앙값',points(matched.median)],['누락을 전손 처리하면',points(matched.bothMissingLost)],
        ['중복 제외 대조 기업',count(matched.distinct)+'곳']])}
      ${matched.complete?link(focus,'paired','대조 기업과 공시 보기'):''}
      ${note('같은 날, 업종 코드 앞 두 자리·회계 유형·흑자 여부가 같고 시가총액이 ¼~4배인 미선정 기업 중 규모가 가까운 세 곳입니다. 빈자리를 훗날 주가가 남은 기업으로 대체하지 않습니다. 전손 가정에서는 양쪽 미확인 건을 각각 −100%로 둡니다.')}
      <h4>처음부터 포착했나요</h4>
      <p>${count(baseline.total)}곳의 첫 비교 시점에 ${count(eligible.total)}곳이 조건에 들었습니다. 결과를 확인한 ${count(baseline.known)}곳 가운데 5배가 된 ${count(baseline.five)}곳 중 ${count(eligible.five)}곳, 절반 이상 하락한 ${count(baseline.half)}곳 중 ${count(eligible.half)}곳을 그날 골랐습니다.</p>
      <div class="mk-tools">${link('all','initial','최초 시점 5배 사례','five')} ${link(focus,'initial','첫날 선정 후 급락','half')}</div>
      ${table('각 조건의 최초 선정 비교',['첫 선정','확인 / 전체','SPY 대비','차이 중앙값','상위 3곳 제외','누락 전손 시','5배 이상','절반 하락','동종 대비','우위 / 대조','첫날 5배 포착'],records)}
      ${note('각 조건을 누르면 개별 사례가 열립니다. 위의 실적 전환 전체·연속 성장 전체·비교 대상 전체 선택 시 이 표의 설명은 가격 조건을 통과한 세 목록을 합쳐서 보여 줍니다. 과거 결과를 확인한 뒤 실시한 추가 검증입니다. 대조 기업은 중복될 수 있고 같은 기간의 업황 영향을 받습니다.')}
      </div>`);
  }
  function proof(r,n,esc) {
    const m=r.match;
    if (!m) return '';
    if (!m.others.length) return note('당시 업종·규모·흑자 여부가 비슷한 미선정 기업 세 곳을 찾지 못해 대조를 보류했습니다.');
    const d=difference(r,n);
    const group=[{item:r,size:m.cap},...m.others];
    return `<h4 data-m-pair>판단 당시 동종 기업 세 곳과 비교</h4>
      ${table('같은 시점의 대조 기업',['기업','추정 시총','수익률','당시 공시'],group.map(({item:x,size})=>
        [esc(x.t),dollar(size),delta(x['m'+n]?.[0]),`<a class="ui-link" href="${source(x.cik,x.acc)}" target="_blank" rel="noopener noreferrer">${iso(x.filed)} ↗</a>`]))}
      ${note(num(d)?'첫 줄이 선정 기업입니다. 같은 기간 나머지 세 기업의 평균에 비해 '+points(d)+'입니다.':'기업 네 곳의 주가가 모두 확인돼야 평균과의 차이를 계산합니다.')}`;
  }
  const headers=['당시 추정 시총 USD','동종 3곳 대비 %p',...[1,2,3].flatMap(i=>['종목','CIK','추정 시총 USD','수익률 %','공시'].map(k=>'대조 '+i+' '+k))];
  function csv(r,n) {
    return [r.match?.cap,difference(r,n),...[0,1,2].flatMap(i=>{
      const a=r.match?.others[i],x=a?.item,v=x?.['m'+n]?.[0];
      return [x?.t,x?.cik,a?.size,num(v)?v:null,x?.acc];
    })];
  }
  return {connect,member,difference,initial,summary,proof,times,headers,csv};
})();
if (typeof module!=='undefined') module.exports=MarketComparison;
