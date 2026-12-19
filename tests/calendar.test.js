const test=require('node:test');
const assert=require('node:assert/strict');
const {file,release}=require('../site/calendar.js');

test('a past earnings date cannot inherit a future estimate or timing',()=>{
  const actual={kst:'2026-12-15',eps_actual:0,eps_estimate:1.89};
  const er={next:'2027-03-12',next_detail:{kst:'2027-03-12',eps_estimate:2.07},history:[actual]};
  assert.equal(release({date:actual.kst},er),actual);
  assert.equal(release({date:er.next},er),er.next_detail);
  assert.deepEqual(release({date:'2026-12-16'},er),{});
  assert.deepEqual(release({date:er.next},{...er,next:'2027-03-13'}),{});
  assert.deepEqual(release({date:actual.kst},null),{});
});

test('ICS folds UTF-8 octets, escapes text, deduplicates and preserves year end',()=>{
  const e={date:'2026-12-31',kind:'실적',title:'주식회사'.repeat(32)+', 보고;서\\\r\nATTENDEE:foo',ticker:'TEST'};
  const stamp=new Date('2026-12-15T21:04:05.550Z');
  const text=file([e,e,{...e,date:'2026-02-30'},{date:'2024-02-29',title:'한국어'}],stamp);
  assert.ok(text.endsWith('END:VCALENDAR\r\n'));
  assert.ok(text.split('\r\n').every(line=>Buffer.byteLength(line)<=75));
  assert.equal(text.match(/BEGIN:VEVENT/g).length,2);
  assert.match(text,/DTEND;VALUE=DATE:20270101/);
  assert.match(text,/DTEND;VALUE=DATE:20240301/);
  assert.match(text,/DTSTAMP:20261215T210405Z/);
  assert.equal(text.includes('\r\nATTENDEE:'),false);
  const unfolded=text.replace(/\r\n /g,'');
  assert.ok(unfolded.includes('주식회사'.repeat(32)+'\\, 보고\\;서\\\\\\nATTENDEE:foo'));
  const uid=value=>file([value],stamp).match(/UID:([^\r]+)/)[1];
  assert.equal(uid(e),uid({...e,title:'이름 변경'}));
});
