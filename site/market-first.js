'use strict';
// Follow every issuer once from its first eligible screen, including misses.
// No future selection is allowed to change the first-day denominator.
const MarketFirst=(()=>{
  const {valid,iso,count,num,delta,points,pick,reasons}=MarketScreen;
  const {table,note,price,source}=MarketCompany;
  const terms=['6','12','36','60'];
  const labels={now:'현재까지',6:'6개월',12:'1년',36:'3년',60:'5년'};
  const filters={all:'전체',picked:'첫날 선정',miss:'첫날 미선정',later:'후속 선정',twice:'2배 이상',five:'5배 이상',skipped:'놓친 5배',half:'절반 이하',avoided:'걸러낸 절반 하락',pending:'평가 전',unknown:'가격 미확인'};
  const flags=[[2,'저평가'],[4,'실적 전환'],[8,'연속 성장']];
  const names=mask=>flags.filter(([v])=>mask&v).map(([,name])=>name).join(' · ');
  const mean=values=>values.length?values.reduce((s,v)=>s+v,0)/values.length:null;
  function expand(ledger,months) {
    const result=[],seen=new Set(),now=months==='now';
    for (const run of Object.values(ledger)) {
      const finish=now?run.marked:run.due[terms.indexOf(months)];
      const ready=!!run.marked && (now||run.marked>=finish);
      const value=p=>!ready?null:now?(p.stop||p.pending||p.asof!==finish?null:p.gain):p.marks?.[months]?.gain;
      const spy=value(run.positions.SPY),qqq=value(run.positions.QQQ);
      for (const x of run.selected) {
        if (!valid(x.t)||!source(x.cik,x.acc)||seen.has(x.cik)) throw Error('첫 비교 기록 불일치');
        seen.add(x.cik);
        const p=run.positions[x.t],gain=value(p),hit=run.later[x.t];
        const later=hit&&(now||hit.observed<=finish)?hit:null;
        result.push({...x,observed:run.observed,priceDay:run.reference,expected:run.expected,entry:p.entry,finish,
          ready,known:num(gain),gain,spy,qqq,later,picked:!!(x.flags&15),simple:!!(x.flags&16)});
      }
    }
    return result;
  }
  function summary(rows) {
    const due=rows.filter(x=>x.ready),known=due.filter(x=>x.known);
    const pairs=known.filter(x=>num(x.spy));
    return {n:rows.length,due:due.length,known:known.length,average:mean(known.map(x=>x.gain)),
      versus:mean(pairs.map(x=>x.gain-x.spy)),pairs:pairs.length,twice:known.filter(x=>x.gain>=100).length,
      five:known.filter(x=>x.gain>=400).length,half:known.filter(x=>x.gain<=-50).length};
  }
  function rowMatches(r,scope) {
    switch(scope) {
      case 'all':return true;
      case 'picked':return r.picked;
      case 'miss':return !r.picked;
      case 'later':return !!r.later;
      case 'pending':return !r.ready;
      case 'unknown':return r.ready&&!r.known;
      case 'twice':return r.known&&r.gain>=100;
      case 'five':return r.known&&r.gain>=400;
      case 'skipped':return r.known&&r.gain>=400&&!r.picked;
      case 'half':return r.known&&r.gain<=-50;
      case 'avoided':return r.known&&r.gain<=-50&&!r.picked;
      default:return false;
    }
  }
  function overview(rows,months) {
    const all=summary(rows),picked=summary(rows.filter(x=>x.picked)),miss=summary(rows.filter(x=>!x.picked));
    if (!all.n) return '<p>이 산업의 첫 비교 기록이 없습니다.</p>';
    const list=`<p>최초 비교 <b>${count(all.n)}곳</b> 중 첫날 선정 ${count(picked.n)}곳 · 미선정 ${count(miss.n)}곳. 이후 처음 통과한 ${count(rows.filter(x=>x.later).length)}곳은 첫날 미선정에 남깁니다.</p>`;
    const pending=all.due?`평가 전 ${count(all.n-all.due)}곳 · 가격 미확인 ${count(all.due-all.known)}곳`:
      `아직 ${months==='now'?'진입 종가를':'평가일을'} 기다리고 있습니다. 첫 ${months==='now'?'진입':'평가'} 예정일은 ${iso(rows.map(x=>months==='now'?x.expected:x.finish).sort()[0])}입니다.`;
    const facts=all.known?`<p>${all.five?`5배 이상 ${count(all.five)}곳 중 첫날 ${count(picked.five)}곳 포착 · ${count(miss.five)}곳 미포착`:'가격 확인 기업 중 5배 이상 오른 곳은 없습니다.'}
      ${all.half?`<br>절반 이하 하락 ${count(all.half)}곳 중 첫날 ${count(miss.half)}곳 제외 · ${count(picked.half)}곳 선정`:''}</p>`:'';
    const results=all.due?table('처음 비교한 기업의 결과',['첫날 구분','확인 / 도래','평균','SPY 대비','2배','5배','절반 이하','SPY 비교'],
      [['첫날 선정',picked],['첫날 미선정',miss],['단순 성장',summary(rows.filter(x=>x.simple))],['전체',all]].map(([title,r])=>
        [title,count(r.known)+' / '+count(r.due),delta(r.average),points(r.versus),...[r.twice,r.five,r.half].map(n=>r.known?count(n):'–'),count(r.pairs)])):'';
    return list+facts+note(pending)+results;
  }
  function mount(el,m,u,currentLink) {
    const ledger=m.initialLedger||{};
    if (!Object.keys(ledger).length) return;
    const {esc,csvBtn}=u;
    let months='now',rows=expand(ledger,months),section=rows;
    const industries=[...new Set(rows.map(x=>x.industry))].sort((a,b)=>a.localeCompare(b,'ko'));
    const options=o=>Object.entries(o).map(([k,v])=>`<option value="${esc(k)}">${esc(v)}</option>`).join('');
    el.innerHTML=`<details class="mk-block od-pane mk-sheet mk-initial"><summary>처음부터 찾은 기업과 놓친 기업 · ${count(rows.length)}곳</summary>
      <div><div class="mk-controls">
        <select data-initial-term aria-label="첫 비교부터 평가 기간"><option value="now">현재까지</option>${terms.map(t=>`<option value="${t}">${labels[t]}</option>`).join('')}</select>
        <select data-initial-industry aria-label="첫 비교 산업"><option value="">전체 산업</option>${industries.map(k=>`<option>${esc(k)}</option>`).join('')}</select>
      </div>
      <div data-initial-summary></div>
      <div class="mk-controls"><select data-initial-scope aria-label="최초 선정·미선정과 결과">${options(filters)}</select>
        <input class="od-search" aria-label="첫 비교 종목 또는 기업 번호" data-initial-query placeholder="종목 · CIK" maxlength="12" autocomplete="off"></div>
      <div data-initial-rows></div>
      ${note('기업마다 처음 비교한 미국 날짜와 당시 공시를 고정했습니다. 그다음 거래일 종가로 시작합니다. 후속 선정은 처음 제외된 기업이 나중에 세 목록 중 한 곳에 든 날입니다. 같은 종목과 기업 번호가 확인될 때만 기록합니다.')}
      ${note('현재까지는 기업별 관찰 기간이 다릅니다. 같은 길이로 비교하려면 만기를 선택하세요. 단순 성장은 분기 전년비 최근 15%·직전 10% 이상으로, 다른 구분과 겹칠 수 있습니다. SPY 대비는 시작과 끝 가격이 모두 있는 종목만 비교합니다. 배당과 거래비용은 제외합니다.')}
      </div></details>`;
    const find=k=>el.querySelector('[data-initial-'+k+']');
    function paint() {
      const keyword=find('query').value.trim().toUpperCase();
      const scope=find('scope').value;
      const cases=section.filter(r=>rowMatches(r,scope)&&(!keyword||r.t.includes(keyword)||String(r.cik)===keyword))
        .sort((a,b)=>(b.gain??-Infinity)-(a.gain??-Infinity)||a.t.localeCompare(b.t));
      const outcome=r=>!r.ready?'평가 전':!r.known?'미확인':delta(r.gain);
      const initial=r=>names(r.flags)||'미선정';
      const receipt=r=>`<a class="ui-link" href="${source(r.cik,r.acc)}" target="_blank" rel="noopener noreferrer">공시 ↗</a>`;
      const csv=cases.length?csvBtn('mk-first',['최초 비교일','종목','CIK','산업','SIC','첫 공시','첫 판정','사유','분산 선정','단순 성장','기준일','기준가 USD','첫 거래일','진입가 USD',
        '평가 기간','평가 기준일','상태','가격 수익률 %','SPY %','QQQ %','후속 선정일','후속 기준 종가일','후속 판정','후속 공시'],
        cases.map(r=>[r.observed,r.t,r.cik,r.industry,r.sic,source(r.cik,r.acc),initial(r),pick(reasons,r.reason),
          r.flags&1?'예':'',r.simple?'예':'',r.priceDay,r.quote,r.expected,r.entry,labels[months],r.finish,r.known?'확인':outcome(r),
          r.gain,r.spy,r.qqq,r.later?.observed,r.later?.reference,names(r.later?.flags),source(r.cik,r.later?.acc)]),'first-review-'+months):'';
      find('rows').innerHTML=`<div class="mk-tools mk-count"><h4 role="status">${filters[scope]} ${count(cases.length)}곳</h4>${csv}</div>`+
        (cases.length?table('기업별 첫 판단과 추적',['종목','첫 판정','변화','후속 선정일','첫 비교일','진입가','당시 자료'],cases.slice(0,70).map(r=>
          [currentLink(r,m,esc),initial(r),outcome(r),r.later?iso(r.later.observed):'–',iso(r.observed),price(r.entry),receipt(r)])):'')+
        (cases.length>70?note('수익률순으로 70곳까지 표시합니다. 종목 검색이나 CSV로 나머지도 확인할 수 있습니다.'):'');
    }
    function render() {
      months=find('term').value;
      const industry=find('industry').value;
      section=expand(ledger,months).filter(x=>!industry||x.industry===industry);
      find('summary').innerHTML=overview(section,months);
      paint();
    }
    find('term').onchange=render;
    find('industry').onchange=render;
    find('scope').onchange=paint;
    find('query').oninput=paint;
    const box=el.querySelector('details');
    box.ontoggle=()=>{if(box.open) render();};
  }
  return {expand,summary,rowMatches,mount};
})();
if (typeof module!=='undefined') module.exports=MarketFirst;
