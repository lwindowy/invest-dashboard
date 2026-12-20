// Post-hoc comparisons only. Never filter the historical financial or weekly decisions here.
'use strict';
const UsCoverage = ({esc, fmt, csvBtn}) => {
  const count = n => Number.isSafeInteger(n) && n >= 0;
  const percent = (n,d) => d ? fmt(n*100/d,1)+'%' : '미확인';
  const link = (url,label) => '<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(label)+' ↗</a>';

  function valid(x) {
    return x && [x.issuers,x.matched,x.other,x.missing,x.laterNotice].every(count) &&
      x.matched+x.other+x.missing===x.issuers && x.laterNotice<=x.other+x.missing;
  }
  function periods(c) {
    const rows=[
      {key:'listings',label:c.listings.archived+' 종목 목록',from:c.listings.archived,to:c.listings.archived,x:c.listings},
      {key:'all',label:'10-Q · 전체 기간',from:c.start,to:c.end,x:c.total}
    ];
    for (const [year,x] of Object.entries(c.years)) {
      if (!valid(x)) continue;
      const first=year===c.start.slice(0,4), last=year===c.end.slice(0,4);
      const from=first?c.start:year+'-01-01', to=last?c.end:year+'-12-31';
      const label='10-Q · '+(first||last?from+' ~ '+to.slice(5):year+'년');
      rows.push({key:year,label,from,to,x});
    }
    return rows;
  }
  function breakdown(c,key) {
    const listings=key==='listings';
    const x=listings?c.listings:key==='all'?c.total:c.years[key];
    if (!valid(x) || !x.issuers) return '<p>이 기간의 발행사 수를 확인할 수 없습니다.</p>';
    const omitted=x.other+x.missing;
    const parts=[['대상 시장에 있음',x.matched],['다른 시장·시장 미표시',x.other],['목록에 없음',x.missing]];
    const base=listings?'당시 대상 시장 발행사':'10-Q 제출사';
    const after=listings?'과거 목록 보관일':'해당 기간 마지막 10-Q 제출일';
    return '<div class="coverage-lead"><strong>'+percent(omitted,x.issuers)+'</strong><span>'+base+' '+
      fmt(x.issuers)+'곳 중 <b>'+fmt(omitted)+'곳</b>이 나중 목록의 대상 시장에서 빠집니다.</span></div>'+
      '<div class="coverage-bar" aria-hidden="true">'+parts.map(([,n])=>'<i style="flex:'+n+'"></i>').join('')+'</div>'+
      '<ul class="coverage-legend">'+parts.map(([label,n])=>'<li>'+label+' <b>'+fmt(n)+'곳</b></li>').join('')+'</ul>'+
      '<p>빠진 발행사 중 <b>'+fmt(x.laterNotice)+'곳</b>에 '+after+' 이후 '+esc(c.end)+'까지 상장폐지 관련 공시(Form 25)가 있습니다.</p>'+
      '<small>'+(listings?'':'10-Q 제출사에는 비상장사도 포함됩니다. ')+
      '일부 증권만 폐지되거나 거래소를 옮긴 경우도 있어 이 비율을 전체 상장폐지율로 볼 수 없습니다.</small>';
  }

  function sample(e,c) {
    if (!e || !Array.isArray(e.reused)) return '';
    const reuse=e.reused.map(x=>'<p><b>'+esc(x.ticker)+'</b> · '+
      link('https://www.sec.gov/Archives/edgar/data/'+x.old+'/'+x.accession+'/',x.filed+' 공시')+
      '의 발행사 번호는 '+esc(x.old)+', '+esc(c.snapshot)+' 목록의 같은 종목코드는 '+esc(x.current.join(', '))+
      '입니다. 이 코드만으로 두 주가를 이어 붙일 수 없습니다.</p>').join('');
    return '<details><summary>상장폐지 표본 '+fmt(e.rows)+'건과 대조</summary>'+
      '<p>마지막 거래일 시가총액 10억 달러 이상인 보통주·미국예탁증서 표본입니다. '+fmt(e.verified)+
      '건에서 발행사 번호, 접수번호, 공시 유형과 날짜가 일치했습니다.</p>'+
      '<p>일치한 사례 중 '+fmt(e.absentIssuer)+'건은 대상 시장에 발행사 번호가 없고, '+fmt(e.otherSymbol)+
      '건은 같은 번호로 다른 종목코드만 남았습니다. 번호와 코드가 모두 있는 사례는 '+fmt(e.samePair)+'건입니다.</p>'+
      reuse+'<small>대조 제외 · 발행사 번호 없음 '+fmt(e.noCIK)+'건, 공시 정보 부족 '+fmt(e.noForm)+
      '건, 기간 밖 '+fmt(e.outside)+'건, 불일치 '+fmt(e.unmatched)+'건. 인수·합병을 포함하며 2026년 거래는 검증이 제한적입니다.</small>'+
      '<p><small>자료 · '+link('https://www.quotelinks.com/delisted-stocks-report.html','Quotelinks')+
      ' ('+link('https://creativecommons.org/licenses/by/4.0/','CC BY 4.0')+') · 2021년 10월~2026년 10월 자료를 재집계했습니다.</small></p></details>';
  }

  function panel(c) {
    if (!valid(c?.listings) || !valid(c.total) || !c.years || !c.start || !c.end || !c.snapshot || !Array.isArray(c.markets)) return '';
    const x=c.listings, rows=periods(c);
    const csv=csvBtn('us-coverage',
      ['비교 대상','시작일·보관일','종료일','후속 목록 수집일','발행사 수','대상 시장','다른 시장·시장 미표시','목록에 없음','제외율(%)','제외 중 후속 Form 25 발행사','공시 확인 기한'],
      rows.map(({key,from,to,x})=>[key==='listings'?'종목 목록':'10-Q',from,to,c.snapshot,
        x.issuers,x.matched,x.other,x.missing,x.issuers?(x.other+x.missing)*100/x.issuers:null,
        x.laterNotice,c.end]),'us_issuer_coverage');
    return '<section class="us-coverage"><div class="card-head"><h3>나중에 남은 종목만 보면 얼마나 빠질까?</h3>'+csv+'</div>'+
      '<div class="coverage-controls"><label>비교 대상 <select id="coverage-period">'+rows.map(({key,label})=>
        '<option value="'+esc(key)+'">'+esc(label)+'</option>').join('')+'</select></label>'+
      '<small>대조 기준 · '+esc(c.snapshot)+' 수집본 · '+esc(c.markets.join(' / '))+'</small></div>'+
      '<div id="coverage-result" aria-live="polite" aria-atomic="true">'+breakdown(c,'listings')+'</div>'+
      '<details><summary>종목코드만으로 비교하면 생기는 문제</summary>'+
      '<p>두 SEC 목록에서 종목코드가 같아도 발행사 번호(CIK)가 다른 경우가 '+fmt(x.changedIssuers)+'개입니다. '+
      '같은 발행사 번호인데 기존 코드가 하나도 남지 않은 곳도 '+fmt(x.changedSymbols)+'곳입니다. 회사 재편이나 증권 종류 변경이 원인일 수 있습니다.</p>'+
      '<p>나중 목록의 발행사 '+fmt(c.snapshotIssuers)+'곳 중 '+fmt(x.added)+'곳은 이전 대상 시장에 없었습니다. 우선주만 남아도 같은 번호로 집계됩니다.</p></details>'+
      sample(c.exits,c)+
      '<details><summary>자료와 집계 기준</summary><p>SEC 종목 목록은 보관일과 수집일 기준입니다. 실제 상장일이나 폐지일은 알 수 없습니다. 두 목록과 사후 공시는 과거 심사에 쓰지 않습니다.</p>'+
      '<p>10-Q는 '+esc(c.start)+' ~ '+esc(c.end)+' 접수분 '+fmt(c.documents)+'건을 발행사 번호로 묶었습니다. 공동 제출은 발행사별로 세고 각 기간 안에서는 중복을 뺐습니다. '+
      '발행사 번호를 일부만 확인한 공시 '+fmt(c.partial)+'건, 하나도 확인하지 못한 공시 '+fmt(c.unlinked)+'건입니다. 보관 자료에 일부 누락이 있을 수 있습니다.</p>'+
      link('https://github.com/YevhenChementsov/node-update_frequency-test/blob/362a776919886ca9c250e8d5db02dc9150831762/downloads/company_tickers_exchange.json','2024년 목록')+' · '+
      link('https://github.com/datasets/sec-company-identifiers/tree/6fb76e3ae3b3dd1ace2365e3b6c80c03a7c461cb','2026년 목록')+' · '+
      link('https://github.com/john-friedman/SEC-Filing-Metadata/tree/e8c686ff95d637fb6dd503f1267601533739c5af','SEC 공시 기록')+'</details></section>';
  }
  return {panel,breakdown};
};
if (typeof module !== 'undefined') module.exports = UsCoverage;
