'use strict';
// Use today's US symbol directory and index only to explain current coverage.
// An issuer match never substitutes a different price or share class.
const MarketAccess=(()=>{
  const {link,valid,iso,count,pick,reasons,statuses}=MarketScreen;
  const listing=t=>typeof t==='string'&&/^[A-Z]{1,5}(?:-[A-Z0-9]{1,5})?$/.test(t);
  const issuer=id=>Number.isSafeInteger(id)&&id>0&&id<1e10;
  const messages={
    period:'최근 150일 안에 끝난 분기 자료를 확인할 수 없습니다.',
    industry:'두 공시 자료에서 산업 코드를 일치시킬 수 없습니다.',
    filing:'최근 결산과 보고서 날짜 또는 정정 관련 공시를 확인해야 합니다.',
    checks:'원공시와 재무 자료가 교차 검사를 통과하지 못했습니다.',
    symbol:'공시에서 비교할 보통주 코드를 하나로 확정하지 못했습니다.',
    other:'같은 발행사의 다른 종목 코드만 확인했습니다. 두 주식의 가격을 구분합니다.',
    ambiguous:'하나의 종목 코드가 여러 기업에 연결돼 확인을 보류했습니다.',
    conflict:'기업 번호가 일치하지 않아 자료를 연결하지 않았습니다.',
    absent:'사용한 미국 분기 공시 목록에서 이 코드를 확인하지 못했습니다.'
  };
  function inspect(book,t,cik) {
    if (!listing(t)) return null;
    const record=Object.hasOwn(book.rows,t)?book.rows[t]:null;
    if (cik!==undefined&&!issuer(cik)) return {message:messages.conflict};
    if (record&&(cik===undefined||record.cik===cik)) return {record};
    const row=book.skipped?.[t];
    const [why,id,extra]=Array.isArray(row)?row:[];
    if (record||(cik&&issuer(id)&&id!==cik)) return {message:messages.conflict};
    const source=issuer(id)?id:issuer(cik)?cik:null;
    const related=why==='other'&&valid(extra)&&issuer(id)&&book.rows[extra]?.cik===id?extra:null;
    const end=why==='period'&&iso(extra)!=='미확인'?' 확보한 마지막 결산은 '+iso(extra)+'입니다.':'';
    return {source,related,message:pick(messages,why,messages.absent)+end};
  }
  function lookup(book,data,t) {
    const item=data.watchResearch?.items?.[t];
    if (!item) return inspect(book,t);
    if (item.ticker!==t||item.market!=='us'||item.conflict) return {message:messages.conflict};
    if (!issuer(item.cik)) return {message:'관심기업의 미국 공시 번호를 확인하기 전입니다.',watch:true};
    return {...inspect(book,t,item.cik),watch:true};
  }
  function matched(book,data,codes) {
    return new Set([...codes].filter(t=>lookup(book,data,t)?.record));
  }
  function coverage(book) {
    const ref=book.spReference;
    if (!ref||iso(ref.fetched)==='미확인') return [];
    return Object.entries(ref.entries||{}).filter(([t,cik])=>listing(t)&&issuer(cik)).map(([t,cik])=>{
      const {record,related,message}=inspect(book,t,cik);
      return {t,cik,record,related,message:record?pick(reasons,record.reason):message};
    });
  }
  function report(book,csvBtn) {
    const entries=coverage(book);
    if (!entries.length) return '';
    const included=entries.filter(x=>x.record),others=entries.filter(x=>x.related);
    const accepted=included.filter(x=>!x.record.wait),picks=accepted.filter(x=>x.record.rank);
    const csv=csvBtn('mk-coverage',['명단일','가격일','지도 종목','CIK','같은 종목 확인','기본 비교','저평가 순위','상태','확인 이유','다른 종목 코드'],
      entries.map(({t,cik,record:r,related,message})=>[book.spReference.fetched,book.asof,t,cik,r?'확인':'미확인',
        r&&!r.wait?'가능':'보류',r?.rank,pick(statuses,r?.status,'범위 외'),message,related]),'sp500-comparison');
    return `<div data-m-coverage>
      <div class="mk-tools mk-count"><h4>S&amp;P 500 지도와 대조</h4>${csv}</div>
      <p>${iso(book.spReference.fetched)} 명단 ${count(entries.length)}곳 중 종목과 기업 번호 일치 ${count(included.length)}곳,
        기본 비교 ${count(accepted.length)}곳, 저평가 후보 ${count(picks.length)}곳입니다.</p>
      <p class="mk-caption">다른 종목 코드로만 확인한 ${count(others.length)}곳은 일치 건수에서 제외했습니다. 현재 지수 구성은 과거 실적 검증에 쓰지 않습니다.</p>
      </div>`;
  }
  function missing(book,data,filter,mine,empty,esc) {
    const q=filter.query.trim().toUpperCase().replace('.','-');
    let codes=[];
    if (q&&listing(q)&&(empty||book.skipped?.[q]||mine.has(q))) codes=[q];
    if (!q&&!filter.sector&&!filter.type&&filter.mode==='saved') codes=[...mine].filter(listing);
    const summary=codes.map(t=>{
      const x=lookup(book,data,t);
      if (!x||x.record) return '';
      const {source,related,message,watch}=x;
      const report=watch&&valid(t)?`<a class="ui-link" href="#stocks/${t}/research">관심기업 보고서 →</a>`:'';
      const alternative=related?`<a class="ui-link" href="${link(related)}/${source}">${esc(related)} 자료 보기 →</a>`:'';
      const filings=source?`<a class="ui-link" href="https://www.sec.gov/edgar/browse/?CIK=${source}" target="_blank" rel="noopener noreferrer">SEC 공시 목록 ↗</a>`:'';
      return `<li data-m-skipped="${esc(t)}"><b>${esc(t)}</b> · ${esc(message)}<div class="mk-tools">${report}${alternative}${filings}</div></li>`;
    }).filter(Boolean);
    if (!summary.length) return '';
    const list=`<ul class="mk-list mk-limits">${summary.join('')}</ul>`;
    return q?list:`<details class="mk-refine"><summary>분석 목록에서 확인하지 못한 종목 ${count(summary.length)}개</summary>${list}</details>`;
  }
  return {inspect,coverage,report,matched,missing};
})();
if (typeof module!=='undefined') module.exports=MarketAccess;
