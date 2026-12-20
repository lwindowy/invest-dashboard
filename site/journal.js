// Read the original hypothesis.v1 keys in place. No network, analytics or cloud storage.
'use strict';
const Journal = (() => {
  const prefix='hypothesis.v1.', format='invest-dashboard/hypotheses';
  const verdicts=['검토 중','강화','유지','약화','무효'];
  const metrics=['sales','margin','cash','shares'];
  const ticker=t=>typeof t==='string' && /^[A-Z0-9][A-Z0-9.-]{0,30}$/.test(t);
  const day=v=>typeof v==='string' && /^\d{4}-\d{2}-\d{2}$/.test(v) &&
    Number.isFinite(Date.parse(v)) && new Date(v).toISOString().slice(0,10)===v;
  const object=(obj,keys)=>!!obj && typeof obj==='object' && !Array.isArray(obj) &&
    Object.keys(obj).every(k=>keys.includes(k));
  function issuer(v) {
    return object(v,['cik','acc','name']) && Number.isSafeInteger(v.cik) && v.cik>0 &&
      typeof v.name==='string' && v.name.length>0 && v.name.length<=250 &&
      (v.acc===undefined || typeof v.acc==='string' && /^\d{10}-\d{2}-\d{6}$/.test(v.acc));
  }
  function candidates(entries) {
    const out=new Map();
    for (const item of entries) {
      const id={cik:item.cik,acc:item.acc,name:item.name || item.ticker};
      if (!ticker(item.ticker) || !issuer(id) || !id.acc || !day(item.end)) continue;
      const values=item.refs.map(ref=>ref.row).filter(r=>r.acc===id.acc && r.ticker===item.ticker &&
        (!r.cik || r.cik===id.cik) && r.scale?.end===item.end).map(r=>r.scale);
      // Basic share growth and cumulative cash flow are not the diluted shares and quarterly FCF of an AI file.
      function common(field) {
        const n=values[0]?.[field];
        return Number.isFinite(n) && values.every(v=>v[field]===n) ? n : null;
      }
      const q=values.length ? {end:item.end,sales:common('growth'),margin:common('margin'),cash:null,shares:null} : null;
      out.set(item.ticker,{id,q});
    }
    return out;
  }
  function context(data, index, t, record) {
    const stock=data.stocks?.[t], item=index.get(t), prior=record?.issuer;
    const id=stock ? data.sec?.companies?.[t]?.cik : item?.id.cik;
    if ((prior && (item || stock) && id!==prior.cik) || (record && !stock && item && !prior)) {
      return {conflict:true};
    }
    if (stock) return {stock,id:prior?{cik:id,name:stock.name || prior.name}:null};
    if (item) return {candidate:true,id:item.id,q:data.dailyReview?.paused?null:item.q};
    return {};
  }
  function valid(r) {
    return object(r,['day','idea','counter','note','verdict','due','metric','limit','op','condition','report','q','issuer']) &&
      (r.issuer===undefined || issuer(r.issuer)) &&
      day(r.day) && typeof r.idea==='string' && r.idea.trim().length>0 && r.idea.length<=600 &&
      ['counter','note','condition'].every(k=>r[k]==null || typeof r[k]==='string' && r[k].length<=(k==='counter'?600:800)) &&
      ['due','report'].every(k=>r[k]==null || r[k]==='' || day(r[k])) &&
      (r.verdict==null || verdicts.includes(r.verdict)) &&
      (r.metric==null || metrics.includes(r.metric)) && (r.op==null || ['below','above'].includes(r.op)) &&
      (r.limit==null || (Number.isFinite(r.limit) && !!r.metric && !!r.op)) &&
      (r.q==null || (object(r.q,['end',...metrics]) && day(r.q.end) &&
        metrics.every(k=>r.q[k]==null || Number.isFinite(r.q[k]))));
  }
  function sameIssuer(records) {
    const ids=new Set(records.filter(r=>r.issuer).map(r=>r.issuer.cik));
    return !ids.size || (ids.size===1 && !!records[0]?.issuer);
  }
  function read(t, storage) {
    let raw;
    try {
      if (!ticker(t)) throw Error();
      raw=(storage || localStorage).getItem(prefix+t);
      if (raw===null) return {raw,records:[]};
      const log=JSON.parse(raw);
      if (!Array.isArray(log)) throw Error();
      const records=log.filter(valid);
      if (!sameIssuer(records)) return {raw,records:[],error:true};
      return {raw,records,error:records.length!==log.length};
    } catch { return {raw,records:[],error:true}; }
  }
  function list(storage) {
    const items=[], invalid=[];
    try {
      const db=storage || localStorage;
      for (let i=0;i<db.length;i++) {
        const key=db.key(i);
        if (!key?.startsWith(prefix)) continue;
        const t=key.slice(prefix.length), x=read(t,db);
        if (x.error) invalid.push(t);
        if (x.records.length) items.push({ticker:t,records:x.records});
      }
      return {items,invalid};
    } catch { return {items:[],invalid:[],blocked:true}; }
  }
  function append(t, record, original, storage) {
    const saved=read(t,storage);
    if (saved.error) return '기존 기록을 읽을 수 없어 보호했습니다. 브라우저 저장 권한과 기록 형식을 확인하세요.';
    if (saved.raw!==original) return '다른 창에서 기록이 변경됐습니다. 다시 열어 확인하세요.';
    if (saved.records[0]?.issuer && record?.issuer?.cik!==saved.records[0].issuer.cik) {
      return '이전 발행사 번호와 달라 저장하지 않았습니다.';
    }
    if (!valid(record)) return '가설·날짜·숫자의 입력 형식을 확인하세요.';
    const records=[record,...saved.records], raw=JSON.stringify(records);
    try {
      const db=storage || localStorage;
      db.setItem(prefix+t,raw);
      if (db.getItem(prefix+t)!==raw) throw Error();
      return {raw,records};
    } catch { return '저장하지 못했습니다. 저장 권한과 여유 공간을 확인하세요.'; }
  }
  function backup(snapshot) {
    if (snapshot.blocked || snapshot.invalid.length || !snapshot.items.length) throw Error();
    return JSON.stringify({format,version:1,items:snapshot.items},null,2);
  }
  function decode(text) {
    const file=JSON.parse(text);
    if (!object(file,['format','version','items']) || file.format!==format || file.version!==1 ||
        !Array.isArray(file.items) || !file.items.length) throw Error();
    const seen=new Set();
    for (const x of file.items) {
      if (!object(x,['ticker','records']) || !ticker(x.ticker) || seen.has(x.ticker) ||
          !Array.isArray(x.records) || !x.records.length || !x.records.every(valid) || !sameIssuer(x.records)) throw Error();
      seen.add(x.ticker);
    }
    return file.items;
  }
  function restore(text, storage) {
    const items=decode(text); // Validate the entire file before the first write.
    let added=0, skipped=0, failed=0;
    for (const x of items) {
      try {
        const db=storage || localStorage, key=prefix+x.ticker;
        if (db.getItem(key)!==null) { skipped++; continue; }
        const raw=JSON.stringify(x.records);
        db.setItem(key,raw);
        if (db.getItem(key)!==raw) throw Error();
        added++;
      } catch { failed++; }
    }
    return {added,skipped,failed};
  }
  function outdated(end, today) {
    const age=(Date.parse(today)-Date.parse(end))/86400000;
    return !day(end) || !day(today) || age>180 || age<0;
  }
  function tickerOptions(data,esc,index) {
    const option=(t,name)=>'<option value="'+esc(t)+'">'+esc(t)+' · '+esc(name)+'</option>';
    const watched=Object.entries(data.stocks).map(([t,s])=>option(t,s.name)).join('');
    const extra=[...index.entries()].filter(([t])=>!data.stocks[t]).map(([t,c])=>option(t,c.id.name)).join('');
    return '<optgroup label="관심 종목">'+watched+'</optgroup>'+
      (extra?'<optgroup label="검토 대기 기업">'+extra+'</optgroup>':'');
  }
  function panel(data,esc,index=new Map()) {
    const options=tickerOptions(data,esc,index);
    return `<div id="journal">
      <aside class="journal-side" aria-label="기록 작성과 보관">
        <section class="card journal-compose">
          <h2>가설 작성</h2>
          <div class="journal-tools">
            <label>기록할 회사<select id="journal-ticker">${options}</select></label>
            <button type="button" class="btn primary" id="journal-write">가설 기록하기</button>
          </div>
          <p class="hint">이 브라우저에만 저장됩니다. 같은 프로필을 쓰는 사람이 볼 수 있고, 브라우저 데이터를 지우면 사라집니다.</p>
          <details id="journal-backup"><summary>백업과 복원</summary>
            <p>가설과 판단 이력만 담는 암호화되지 않은 JSON 파일입니다. 안전한 곳에 보관하세요. 복원할 때 이미 기록이 있는 종목은 건너뜁니다.</p>
            <button type="button" class="btn small" id="journal-export">가설 백업 받기</button>
            <label>백업 파일 선택<input type="file" id="journal-file" accept=".json,application/json"></label>
            <button type="button" class="btn small" id="journal-restore" disabled>빈 종목만 복원</button>
            <p id="journal-status" role="status"></p>
          </details>
        </section>
        <div class="card" id="journal-models"></div>
      </aside>
      <section class="card journal-board">
        <h2>내 투자 가설</h2>
        <div id="journal-warning" role="status"></div>
        <div id="journal-stats"></div>
        <div class="journal-tools">
          <label>표시할 기록<select id="journal-filter"><option value="all">전체 기록</option><option value="due">재점검</option>
            <option value="archive">관심 목록 밖</option>${verdicts.map(v=>'<option>'+v+'</option>').join('')}</select></label>
          <label>기록 검색<input type="search" id="journal-query" placeholder="종목·가설·메모" autocomplete="off"></label>
        </div>
        <div class="journal-filtered" hidden>
          <span id="journal-count" role="status"></span><button class="ui-link" type="button" id="journal-reset">검색과 필터 초기화</button>
        </div>
        <div id="journal-items"></div>
      </section>
    </div>`;
  }
  const el=id=>document.getElementById('journal-'+id);
  function updateTickers(data,h) {
    const ticker=el('ticker');
    if (!ticker) return;
    const previous=ticker.value;
    ticker.innerHTML=tickerOptions(data,h.esc,h.index());
    if (previous && [...ticker.options].some(o=>o.value===previous)) ticker.value=previous;
    el('write').disabled=!ticker.value;
  }
  function render(data, h) {
    if (!el('items')) return;
    const {esc, due, history, today, scenarios, payoff}=h;
    const index=h.index();
    const x=list(), filter=el('filter').value, query=el('query').value.trim().toLowerCase();
    const opened=new Set(Array.from(el('items').querySelectorAll('[data-journal-log][open]')).map(n=>n.dataset.journalLog));
    const rows=x.items.map(({ticker:t,records})=>{
      const r=records[0], ctx=context(data,index,t,r), active=!!ctx.stock;
      const signals=ctx.conflict?['발행사 확인 필요']:active || ctx.candidate?[due(t,r)].filter(Boolean):[];
      if (r.due && r.due<=today() && !signals.includes('재점검일 도래')) signals.push('재점검일 도래');
      return {t,records,active,r,signals,ctx};
    }).sort((a,b)=>Number(!!b.signals.length)-Number(!!a.signals.length) ||
      (a.r.due || '9999').localeCompare(b.r.due || '9999') || b.r.day.localeCompare(a.r.day) || a.t.localeCompare(b.t));
    const stat=(label,n)=>'<div><span>'+label+'</span><b>'+n+'</b></div>';
    el('warning').textContent=x.blocked?'브라우저의 저장 권한을 확인하세요.':x.invalid.length?
      '일부 기록을 안전하게 읽지 못했습니다. 원본을 보호하기 위해 해당 종목의 저장과 전체 백업을 중단했습니다.':'';
    el('stats').innerHTML=stat('기록한 종목',rows.length)+stat('재점검',rows.filter(r=>r.signals.length).length)+
      stat('누적 판단',rows.reduce((n,x)=>n+x.records.length,0));
    el('export').disabled=x.blocked || !!x.invalid.length || !rows.length;
    const shown=rows.filter(({active,r,signals,t,records})=>
      (filter==='all' || filter==='due' && signals.length || filter==='archive' && !active || filter===r.verdict) &&
      (!query || [t,r.issuer?.name,data.stocks[t]?.name,...records.flatMap(v=>[v.idea,v.counter,v.note])].some(v=>v?.toLowerCase().includes(query))));
    const filtered=!!query || filter!=='all';
    el('count').parentElement.hidden=!filtered;
    el('count').textContent=filtered?'조건에 맞는 기록 '+shown.length+'곳':'';
    el('items').innerHTML=shown.map(({t,active,r,records,signals,ctx})=>{
      const name=active?'<a href="#stocks/'+encodeURIComponent(t)+'">'+esc(t)+' · '+esc(data.stocks[t].name)+'</a>':esc(t)+' · '+
        (r.issuer?esc(r.issuer.name)+' · ':'')+(ctx.candidate?'검토 대기':'관심 목록 밖');
      const prev=records[1];
      const label=prev?.verdict && prev.verdict!==r.verdict ? prev.verdict+' → '+r.verdict : r.verdict || '판단 미기록';
      return '<article class="journal-entry"><header><h3>'+name+'</h3>'+
        '<span>'+esc(r.day)+' · '+esc(label)+'</span>'+
        (active || ctx.candidate?'<button type="button" class="btn small" data-hyp="'+esc(t)+'">다시 점검</button>':
          r.issuer && !ctx.conflict?'<a class="ui-link" href="#opportunities/explore/value/'+encodeURIComponent(t)+'">가치·성장 다시 보기</a>':'')+'</header>'+
        (signals.length?'<b class="journal-due">'+esc(signals.join(' · '))+'</b>':'')+
        '<p class="journal-idea">'+esc(r.idea)+'</p><p><b>반론</b> '+esc(r.counter || '미기록')+'</p>'+
        '<p><b>판단 근거</b> '+esc(r.note || '미기록')+'</p>'+
        '<p><b>다음 점검</b> '+esc(r.due || '날짜 미정')+' · '+esc(r.condition || '조건 미설정')+'</p>'+
        '<details data-journal-log="'+esc(t)+'"'+(opened.has(t)?' open':'')+'><summary>전체 판단과 당시 분기 수치 · '+records.length+'건</summary>'+
        history(records)+'</details></article>';
    }).join('') || (rows.length?'<p class="empty">조건에 맞는 기록이 없습니다.</p>':
      x.blocked || x.invalid.length?'<p class="empty">열 수 있는 기록이 없습니다.</p>':
      '<div class="journal-empty"><strong>아직 기록한 가설이 없습니다.</strong><p>관심 종목이나 검토 대기 기업을 골라 가설과 가장 강한 반론을 남겨 보세요.</p></div>');
    const models=Object.keys(data.stocks).map(t=>{
      const saved=scenarios(t), years=[1,3,5].filter(y=>payoff(t,y));
      if (!saved.length && !years.length) return '';
      return '<div><b>'+esc(t)+'</b>'+
        (saved.length?'<button class="btn small" type="button" data-scenario45="'+esc(t)+'">선반영 복기 '+saved.length+'건</button>':'')+
        years.map(y=>'<button type="button" class="btn small" data-payoff="'+esc(t)+'" data-years="'+y+'">'+y+'년 손익비</button>').join('')+'</div>';
    }).join('');
    el('models').innerHTML=models?'<h3>저장한 가격 가정</h3>'+models+'<p class="hint">현재 관심 종목의 가격 가정은 가설 백업에 포함되지 않습니다.</p>':'';
  }

  function mount(data,h) {
    if (!el('items')) return;
    const refresh=()=>render(data,h), status=el('status');
    el('query').oninput=el('filter').onchange=refresh;
    el('reset').onclick=()=>{
      el('query').value=''; el('filter').value='all';
      refresh();
      el('query').focus();
    };
    el('write').disabled=!el('ticker').value;
    el('write').onclick=()=>h.open(el('ticker').value);
    el('export').onclick=()=>{
      try {
        const text=backup(list()), a=document.createElement('a');
        const url=URL.createObjectURL(new Blob([text],{type:'application/json'}));
        a.href=url; a.download='hypotheses_'+h.today()+'.json';
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(()=>URL.revokeObjectURL(url),2000);
        status.textContent='가설 백업 파일에 개인 메모가 포함됩니다. 공유에 주의하세요.';
      } catch { status.textContent='백업할 가설과 브라우저 저장 권한을 확인하세요.'; }
    };
    let pending='';
    const restoreButton=el('restore'), input=el('file');
    input.onchange=async()=>{
      pending='';
      restoreButton.disabled=true;
      status.textContent='';
      const file=input.files[0];
      if (!file) return;
      try {
        if (file.size>16*1024*1024) throw Error();
        const text=await file.text(), items=decode(text);
        if (file!==input.files[0] || !input.isConnected) return;
        const add=items.filter(x=>localStorage.getItem(prefix+x.ticker)===null).length;
        pending=text;
        status.textContent='총 '+items.length+'곳 · 새로 추가 '+add+'곳 · 기존 기록 유지 '+(items.length-add)+'곳';
        restoreButton.disabled=!add;
      } catch { status.textContent='읽을 수 없는 백업입니다. 파일 형식, 16MB 제한과 브라우저 권한을 확인하세요.'; }
    };
    restoreButton.onclick=()=>{
      if (!pending) return;
      const {added,skipped,failed}=restore(pending);
      status.textContent='복원 '+added+'곳 · 기존 기록 유지 '+skipped+'곳 · 실패 '+failed+'곳'+
        (failed?' · 저장 권한과 여유 공간을 확인하세요.':'');
      pending=''; input.value=''; restoreButton.disabled=true;
      refresh(); h.update();
    };
    refresh();
  }
  return {candidates, context, read, list, append, backup, decode, restore, outdated, panel, mount, render, updateTickers};
})();
if (typeof module!=='undefined') module.exports=Journal;
