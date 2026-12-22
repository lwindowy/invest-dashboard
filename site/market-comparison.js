'use strict';
// First comparable observation and first selection have different denominators.
// Never drop an issuer's first observation because the eventual price is unknown.
const MarketComparison=(()=>{
  const {num,delta,count,points,iso,percent,reasons}=MarketScreen;
  const {note,panel,table,cells,source}=MarketCompany;
  const names={union:'세 목록 합산',basket:'분산 선정',candidate:'저평가 전체',discountTurn:'전환과 가격',room:'연속 성장과 가격'};
  const times={'':'전체 시점',first:'조건에 든 첫 시점',initial:'최초 비교 시점',paired:'첫 선정 · 동종 대조 완료'};
  const codes={basket:1,candidate:2,discountTurn:4,room:8,union:15};
  const bits=r=>Number(!!r.slot)+2*!!r.rank+4*(r.stage==='relative')+8*(r.step==='pass');
  const member=(r,key)=>key==='all'||(key==='early'&&r.change)||(key==='sustained'&&r.step)||!!(bits(r)&codes[key])||MarketRecovery.member(r,key)||
    (key==='simple'&&r.growth>=15&&r.prior>=10)||
    (key==='spend'&&!!r.spend)||(key==='extra'&&!!r.spend?.after)||(key==='combined'&&!!(bits(r)||r.spend?.after));
  const equipment='PaymentsToAcquirePropertyPlantAndEquipment';
  const scope=a=>a.basis===equipment?'기존 유형자산 항목':'대체 항목';
  const lanes=a=>['candidate','discountTurn','room'].filter(k=>a.after&codes[k]).map(k=>names[k]).join(' · ')||'추가 선정 없음';
  const pair=(x,y)=>count(x)+' / '+count(y);
  const dollar=n=>num(n)?'$'+(n/1e8).toLocaleString('ko-KR',{maximumFractionDigits:2})+'억':'–';
  function connect(rows,list,spend) {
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
    for (const [day,values] of Object.entries(spend||{})) {
      for (const [cik,acc,basis,prior,capex,ocf,before,after,reason] of values) {
        const r=byKey.get(day+'/'+cik);
        if (!r||r.spend||r.acc!==acc||before!==0||bits(r)||!Number.isInteger(after)||after<0||after>14||after%2||
          Boolean(after&2)!==(reason==='passed')||!Object.hasOwn(reasons,reason)||!num(capex)||capex<0||!num(ocf)||
          !/^[A-Za-z]{5,90}$/.test(basis)||(prior!==null&&!source(cik,prior))) throw Error('투자 지출 비교 불일치');
        r.spend={basis,prior,capex,ocf,after,reason};
      }
    }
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
  function spending(h,link) {
    const test=h.spending;
    if (!test) return '';
    const {same,other,changed,earliest,combined}=test;
    const a=changed.first,b=h.issuerStudy.lanes.union.signal;
    const rows=[[link('union','first','기존 세 목록'),b],[link('extra','first','추가로 통과'),a],
      [link('combined','first','합친 결과'),combined]].map(([key,x])=>
        [key,pair(x.known,x.total),points(x.excess),points(x.medianExcess),count(x.five),count(x.half)]);
    return `<div data-m-spending><h4>투자 지출이 비어 있던 기업도 확인하면</h4>
      <p>영업현금만 알던 ${count(changed.n)}건에서 투자액을 찾아 ${count(changed.added)}건이 추가로 통과했습니다.
      기업별 첫 비교일에 새로 잡힌 ${count(earliest.total)}곳 중 주가 확인은 ${count(earliest.known)}곳, 5배 이상은 ${count(earliest.five)}곳, 절반 이상 하락은 ${count(earliest.half)}곳입니다.</p>
      ${table('투자액 확인 전후 기업별 첫 통과',['첫 통과','확인 / 전체','SPY 대비','차이 중앙값','5배 이상','절반 하락'],rows)}
      ${note((same.n?'기존 유형자산 항목을 누적액으로 복원한 '+count(same.n)+'건 중 '+count(same.added)+'건, ':'')+'생산용 자산 등 다른 항목을 쓴 '+count(other.n)+'건 중 '+count(other.added)+'건이 통과했습니다. 각 줄은 해당 조건을 처음 충족한 날 기준입니다. 합친 결과에서는 한 기업을 한 번만 셉니다.')}
      ${note('당시 주가와 동종 기준을 고정하고 한 기업씩 재계산했습니다. 무형자산 등이 포함될 수 있어 이 실험은 원래 순위와 별개입니다.')}
      ${link('spend','initial','첫 비교일에 투자액을 확인한 사례')}</div>`;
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
      ${spending(h,link)}
      </div>`);
  }
  function proof(r,n,esc) {
    if (r.spend) {
      const a=r.spend;
      return `<h4 data-m-outlay>투자 지출 추가 검사 · ${scope(a)}</h4><p>${lanes(a)}</p>
        <p>영업현금 ${dollar(a.ocf)} − 투자 지출 ${dollar(a.capex)} = 잉여현금 ${dollar(a.ocf-a.capex)}</p>
        ${note('재계산한 저평가 기준 · '+reasons[a.reason])}
        ${note((a.basis===equipment?'같은 항목의 누적액':'무형자산 등이 포함될 수 있는 별도 항목')+'으로 계산했습니다. 기존 순위는 유지합니다.')}
        <p class="mk-caption" style="overflow-wrap:anywhere">${esc(a.basis)}</p>
        ${a.prior?`<a class="ui-link" href="${source(r.cik,a.prior)}" target="_blank" rel="noopener noreferrer">직전 연간 공시 ↗</a>`:''}`;
    }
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
  const headers=['당시 추정 시총 USD','동종 3곳 대비 %p',...[1,2,3].flatMap(i=>['종목','CIK','추정 시총 USD','수익률 %','공시'].map(k=>'대조 '+i+' '+k)),
    '추가 검사 항목','사용한 연간 공시','영업현금 USD','투자 지출 USD','잉여현금 USD','추가 통과','추가 검사 저평가 판정 근거'];
  function csv(r,n) {
    const a=r.spend;
    return [r.match?.cap,difference(r,n),...[0,1,2].flatMap(i=>{
      const a=r.match?.others[i],x=a?.item,v=x?.['m'+n]?.[0];
      return [x?.t,x?.cik,a?.size,num(v)?v:null,x?.acc];
    }),a?.basis,a?.prior,a?.ocf,a?.capex,a?a.ocf-a.capex:null,a&&lanes(a),a&&reasons[a.reason]];
  }
  return {connect,member,difference,initial,summary,proof,times,headers,csv};
})();
if (typeof module!=='undefined') module.exports=MarketComparison;
