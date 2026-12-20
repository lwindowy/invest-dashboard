/* Common market dates, stored closes, and an isolated external chart. */
const StockCharts = (() => {
  'use strict';
  function observations(chart) {
    const dates=chart?.dates, v=chart?.close;
    if (!Array.isArray(dates) || !Array.isArray(v) || v.length!==dates.length) return [];
    const rows=[];
    for (let i=0;i<dates.length;i++) {
      const d=dates[i];
      if (typeof d!=='string' || !/^\d{4}-\d\d-\d\d$/.test(d) || !Number.isFinite(Date.parse(d)) ||
          new Date(d).toISOString().slice(0,10)!==d || (i && dates[i-1]>=d)) return [];
      if (Number.isFinite(v[i]) && v[i]>0) rows.push([d,v[i]]);
    }
    return rows;
  }
  function align(charts) {
    const sources=charts.map(c=>new Map(observations(c)));
    const dates=[...sources[0].keys()].filter(d=>sources.every(map=>map.has(d)));
    if (dates.length<2) return null;
    const values=sources.map(map=>dates.map(d=>map.get(d)/map.get(dates[0])*100));
    return {dates,values};
  }

  function cached(s,{esc,price,signed,fmt}) {
    const rows=observations(s.chart);
    if (rows.length<2) return '<p class="empty">이 종목의 저장된 종가가 부족합니다.</p>';
    const [first,base]=rows[0], [last,value]=rows.at(-1), close=rows.map(r=>r[1]);
    const high=Math.max(...close), low=Math.min(...close), span=high-low;
    const x=i=>5+590*i/(rows.length-1), y=v=>span ? 14+(high-v)/span*146 : 87;
    const line=rows.map(([d,v],i)=>x(i).toFixed(1)+','+y(v).toFixed(1)).join(' ');
    return '<div class="stored-close"><div class="card-head"><h3>'+esc(s.name)+' · 저장 종가</h3>'+
      '<b>'+price(value,s.currency)+' · '+signed((value/base-1)*100,1,'%')+'</b></div>'+
      '<small>'+first+' ~ '+last+' · '+fmt(rows.length,0)+'개 관측값 · Yahoo Finance'+(s.stale?' · 이전 자료':'')+'</small>'+
      '<svg viewBox="0 0 600 175" role="img" aria-label="'+esc(s.name)+'의 저장된 일별 종가">'+
      '<line x1="5" y1="87" x2="595" y2="87" stroke="var(--line)" stroke-dasharray="5 5"/>'+
      '<polyline fill="none" points="'+line+'" stroke="var(--blue)" stroke-width="2" vector-effect="non-scaling-stroke"/>'+
      '<circle fill="var(--blue)" cx="595" cy="'+y(value)+'" r="4"/></svg>'+
      '<small>기간 최저 '+price(low,s.currency)+' · 최고 '+price(high,s.currency)+'</small></div>';
  }

  function widget(symbol,dark) {
    // Never give the provider's script the origin that holds the user's journal.
    const config=JSON.stringify({autosize:true,symbol,interval:'D',timezone:'Asia/Seoul',theme:dark?'dark':'light',
      style:'1',locale:'kr',allow_symbol_change:false,hide_side_toolbar:true,support_host:'https://www.tradingview.com'})
      .replace(/</g,'\\u003c');
    const frame=document.createElement('iframe');
    frame.title='TradingView · '+symbol;
    frame.setAttribute('sandbox','allow-scripts allow-popups allow-popups-to-escape-sandbox');
    frame.referrerPolicy='no-referrer';
    frame.srcdoc='<!doctype html><html lang="ko"><meta charset="UTF-8"><meta name="referrer" content="no-referrer">'+
      '<style>html,body,.tradingview-widget-container,.tradingview-widget-container__widget{height:100%;margin:0}</style>'+
      '<body><div class="tradingview-widget-container"><div class="tradingview-widget-container__widget"></div>'+
      '<script>const observer=new MutationObserver(()=>{if(document.querySelector("iframe")){'+
      'observer.disconnect();parent.postMessage("stock-widget:frame","*");}});'+
      'observer.observe(document.body,{childList:true,subtree:true});</script>'+
      '<script async src="https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js" '+
      'onerror="parent.postMessage(\'stock-widget:failed\',\'*\')">'+config+'</script></div></body></html>';
    return frame;
  }

  function show(holder,stock,dark,format) {
    if (!holder || !stock) return;
    const symbol=holder.dataset.symbol;
    holder.className='tv-on';
    holder.innerHTML='<div class="tv-controls"><button type="button" class="btn small"></button>'+
      '<a rel="noopener noreferrer" target="_blank" href="https://www.tradingview.com/chart/?symbol='+
      encodeURIComponent(symbol)+'">TradingView에서 열기 ↗</a></div><div role="status"></div>'+
      '<div class="tv-screen"></div>';
    const button=holder.querySelector('button'), status=holder.querySelector('[role=status]'), screen=holder.querySelector('.tv-screen');
    let frame=null, timer=null;
    function stop() {
      clearTimeout(timer);
      window.removeEventListener('message',receive);
    }
    function stored(failed) {
      stop();
      if (!screen.isConnected) return;
      frame=null;
      screen.innerHTML=cached(stock,format);
      status.textContent=failed?'외부 위젯을 불러오지 못했습니다.':'';
      button.textContent='위젯 다시 열기';
    }
    function receive(event) {
      if (!frame || event.source!==frame.contentWindow || event.origin!=='null') return;
      if (event.data==='stock-widget:failed') stored(true);
      if (event.data==='stock-widget:frame') { stop(); status.textContent=''; }
    }
    function start() {
      frame=widget(symbol,dark);
      status.textContent='외부 차트를 불러오는 중입니다.';
      button.textContent='저장 종가 보기';
      window.addEventListener('message',receive);
      timer=setTimeout(()=>stored(true),12000);
      screen.replaceChildren(frame);
    }
    button.onclick=()=>frame?stored(false):start();
    start();
  }
  return {observations,align,show};
})();
if (typeof module!=='undefined') module.exports=StockCharts;
