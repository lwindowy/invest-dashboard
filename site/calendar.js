/* Calendar dates are intentionally date-only. The source's market date stays visible. */
const CalendarData = (() => {
  'use strict';
  function release(e, earnings) {
    if (!e.date) return {};
    const actual = earnings?.history?.find(h => h.kst===e.date && Number.isFinite(h.eps_actual));
    if (actual) return actual;
    const next = earnings?.next_detail;
    return next?.kst===e.date && earnings.next===e.date ? next : {};
  }

  function validDate(s) {
    return typeof s==='string' && /^\d{4}-\d\d-\d\d$/.test(s) &&
      Number.isFinite(Date.parse(s)) && new Date(s).toISOString().slice(0,10)===s;
  }
  function escape(value) {
    return String(value).replace(/\\/g,'\\\\').replace(/\r\n?|\n/g,'\\n').replace(/[;,]/g,'\\$&')
      .replace(/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]/g,'');
  }
  function fold(line) {
    const encoder=new TextEncoder();
    let length=0, result='';
    for (const char of line) {
      const size=encoder.encode(char).length;
      if (length+size>75) {
        result+='\r\n ';
        length=1;
      }
      result+=char;
      length+=size;
    }
    return result;
  }
  function file(events, now=new Date(), includePersonal=false) {
    const stamp=now.toISOString().slice(0,19).replace(/[-:]/g,'')+'Z';
    const lines=['BEGIN:VCALENDAR','VERSION:2.0','PRODID:-//invest-dashboard//Calendar//KO','CALSCALE:GREGORIAN'];
    const seen=new Set();
    for (const e of events) {
      if (!validDate(e.date) || !e.title || (e.personal && includePersonal!==true)) continue;
      const key=e.personal ? 'personal/'+encodeURIComponent(e.id) :
        [e.date,e.kind,e.ticker && e.kind==='실적'?e.ticker:e.id||e.title].map(encodeURIComponent).join('/');
      if (seen.has(key)) continue;
      seen.add(key);
      const next=new Date(Date.parse(e.date)+86400000).toISOString().slice(0,10);
      const note=[e.kind,e.kind==='실적'?'한국 날짜':'',e.local,e.timing,e.source,e.stale?'이전 자료':'',e.reported?'발표 완료':'']
        .filter(Boolean).join(' · ');
      lines.push('BEGIN:VEVENT','UID:'+key+'@invest-dashboard','DTSTAMP:'+stamp,
        'DTSTART;VALUE=DATE:'+e.date.replace(/-/g,''),'DTEND;VALUE=DATE:'+next.replace(/-/g,''),
        'SUMMARY:'+escape(e.title),'DESCRIPTION:'+escape(note),
        ...(e.personal && e.status==='잠정'?['STATUS:TENTATIVE']:[]),'TRANSP:TRANSPARENT','END:VEVENT');
    }
    lines.push('END:VCALENDAR');
    return lines.map(fold).join('\r\n')+'\r\n';
  }
  function launchRows(info, now=Date.now()) {
    if (!info || !Array.isArray(info.rows)) return [];
    const age=now-Date.parse(info.checked);
    if (!(age>=0 && age<86400000)) return [];
    return info.rows.filter(r=>Date.parse(r.net)>now).map(r=>({...r,stale:!!info.stale}));
  }
  return {release,file,launchRows,validDate};
})();
if (typeof module!=='undefined') module.exports=CalendarData;
