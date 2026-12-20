// Private, append-only decisions. No public approvals, requests or alerts are produced here.
'use strict';
const WeeklyStudy=(()=>{
  const key='weeklyStudy.v1', format='invest-dashboard/weekly-study';
  const types={study:'이번 주 공부',hold:'보류',done:'점검 완료'};
  const validDay=d=>typeof d==='string' && /^\d{4}-\d\d-\d\d$/.test(d) &&
    Number.isFinite(Date.parse(d)) && new Date(d).toISOString().slice(0,10)===d;
  const plus=(date,days)=>new Date(Date.parse(date)+days*86400000).toISOString().slice(0,10);
  const week=date=>plus(date,-((new Date(date).getUTCDay()+6)%7));
  // A proposed check-in is a personal target, never a forecast of the actual earnings date.
  function schedule(now,scheduled,prior) {
    if (validDay(prior) && prior>=now) return {due:prior,source:'prior'};
    if (validDay(scheduled) && scheduled>=now) return {due:scheduled,source:'earnings'};
    return {due:plus(week(now),7),source:'suggestion'};
  }
  const plain=(x,fields)=>x && typeof x==='object' && !Array.isArray(x) &&
    Object.keys(x).every(k=>fields.includes(k));
  const text=(v,n)=>typeof v==='string' && v.trim().length>0 && v.length<=n;
  const identity=x=>x && typeof x.ticker==='string' && /^[A-Z0-9][A-Z0-9.-]{0,30}$/.test(x.ticker) &&
    Number.isSafeInteger(x.cik) && x.cik>0 && x.cik<=9999999999 && text(x.name,240) &&
    typeof x.acc==='string' && /^\d{10}-\d{2}-\d{6}$/.test(x.acc) && validDay(x.end);
  const exact=(a,b)=>a && b && a.cik===b.cik && a.ticker===b.ticker && a.acc===b.acc && a.end===b.end;

  function publicState(data,now) {
    const review=data?.dailyReview, results=review?.results;
    if (!Array.isArray(data?.discoveries)) return 'disconnected';
    if (review?.paused) return 'paused';
    if (!review || review.date!==now || !Array.isArray(results) || !results.length) return 'waiting';
    if (results.some(r=>!['정성 검토','조건부 검토','보류','자료 부족'].includes(r?.status))) return 'partial';
    return 'complete';
  }
  function valid(r) {
    if (!r || typeof r.kind!=='string' || !validDay(r.date) || !text(r.reason,600)) return false;
    if (r.kind==='none') return plain(r,['kind','date','reason']);
    return plain(r,['kind','ticker','name','cik','acc','end','date','reason','question','due','asof','price','fpe','median']) &&
      Object.hasOwn(types,r.kind) && identity(r) && r.end<=r.date &&
      (r.kind==='done'?r.due===null:validDay(r.due) && r.due>=r.date) &&
      text(r.question,600) && (r.asof==null?
        [r.price,r.fpe,r.median].every(x=>x==null):
        validDay(r.asof) && r.asof<=r.date && Number.isFinite(r.price) && r.price>0 &&
        [r.fpe,r.median].every(x=>x==null || (Number.isFinite(x) && x>0)));
  }
  function latest(events) {
    const byIssuer=new Map();
    for (const e of events) if (e.kind!=='none') byIssuer.set(e.cik,e);
    return [...byIssuer.values()].sort((a,b)=>b.date.localeCompare(a.date) || a.ticker.localeCompare(b.ticker));
  }
  function summary(events,now) {
    const current=events.filter(e=>week(e.date)===week(now)), items=latest(current);
    const study=items.filter(e=>e.kind==='study');
    const last=current.findLast(e=>['none','study'].includes(e.kind));
    const next=latest(events).filter(e=>e.due).sort((a,b)=>a.due.localeCompare(b.due));
    return {items,study,zero:last?.kind==='none'?last:null,
      held:items.filter(e=>e.kind==='hold'),next,due:next.filter(e=>e.due<=now)};
  }
  function validate(events) {
    if (!Array.isArray(events)) throw Error('format');
    let current='', prior='';
    const studying=new Set();
    for (const e of events) {
      if (!valid(e) || e.date<prior) throw Error('format');
      prior=e.date;
      const start=week(e.date);
      if (current!==start) { current=start; studying.clear(); }
      if (e.kind==='none' && studying.size) throw Error('occupied');
      if (e.kind==='study') studying.add(e.cik);
      else studying.delete(e.cik);
      if (studying.size>3) throw Error('limit');
    }
    return events;
  }
  function read(storage) {
    try {
      const raw=(storage || localStorage).getItem(key);
      return {raw,events:raw===null?[]:validate(JSON.parse(raw))};
    } catch { return {error:true,events:[]}; }
  }
  function write(events,original,storage) {
    validate(events);
    const raw=JSON.stringify(events);
    const db=storage || localStorage;
    if (db.getItem(key)!==original) throw Error('changed');
    db.setItem(key,raw);
    if (db.getItem(key)!==raw) throw Error('blocked');
  }
  function append(record,snapshot,storage) {
    if (snapshot.error) throw Error('blocked');
    write([...snapshot.events,record],snapshot.raw,storage);
  }
  function backup(snapshot) {
    if (snapshot.error || !snapshot.events.length) throw Error('empty');
    return JSON.stringify({format,version:1,events:validate(snapshot.events)},null,2);
  }
  function merge(source,snapshot,today) {
    const file=JSON.parse(source);
    if (snapshot.error || !plain(file,['format','version','events']) || file.format!==format ||
        file.version!==1 || !file.events?.length) throw Error('format');
    const all=validate(file.events);
    if (all.some(e=>e.date>today)) throw Error('future');
    const taken=new Set(snapshot.events.map(e=>week(e.date)));
    const fresh=all.filter(e=>!taken.has(week(e.date)));
    return {added:fresh.length,skipped:all.length-fresh.length,
      events:validate([...snapshot.events,...fresh].sort((a,b)=>a.date.localeCompare(b.date)))};
  }
  return {key,types,validDay,identity,exact,plus,week,schedule,publicState,latest,summary,read,write,append,backup,merge};
})();
if (typeof module!=='undefined') module.exports=WeeklyStudy;
