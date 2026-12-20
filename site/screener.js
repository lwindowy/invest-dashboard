// 스크리너와 업종 비교에서 같은 기간·위험 기준을 사용한다.
'use strict';
function Screener({store,icon,esc,money,dir,signed,fmt,md,csvBtn,scanSaved,changeBookmark}) {
  var SF = [
    ['market_cap', '시가총액(달러)', 'cap'], ['pe', 'PER', 'x'], ['fpe', '선행 PER', 'x'], ['ps', 'PSR', 'x'], ['peg', 'PEG', 'x'], ['ev_ebitda', 'EV/EBITDA', 'x'],
    ['rev_growth', '매출 성장률', '%'], ['eps_growth', '이익 성장률', '%'], ['gross_margin', '매출총이익률', '%'], ['op_margin', '영업이익률', '%'],
    ['net_margin', '순이익률', '%'], ['roe', 'ROE', '%'], ['fcf_yield', 'FCF 수익률', '%'], ['debt_equity', '부채비율(D/E)', '%'], ['div_yield', '배당수익률', '%'],
    ['beta', '베타', 'x'], ['short_float', '공매도 비율', '%'], ['target_upside', '목표주가 여력', '%'], ['rec', '애널리스트 의견', 'n'],
    ['r1m', '1개월 수익률', '%'], ['r3m', '3개월 수익률', '%'], ['r1y', '1년 수익률', '%'], ['from_high', '52주 고점 대비', '%'], ['vs_ma200', '200일선 대비', '%']
  ];
  var SFH = { market_cap: '단위: 10억 달러(B). 예: 100 = 1,000억 달러', rev_growth: '최근 분기 매출의 전년 같은 분기 대비 (Yahoo)', eps_growth: '최근 분기 이익의 전년 같은 분기 대비 (Yahoo)',
    debt_equity: '총부채 ÷ 자기자본 × 100 (Yahoo)', rec: '1 강력 매수 ~ 5 매도 (Yahoo 평균)', fcf_yield: 'Yahoo 최근 12개월 FCF ÷ 시가총액', target_upside: '애널리스트 평균 목표주가 ÷ 현재가 − 1',
    r1y: '252거래일 전 종가 대비. 253개 종가가 없으면 제외', from_high: '최근 최대 252거래일 최고 종가 대비', vs_ma200: '200일 이동평균 대비' };
  var SP = [
    { name: '성장 + 적정 가격', f: [['rev_growth', '>=', 20], ['fpe', '<=', 35]] },
    { name: '고퀄리티', f: [['roe', '>=', 20], ['op_margin', '>=', 25], ['debt_equity', '<=', 100]] },
    { name: '현금 창출', f: [['fcf_yield', '>=', 4]] },
    { name: '낙폭 과대', f: [['from_high', '<=', -30]] },
    { name: '추세 강함', f: [['vs_ma200', '>=', 0], ['r3m', '>=', 10]] }
  ];
  // 같은 종목이 여러 기간의 검토 조건을 충족할 수 있다.
  var horizons = [
    ['전체', '', []],
    ['단기', '3~6개월', [['r3m', 0], ['vs_ma200', 0]]],
    ['중기', '6개월~1년', [['rev_growth', 10], ['op_margin', 0]]],
    ['장기', '1~3년', [['rev_growth', 10], ['fcf_yield', 0]]],
    ['초장기', '3~5년 이상', [['roe', 15], ['op_margin', 15], ['fcf_yield', 0]]]
  ];
  var riskNames = ['전체', '저위험', '중위험', '고위험', '초고위험', '자료 부족'];
  function screenRisk(r) {
    if (![r.op_margin, r.fcf_yield, r.beta].every(Number.isFinite)) return 5;
    var flags = Number(r.op_margin < 0) + Number(r.fcf_yield < 0) + Number(Math.abs(r.beta) >= 1.5);
    return flags ? flags + 1 : Math.abs(r.beta) <= 1 && r.op_margin > 0 && r.fcf_yield > 0 ? 1 : 2;
  }
  function fitsPeriod(r, h) {
    return horizons[h][2].every(function (test) {
      var v = r[test[0]];
      return Number.isFinite(v) && (test[1] === 0 ? v > 0 : v >= test[1]);
    });
  }
  function periodRule(h) {
    return horizons[h][2].map(function (test) {
      return sfMeta(test[0])[1] + ' ' + test[1] + '%' + (test[1] ? ' 이상' : ' 초과');
    }).join(' · ');
  }
  function discovery(rows) {
    function group(field, labels, counts) {
      return '<div class="discover ' + field + '">' + labels.map(function (label, i) {
        return '<button type="button" data-discover="' + field + '" data-choice="' + i +
          '" aria-pressed="' + (scrP[field] === i) + '">' + label + ' <b>' + counts[i] + '</b>' +
          (field === 'period' ? '<small>' + (horizons[i][1] || '모든 기간') + '</small>' : '') + '</button>';
      }).join('') + '</div>';
    }
    var p = scrP.period, risk = scrP.risk;
    var pc = horizons.map(function (_, i) {
      return rows.filter(function (r) { return (!risk || screenRisk(r) === risk) && fitsPeriod(r, i); }).length;
    });
    var rc = riskNames.map(function (_, i) {
      return rows.filter(function (r) { return (!i || screenRisk(r) === i) && fitsPeriod(r, p); }).length;
    });
    return '<h3>투자 기간</h3>' + group('period', horizons.map(function (h) { return h[0]; }), pc) +
      '<p class="hint">' + (p ? periodRule(p) + ' 조건을 모두 충족한 후보입니다.' : '한 종목이 여러 기간에 해당할 수 있습니다. 전체에는 어느 기간에도 해당하지 않는 종목도 포함됩니다.') + '</p>' +
      '<h3>위험 등급</h3>' + group('risk', riskNames, rc) +
      '<details class="rules discover-help"><summary>기간과 위험 등급은 어떻게 정하나요?</summary>' +
      horizons.slice(1).map(function (h, i) { return '<p><b>' + h[0] + '</b>　' + periodRule(i + 1) + '</p>'; }).join('') +
      '<p>기간은 현재 지표로 검토할 후보를 찾기 위한 예시입니다. 기간별 수익률이나 적정 보유 기간을 예측하지 않습니다. 필요한 지표가 없으면 해당 기간에서 제외합니다.</p>' +
      '<p>영업이익률 음수, FCF 수익률 음수, 베타 절댓값 1.5 이상을 각각 한 건으로 셉니다. 3건은 초고위험, 2건은 고위험입니다. 두 수익성 지표가 모두 양수이고 베타 절댓값이 1 이하면 저위험, 그 외는 중위험입니다. 하나라도 누락되면 자료 부족입니다.</p>' +
      '<p>대시보드에서 정한 비교 기준입니다. 부채 만기, 주가 수준, 임상 실패 등은 반영하지 않아 저위험도 큰 손실이 날 수 있습니다.</p></details>';
  }
  const defaults=()=>({period:0,risk:0,f:[],sort:'market_cap',desc:true,only:'all'});
  const scrP=defaults();
  try {
    const pref = JSON.parse(store.get('scrPrefs', '{}'));
    if (Number.isInteger(pref.period) && horizons[pref.period]) scrP.period = pref.period;
    if (Number.isInteger(pref.risk) && riskNames[pref.risk]) scrP.risk = pref.risk;
    if (sfMeta(pref.sort)) scrP.sort = pref.sort;
    if (typeof pref.desc === 'boolean') scrP.desc = pref.desc;
    if (['watch','ndx','all'].includes(pref.only)) scrP.only = pref.only;
    if (Array.isArray(pref.f)) scrP.f = pref.f.filter(x => Array.isArray(x) && x.length===3 && sfMeta(x[0]) &&
      ['>=','<='].includes(x[1]) && Number.isFinite(x[2]));
  } catch (e) {}
  function scrSave() { store.set('scrPrefs', JSON.stringify(scrP)); }
  function sfMeta(k) { return SF.filter(function (x) { return x[0] === k; })[0]; }
  var SF_RATIO = ['pe', 'fpe', 'ps', 'peg', 'ev_ebitda'];   // 배수는 분모가 적자면 뜻이 없어 값 없음으로 본다
  function sfVal(r, k) { var v = r[k]; return v == null || (SF_RATIO.indexOf(k) >= 0 && v <= 0) ? null : k === 'market_cap' ? v / 1e9 : v; }
  function sfFmt(r, k) {
    var v = r[k], m = sfMeta(k);
    if (!Number.isFinite(v)) return '<span class="flat">–</span>';
    if (SF_RATIO.indexOf(k) >= 0 && v <= 0) return '<span class="flat" title="이익이 0 이하라 배수가 뜻이 없습니다">적자</span>';
    if (m[2] === 'cap') return money(v, 'USD', true);
    if (m[2] === '%') return ['r1m', 'r3m', 'r1y', 'from_high', 'vs_ma200', 'target_upside', 'rev_growth', 'eps_growth'].indexOf(k) >= 0 ? '<span class="' + dir(v) + '">' + signed(v, 1, '%') + '</span>' : fmt(v, 1) + '%';
    return fmt(v, k === 'peg' || k === 'beta' ? 2 : 1) + (m[2] === 'x' ? '배' : '');
  }
  function csv(hit) {
    return csvBtn('scr', ['티커', '이름', '섹터', '업종', '관심 종목', '나스닥 100', '주가', '기준일', '해당 기간', '위험 등급'].concat(SF.map(function (m) { return m[1] + (m[2] === '%' ? ' (%)' : m[2] === 'x' ? ' (배)' : ''); })),
      hit.map(function (r) { return [r.ticker, r.name, r.sector, r.industry, r.watch ? 'O' : '', r.ndx ? 'O' : '', r.price, r.asof, horizons.slice(1).map(function (h, i) { return fitsPeriod(r, i + 1) ? h[0] : ''; }).filter(Boolean).join(' / '), riskNames[screenRisk(r)]].concat(SF.map(function (m) { return r[m[0]]; })); }), 'screener_results');
  }
  function guide(SCR) {
    const u=SCR.universe || {};
    return '<p class="src">나스닥 100(' + esc(u.source || '') + (u.asof ? ', ' + esc(u.asof) + ' 기준' : '') + ') + 관심 종목(미국). ★ = 관심 종목(누르면 종목 화면), 나머지는 Yahoo 페이지로 열립니다. ' +
      '숫자는 Yahoo Finance 종목 요약 값(Yahoo 정의)이고, 1개월·3개월·1년은 21·63·252거래일 전 종가 대비입니다. 52주 고점은 최근 최대 252거래일의 최고 종가입니다. 하루 한 번 받습니다(' + md(SCR.fetched) + ' 수집' + (SCR.failed ? ', 실패 ' + SCR.failed + '개는 이전 값' : '') + '). ' +
      '예시 조건의 숫자는 대시보드가 정한 값입니다. 투자 권유가 아닙니다.</p>';
  }

  function options(key) {
    return SF.map(([k,label])=>`<option value="${k}"${k===key?' selected':''}>${esc(label)}</option>`).join('');
  }
  function fields() {
    return scrP.f.map(([k,op,num],i)=>{
      const [,name,unit]=sfMeta(k);
      const suffix=({cap:'B$','%':'%',x:'배'})[unit] || '';
      const hint=SFH[k] ? ` aria-describedby="sf-help-${i}"` : '';
      return `<div class="sf">
        <select data-sf="k" data-i="${i}" aria-label="조건 ${i+1} 지표">${options(k)}</select>
        <select data-sf="op" data-i="${i}" aria-label="조건 ${i+1} 비교">
          <option value="&gt;="${op==='>='?' selected':''}>이상</option>
          <option value="&lt;="${op==='<='?' selected':''}>이하</option>
        </select>
        <label><input type="number" step="any" data-sf="v" data-i="${i}" value="${esc(num)}"
          aria-label="조건 ${i+1} ${esc(name)} 기준값 ${suffix}"${hint}>${suffix}</label>
        <button type="button" class="icon-btn" data-sf-del="${i}" aria-label="조건 ${i+1} 지우기">${icon('close',17)}</button>
        ${SFH[k]?`<small id="sf-help-${i}">${esc(SFH[k])}</small>`:''}
      </div>`;
    }).join('');
  }
  function filter(rows,query) {
    const {only,period,risk,f,sort,desc}=scrP;
    const pool=rows.filter(r=>only==='all' || (only==='watch'?r.watch:r.ndx));
    const terms=query.toLowerCase().trim().split(/\s+/);
    let missing=0;
    const candidates=pool.filter(r=>{
      const text=[r.ticker,r.name,r.sector,r.industry].join(' ').toLowerCase();
      if (!terms.every(term=>text.includes(term))) return false;
      // 지표 누락만으로 제외된 종목과 조건을 만족하지 못한 종목을 구분한다.
      let unknown=false;
      for (const [k,op,n] of f) {
        const v=sfVal(r,k);
        if (v==null) unknown=true;
        else if (op==='>=' ? v<n : v>n) return false;
      }
      if (unknown) missing++;
      return !unknown;
    });
    const hit=candidates.filter(r=>fitsPeriod(r,period) && (!risk || screenRisk(r)===risk));
    hit.sort((a,b)=>{
      const x=sfVal(a,sort), y=sfVal(b,sort);
      if (x==null || y==null) return Number(x==null)-Number(y==null);
      return desc?y-x:x-y;
    });
    return {hit,missing,candidates,total:pool.length};
  }
  function columns() {
    const keys=new Set(horizons[scrP.period][2].map(([k])=>k));
    for (const k of ['op_margin','fcf_yield','beta','market_cap']) keys.add(k);
    scrP.f.forEach(([k])=>keys.add(k));
    for (const k of ['pe','fpe','rev_growth','op_margin','r1m','from_high']) if (keys.size<9) keys.add(k);
    keys.add(scrP.sort);
    return [...keys];
  }
  function grid(rows) {
    const cols=columns(), {sort,desc}=scrP;
    const head=cols.map(k=>{
      const state=k===sort?` aria-sort="${desc?'descending':'ascending'}"`:'';
      return `<th scope="col"${state}><button type="button" data-ssort="${k}">${esc(sfMeta(k)[1])}${state?(desc?' ↓':' ↑'):''}</button></th>`;
    }).join('');
    const kept=new Set(scanSaved());
    const body=rows.map(r=>{
      const t=esc(r.ticker), url=encodeURIComponent(r.ticker);
      const link=r.watch?`href="#stocks/${url}"`:`href="https://finance.yahoo.com/quote/${url}" target="_blank" rel="noopener"`;
      const company=esc(r.name || '');
      return `<tr>
        <th scope="row"><div class="scr-company"><button type="button" class="icon-btn" data-scr-save="${t}" aria-pressed="${kept.has(r.ticker)}" aria-label="${t} 보관">${icon('book',15,kept.has(r.ticker))}</button><a ${link}>${r.watch?icon('star',14,true):''}${t}${r.watch?'':icon('external',13)}</a>
          ${r.stale?'<span class="scr-old">이전 값</span>':''}<small title="${company}">${company}</small></div></th>
        <td class="scr-risk">${riskNames[screenRisk(r)]}</td>
        ${cols.map(k=>`<td class="${sort===k?'scr-key':'scr-metric'}"><span class="scr-caption">${esc(sfMeta(k)[1])}</span><b>${sfFmt(r,k)}</b></td>`).join('')}
        <td class="scr-more"><button type="button" class="icon-btn" data-scr-more aria-expanded="false" aria-label="${t} 지표 보기">${icon('down',18)}</button></td>
      </tr>`;
    }).join('');
    return `<div class="scr-grid" tabindex="0" role="region" aria-label="검색 결과 지표 표">
      <table aria-label="스크리너 종목 비교"><thead><tr><th scope="col">종목</th><th scope="col">위험 등급</th>${head}<th class="scr-more">지표</th></tr></thead><tbody>${body}</tbody></table>
    </div>`;
  }

  // 검색어·현재 페이지·펼친 행은 저장하지 않는다. CSV는 항상 필터를 통과한 전체를 내보낸다.
  const pageSize=20;
  function mount(root,data) {
    let page=0, all=false;
    const by=selector=>root.querySelector(selector);
    const scopes=[['all','전체'],['ndx','나스닥 100'],['watch','관심 종목']];
    root.innerHTML=`<section class="card scr-settings" aria-label="조건 스크리너">
      <div class="scr-top">
        <h2>종목 조건</h2>
        <div class="scr-scopes" role="group" aria-label="대상">
          ${scopes.map(([k,name])=>`<button type="button" data-sonly="${k}">${name}</button>`).join('')}
        </div>
        <label class="od-search">${icon('search',17)}<input type="search" id="scr-query" aria-label="종목명, 티커, 섹터 또는 업종 검색" placeholder="종목명, 티커, 섹터 또는 업종" autocomplete="off"></label>
        <button type="button" class="ui-link" data-clear-screen>전체 초기화</button>
      </div>
      <div class="scr-presets"><h3>예시 조건</h3>
        ${SP.map((item,i)=>`<button type="button" class="btn small" data-sp="${i}">${esc(item.name)}</button>`).join('')}
        <button type="button" class="btn small" data-sf-add>${icon('plus',15)}조건 추가</button>
      </div>
      <div id="scr-fields"></div>
      <details class="rules" id="scr-advanced">
        <summary>${icon('sliders',16)}투자 기간 · 위험 등급 <b></b></summary>
        <div id="scr-choices"></div>
        <p class="hint">숫자는 다른 조건을 반영한 종목 수입니다. 검색어를 제외한 조건과 정렬은 이 브라우저에 저장됩니다.</p>
      </details>
    </section>
    <section class="card scr-results" aria-label="스크리너 결과">
      <div class="scr-tools">
        <h2 tabindex="-1" id="scr-count" aria-live="polite" aria-atomic="true"></h2>
        <div class="scr-sort">
          <select id="scr-sort" aria-label="정렬 지표">${options(scrP.sort)}</select>
          <button type="button" id="scr-order"></button>
        </div>
        <div id="scr-csv"></div>
      </div>
      <div id="scr-window"></div>
      <p id="scr-missing" class="hint"></p>
      <div id="scr-list"></div>
      <nav aria-label="검색 결과 페이지" id="scr-pages"></nav>
      <details class="rules"><summary>자료 출처와 계산 기준</summary>${guide(data)}</details>
    </section>`;
    const input=by('#scr-query');
    function paint() {
      const {hit,missing,candidates,total}=filter(data.rows,input.value);
      const {period,risk,sort,desc,f,only}=scrP;
      const selection=by('#scr-choices');
      const helpOpen=selection.querySelector('.discover-help')?.open;
      selection.innerHTML=discovery(candidates);
      if (helpOpen) selection.querySelector('.discover-help').open=true;
      by('#scr-advanced summary b').textContent=`${horizons[period][0]} · ${riskNames[risk]}`;
      root.querySelectorAll('[data-sonly]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.sonly===only)));
      root.querySelectorAll('[data-sp]').forEach(b=>b.setAttribute('aria-pressed',String(JSON.stringify(f)===JSON.stringify(SP[b.dataset.sp].f))));
      by('#scr-sort').value=sort;
      const order=by('#scr-order'), direction=desc?'내림차순':'오름차순';
      order.textContent=desc?'↓':'↑';
      order.title=direction+' · 순서 바꾸기';
      order.setAttribute('aria-label',order.title);
      const pages=Math.ceil(hit.length/pageSize);
      page=Math.max(0,Math.min(page,pages-1));
      const start=all?0:page*pageSize, end=all?hit.length:Math.min(start+pageSize,hit.length);
      by('#scr-count').innerHTML=`결과 <strong>${hit.length}</strong><small> / ${total}개</small>${hit.length?`<span class="sr-only"> ${start+1}~${end}번째, ${esc(sfMeta(sort)[1])} ${direction}</span>`:''}`;
      by('#scr-csv').innerHTML=hit.length?csv(hit):'';
      by('#scr-window').hidden=pages<2;
      by('#scr-window').innerHTML=`<span>${all?'전체 표시':(start+1)+'–'+end+'번째 표시'} · CSV는 결과 전체</span>
        <button type="button" class="ui-link" data-scr-all>${all?pageSize+'개씩 보기':'결과 전부 펼치기'}</button>`;
      by('#scr-missing').hidden=!missing;
      by('#scr-missing').textContent=`기간·위험 등급 적용 전, 추가 조건의 지표가 없거나 배수를 계산할 수 없는 종목 ${missing}개는 결과에서 뺐습니다.`;
      by('#scr-list').innerHTML=hit.length?grid(hit.slice(start,end)):`<p class="empty">조건에 맞는 종목이 없습니다. <button type="button" class="ui-link" data-clear-screen>모든 종목 보기</button></p>`;
      by('#scr-pages').hidden=pages<2;
      by('#scr-pages').innerHTML=pages<2?'':`<span>${start+1}–${end} / ${hit.length}개</span>
        ${all?'':`<button type="button" class="icon-btn" data-scr-step="-1" aria-label="이전 페이지" ${page?'':'disabled'}>${icon('left')}</button>
          <b>${page+1} / ${pages}</b>
          <button type="button" class="icon-btn" data-scr-step="1" aria-label="다음 페이지" ${page+1<pages?'':'disabled'}>${icon('right')}</button>`}
        <button type="button" class="ui-link" data-scr-start>맨 위로</button>`;
    }
    function update() {
      scrSave();
      page=0;
      paint();
    }
    by('#scr-fields').innerHTML=fields();
    paint();
    input.oninput=()=>{page=0;paint();};
    by('#scr-sort').onchange=e=>{scrP.sort=e.target.value; update();};
    by('#scr-fields').onchange=e=>{
      const el=e.target, {sf,i}=el.dataset, row=scrP.f[i];
      if (!row) return;
      if (sf==='k') {
        row[0]=el.value;
        by('#scr-fields').innerHTML=fields();
        by(`[data-sf=k][data-i="${i}"]`).focus({preventScroll:true});
      } else if (sf==='op') row[1]=el.value;
      else if (Number.isFinite(el.valueAsNumber)) row[2]=el.valueAsNumber;
      else {el.value=row[2];return;}
      update();
    };
    root.onclick=e=>{
      const b=e.target.closest('button');
      if (!b) return;
      const d=b.dataset;
      if (d.scrSave) {
        const result=changeBookmark(d.scrSave);
        if (!result) {DashboardUI.dialog('save-error','보관 실패','<p>브라우저에 저장할 수 없습니다.</p>');return;}
        b.setAttribute('aria-pressed',String(result.adding));
        b.innerHTML=icon('book',15,result.adding);
        return;
      }
      if ('scrStart' in d) {
        input.focus({preventScroll:true});
        window.scrollTo(0,0);
        return;
      }
      if ('scrMore' in d) {
        const open=b.closest('tr').classList.toggle('expanded');
        b.setAttribute('aria-expanded',String(open));
        return;
      }
      if ('scrStep' in d || 'scrAll' in d) {
        if ('scrAll' in d) {all=!all;page=0;} else page+=Number(d.scrStep);
        paint();
        DashboardUI.jump(by('.scr-results'));
        return;
      }
      let focus='', rewrite=false;
      if (d.discover) {
        scrP[d.discover]=Number(d.choice);
        focus=`[data-discover="${d.discover}"][data-choice="${d.choice}"]`;
      } else if ('clearScreen' in d) {
        Object.assign(scrP,defaults());
        input.value='';
        all=false;
        rewrite=true;
        focus='#scr-query';
      } else if (d.sp!=null) {
        scrP.f=SP[d.sp].f.map(x=>x.slice());
        rewrite=true;
      } else if (d.sfDel!=null) {
        scrP.f.splice(Number(d.sfDel),1);
        rewrite=true;
        focus=scrP.f.length?`[data-sf-del="${Math.min(d.sfDel,scrP.f.length-1)}"]`:'[data-sf-add]';
      } else if ('sfAdd' in d) {
        scrP.f.push(['pe','<=',30]);
        rewrite=true;
        focus=`[data-sf=k][data-i="${scrP.f.length-1}"]`;
      } else if (d.sonly) scrP.only=d.sonly;
      else if (b.id==='scr-order') scrP.desc=!scrP.desc;
      else if (d.ssort) {
        scrP.desc=scrP.sort===d.ssort?!scrP.desc:true;
        scrP.sort=d.ssort;
        focus=`[data-ssort="${d.ssort}"]`;
      } else return;
      if (rewrite) by('#scr-fields').innerHTML=fields();
      update();
      if (focus) by(focus).focus();
    };
  }
  return {mount,horizons,riskNames,screenRisk,fitsPeriod,periodRule,sfVal};
}
