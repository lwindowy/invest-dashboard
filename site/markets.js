// Sections retain their order from dashboard.json. Only join adjacent related panels.
'use strict';
const Markets = (() => {
  const menus={
    macro:[['fed_funds','금리'],['curve','곡선·FOMC'],['ig_spread','신용'],['pe_nasdaq100','기업 가치'],
      ['cpi','물가·고용'],['gdp','경기'],['dxy','통화·상품'],['kr_base_rate','한국']],
    flows:[['cot_es','선물·CTA'],['tmt_mom','기술주'],['net_liq','유동성'],['etfFlows','ETF'],
      ['insider','내부자'],['dart','공시'],['managers','13F'],['investorFlows','국내 수급']],
    industry:[['sp500map','시장 지도'],['heatmap','섹터'],['ai_chain','AI'],['space','우주'],
      ['quantum','양자'],['ev','전기차'],['bio','바이오'],['milestones','주요 일정']]
  };
  function bind(tab,sec,html,esc) {
    if (!html || !Object.hasOwn(menus,tab)) return html;
    const key=sec.type==='cards'?sec.items[0]:sec.group || sec.type;
    return `<div data-board="${esc(key)}">${html}</div>`;
  }
  function pair(a,b) {
    const left=document.querySelector(`[data-board="${a}"]`);
    if (!left || left.nextElementSibling?.dataset.board!==b) return;
    const right=left.nextElementSibling, box=document.createElement('div');
    box.className='board-pair';
    left.before(box);
    box.append(left,right);
  }
  function mount(tab,series,esc) {
    if (!Object.hasOwn(menus,tab.id)) return;
    if (tab.id==='macro') {
      pair('curve','fedwatch');
      pair('cpi','nfp');
    }
    if (tab.id==='flows') pair('cot_es','cta_es');
    const options=menus[tab.id].map(([id,label])=>[label,`[data-board="${id}"]`]);
    DashboardUI.outline(tab.label+' 항목',options);
    if (tab.id==='industry') return;
    const list=[...document.querySelectorAll('[data-board] [data-indicator]')];
    if (!list.length) return;
    const optionsHtml=list.map(({dataset:{indicator}},i)=>
      `<option value="${i}">${esc(series[indicator].name)}</option>`).join('');
    const meta=document.getElementById('page-meta');
    meta.hidden=false;
    meta.textContent='지표 '+list.length+'개';
    meta.insertAdjacentHTML('afterend',
      `<label class="metric-jump">${DashboardUI.icon('list',17)}
        <select id="metric-select" aria-label="지표로 바로 이동"><option value="">지표 바로가기</option>${optionsHtml}</select></label>`);
    document.getElementById('metric-select').onchange=e=>{
      const el=list[e.target.value];
      if (!el) return;
      e.target.value='';
      const key=el.querySelector('button[data-chart]') || el;
      if (key===el && !key.hasAttribute('tabindex')) key.tabIndex=-1;
      key.focus({preventScroll:true});
      el.scrollIntoView({block:'center'});
    };
  }
  // All counts are taken from the visible sector and the selected return window.
  function mapHeader({rows,ix,sector,sectorNames,sectors,key,periods,asof,stale,narrow,zoom,esc,md}) {
    const labels=[['up','상승'],['down','하락'],['flat','보합'],['missing','자료 없음']];
    const totals={up:0,down:0,flat:0,missing:0};
    for (const r of rows) {
      const n=r[ix[key]];
      totals[!Number.isFinite(n)?'missing':n>0?'up':n<0?'down':'flat']++;
    }
    const shown=labels.filter(([k])=>k!=='missing' || totals[k]);
    const bar=shown.map(([k])=>`<i class="sm-${k}" style="flex:${totals[k]}"></i>`).join('');
    const count=shown.map(([k,name])=>`<span>${name} <b class="${k}">${totals[k]}</b></span>`).join('');
    const options=sectors.map(k=>`<option value="${esc(k)}"${sector===k?' selected':''}>${esc(sectorNames[k] || k)}</option>`).join('');
    const tabs=periods.map(([k,name])=>`<button type="button" class="btn small" data-map-p="${k}" aria-pressed="${k===key}">${name}</button>`).join('');
    return `<div class="card-head"><h2>S&amp;P 500 지도 <small>${asof?esc(md(asof))+' 종가':''}${stale?' · 이전 값':''}</small></h2>
        <div class="seg wrap">${tabs}</div></div>
      <div class="sm-overview">
        <div class="sm-totals" aria-live="polite"><div>${count}</div><div class="sm-share" aria-hidden="true">${bar}</div></div>
        <label><select aria-label="지도 업종" id="map-sector"><option value="">전체 업종</option>${options}</select></label>
        ${narrow?`<button type="button" class="btn small" id="map-zoom" aria-pressed="${zoom}">${zoom?'한눈에 보기':'크게 보기'}</button>`:''}
      </div>`;
  }
  return {bind,mount,mapHeader};
})();
