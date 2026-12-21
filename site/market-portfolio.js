'use strict';
// One archived account per strategy. No personal balances or live execution.
const MarketPortfolio=(()=>{
  const {num,count,percent,delta,points,iso,valid,pick}=MarketScreen;
  const {cells,panel,table,note,price,source}=MarketCompany;
  const choices={basket:'분산 선정',candidate:'저평가 전체',discountTurn:'실적 전환과 가격',room:'연속 성장과 가격',
    union:'세 목록 합계',simple:'단순 성장',all:'비교 대상 전체'};
  const marks={flat:'변동 없음',loss:'전액 손실'};
  const columns='t,cik,acc,mask,status,gain';
  const all=(r,key)=>r.quarters.map(p=>p.rows.filter(x=>x[3]&r.masks[key]));
  const total=(list,k)=>list.reduce((a,p)=>a+p[k],0);
  const options=obj=>Object.entries(obj).map(([k,v])=>`<option value="${k}">${v}</option>`).join('');
  function matches(r) {
    if (r?.version!==1 || r.cost!==.0025 || r.columns?.join(',')!==columns || r.quarters?.length!==16) return false;
    const account=a=>a?.periods?.length===16&&num(a.value)&&a.value===a.periods.at(-1).balance&&
      a.periods.every(p=>num(p.balance)&&p.balance>=0&&num(p.n)&&num(p.entered)&&num(p.unknown));
    if (!account(r.spy)||!account(r.qqq)) return false;
    if (!r.quarters.every((p,i)=>p.day<p.start&&p.start<p.end&&(!i||r.quarters[i-1].end===p.start)&&
      Array.isArray(p.rows)&&p.rows.every(x=>valid(x?.[0])&&Number.isSafeInteger(x[1])&&source(x[1],x[2])&&
        Number.isInteger(x[3])&&(x[5]===null||num(x[5])&&x[5]>=-100)))) return false;
    return Object.keys(choices).every(k=>{
      const s=r.methods?.[k];
      if (!Number.isInteger(r.masks?.[k])||!s?.influence||!['flat','loss','gross','weighted'].every(x=>account(s[x]))) return false;
      return all(r,k).every((rows,i)=>{
        const a=s.flat.periods[i],b=s.loss.periods[i];
        const prices=rows.filter(x=>x[4]!=='entry');
        return rows.length===a.n&&a.n===b.n&&prices.length===a.entered&&a.entered===b.entered&&
          prices.filter(x=>x[5]===null).length===a.unknown&&a.unknown===b.unknown;
      });
    });
  }
  function curve(account,spy,i) {
    const amounts=a=>[100,...a.periods.map(p=>p.balance)],primary=amounts(account),index=amounts(spy);
    const low=Math.min(...primary,...index),high=Math.max(...primary,...index);
    const step=high-low>120?50:high-low>65?25:20;
    const min=Math.floor(low/step)*step, max=Math.max(min+step,Math.ceil(high/step)*step);
    const x=j=>47+352*j/16,y=v=>12+136*(max-v)/(max-min);
    const path=vs=>vs.map((v,j)=>(j?'L':'M')+x(j)+','+y(v).toFixed(2)).join(' ');
    let grid='';
    for(let value=min;value<=max;value+=step) {
      grid+=`<line x1="47" x2="399" y1="${y(value)}" y2="${y(value)}"/><text x="40" y="${y(value)+5}" text-anchor="end">$${value}</text>`;
    }
    return `<svg class="mk-curve" viewBox="0 0 414 184" role="img" aria-label="100달러의 분기별 변화. 실선은 선택한 목록, 점선은 SPY입니다. 분기마다의 금액은 아래 표에서 확인할 수 있습니다.">
      <g>${grid}${[2022,2023,2024,2025,2026].map((yr,j)=>`<text x="${x(j*4)}" text-anchor="${j===4?'end':'middle'}" y="174">${yr}.3</text>`).join('')}</g>
      <rect x="${x(i)}" y="6" width="22" height="148"/>
      <path class="mk-index" d="${path(index)}"/><path d="${path(primary)}"/>
      <circle cx="${x(i+1)}" cy="${y(primary[i+1])}" r="4.5"/></svg>`;
  }
  function intro(r,key,mode) {
    const data=r.methods[key],a=data[mode],p=a.periods;
    const n=total(p,'n'),entered=total(p,'entered'),missing=total(p,'unknown');
    const chosen=key==='basket'?'한 종목에 5%씩 담고 빈자리는 현금으로 둡니다.':'선정 종목에 똑같이 나누고 진입가가 없으면 그 몫은 현금으로 둡니다.';
    return `<p class="mk-caption">${chosen} 매수·매도 금액의 0.25%씩 차감합니다.</p>
      <div class="mk-balance"><div><span>${choices[key]} · 100달러가</span><b>${price(a.value)}</b></div>
        <div><span>같은 기간 SPY</span><b>${price(r.spy.value)}</b></div></div>
      <p>누적 ${delta(a.value-100)} · SPY 대비 ${points(a.value-r.spy.value)} · 연 환산 ${delta(a.annual)}</p>
      <div data-m-chart></div>
      ${cells([['분기 기준 최대 하락',percent(a.drawdown)],['비용 합계',price(total(p,'fees'))],
        ['평균 주식 비중',percent(total(p,'invested')/p.length)],['같은 비중 SPY',price(data.weighted.value)],
        ['QQQ 전액 보유',price(r.qqq.value)],['SPY보다 앞선 분기',count(p.filter((q,i)=>q.gain>r.spy.periods[i].gain).length)+' / 16']])}
      ${note(`총 ${count(n)}건 중 진입가 미확인 ${count(n-entered)}건 · 정산 미확인 ${count(missing)}건 · 상장 종료 반영 ${count(total(p,'exits'))}건. 정산 미확인을 0%로 두면 ${price(data.flat.value)}, 전액 손실로 두면 ${price(data.loss.value)}입니다.`)}`;
  }
  function influence(data,esc) {
    const v=data.influence;
    return panel('몇 곳의 급등이 얼마나 큰 영향을 줬나요',`<p>수익 기여가 가장 컸던 ${v.leaders.map(x=>esc(x[0])).join(' · ')}의 자리를 현금으로 두고 다시 계산했습니다.</p>
      ${cells([['기본 가정',price(data.flat.value)],['한 곳 제외',price(v.single)],['세 곳 제외',price(v.exclude)]])}
      ${note('분기 초 비중과 실제 수익률을 곱해 기업별로 합친 순서입니다. 정산 미확인은 0%로 둡니다. 결과를 본 뒤 영향력을 살핀 검사입니다.') }`);
  }
  function details(r,key,mode,rows,paths,u) {
    const a=r.methods[key][mode],d=r.methods[key],qs=r.quarters;
    const statuses=k=>pick(paths,k,'미확인');
    const records=rows.flatMap((group,i)=>group.map(([t,cik,acc,,status,gain])=>
      [choices[key],qs[i].day,qs[i].start,qs[i].end,t,cik,acc,source(cik,acc),statuses(status),gain,
        status==='entry'?0:100/(key==='basket'?20:group.length)]));
    const csv=u.csvBtn('mk-positions',['전략','판단일','매수일','교체일','종목','CIK','접수번호','원공시','거래 상태','비용 전 확인 수익률 %','목표 비중 %'],records,'quarterly-holdings-'+key);
    const balances=u.csvBtn('mk-account',['전략','정산 미확인 가정','판단일','시작','교체','선정','진입','정산 미확인','주식 비중 %','거래 금액 USD','비용 USD','분기 수익률 %','잔액 USD','SPY USD','같은 주식 비중 SPY USD','QQQ USD'],
      a.periods.map((p,i)=>[choices[key],marks[mode],qs[i].day,qs[i].start,qs[i].end,p.n,p.entered,p.unknown,p.invested,p.amount,p.fees,p.gain,p.balance,
        r.spy.periods[i].balance,d.weighted.periods[i].balance,r.qqq.periods[i].balance]),'quarterly-balances-'+key+'-'+mode);
    return panel('분기별 거래와 잔액',`<div class="mk-tools">계좌 ${balances} 종목 ${csv}</div>
      ${table('교체 시점의 계좌 잔액',['교체일','선정','수익률','잔액','SPY','같은 비중 SPY','주식 비중','거래 금액','비용'],a.periods.map((q,i)=>
        [iso(qs[i].end),count(q.n),delta(q.gain),price(q.balance),price(r.spy.periods[i].balance),price(d.weighted.periods[i].balance),percent(q.invested),price(q.amount),price(q.fees)]))}
      ${note('교체일은 이 기간의 마지막 거래일입니다. 거래 금액과 비용은 기간 시작일에 이전 종목을 교체하며 발생한 금액이고 마지막 분기는 청산 비용까지 포함합니다. 종목별 수익률은 거래비용 제외, 계좌 잔액과 분기 수익률은 비용 반영 후입니다.') }`);
  }
  function summary(r) {
    return panel('같은 기간 다른 선별 방식과 비교',table('계좌별 최종 금액',['선별 방식','기본','미확인 전액 손실','비용 제외','같은 비중 SPY'],
      Object.entries(choices).map(([key,title])=>[title,...['flat','loss','gross','weighted'].map(h=>price(r.methods[key][h].value))]))+
      note('기본과 비용 제외는 정산 미확인 수익률을 0%로 둡니다. 세 목록은 저평가·실적 전환·연속 성장의 가격 조건 통과 기업을 한 번씩 담았습니다. 단순 성장은 최근·직전 분기 전년비 15%·10% 이상입니다.'));
  }
  function quarter(r,key,mode,rows,i,paths) {
    const q=r.quarters[i],a=r.methods[key][mode].periods[i],spy=r.spy.periods[i];
    const items=rows[i].slice().sort((a,b)=>(a[5]??-Infinity)-(b[5]??-Infinity)||a[0].localeCompare(b[0]));
    const title=`목록 ${delta(a.gain)} · SPY ${delta(spy.gain)} · 잔액 ${price(a.balance)}`;
    const body=items.length?table('해당 분기 종목별 결과',['종목','비용 전 수익률','상태','판단일 공시'],items.map(([t,cik,acc,,kind,gain])=>
      [t,delta(gain),pick(paths,kind,'미확인'),`<a class="ui-link" href="${source(cik,acc)}" target="_blank" rel="noopener noreferrer">SEC ↗</a>`])):'전액 현금으로 두었습니다.';
    return `<p role="status">${title}</p>${note(`${iso(q.day)} 판단 · 진입 ${count(a.entered)}곳 · 주식 ${percent(a.invested)} · 비용 ${price(a.fees)}`)}
      <details class="mk-refine"><summary>이 분기에 선정한 ${count(a.n)}곳 보기</summary>${body}</details>`;
  }
  function mount(el,r,u,paths,citation) {
    if (!matches(r)) throw Error('분기 운용 검증 자료를 대조할 수 없습니다.');
    let key='basket',mode='flat',i=15,rows;
    el.innerHTML=`<section class="mk-block od-pane mk-report mk-account">
      <h3>분기마다 바꿔 담았다면</h3>
      ${note('2022.03.11 – 2026.03.11 · 16개 분기 · 달러 모의 운용')}
      <div class="mk-port-select"><label>선별 방식<select data-m-account>${options(choices)}</select></label>
        <label>정산 미확인<select data-m-assume>${options(marks)}</select></label></div>
      <div data-m-summary></div>
      <label class="mk-qpick">분기 선택<select data-m-quarter>${r.quarters.map((q,j)=>`<option value="${j}" ${j===i?'selected':''}>${iso(q.start)} – ${iso(q.end)}</option>`).join('')}</select></label>
      <div data-m-quarter-items></div></section>
      <div data-m-inspect></div>${summary(r)}
      ${panel('가정과 한계',`<p>각 판단일 다음 거래일 종가에 시작하고 다음 판단일 다음 거래일 종가에 교체합니다. 같은 종목의 비중은 달라진 금액만 거래합니다. 소수 주를 사고팔 수 있고 현금에는 이자가 없다고 봤습니다.</p>
        <p>같은 비중 SPY는 해당 목록과 같은 주식 비중으로 SPY를 보유합니다. SPY·QQQ 전액 보유는 시작과 마지막에만 거래합니다. 분기 최대 하락은 교체일의 잔액만 비교해 분기 중 손실을 작게 보일 수 있습니다.</p>
        <p>실제 정산가를 모르는 종목은 선택한 가정을 적용합니다. 두 경우 모두 그 가격에 팔 수 있었다는 뜻은 아닙니다. 세금·배당·환율·개별 호가 차이는 제외했습니다. 과거 결과를 보고 추가한 모의 실험입니다.</p>${citation()}`)}`;
    function show() {
      el.querySelector('[data-m-chart]').innerHTML=curve(r.methods[key][mode],r.spy,i);
      el.querySelector('[data-m-quarter-items]').innerHTML=quarter(r,key,mode,rows,i,paths);
    }
    function render() {
      rows=all(r,key);
      el.querySelector('[data-m-summary]').innerHTML=intro(r,key,mode);
      el.querySelector('[data-m-inspect]').innerHTML=influence(r.methods[key],u.esc)+details(r,key,mode,rows,paths,u);
      show();
    }
    el.onchange=e=>{
      const s=e.target;
      if (s.hasAttribute('data-m-account')) {key=s.value;render();}
      if (s.hasAttribute('data-m-assume')) {mode=s.value;render();}
      if (s.hasAttribute('data-m-quarter')) {i=Number(s.value);show();}
    };
    render();
  }
  return {matches,all,mount};
})();
if (typeof module!=='undefined') module.exports=MarketPortfolio;
