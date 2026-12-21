// Display filters and sorting are temporary. Only the existing edit actions
// change the saved watchlist order, visibility or favorites.
'use strict';
function createStockView({$,esc,fmt,price,money,signed,dir,sparkline,md,stamp,q,issueUrl,ordered,prefs,state,research}) {
  const {icon}=DashboardUI;
  const markets=[['us','미국'],['kr','한국']];
  let scope='all', query='', metrics=false, sort='', order=-1;
  const columns=[['name','종목'],['price','현재가'],['change_pct','등락률'],['','3개월 추이'],
    ['rsi','RSI(14)','rsi'],['from_high_pct','52주 고점 대비','from_high'],['market_cap','시가총액']];
  const favorite=s=>prefs.fav.includes(s.ticker);
  const normalize=s=>String(s || '').toLowerCase().replace(/\s+/g,'');
  const cap=(data,s)=>data.stocks[s.ticker]?.fund?.market_cap;
  function sortRows(data,rows) {
    if (!sort) return rows;
    const metric=s=>s.error?null:sort==='market_cap'?cap(data,s):s[sort];
    return rows.sort((a,b)=>{
      if (sort==='name') return order*a.name.localeCompare(b.name,'ko');
      const x=metric(a), y=metric(b);
      // Missing figures belong at the end, even in ascending order.
      if (!Number.isFinite(x) || !Number.isFinite(y)) return Number.isFinite(y)-Number.isFinite(x);
      return order*(x-y);
    });
  }
  function list() {
    const options=columns.filter(([key])=>key).map(([key,name])=>
      `<option value="${key}">${name}</option>`).join('');
    return `<div id="watch">
      <div class="watch-bar">
        <label class="watch-search">${icon('search',18)}<input type="search" id="watch-query" autocomplete="off"
          aria-label="관심 종목 검색" placeholder="기업명 또는 종목 코드 검색" value="${esc(query)}"></label>
        <div class="watch-actions">
          <button class="btn" type="button" data-act="edit" aria-pressed="false"></button>
          <button class="btn primary" id="watch-add" type="button" aria-expanded="false" aria-controls="watch-form">${icon('plus',16)} 종목 추가</button>
        </div>
      </div>
      <section class="card" id="watch-form" aria-label="종목 추가" hidden>
        <h2>종목 추가</h2>
        <form class="add" data-add>
          <label>티커<input name="ticker" required maxlength="12" pattern="[A-Za-z0-9.\\-]+" placeholder="TSLA 또는 005930" autocomplete="off" autocapitalize="characters"></label>
          <label>화면에 보일 이름 (선택)<input name="name" maxlength="30" placeholder="테슬라" autocomplete="off"></label>
          <button type="submit" class="btn primary">추가 요청 열기 ${icon('external',15)}</button>
        </form>
        <p class="src">미국 종목은 티커, 한국 종목은 숫자 6자리를 적습니다. GitHub의 공개 요청 화면이 열립니다. 이름에도 개인 정보는 쓰지 마세요. GitHub에 로그인한 저장소 소유자가 제출하면 갱신과 배포를 거쳐 반영됩니다. 삭제는 목록 편집에서 요청합니다.</p>
        <p class="src">등록 후 24시간 안에 첫 분석을 제공하는 것이 목표입니다. 종목별로 확인한 근거와 보완할 부분을 표시합니다.</p>
      </section>
      <div id="wr-queue"></div>
      <div class="card watch-card">
        <div class="watch-filter">
          <div role="group" aria-label="관심 종목 범위" id="watch-scopes"></div>
          <div class="watch-sorts">
            <select id="watch-sort" aria-label="시장별 종목 정렬 기준"><option value="">내 순서</option>${options}</select>
            <button type="button" class="icon-btn" id="watch-order"></button>
            <button type="button" class="btn small" id="watch-metrics" aria-pressed="false">상세 지표</button>
          </div>
        </div>
        <div id="watch-note" role="status"></div>
        <div id="watch-rows"></div>
        <p class="src watch-caption">종목 이름을 누르면 종목 한 장 요약이 열립니다. 주가와 3개월 추이는 Yahoo Finance 기준입니다. 숨기기·순서·즐겨찾기는 이 브라우저에만 저장됩니다. 숨기기는 화면에서만 가리고, 삭제 요청은 수집 대상에서 완전히 뺍니다.</p>
      </div>
    </div>`;
  }
  function head() {
    return `<div class="tr th" role="row">${columns.map(([key,name,help])=>{
      const selected=sort && sort===key;
      const label=key?`<button type="button" data-watch-sort="${key}">${name}${selected?(order===1?' ↑':' ↓'):''}</button>`:name;
      return `<span role="columnheader"${selected?` aria-sort="${order===1?'ascending':'descending'}"`:''}>${label}${q(help)}</span>`;
    }).join('')}</div>`;
  }
  function stockName(s,mixed=false) {
    const t=s.ticker, code=t.replace(/\.K[SQ]$/,'');
    return `<div class="stock-name"${state.edit?'':' role="rowheader"'}>
      <a href="#stocks/${encodeURIComponent(t)}"><b>${favorite(s)?'<span class="sr-only">즐겨찾기 </span>'+icon('star',14,true):''}${esc(s.name)}</b></a>
      <span>${esc(code)}${prefs.hidden.includes(t)?' · 숨김':''}${mixed?' · '+(md(s.asof)||'기준일 미확인'):''}${s.stale?' · 이전 값':''}</span>
    </div>`;
  }
  function editRow(s,i,rows) {
    const t=esc(s.ticker), name=esc(s.name), hid=prefs.hidden.includes(s.ticker), fav=favorite(s);
    const move=(step,label,key)=>`<button type="button" class="btn" data-act="${key}" data-m="${esc(s.market)}" data-t="${t}"
      aria-label="${name} ${label}"${!rows[i+step] || favorite(rows[i+step])!==fav?' disabled':''}>${step<0?'↑':'↓'}</button>`;
    return `<div class="tr edit${hid?' dim':''}">${stockName(s)}<div class="tools" role="group" aria-label="${name} 편집">
      <button type="button" class="btn" data-act="fav" data-t="${t}" aria-pressed="${fav}">${icon('star',15,fav)}즐겨찾기</button>
      ${move(-1,'위로','up')}${move(1,'아래로','down')}
      <button type="button" class="btn" data-act="hide" data-t="${t}" aria-pressed="${hid}">${hid?'다시 보이기':'숨기기'}</button>
      <a class="btn link del" href="${esc(issueUrl('삭제',s.ticker))}" target="_blank" rel="noopener">삭제 요청</a>
    </div></div>`;
  }
  function row(data,s,mixed) {
    const ok=!s.error && s.price!=null, d=ok?dir(s.change_pct):'flat';
    const val=(v,render)=>ok && Number.isFinite(v)?render(v):'–';
    const fund=data.stocks[s.ticker]?.fund;
    const chart=ok?sparkline(s.spark,d,94,27):'';
    return `<div class="tr watch-row" role="row">${stockName(s,mixed)}
      <span role="cell" class="price"><span class="sr-only">현재가 </span>${ok?price(s.price,s.currency):'–'}</span>
      <span role="cell" class="chg-cell ${d}"><span class="sr-only">등락률 </span>${ok?val(s.change_pct,v=>signed(v,2,'%')):'수집 실패'}</span>
      <span role="cell" class="watch-spark">${chart}</span>
      <span role="cell"><small>RSI</small>${val(s.rsi,v=>fmt(v,0))}</span>
      <span role="cell" class="flat"><small>52주 고점 대비</small>${val(s.from_high_pct,v=>signed(v,1,'%'))}</span>
      <span role="cell"><small>시가총액</small>${val(cap(data,s),v=>money(v,s.currency))}${fund?.stale?' · 이전 값':''}</span>
    </div>`;
  }
  function results(data) {
    const filter=!state.edit, all=markets.flatMap(([k])=>ordered(k,!filter));
    const favs=all.filter(favorite).length;
    const groups=[['all','전체',all.length],...markets.map(([k,name])=>[k,name,ordered(k).length]),['fav','즐겨찾기',favs]];
    const edit=$('watch').querySelector('[data-act=edit]');
    edit.innerHTML=icon(state.edit?'check':'sliders',16)+(state.edit?'편집 끝내기':'목록 편집');
    edit.setAttribute('aria-pressed',state.edit);
    edit.hidden=!markets.some(([k])=>data.watchlist[k].length);
    $('watch-query').disabled=state.edit;
    $('watch').querySelector('.watch-filter').hidden=state.edit;
    $('watch-scopes').innerHTML=groups.map(([k,name,n])=>
      `<button type="button" data-watch-scope="${k}" aria-pressed="${scope===k}">${name} <span>${n}</span></button>`).join('');
    $('watch-sort').value=sort;
    const direction=$('watch-order');
    direction.hidden=!sort;
    direction.setAttribute('aria-label',order===1?'오름차순 · 내림차순으로 변경':'내림차순 · 오름차순으로 변경');
    direction.textContent=order===1?'↑':'↓';
    $('watch-metrics').setAttribute('aria-pressed',metrics);
    $('watch').classList.toggle('show-metrics',metrics);
    const term=normalize(query);
    let hits=0;
    const visible=[];
    const sections=markets.map(([k,name])=>{
      if (filter && !['all','fav',k].includes(scope)) return '';
      const source=ordered(k,state.edit);
      const rows=filter?sortRows(data,source.filter(s=>(scope!=='fav' || favorite(s)) &&
        (!term || [s.name,s.ticker,data.stocks[s.ticker]?.fund?.long_name].some(t=>normalize(t).includes(term))))):source;
      hits+=rows.length;
      if (filter) visible.push(...rows);
      if (!rows.length && filter && (term || scope==='fav')) return '';
      const dates=[...new Set(rows.map(s=>s.asof).filter(Boolean))].sort();
      const asof=dates.length===1?md(dates[0])+' 기준':dates.length?'종목별 기준일 확인':'';
      const heading=`<div class="watch-market"><h2>${name}</h2><span>${rows.length}개</span><small>${asof}</small></div>`;
      const hint=data.watchlist[k].length?'목록 편집에서 숨긴 종목을 다시 보이게 할 수 있습니다.':
        '등록한 종목이 없습니다. 종목 추가에서 '+(k==='us'?'미국 티커':'한국 종목코드 6자리')+'를 입력하세요.';
      const table=state.edit?rows.map(editRow).join(''):`<div class="table" role="table" aria-label="${name} 관심 종목">
        ${head()}${rows.map(s=>row(data,s,dates.length!==1)).join('')}</div>`;
      return `<section class="watch-group" aria-label="${name} 종목">${heading}${rows.length?table:`<p class="empty">${hint}</p>`}</section>`;
    }).join('');
    const queue=$('wr-queue');
    const opened=queue.querySelector('details')?.open;
    queue.innerHTML=research.queue(data,visible,opened);
    $('watch-note').textContent=state.edit?'숨긴 종목을 포함한 전체 목록입니다. 즐겨찾기는 위에 고정되며 같은 그룹 안에서 순서를 바꿀 수 있습니다.':
      term?'검색 결과 '+hits+'개':'';
    const empty=scope==='fav' && !favs?'목록 편집에서 자주 볼 종목에 별표를 표시하세요.':'조건에 맞는 종목이 없습니다.';
    $('watch-rows').innerHTML=sections || `<p class="empty">${empty}</p><button class="ui-link" type="button" data-watch-reset>전체 종목 보기</button>`;
  }
  function mount(data) {
    const watch=$('watch');
    if (!watch) return;
    results(data);
    const add=$('watch-add'), form=$('watch-form');
    add.onclick=()=>{
      form.hidden=!form.hidden;
      add.setAttribute('aria-expanded',!form.hidden);
      if (!form.hidden) form.querySelector('input').focus();
    };
    $('watch-query').oninput=e=>{query=e.target.value;results(data);};
    $('watch-sort').onchange=e=>{
      sort=e.target.value;order=sort==='name'?1:-1;
      if (['rsi','market_cap','from_high_pct'].includes(sort)) metrics=true;
      results(data);
    };
    $('watch-order').onclick=()=>{order*=-1;results(data);};
    $('watch-metrics').onclick=()=>{metrics=!metrics;results(data);};
    watch.onclick=e=>{
      const b=e.target.closest('[data-watch-scope],[data-watch-sort],[data-watch-reset]');
      if (!b) return;
      const key=b.dataset.watchSort;
      const group=b.closest('.watch-group');
      if (b.hasAttribute('data-watch-reset')) {
        scope='all';query='';$('watch-query').value='';sort='';
      } else if (key) {
        const initial=key==='name'?1:-1;
        if (key!==sort) { sort=key;order=initial; }
        else if (order===initial) order*=-1;
        else sort='';
      } else scope=b.dataset.watchScope;
      const idx=[...watch.querySelectorAll('.watch-group')].indexOf(group);
      results(data);
      const target=group?[...watch.querySelectorAll('.watch-group')][idx]?.querySelector(`[data-watch-sort="${key}"]`):
        watch.querySelector('[data-watch-scope][aria-pressed=true]');
      target?.focus({preventScroll:true});
    };
  }
  function update(data,act,ticker) {
    results(data);
    if (!ticker) return;
    const same=[...$('watch-rows').querySelectorAll('button[data-t]')].filter(b=>b.dataset.t===ticker);
    const target=same.find(b=>b.dataset.act===act && !b.disabled) || same.find(b=>!b.disabled);
    target?.focus();
  }
  function heading(s) {
    const items=markets.flatMap(([key])=>ordered(key));
    if (!s) return DashboardUI.heading('관심 종목',items.length+'개');
    if (!items.some(x=>x.ticker===s.ticker)) items.push(s);
    const pick=items.map(x=>`<option value="${esc(x.ticker)}"${x.ticker===s.ticker?' selected':''}>${esc(x.name)} · ${esc(x.ticker.replace(/\.K[SQ]$/,''))}</option>`);
    DashboardUI.heading('종목 분석','',
      `<a href="#stocks" class="back ui-link">${icon('back',16)} 종목 목록</a>
      <select id="stock-change" aria-label="다른 관심 종목 보기">${pick.join('')}</select>`);
    $('stock-change').onchange=e=>{location.hash='#stocks/'+encodeURIComponent(e.target.value);};
  }

  function company(data,s,tools,links) {
    const f=s.fund || {}, code=s.ticker.replace(/\.K[SQ]$/,'');
    const quote=data.watchlist[s.market]?.find(x=>x.ticker===s.ticker);
    const details=[f.long_name,f.industry].filter(Boolean).map(esc).join(' · ');
    const metric=(label,v)=>`<div><dt>${label}</dt><dd>${v}</dd></div>`;
    const gain=v=>Number.isFinite(v)?`<span class="${dir(v)}">${signed(v,1,'%')}</span>`:'–';
    const trend=quote?.asof===s.asof && quote?.spark?.length>1?
      `<div class="stock-trend">${sparkline(quote.spark,dir(s.change_pct),144,45)}<span>3개월 추이</span></div>`:'';
    return `<section class="card stock-head">
      <div class="stock-title">
        <div class="stock-id"><h2>${esc(s.name)} <span>${esc(code)}</span></h2>${details?`<p>${details}</p>`:''}</div>
        ${trend}
        <div class="stock-price">
          <div class="quote"><b>${price(s.price,s.currency)}</b><span class="${dir(s.change_pct)}">${signed(s.change_pct,2,'%')}</span></div>
          <p>${stamp(s) || '가격 미확인'} · 주가 약 15분 지연</p>
        </div>
      </div>
      <dl class="stock-stats">
        ${metric('1주 등락률',gain(s.w1_pct))}${metric('1개월 등락률',gain(s.m1_pct))}
        ${metric('52주 고점 대비',gain(s.from_high_pct))}
        ${metric('시가총액'+(f.stale?' · 이전 값':''),money(f.market_cap,s.currency))}
      </dl>
      <div class="stock-actions">
        <div class="hyp-stock">${tools}</div>
        <details class="stock-sources"><summary>${icon('external',15)} 외부 자료 ${icon('down',16)}</summary>${links}</details>
      </div>
    </section>`;
  }
  function panels(sections) {
    return sections.filter(([,body])=>body).map(([label,body])=>
      `<div class="stock-part" data-stock-part="${esc(label)}">${body}</div>`).join('');
  }
  function navigate() {
    const options=[...document.querySelectorAll('[data-stock-part]')].map(el=>[el.dataset.stockPart,el]);
    DashboardUI.outline('종목 분석 항목',options);
  }
  return {list,mount,update,heading,company,panels,navigate};
}
