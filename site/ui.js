// Shared chrome for the static dashboard. All icons are local line drawings.
'use strict';
const DashboardUI = (() => {
  const paths = {
    menu:'M3 6h18M3 12h18M3 18h18',
    moon:'M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10Z',
    sun:'M12 1.5v3m0 15v3M1.5 12h3m15 0h3M4.6 4.6l2 2m10.8 10.8 2 2M4.6 19.4l2-2M17.4 6.6l2-2M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0',
    sliders:'M3 6h5m5 0h8M3 18h10m5 0h3M13 6a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0M18 18a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0',
    search:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Zm-2 5 6 6',
    left:'m14.5 6-6 6 6 6', right:'m9.5 6 6 6-6 6', down:'m6 9 6 6 6-6',
    close:'m6 6 12 12M6 18 18 6',arrow:'M3 12h17m-7-7 7 7-7 7',back:'M21 12H4m7-7-7 7 7 7',
    day:'M3 8h18M7 2v4m10-4v4M6 4h12q3 0 3 3v11q0 3-3 3H6q-3 0-3-3V7q0-3 3-3M7 12h2m3 0h2m-7 4h2',
    info:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 11v5m0-9v.2',
    alert:'M12 8v5m0 3v.1M10 4 2 18q-1 2 1.5 2h17q2.5 0 1.5-2L14 4q-2-3.5-4 0Z',
    book:'M5 21V5q0-2 2-2h10q2 0 2 2v16l-7-4-7 4Z',
    pen:'M4 20l1-5L17 3q1-1 2 0l2 2q1 1 0 2L9 19l-5 1Zm11-15 4 4M13 20h8',
    chart:'M4 20V4m0 16h17M8 15l4-5 3 2 5-7m-5 0h5v5',
    target:'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 0 1 19 0M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 12h.01',
    list:'M9 6h12M9 12h12M9 18h12M3 6h1m-1 6h1m-1 6h1',
    compass:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM16 8l-2.6 5.4L8 16l2.6-5.4Z',
    history:'M3 4v6h6m-6 0a9 9 0 1 1 1 7m8-10v5l3 2',
    tools:'M3 8h18v12H3zM8 8V4h8v4M3 13h18M10 13v2h4v-2'
  };
  function icon(key, size=18, filled=false) {
    return `<svg aria-hidden="true" class="ui-icon" viewBox="0 0 24 24" width="${size}" height="${size}" fill="${filled?'currentColor':'none'}" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[key]}"/></svg>`;
  }
  function init({$, store}) {
    const menu=$('btn-menu'), header=menu.closest('header'), tabs=$('tabs');
    const mobile=matchMedia('(max-width:1000px)');
    const expanded=()=>menu.getAttribute('aria-expanded')==='true';
    function toggle(open, returnFocus=false) {
      menu.setAttribute('aria-expanded',String(open));
      menu.innerHTML=icon(open?'close':'menu',20);
      tabs.classList.toggle('is-open',open);
      if (open) (tabs.querySelector('[aria-current]') || tabs.firstElementChild)?.focus();
      else if (returnFocus) menu.focus({preventScroll:true});
    }
    toggle(false);
    menu.onclick=()=>toggle(!expanded());
    tabs.addEventListener('click',e=>{
      if (expanded() && e.target.closest('a')) toggle(false,true);
    });
    header.addEventListener('keydown',e=>{
      if (expanded() && e.key==='Escape') toggle(false,true);
    });
    header.addEventListener('focusout',e=>{
      if (expanded() && e.relatedTarget && !header.contains(e.relatedTarget)) toggle(false);
    });
    document.addEventListener('pointerdown',e=>{
      if (expanded() && !tabs.contains(e.target) && !menu.contains(e.target)) toggle(false);
    });
    mobile.addEventListener('change',()=>toggle(false));
    $('skip').onclick=e=>{e.preventDefault();$('view').focus();};
    $('btn-settings').innerHTML=icon('sliders',20);
    $('btn-settings').onclick=()=>{
      toggle(false);
      $('display-settings').showModal();
    };
    const density=$('density');
    density.value=store.get('reviewDensity','normal')==='compact'?'compact':'normal';
    const apply=()=>{document.documentElement.dataset.density=density.value;};
    density.onchange=()=>{store.set('reviewDensity',density.value);apply();};
    apply();
    document.querySelectorAll('[data-ui-close]').forEach(b=>{b.innerHTML=icon('close',21);});
    document.addEventListener('click',e=>{
      const close=e.target.closest('[data-ui-close]');
      if (close) close.closest('dialog').close();
      if (e.target.closest('[data-sync-open]')) $('sync-dialog').showModal();
      if (e.target.matches('dialog.ui-dialog')) {
        const r=e.target.getBoundingClientRect();
        if (e.clientX<r.left || e.clientX>r.right || e.clientY<r.top || e.clientY>r.bottom) e.target.close();
      }
    });
  }
  function dialog(id, title, body, wide=false) {
    const d=document.createElement('dialog');
    d.className='ui-dialog'+(wide?'':' narrow');
    d.id=id;
    d.setAttribute('aria-labelledby',id+'-title');
    d.innerHTML=`<div class="ui-head"><h2 id="${id}-title"></h2>
      <button type="button" class="icon-btn" data-ui-close aria-label="닫기">${icon('close',21)}</button></div>
      <div class="ui-body">${body}</div>`;
    d.querySelector('h2').textContent=title;
    d.onclose=()=>d.remove();
    document.body.appendChild(d);
    d.showModal();
    return d;
  }
  return {icon, init, dialog};
})();
