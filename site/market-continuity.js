'use strict';
// Keep supplemental estimates separate from the archived closing prices.
const MarketContinuity=(()=>{
  const {count,num,iso,valid,points,delta}=MarketScreen;
  const {source,table,price,note}=MarketCompany;
  const types={exchange:'인수 주식 매도 가정',symbol:'같은 기업의 코드 변경 가정'};
  function notice(x) {
    const id=x.notice?.split?.('/').at(-2);
    const path=`https://www.sec.gov/Archives/edgar/data/${x.cik}/${id}/`;
    return /^\d{18}$/.test(id)&&path===x.notice?path:'';
  }
  function validEvent(x) {
    if (!valid(x.t)||!valid(x.other)||!source(x.cik,x.acc)||!source(x.issuer,x.prior)||!source(x.issuer,x.next)) return false;
    if (![x.decision,x.entryDay,x.day,x.end].every(d=>iso(d)!=='미확인')||!(x.decision<x.entryDay&&x.entryDay<x.day&&x.day<=x.end)) return false;
    if (![x.start,x.last,x.oldClose,x.newClose].every(n=>num(n)&&n>0)||!num(x.gain)||Math.abs(100*(x.last/x.start-1)-x.gain)>.0001) return false;
    if (x.kind==='symbol') return !!source(x.issuer,x.again)&&x.cik===x.issuer&&x.t!==x.other&&
      num(x.shares)&&Math.abs(x.shares)<=15&&Math.abs(x.newClose/x.oldClose-1)<=.200001;
    return x.kind==='exchange'&&x.cik!==x.issuer&&!!notice(x)&&x.settled>=x.day&&x.settled<=x.end&&
      num(x.ratio)&&x.ratio>0&&num(x.cash)&&x.cash>=0&&Math.abs(x.ratio*x.newClose+x.cash-x.last)<.000001&&
      Math.abs(x.last/x.oldClose-1)<=.050001;
  }
  function consistent(data,h) {
    if (!Array.isArray(data?.events)||!data.events.every(validEvent)) return false;
    const seen=new Set();
    for (const x of data.events) {
      const id=x.decision+'/'+x.cik;
      if (seen.has(id)||!h.series.some(s=>s.day===x.decision&&s.start===x.entryDay&&s.end===x.end)) return false;
      seen.add(id);
    }
    return ['all','union','basket'].every(k=>{
      const g=data.groups?.[k],sample=data.events.filter(x=>k==='all'||x[k]);
      return g?.base&&g.extended&&g.base.total===g.extended.total&&g.base.known+sample.length===g.extended.known&&
        g.base.half+sample.filter(x=>x.gain<=-50).length===g.extended.half&&
        g.base.five+sample.filter(x=>x.gain>=400).length===g.extended.five&&
        g.base.known===h.groups[k]?.known&&g.base.total===h.groups[k].n&&
        g.base.five===h.groups[k].five&&g.base.half===h.groups[k].half;
    });
  }
  const link=(href,label)=>`<a class="ui-link" href="${href}" target="_blank" rel="noopener noreferrer">${label} ↗</a>`;
  function proof(x) {
    const stock=x.kind==='exchange';
    const detail=stock?
      `${iso(x.settled)}에 받은 ${x.other} ${x.ratio}주를 종가 ${price(x.newClose)}에 팔았다면${x.cash?' 현금 '+price(x.cash)+'를 더해':''} 한 주당 ${price(x.last)}입니다. ${x.t}의 마지막 종가 ${price(x.oldClose)}와 대조했습니다. 이후에는 현금으로 두었습니다.`:
      `${iso(x.day)} 직전 ${x.t} 종가 ${price(x.oldClose)}에서 ${x.other} 종가 ${price(x.newClose)}로 이어집니다. 두 공시의 희석주식 수 변화는 ${delta(x.shares)}입니다. 1대1 변경으로 가정합니다.`;
    return `<div class="mk-signal"><h4>${x.t} → ${x.other} · ${types[x.kind]}</h4>
      <p>${iso(x.entryDay)} ${price(x.start)} → ${iso(x.end)} ${price(x.last)} · ${delta(x.gain)}</p>
      <p>${detail}</p>
      <div class="mk-tools">${link(source(x.cik,x.acc),'판단 공시')} ${link(source(x.issuer,x.prior),stock?'인수사 이전 공시':'변경 전 공시')}
        ${link(source(x.issuer,x.next),stock?'인수사 이후 공시':'변경 후 공시')}
        ${stock?link(notice(x),'Form 25'):link(source(x.issuer,x.again),'추가 공시')}</div>
      ${note(stock?'공시 목록과 가격, 외부 계약 요약을 대조한 추정입니다. 인수사 공시로 기업을 식별하며 실제 수령일과 매도가는 확인하지 못했습니다.':'상장 주식의 종류나 교환비율이 달라졌을 수 있습니다. 같은 번호라도 원공시를 확인하세요.')}</div>`;
  }
  function display(data,host,n,csvBtn) {
    const {groups:g,events}=data;
    const labels={union:'세 목록',basket:'분산 선정',all:'비교 대상'};
    const csv=csvBtn('mk-transitions',['판단일','종목','CIK','분산 선정','세 목록','구분','변경일','연결 종목','연결 CIK','옛 종가 USD','새 종가 USD','교환 주식 수',
      '주당 현금 USD','희석주식 수 변화 %','시작일','시작가 USD','만기일','보완 금액 USD','보완 수익률 %','시작 공시','전 공시','후 공시','추가 공시','Form 25','정산 가정일'],
      events.map(x=>[x.decision,x.t,x.cik,x.basket?'포함':'',x.union?'포함':'',types[x.kind],x.day,x.other,x.issuer,x.oldClose,x.newClose,x.ratio,x.cash,x.shares,
        x.entryDay,x.start,x.end,x.last,x.gain,source(x.cik,x.acc),source(x.issuer,x.prior),source(x.issuer,x.next),source(x.issuer,x.again),notice(x),x.settled]),'market-transitions-'+n+'m');
    const symbols=events.filter(x=>x.kind==='symbol').length;
    host.innerHTML=`<div class="mk-tools mk-count"><h4>코드 변경과 인수 주식을 반영해 보면</h4>${csv}</div>
      <p>원래 가격을 확인하지 못한 ${count(g.all.base.total-g.all.base.known)}건에서 코드 변경 ${count(symbols)}건, 주식 인수 ${count(events.length-symbols)}건을 추가로 계산했습니다. 선정과 기본 수익률은 그대로입니다.</p>
      ${table('보완 가정과 기존 결과',['범위','추가 건수','기존 SPY 대비','보완 SPY 대비','보완 5배','보완 절반 하락','미확인 잔여'],Object.entries(labels).map(([k,v])=>{
        const {base:b,extended:a}=g[k];return [v,count(a.known-b.known),points(b.excess),points(a.excess),count(a.five),count(a.half),count(a.total-a.known)];
      }))}
      <label class="mk-qpick">사례 선택<select data-m-transition>${events.map((x,i)=>`<option value="${i}">${iso(x.decision)} · ${x.t} → ${x.other}${x.union?' · 선정':''}</option>`).join('')}</select></label>
      <div data-m-transition-case></div>
      ${note('코드가 바뀐 기업은 변경 전후의 공시와 각 20거래일의 시세, 주식 수를 대조했습니다. 인수 주식은 거래 완료 시점에 팔았다고 가정했습니다. 같은 회사가 여러 번 포함될 수 있습니다.') }`;
    const select=host.querySelector('[data-m-transition]');
    const update=()=>{host.querySelector('[data-m-transition-case]').innerHTML=proof(events[select.selectedIndex]);};
    select.onchange=update;
    update();
  }
  function bind(el,h,months,u) {
    const host=el.querySelector('[data-m-transitions]');
    if (!host) return;
    const box=host.closest('details');
    let busy=false,completed=false;
    box.addEventListener('toggle',async()=>{
      if (!box.open || busy || completed) return;
      busy=true;
      try {
        const ref=await u.request('studies/market-continuity.json');
        if (!host.isConnected) return;
        const info=ref.periods[months];
        if (ref?.version!==1 || !consistent(info,h)) throw Error('보완 표본 불일치');
        display(info,host,months,u.csvBtn);
        completed=true;
      } catch {
        host.textContent='코드 변경·주식 인수 자료와 대조할 수 없습니다. 접었다 열어 다시 확인하세요.';
      } finally {busy=false;}
    });
  }
  return {bind,consistent,validEvent};
})();
if (typeof module!=='undefined') module.exports=MarketContinuity;
