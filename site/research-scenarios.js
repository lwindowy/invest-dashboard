'use strict';
// All monetary inputs are dollars except explicitly labelled hundreds of millions.
// One model per scenario: a per-share earnings path OR a margin and financing bridge.
const ResearchScenarios = (() => {
  const valid = (x,lo,hi)=>Number.isFinite(x) && x>=lo && x<=hi;
  const pos = x=>Number.isFinite(x) && x>0;
  function calculate(a) {
    const {mode,price,growth,per,hurdle}=a;
    if (!['eps','sales','cloud'].includes(mode) || !pos(price) ||
        !valid(growth,-95,300) || !valid(per,.1,500) || !valid(hurdle,0,100)) return null;
    const target=price*(1+hurdle/100)**3;
    const factor=1+growth/100;
    let eps, result={};
    if (mode==='eps') {
      if (!pos(a.fpe)) return null;
      const first=price/a.fpe;
      eps=first*factor**3;
      result={first,need:100*(Math.cbrt(target/(first*per))-1),
        double:100*(Math.cbrt(2*price/(first*per))-1)};
    } else {
      if (!valid(a.margin,-100,100) || !valid(a.dilution,-25,100)) return null;
      let salesPerShare, interestPerShare=0, issue=0;
      if (mode==='sales') {
        if (!pos(a.ps)) return null;
        salesPerShare=price/a.ps*factor**3;
      } else {
        if (!pos(a.cap) || !pos(a.arr) || !valid(a.conversion,0,100) ||
            !valid(a.gap,0,1e12) || !valid(a.equity,0,100) || !valid(a.cost,0,50) ||
            !valid(a.discount,0,90) || !valid(a.other,0,1e12)) return null;
        // A run rate reached in year 1 grows for two further years.
        const sales=a.arr*a.conversion/100*factor**2+a.other;
        const shares=a.cap/price;
        const issuePrice=price*(1-a.discount/100);
        const funding=a.gap*a.equity/100;
        const interest=(a.gap-funding)*a.cost/100;
        issue=funding/(issuePrice*shares);
        interestPerShare=interest/shares;
        salesPerShare=sales/shares;
        result={sales,interest,issue:100*issue,newShares:funding/issuePrice,issuePrice,
          equityFunding:funding,borrowing:a.gap-funding,profit:sales*a.margin/100-interest,
          finalShares:shares*(1+issue)*(1+a.dilution/100)**3};
      }
      const sharesFactor=(1+issue)*(1+a.dilution/100)**3;
      eps=(salesPerShare*a.margin/100-interestPerShare)/sharesFactor;
      const marginFor=goal=>salesPerShare>0?100*(goal/per*sharesFactor+interestPerShare)/salesPerShare:null;
      Object.assign(result,{salesPerShare:salesPerShare/sharesFactor, sharesFactor,
        need:marginFor(target),double:marginFor(price*2),
        hurdleSales:mode==='cloud' && a.margin>0?(target/per*result.finalShares+result.interest)*100/a.margin:null});
    }
    const exit=eps>0?eps*per:null;
    if (![eps,...Object.values(result)].every(n=>n===null || Number.isFinite(n)) ||
        (exit!==null && !Number.isFinite(exit))) return null;
    if (!pos(target) || (exit!==null && (!pos(exit) || !Number.isFinite(100*(exit/price-1))))) return null;
    return {...result,eps,exit,annual:exit?100*(Math.cbrt(exit/price)-1):null,
      total:exit?100*(exit/price-1):null,meets:exit!==null && exit>=target*(1-1e-12),
      present:exit===null?null:exit/(1+hurdle/100)**3};
  }

  function setup(row,q) {
    const ttm=row.book?.ttm, bridge=row.book?.evidence?.bridge;
    const ps=pos(ttm?.ps)?ttm.ps:q.ps;
    const cloud=!!(bridge && pos(q.market_cap) && pos(q.price) && pos(bridge.contractFloor)
      && bridge.capexPlan>=bridge.committed);
    const mode=cloud?'cloud':pos(q.fpe) && !((ttm?.net_income??1)<=0)?'eps':'sales';
    return {mode,price:q.price,ps,fpe:q.fpe,cap:q.market_cap,hurdle:10,arr:bridge?.contractFloor,
      gap:cloud?bridge.capexPlan-bridge.committed:0,discount:10,cost:8,equity:50,other:0};
  }

  function examples(mode,base,ttm) {
    const p=pos(base.fpe)?Math.min(250,base.fpe):20;
    const m=valid(ttm?.netMargin,1,75)?ttm.netMargin:10;
    const round=n=>Math.round(n*10)/10;
    // These are independent stress inputs. No probabilities and no analyst targets.
    return [0,1,2].map(i=>mode==='eps'?
      {growth:[-10,10,25][i],per:Math.max(.1,round(p*[.7,1,1.15][i]))}:
      {growth:[0,10,25][i],margin:mode==='cloud'?[-5,10,20][i]:round(Math.min(100,m*[.6,1,1.2][i])),
       dilution:[5,2,0][i],per:[12,20,30][i],conversion:[60,85,100][i]});
  }

  function create({esc,fmt,pct,usd,li,csvBtn}) {
    const titles=['보수','기준','낙관'];
    const labels={eps:'주당이익 변화',sales:'매출과 순이익률',cloud:'가동과 자금 조달'};
    const defs={
      growth:['연 성장률',-95,300,'%'], margin:['순이익률',-100,100,'%'],
      per:['최종 PER',.1,500,'배'], dilution:['연 주식 증가',-25,100,'%'],
      conversion:['목표 실현',0,100,'%'], equity:['증자 비중',0,100,'%'],
      cost:['신규 금리',0,50,'%'], discount:['발행가 할인',0,90,'%'],
      gap:['추가 조달액',0,10000,'억 달러'],other:['3년 뒤 기타 매출',0,10000,'억 달러'],
      hurdle:['요구 연 수익률',0,100,'%'], price:['기준 주가',.0001,1000000,'달러'],
      ps:['시작 매출 배수',.001,10000,'배'], fpe:['시작 선행 PER',.001,10000,'배']
    };
    const money=n=>Number.isFinite(n)?fmt(n/1e8,2)+'억 달러':'계산 보류';
    function render(row,q) {
      const base=setup(row,q);
      const modes=[...(base.mode==='cloud'?['cloud']:[]),'eps','sales'];
      return `<details class="rs-model" data-rs-model><summary>7　3년 뒤 주당 가치 <span>시나리오 비교</span></summary>
        <div class="rs-head"><label>계산 방식<select data-rs-mode>${modes.map(m=>`<option value="${m}" ${m===base.mode?'selected':''}>${labels[m]}</option>`).join('')}</select></label>
          <button type="button" class="btn small" data-rs-reset>예시 복원</button></div>
        <div data-rs-form></div>
        <div data-rs-result role="status" aria-live="polite"></div>
        <div data-rs-csv></div>
        <small>세 경우는 비교용 가정입니다. 발생 확률이나 목표주가를 뜻하지 않습니다. 배당·환율·매매비용을 제외한 달러 기준입니다. 보고서에는 현재 입력값이 포함됩니다.</small>
        </details>`;
    }
    function bind(host,row,q) {
      const root=host.querySelector('[data-rs-model]');
      if (!root) return;
      const find=s=>root.querySelector(s), form=find('[data-rs-form]'), results=find('[data-rs-result]');
      const base=setup(row,q);
      const control=(key,n,s='')=>{
        const [name,min,max,unit]=defs[key];
        const label=name+' ('+unit+')';
        return `<input type="number" aria-label="${s?s+' ':''}${label}" min="${min}" max="${max}" step="any" value="${Number.isFinite(n)?n:''}" required data-rs="${key}" placeholder="입력">`;
      };
      function reset(){
        const mode=find('[data-rs-mode]').value;
        const perShare=mode==='eps', cloud=mode==='cloud', configs=examples(mode,base,row.book?.ttm);
        const common=cloud?['gap','equity','cost','discount','other','hurdle']:['price',perShare?'fpe':'ps','hurdle'];
        const fields=perShare?['growth','per']:[...(cloud?['conversion']:[]),'growth','margin','dilution','per'];
        const help=perShare?'시작 주당이익은 주가 ÷ 선행 PER입니다. 연 성장률은 예상 주당이익 기준으로 희석을 이미 반영한 값입니다. 시작 배수가 250배를 넘으면 예시의 기준 배수는 250배로 제한합니다.':
          cloud?`회사 ARR 목표의 하한 ${money(base.arr)}에 1년 차 매출 전환 비율을 적용하고 2년 더 성장시킵니다. 기타 매출은 3년 차 금액만 더합니다. 구속력 있는 매출 전망은 아닙니다.`:
          '시작 주당 매출은 주가 ÷ 매출 배수입니다. 매출을 3년 성장시킨 뒤 순이익률을 적용하고 늘어난 주식 수로 나눕니다. 순이익률 예시는 최근 4분기 1~75% 구간의 실적을 기준으로 잡고 그 밖은 10%로 설정합니다.';
        const origin=pos(base.price)?esc(q.asof)+' 기준 '+usd(base.price)+(q.reference?' · 보관 시세 대조':''):'시세 미확인 · 직접 입력';
        form.innerHTML=`<p><b>${origin}</b>　${help}</p>
          ${cloud?`<div class="rb-box"><b>어디까지 자금을 조달하나</b>
            <p>회사는 300MW 프로그램 재원을 확보했다고 밝혔습니다. 아래 ${money(base.gap)}는 전체 증설에 남은 조달 목표입니다. 예시는 추가 설비 매출을 따로 더하지 않고 조달 부담을 적용했습니다.</p>
            <div class="rb-jump"><button type="button" data-rs-fund="0">추가 조달 제외</button><button type="button" data-rs-fund="1">전체 조달 반영</button></div>
            <small data-rs-hint>버튼은 조달액만 바꿉니다. 증설 기여분은 연 성장률 또는 3년 뒤 기타 매출에 직접 반영하세요.</small></div>
            <p>순이익률은 신규 이자를 빼기 전입니다. 증자 외 금액은 차입으로 보고 1년 이자를 세금 절감 없이 차감합니다. 기존 금융비용은 순이익률에 반영하고 일시 증자와 매년의 추가 희석은 나눕니다.</p>`:''}
          ${mode==='sales'?`<small>시작 배수 출처 · ${pos(row.book?.ttm?.ps)?'시가총액과 SEC 4분기 매출':pos(q.ps)?'시세 제공처':'직접 입력 필요'}</small>`:''}
          <div class="rs-common">${common.map(k=>`<label>${defs[k][0]} (${defs[k][3]})${control(k,['gap','other'].includes(k)?base[k]/1e8:base[k])}</label>`).join('')}</div>
          <table class="rs-input"><caption>가정 편집 · 연 성장률은 ${perShare?'주당이익':cloud?'2~3년 차 AI 매출':'매출'} 기준</caption>
          <thead><tr><th scope="col">가정</th>${titles.map(t=>`<th scope="col">${t}</th>`).join('')}</tr></thead><tbody>
          ${fields.map(k=>`<tr><th scope="row">${defs[k][0]} (${defs[k][3]})</th>${configs.map((v,i)=>`<td data-case="${i}">${control(k,v[k],titles[i])}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
        form.querySelectorAll('[data-rs-fund]').forEach(btn=>{
          btn.onclick=()=>{find('[data-rs=gap]').value=btn.dataset.rsFund==='1'?base.gap/1e8:0;update();};
        });
        update();
      }
      function update(){
        const mode=find('[data-rs-mode]').value;
        const read=s=>Object.fromEntries([...form.querySelectorAll(s)].map(el=>{
          el.setAttribute('aria-invalid',String(!el.validity.valid));
          const k=el.dataset.rs;
          return [k,el.validity.valid?el.valueAsNumber*(['gap','other'].includes(k)?1e8:1):NaN];
        }));
        const constants={...base,mode,...read('.rs-common input')};
        const args=titles.map((_,i)=>({...constants,...read(`[data-case="${i}"] input`)}));
        const values=args.map(calculate);
        const csv=find('[data-rs-csv]');
        csv.innerHTML='';
        if (values.some(v=>!v)) {
          const bad=form.querySelector('[aria-invalid=true]');
          results.innerHTML=bad?`<p class="ig-warning">${esc(bad.getAttribute('aria-label'))} 입력 범위는 ${bad.min}~${bad.max}입니다. 확인되지 않은 시작값은 직접 입력하세요.</p>`:'<p>현재 가정으로는 계산할 수 없습니다.</p>';
          return;
        }
        const cloud=mode==='cloud', eps=mode==='eps';
        const moneyOrLoss=n=>n===null?'적자·손익분기':usd(n);
        const rate=n=>Number.isFinite(n)?pct(n):'산정 보류';
        const rows=[
          ...(cloud?[['3년 차 매출','sales',money],['순이익','profit',money]]:[]),
          ['주당이익','eps',usd],['PER 적용가','exit',moneyOrLoss],['3년 누적','total',rate],['연평균','annual',rate],
          ['현재가치¹','present',n=>n===null?'보류':usd(n)],['요구수익²','need',rate],['두 배 조건²','double',rate]
        ];
        const middle=values[1];
        const message=middle.exit===null?'기준 가정에서 이익이 남지 않아 PER로 환산할 수 없습니다.':
          `기준 가정 연평균 ${pct(middle.annual)} · 요구 수익률 ${pct(constants.hurdle)}${middle.meets?' 충족':' 미달'}`;
        results.innerHTML=`<p class="rs-status">${message}</p>
          <table class="rs-values"><caption>3년 뒤 결과 · 주당 금액은 달러</caption><thead><tr><th scope="col">항목</th>${titles.map(t=>`<th scope="col">${t}</th>`).join('')}</tr></thead>
          <tbody>${rows.map(([title,k,format])=>`<tr><th scope="row">${title}</th>${values.map(v=>`<td>${format(v[k])}</td>`).join('')}</tr>`).join('')}</tbody></table>
          <small>¹ 3년 뒤 가격을 요구 수익률로 할인한 값입니다.　² 현재가에서 요구 수익률을 내거나 두 배가 되는 데 필요한 ${eps?'주당이익 연 성장률':'3년 차 순이익률'}입니다. 적자나 손익분기에는 PER로 주가를 추정하지 않습니다.</small>
          ${cloud?`<dl class="ig-dl">${li('일시 증자 · 주식 수 증가',pct(middle.issue))}${li('연간 추가 이자',money(middle.interest))}
          ${li('증자 가정 발행가',usd(middle.issuePrice))}${li('기준 수익률 필요 매출',money(middle.hurdleSales))}</dl>
          <p>조달액 ${money(constants.gap)} 중 ${money(middle.equityFunding)} 증자, ${money(middle.borrowing)} 차입 가정입니다. 주식 수는 시가총액 ÷ 주가로 역산합니다.</p>
          <p>시작 주식 수 ${fmt(constants.cap/constants.price/1e6,1)}백만 주 → 기준 가정 3년 뒤 ${fmt(middle.finalShares/1e6,1)}백만 주입니다. 전환증권·약정·기존 자금의 인출 가능 시점과 상환 일정은 별도 확인이 필요합니다.</p>`:''}
          ${sensitivity(args[1],middle,cloud)}`;
        const fields=['growth','per',...(eps?['fpe']:['margin','dilution']),...(cloud?['conversion','gap','equity','cost','discount','other']:mode==='sales'?['ps']:[])];
        const headings=['종목','시세 기준일','방식','가정','기준 주가','요구수익률(%)','시작값 구분',
          ...(cloud?['시가총액(달러)','목표 하한(달러)','일시 주식 수 증가(%)','3년 뒤 주식 수','연간 추가 이자(달러)','필요 매출(달러)']:[]),...fields.map(k=>defs[k][0]+' ('+defs[k][3]+')'),
          ...rows.map(([title,k])=>title+(['annual','total','need','double'].includes(k)?' (%)':' (달러)'))];
        const manual=constants.price!==base.price || (eps && constants.fpe!==base.fpe) || (mode==='sales' && constants.ps!==base.ps);
        const records=values.map((v,i)=>[row.t,q.asof,labels[mode],titles[i],constants.price,constants.hurdle,
          manual?'직접 변경':q.reference?'보관 시세 대조':q.source,
          ...(cloud?[constants.cap,constants.arr,v.issue,v.finalShares,v.interest,v.hurdleSales]:[]),
          ...fields.map(k=>args[i][k]/(['gap','other'].includes(k)?1e8:1)),...rows.map(([,k])=>v[k])]);
        csv.innerHTML=csvBtn('scenario-'+row.t,headings,records,'scenario-'+row.t);
      }
      function sensitivity(a,mid,cloud) {
        if (!Number.isFinite(mid.eps)) return '';
        const variants=cloud?[['목표 실현 −10%p',{conversion:a.conversion-10}],['최종 PER −30%',{per:a.per*.7}],
          ...(a.gap?[['모두 차입',{equity:0}],['전액 증자',{equity:100}],['신규 금리 +2%p',{cost:a.cost+2}]]:[])] :
          [['최종 PER −30%',{per:a.per*.7}],['성장률 −10%p',{growth:a.growth-10}],['동시에 하락',{growth:a.growth-10,per:a.per*.7}]];
        return `<div class="rs-test"><b>기준 가정에 충격을 주면</b>${variants.map(([title,x])=>{
          const r=calculate({...a,...x});
          return `<div><span>${title}</span><strong>${!r?'범위 밖':r.exit===null?'이익 없음':usd(r.exit)+' · 연 '+pct(r.annual)}</strong></div>`;
        }).join('')}</div>`;
      }
      form.oninput=update;
      find('[data-rs-mode]').onchange=reset;
      find('[data-rs-reset]').onclick=reset;
      reset();
    }
    return {render,bind};
  }
  return {calculate,examples,setup,create};
})();
if (typeof module!=='undefined') module.exports=ResearchScenarios;
