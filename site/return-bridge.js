'use strict';
// Browser version of scripts/return_bridge.py. Both are checked against the
// same cases, including dilution, buybacks and unprofitable exits.
const ReturnBridge=(()=>{
  const valid=(n,lo,hi)=>Number.isFinite(n) && n>=lo && n<=hi;
  const subject={profit:'순이익',sales:'매출',margin:'매출',equity:'자기자본'};
  const basis={profit:'PER',sales:'매출 배수',margin:'PER',equity:'PBR'};
  function project({mode,start,growth,dilution,multiple,hurdle=15,price=null,margin=null}) {
    if (typeof mode!=='string' || !Object.hasOwn(subject,mode) || !valid(start,.0001,10000) || !valid(growth,-99,300)
        || !valid(dilution,-50,200) || !valid(multiple,.0001,10000) || !valid(hurdle,0,100)
        || (price!==null&&!valid(price,.000001,1e10)) || (mode==='margin'&&!valid(margin,-100,100))) return null;
    const g=1+growth/100,d=1+dilution/100,r=1+hurdle/100,goal=r**3;
    const perShare=(g/d)**3;
    let ratio=multiple/start;
    const z=price===null?{}:{target:price*goal};
    if (mode==='margin') {
      z.needMargin=100*goal/(perShare*ratio);
      if (margin<=0) return z;
      ratio*=margin/100;
    }
    const units=perShare*ratio,need=100*(r*d/Math.cbrt(ratio)-1);
    Object.assign(z,{total:100*(units-1),annual:100*(Math.cbrt(units)-1),need,gap:growth-need,
      double:100*(d*Math.cbrt(2/ratio)-1),limit:100*(g*Math.cbrt(ratio)/r-1),
      needMultiple:multiple*goal/units,shareImpact:100*(1/d**3-1)});
    if (price!==null) Object.assign(z,{exit:price*units,present:price*units/goal});
    return Object.values(z).every(Number.isFinite)?z:null;
  }
  const fmt=(v,digits=1)=>Number.isFinite(v)?v.toLocaleString('ko-KR',{maximumFractionDigits:digits}):'–';
  const pct=x=>fmt(x)+'%';
  const signed=x=>(x>=.05?'+':'')+pct(x);
  const times=v=>fmt(v,2)+'배';
  const usd=x=>'$'+fmt(x,x<1?4:2);
  const control=(key,label,v,lo,hi)=>`<label>${label}<input name="${key}" inputmode="${lo<0?'text':'decimal'}"
    type="number" min="${lo}" max="${hi}" step="any" required value="${Number(v)}"></label>`;

  function form(a,watch=false) {
    if (!a || !project(a)) return '';
    const {mode,start,growth,dilution,multiple,margin,hurdle=15,price}=a;
    const base=mode==='margin'?'매출 배수':basis[mode];
    return `<fieldset class="${watch?'wr-calc ':''}wr-bridge" data-bridge="${mode}" data-base="${start}" data-price="${price??''}">
      <legend>${mode==='margin'?'흑자 전환 가정 바꾸기':'3년 뒤 필요한 성장률'}</legend>
      <p class="rb-origin">${price?'기준 주가 '+usd(price)+' · ':''}현재 ${base} ${times(start)} · 연 복리 기준</p>
      ${control('growth',subject[mode]+' 연 성장률 (%)',growth,-99,300)}
      ${control('dilution','연 주식 수 변화 (%)',dilution,-50,200)}
      ${control('multiple','3년 후 '+basis[mode],multiple,.0001,10000)}
      ${mode==='margin'?control('margin','3년 후 순이익률 (%)',margin,-100,100):''}
      ${control('hurdle','원하는 연 수익률 (%)',hurdle,0,100)}
      ${price?control('price','매수 가정가 ($)',price,.000001,1e10):''}
      <button type="button" class="btn small" data-rb-reset>처음 가정으로</button>
      <output aria-live="polite"></output>
      <details class="rb-grid"><summary>가정에 따라 얼마나 달라질까</summary>
        <div data-rb-more></div>
      </details>
    </fieldset>`;
  }

  function describe(a) {
    const z=project(a), key=subject[a.mode];
    if (!z) return ['각 입력란에 허용 범위 안의 숫자를 적어 주세요.',''];
    const needMargin=z.needMargin!=null?`매출이 매년 ${pct(a.growth)}씩 변할 때 필요한 순이익률은 ${pct(z.needMargin)}입니다.${z.needMargin>100?' 매출보다 이익이 커야 하므로 이 가정을 다시 확인하세요.':''}`:'';
    if (z.need==null) return [needMargin+' 적자이거나 이익이 0이면 PER로 가격을 계산할 수 없습니다.',''];
    const head=`<span>연 ${pct(a.hurdle)} 수익에 필요한 ${key} 성장률</span><strong>연 ${pct(z.need)}</strong>
      <span>입력한 ${pct(a.growth)}${Math.abs(z.gap)<.05?'와 거의 같습니다.':'보다 '+fmt(Math.abs(z.gap))+'%p '+(z.gap>0?'낮습니다.':'높습니다.')}</span>
      ${needMargin?`<span>${needMargin}</span>`:''}
      ${z.exit!=null?`<span>3년 뒤 ${usd(z.exit)} · 필요한 가격 ${usd(z.target)}</span>`:''}
      <span>3년 누적 ${signed(z.total)} · 연 환산 ${signed(z.annual)}</span>`;
    const rates=[a.growth-10,a.growth,a.growth+10], prices=[.75,1,1.25].map(k=>k*a.multiple);
    const grid=`<p>연 ${key} 성장률을 10%p씩, 최종 ${basis[a.mode]}를 25%씩 바꿨을 때의 연 환산 수익률입니다. 굵은 값은 현재 입력입니다.</p>
      <table aria-label="성장률과 배수에 따른 연 수익률"><thead><tr><th scope="col">성장률</th>${prices.map(m=>`<th scope="col">${times(m)}</th>`).join('')}</tr></thead>
      <tbody>${rates.map((growth,i)=>`<tr><th scope="row">${pct(growth)}</th>${prices.map((multiple,j)=>{
        const r=project({...a,growth,multiple});
        const v=r?signed(r.annual):'–';
        return `<td>${i===1&&j===1?'<b>'+v+'</b>':v}</td>`;
      }).join('')}</tr>`).join('')}</tbody></table>
      <p>같은 수익을 내려면 최종 ${basis[a.mode]}가 ${times(z.needMultiple)} 이상이어야 합니다. 주식 수 변화가 주당 가치에 미치는 3년 누적 영향은 ${signed(z.shareImpact)}입니다.</p>
      <p>3년 뒤 원금이 두 배가 되려면 ${key}이 연 ${pct(z.double)}씩 성장해야 합니다.${z.present!=null?' 입력한 가정으로 원하는 수익률을 맞출 수 있는 시작 가격은 '+usd(z.present)+'입니다.':''}</p>`;
    return [head,grid];
  }

  function mount(host) {
    host?.querySelectorAll('[data-bridge]').forEach(box=>{
      const inputs=[...box.querySelectorAll('input')];
      function update() {
        const a={mode:box.dataset.bridge,start:Number(box.dataset.base)};
        for (const input of inputs) a[input.name]=input.validity.valid?input.valueAsNumber:NaN;
        // A different entry price changes the starting multiple proportionally.
        if (a.price!=null) a.start*=a.price/Number(box.dataset.price);
        const [head,more]=describe(a);
        box.querySelector('output').innerHTML=head;
        box.querySelector('[data-rb-more]').innerHTML=more;
        box.querySelector('.rb-grid').hidden=!more;
      }
      box.oninput=update;
      box.querySelector('[data-rb-reset]').onclick=()=>{
        inputs.forEach(e=>{e.value=e.defaultValue;});
        update();
      };
      update();
    });
  }
  return {project,form,mount,describe};
})();
if (typeof module!=='undefined') module.exports=ReturnBridge;
