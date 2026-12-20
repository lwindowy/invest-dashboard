// Dates copied by the reader from public notices. Never included in dashboard.json.
const Milestones = (() => {
  'use strict';
  const storeKey = 'invest-dashboard.milestones.v1';
  const kinds = ['IPO', 'PDUFA', '임상 발표'];
  const hint = {
    'IPO':'거래소나 회사가 밝힌 첫 거래 예정일을 적으세요. 증권신고서 제출일·공모가 확정일과 다릅니다.',
    'PDUFA':'회사가 공지한 FDA 심사 목표일을 적으세요. 목표일은 바뀔 수 있고 승인 여부는 알 수 없습니다.',
    '임상 발표':'회사나 학회가 공개한 결과 발표 예정일을 적으세요. 임상 등록 자료의 연구 종료일과 다릅니다.'
  };
  const calendar = typeof module === 'undefined' ? CalendarData : require('./calendar.js');
  const clean = (v, max) => typeof v === 'string' && v.length <= max && v.trim() && !/[\x00-\x1f\x7f]/.test(v);
  function normalize(row) {
    if (!row || !/^[0-9a-f-]{36}$/.test(row.id) || !kinds.includes(row.kind) ||
        !clean(row.title, 100) || !calendar.validDate(row.date) || !['잠정','일정 공지'].includes(row.status)) {
      throw Error('종류, 일정 이름, 원문에 적힌 날짜와 상태를 확인해 주세요.');
    }
    let url;
    try { if (clean(row.url, 1500)) url = new URL(row.url); } catch {}
    if (!url || url.protocol !== 'https:' || url.username || url.password || !url.hostname.includes('.') ||
        url.href.length > 1500 || /^(?:.*\.)?(?:localhost|local)$|^[\d.]+$/.test(url.hostname)) {
      throw Error('공개 원문 주소를 https://부터 입력해 주세요. 로그인 정보는 넣을 수 없습니다.');
    }
    return {id:row.id, kind:row.kind, date:row.date, title:row.title.trim(), status:row.status, url:url.href};
  }
  function read(storage) {
    try {
      const raw = (storage || window.localStorage).getItem(storeKey);
      const rows = (raw === null ? [] : JSON.parse(raw)).map(normalize);
      if (new Set(rows.map(r=>r.id)).size !== rows.length) throw Error();
      return {raw, rows:rows.sort((a,b)=>a.date.localeCompare(b.date))};
    } catch {
      return {rows:[], error:'이 기기에 저장한 일정을 읽지 못했습니다. 기존 내용은 유지됩니다. 브라우저 저장 권한이나 자료 형식을 확인해 주세요.'};
    }
  }
  function change(snapshot, id, fields, storage) {
    if (snapshot.error) throw Error(snapshot.error);
    const rows = snapshot.rows.filter(r=>r.id!==id);
    if (id && rows.length===snapshot.rows.length) throw Error('해당 일정을 찾을 수 없습니다.');
    if (fields) {
      const item = normalize({...fields, id:id || crypto.randomUUID()});
      if (rows.some(r=>r.date===item.date && r.kind===item.kind && r.title===item.title)) {
        throw Error('같은 날짜에 같은 일정이 이미 있습니다. 등록된 일정을 수정해 주세요.');
      }
      rows.push(item);
    } else if (!id) throw Error('삭제할 일정을 선택해 주세요.');
    const current = read(storage);
    if (current.error || current.raw!==snapshot.raw) throw Error('다른 화면에서 일정이 변경됐거나 저장소를 읽지 못했습니다. 새로고침 후 다시 확인해 주세요.');
    try { (storage || window.localStorage).setItem(storeKey, JSON.stringify(rows)); }
    catch { throw Error('저장에 실패했습니다. 브라우저 저장 권한과 남은 공간을 확인해 주세요.'); }
  }
  function events(snapshot) {
    return snapshot.rows.map(r=>({...r, personal:true, timing:r.status, local:'원문 날짜',
      source:'직접 입력 · '+new URL(r.url).hostname}));
  }
  function panel(today,esc) {
    const snapshot=read(), rows=events(snapshot), upcoming=rows.filter(r=>r.date>=today);
    function item(r) {
      return '<li><div><small>'+r.date+' · '+r.kind+' · '+r.status+'</small><b>'+esc(r.title)+'</b>'+
        '<a href="'+esc(r.url)+'" rel="noopener noreferrer" target="_blank">'+esc(new URL(r.url).hostname)+' ↗</a></div>'+
        '<button type="button" class="btn small" data-milestone="'+r.id+'">수정</button></li>';
    }
    const rest = [...upcoming.slice(4), ...rows.filter(r=>r.date<today).reverse()];
    return '<section class="card milestones" aria-label="직접 등록한 일정"><div class="card-head"><h2>IPO · FDA 심사 · 임상 발표</h2>'+
      (snapshot.error?'':'<button type="button" class="btn small" data-milestone="">일정 등록</button>')+'</div>'+
      (snapshot.error?'<p class="notice">'+snapshot.error+'</p>':
        '<p class="src">원문 날짜를 그대로 표시합니다. 이 브라우저에만 저장되며 변경과 연기는 직접 반영해야 합니다.</p>'+
        (upcoming.length?'<ul>'+upcoming.slice(0,4).map(item).join('')+'</ul>':'<p class="empty">등록한 예정 일정이 없습니다.</p>')+
        (rest.length?'<details><summary>나머지·지난 일정 '+rest.length+'건</summary><ul>'+rest.map(item).join('')+'</ul></details>':''))+
      '</section>';
  }
  function open(id, onSaved) {
    const snapshot=read(), row=snapshot.rows.find(r=>r.id===id);
    const dialog=document.createElement('dialog');
    dialog.className='research9 milestone-form';
    dialog.setAttribute('aria-label','공개 일정 등록과 수정');
    dialog.innerHTML='<div class="sc-head"><h2>'+(id?'일정 수정':'일정 등록')+'</h2><button type="button" class="btn small">닫기</button></div>'+
      '<form class="hyp-form"><label>종류<select name="kind">'+kinds.map(k=>'<option>'+k+'</option>').join('')+'</select></label>'+
      '<p class="hint"></p><label>회사와 일정 이름<input required maxlength="100" name="title" autocomplete="off"></label>'+
      '<div class="hyp-pair"><label>원문 날짜<input type="date" name="date" required></label>'+
      '<label>상태<select name="status"><option>잠정</option><option>일정 공지</option></select></label></div>'+
      '<label>회사·거래소·학회 원문 주소<input type="url" name="url" required placeholder="https://" autocomplete="off" maxlength="1500"></label>'+
      '<p class="src">이 브라우저에만 저장합니다. 실제 일정과 변경 여부는 공개 원문에서 직접 확인해 주세요.</p>'+
      '<p role="alert"></p><div class="card-head"><button type="submit" class="btn" aria-pressed="true">저장</button>'+
      (row?'<button class="btn" type="button" data-remove>이 일정 삭제</button>':'')+'</div></form>';
    const form=dialog.querySelector('form'), controls=form.elements;
    const error=dialog.querySelector('[role=alert]');
    if (row) for (const key of ['kind','date','title','url','status']) controls.namedItem(key).value=row[key];
    if (snapshot.error || (id && !row)) {
      error.textContent=snapshot.error || '이미 변경된 일정입니다. 새로고침해 주세요.';
      form.querySelector('[type=submit]').disabled=true;
    }
    controls.kind.onchange=()=>{ dialog.querySelector('.hint').textContent=hint[controls.kind.value]; };
    controls.kind.onchange();
    function update(fields) {
      try { change(snapshot,id,fields); }
      catch (err) { error.textContent=err.message; return; }
      dialog.close();
      onSaved(fields);
    }
    form.onsubmit=event=>{ event.preventDefault(); update(Object.fromEntries(new FormData(form))); };
    if (row) form.querySelector('[data-remove]').onclick=()=>{
      if (window.confirm('이 기기에서 선택한 일정을 삭제할까요?')) update(null);
    };
    dialog.querySelector('button').onclick=()=>dialog.close();
    dialog.onclose=()=>dialog.remove();
    document.body.appendChild(dialog);
    dialog.showModal();
  }
  return {kinds, read, change, events, panel, open};
})();
if (typeof module !== 'undefined') module.exports = Milestones;
