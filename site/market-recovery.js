'use strict';
// These nested operating checks are independent of the three tracked lists.
// Retain an explicit third state for missing disclosures.
const MarketRecovery=(()=>{
  const {num,percent,count,delta,points,times,pick}=MarketScreen;
  const {note,cells,panel,table}=MarketCompany;
  const groups={preProfit:'흑자 전 기업',improving:'흑자 전 · 영업',funded:'흑자 전 · 자금',belowSales:'흑자 전 · 가격'};
  const keys=Object.keys(groups);
  const short=['흑자 전','영업 기준','자금 기준까지','매출 배수까지'];
  const member=(r,k)=>!!r.recovery&&Object.hasOwn(groups,k)&&r.recovery.level>=keys.indexOf(k);
  const pass=v=>v===true?'충족':v===false?'미달':'미확인';
  const ratio=(x,y)=>count(x)+' / '+count(y);
  const label=r=>short[r.recovery?.level]||'미확인';
  const fields=['level','sales','margin','funds','price','perShare','opMargin','improvement','fcf','runway','liabilities','peer'];
  const method='분기 매출 8%와 주당 매출 5% 이상 성장에 영업흑자 또는 영업이익률 3%p 이상 개선을 요구합니다. 그중 잉여현금이 0 이상이거나 현금이 적자 24개월분 이상이고, 부채가 자산의 85% 이하, 주식 수 증가가 10% 이하인 곳을 남깁니다. 마지막으로 매출 배수가 동종 5곳 이상의 중앙값 이하인지 봅니다.';
  const captions=['최근 4분기 순이익이 0 이하인 일반 기업입니다.','매출·주당 매출 성장과 영업흑자 또는 이익률 개선을 확인했습니다.',
    '영업 기준에 이어 잉여현금·부채·주식 수 기준을 확인했습니다.','영업·자금 기준을 충족했고 매출 배수가 동종 중앙값 이하입니다.'];
  function caption(k) {
    return captions[keys.indexOf(k)]+' 흑자 전 관찰용이며 저평가 판정은 보류합니다.';
  }
  function connect(rows,raw,report) {
    if (report.recoveryVersion!==raw.recoveryVersion || !!raw.recoveryVersion!==!!raw.recoveryData)
      throw Error('흑자 전 자료 버전 불일치');
    if (!raw.recoveryData) return;
    if (JSON.stringify(fields)!==JSON.stringify(raw.recoveryFields)) throw Error('검사 항목 불일치');
    const index=new Map(rows.map(r=>[r.day+'/'+r.cik,r]));
    for (const [day,records] of Object.entries(raw.recoveryData)) {
      for (const [cik,...data] of records) {
        const r=index.get(day+'/'+cik);
        const a=Object.fromEntries(fields.map((k,i)=>[k,data[i]]));
        const level=!a.sales||!a.margin?0:!a.funds?1:a.price?3:2;
        if (!r||r.recovery||r.reason!=='loss'||data.length!==fields.length||a.level!==level||
          !data.slice(1,5).every(x=>typeof x==='boolean'||x===null)||
          !data.slice(5).every(x=>num(x)||x===null)||(a.price!==null)!==(a.peer>0))
          throw Error('흑자 전 판단 불일치');
        r.recovery=a;
      }
    }
    for (const [n,h] of Object.entries(report.horizons)) {
      const active=rows.filter(r=>r.recovery&&r['m'+n]!=null);
      if (keys.some(k=>active.filter(r=>member(r,k)).length!==h.recovery?.[k]?.n)) throw Error('흑자 전 표본 불일치');
    }
  }
  function conditions(r) {
    const a=r.recovery;
    if (!a) return '';
    const reserves=num(a.fcf)&&a.fcf>=0?'잉여현금 0 이상':num(a.runway)?a.runway.toFixed(1)+'개월':'현금 여력 미확인';
    return `<div data-m-recovery><h4>흑자 전 점검 · ${label(r)}</h4>
      ${table('흑자 전 점검 항목',['기준','판정','확인한 수치'],[
        ['매출',pass(a.sales),'전년비 '+delta(r.growth)+' · 주당 '+delta(a.perShare)],
        ['영업',pass(a.margin),'이익률 '+percent(a.opMargin)+' · 전년비 '+points(a.improvement)],
        ['자금',pass(a.funds),reserves+' · 부채 '+percent(a.liabilities)+' · 주식 수 '+delta(r.dilution)],
        ['매출 배수',pass(a.price),times(r.ps)+' / 동종 '+times(a.peer)]
      ])}
      ${note('각 행의 충족 여부는 따로 봅니다. 첫 두 항목부터 차례로 통과해야 다음 단계에 포함됩니다.')}
      ${note(method+' 향후 증자와 부채 상환은 별도로 확인하세요.')}</div>`;
  }
  function summary(h,n,href) {
    const groups=h.recovery;
    if (!groups) return '';
    const link=(k,t,label,result='all')=>`<a class="ui-link" href="${href}/${t}/${k}/${n}/${result}">${label} →</a>`;
    const items=keys.map((k,i)=>{
      const {signal:g,initial:b,accounting:a}=groups[k];
      return [link(k,'first',short[i]),ratio(g.known,g.total),delta(g.median),points(g.excess),points(g.medianExcess),
        points(g.lessThree),points(g.lower),ratio(g.five,g.half),ratio(b.five,b.half),
        ...(a?[ratio(a.turn.total,a.turn.total+a.negative.total)]:[])];
    });
    const {signal:s,accounting:a}=groups.belowSales;
    const base=groups.preProfit.signal;
    const turn=a?table('3년 뒤 흑자 전환과 주가 결과',['3년 뒤 순이익','기업','주가 확인','수익 중앙값','5배','절반 하락'],
      [['turn','흑자'],['negative','0 이하'],['unknown','미확인']].map(([k,label])=>{
        const x=a[k];
        return [link('belowSales','first',label,'later-'+k),count(x.total),count(x.known),delta(x.median),count(x.five),count(x.half)];
      })):'';
    return panel('흑자 전 기업을 일찍 찾을 수 있었나요',`<div data-m-recovery-study>
      <p>흑자 전 기업 ${count(base.total)}곳 중 마지막 가격 조건까지 통과한 곳은 ${count(s.total)}곳입니다. 그중 ${count(s.known)}곳의 주가를 확인했고 5배 이상 상승 ${count(s.five)}곳, 절반 이상 하락 ${count(s.half)}곳이었습니다.</p>
      ${cells([['SPY보다 높은 기업',ratio(s.wins,s.known)],['SPY 대비 평균',points(s.excess)],['차이 중앙값',points(s.medianExcess)],['상위 3곳 제외',points(s.lessThree)]])}
      ${table('흑자 전 기준을 차례로 적용한 결과',['첫 통과','주가 확인 / 전체','수익 중앙값','SPY 대비','차이 중앙값','상위 3곳 제외','누락 전손 시','5배 / 절반 하락','첫날 5배 / 절반 하락',...(a?['3년 뒤 흑자 / 확인']:[])],items)}
      ${note('같은 기업에서 각 단계에 처음 도달한 날을 한 번씩 셌습니다. 첫날은 기업이 표본에 처음 나타난 날만 셉니다. 단계별로 시작일이 다르고 작은 집단은 일부 기업의 영향을 크게 받습니다.')}
      <div class="mk-tools">${link('belowSales','first','가격 조건 통과 후 5배','five')} ${link('belowSales','first','통과 후 절반 하락','half')}</div>
      ${a?`<h4>매출 배수까지 통과한 뒤의 실제 실적</h4>${turn}
        ${note('3년 뒤 같은 결산 분기의 최근 네 분기 순이익을 썼습니다. 흑자 전환 여부는 사후 결과입니다. 주가만 확인된 기업과 실적만 확인된 기업을 각각 셉니다.'+(Number(n)===60?' 이 표의 주가 수익은 5년입니다.':''))}`:''}
      ${note('동종 비교가 가능하고 순이익이 0 이하인 일반 기업을 따로 추렸습니다. '+method)}
      ${note('기존 결과를 확인한 뒤 만든 추가 검사입니다. 저평가 순위와 실전 명단에는 반영하지 않습니다.')}
      </div>`);
  }
  const headers=['흑자 전 단계','매출 성장 확인','영업 기준 확인','자금 기준 확인','매출 배수 확인','주당 매출 성장 %','영업이익률 %','이익률 변화 %p','최근 4분기 잉여현금 USD','적자 유지 시 현금 개월','자산 중 부채 %','동종 매출 배수'];
  function csv(r) {
    const a=r.recovery;
    return a?[label(r),pass(a.sales),pass(a.margin),pass(a.funds),pass(a.price),a.perShare,a.opMargin,a.improvement,a.fcf,a.runway,a.liabilities,a.peer]:Array(headers.length).fill(null);
  }
  return {groups,member,label,connect,caption,conditions,summary,headers,csv};
})();
if (typeof module!=='undefined') module.exports=MarketRecovery;
