// Browser-only import. Never publish, upload or persist investor trading files.
const InvestorFlows = (() => {
  'use strict';
  const companies={'005930':'삼성전자','000660':'SK하이닉스'};
  function decode(bytes) {
    try { return new TextDecoder('utf-8',{fatal:true}).decode(bytes); }
    catch {
      try { return new TextDecoder('euc-kr',{fatal:true}).decode(bytes); }
      catch { throw Error('UTF-8 또는 CP949로 저장한 CSV를 선택하세요.'); }
    }
  }
  // Numeric tables have no multiline fields. Reject broken quoting before assigning columns.
  function cells(line) {
    const fields=[];
    const cell=/(?:"((?:[^"]|"")*)"|([^",]*))(,|$)/y;
    while (true) {
      const m=cell.exec(line);
      if (!m) throw Error('CSV 따옴표나 열 구분을 확인하세요.');
      fields.push((m[1]!==undefined ? m[1].replace(/""/g,'"') : m[2]).trim());
      if (!m[3]) return fields;
    }
  }
  function quantity(value) {
    if (!/^[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)$/.test(value)) throw Error('빠진 값이나 정수가 아닌 수량이 있습니다.');
    const n=Number(value.replace(/,/g,''));
    if (!Number.isSafeInteger(n)) throw Error('수량이 너무 큽니다.');
    return n;
  }
  function parse(text,filename,today) {
    const lines=text.replace(/^\ufeff/,'').trimEnd().split(/\r\n?|\n/);
    const head=cells(lines.shift());
    const dateColumn=head.includes('일자')?'일자':'날짜';
    const coded=head.includes('종목코드');
    const full=head.includes('기관합계') && head.includes('외국인합계');
    const keys=full ? ['기관합계','기타법인','개인','외국인합계','전체'] : ['기관순매수','외국인순매수'];
    if (new Set(head).size!==head.length || ![dateColumn,...keys].every(k=>head.includes(k)) ||
        head.some(k=>/거래대금|백만원|천원|천주/.test(k))) throw Error('일별 순매수 거래량(주) CSV의 열 이름과 단위를 확인하세요.');
    const code=filename.match(/^(005930|000660)(?:[_.-]|$)/)?.[1];
    if (!coded && !code) throw Error('종목코드 열이 없으면 회사 확인 후 파일명을 005930.csv 또는 000660.csv로 바꾸세요.');
    const grouped=new Map(), seen=new Set();
    for (const line of lines) {
      if (!line.trim()) continue;
      const values=cells(line);
      if (values.length!==head.length) throw Error('CSV 열 수가 일정하지 않습니다.');
      const get=key=>values[head.indexOf(key)];
      const ticker=coded?get('종목코드'):code;
      if (!Object.hasOwn(companies,ticker)) continue;
      if ((code && code!==ticker) || (head.includes('종목명') && get('종목명').replace(/\s/g,'')!==companies[ticker])) {
        throw Error('회사 이름과 종목코드가 서로 다릅니다.');
      }
      const date=get(dateColumn).replace(/^(\d{4})([./-]?)(\d\d)\2(\d\d)$/,'$1-$3-$4');
      if (!/^\d{4}-\d\d-\d\d$/.test(date) || !Number.isFinite(Date.parse(date)) ||
          new Date(date).toISOString().slice(0,10)!==date || date>today || [0,6].includes(new Date(date).getUTCDay())) {
        throw Error('거래일 형식, 주말 또는 미래 날짜를 확인하세요.');
      }
      const key=ticker+' '+date;
      if (seen.has(key)) throw Error(key+' 자료가 중복됐습니다.');
      seen.add(key);
      const nums=keys.map(k=>quantity(get(k)));
      if (full && (nums[4]!==0 || nums.slice(0,4).reduce((a,b)=>a+b)!==0)) {
        throw Error(key+' 투자자별 순매수 합계가 0이 아닙니다.');
      }
      if (!grouped.has(ticker)) grouped.set(ticker,[]);
      grouped.get(ticker).push({date,institution:nums[0],foreign:nums[full?3:1]});
    }
    if (!grouped.size) throw Error('삼성전자(005930) 또는 SK하이닉스(000660) 거래 행이 없습니다.');
    return [...grouped].map(([ticker,rows])=>{
      rows.sort((a,b)=>b.date.localeCompare(a.date));
      const periods=[1,5,20].filter(n=>n<=rows.length);
      if (rows.length<20 && !periods.includes(rows.length)) periods.push(rows.length);
      const totals=periods.map(n=>{
        const sum=key=>rows.slice(0,n).reduce((a,b)=>a+b[key],0);
        const foreign=sum('foreign'), institution=sum('institution');
        if (![foreign,institution].every(Number.isSafeInteger)) throw Error('기간 합계가 너무 큽니다.');
        return {n,start:rows[n-1].date,foreign,institution};
      });
      return {ticker,full,coded,rows,totals};
    });
  }
  function panel() {
    return '<section class="card" id="investor-flows"><h2>국내 외국인·기관 순매수</h2>'+
      '<p class="hint">삼성전자와 SK하이닉스의 일별 순매수 거래량을 비교합니다. 파일은 이 화면에서만 읽습니다.</p>'+
      '<details><summary>파일 준비 방법</summary><p><a target="_blank" rel="noopener noreferrer" href="https://data.krx.co.kr/">KRX 정보데이터시스템 ↗</a>에서 투자자별 거래실적(개별종목)의 일별 추이·일반을 참고하세요. 거래량, 순매수, 단위 주를 선택합니다.</p>'+
      '<p>일자, 기관합계, 기타법인, 개인, 외국인합계, 전체 열이 필요합니다. 코드 열이 없으면 회사 확인 후 005930.csv 또는 000660.csv로 저장하세요.</p>'+
      '<p>여러 회사를 담은 표는 종목코드, 날짜, 외국인순매수, 기관순매수 열로도 읽습니다. 날짜는 YYYY-MM-DD, 수량은 부호가 있는 정수로 적습니다. 금액·비율 자료는 사용할 수 없습니다.</p></details>'+
      '<label><input type="checkbox" id="investor-check"> 순매수 거래량(주) 자료임을 확인했습니다.</label>'+
      '<label class="kr-upload"><input type="file" id="investor-file" accept=".csv,text/csv" disabled><span class="btn small">CSV 파일 선택</span></label>'+
      '<div id="investor-result" role="status"></div></section>';
  }
  function mount(today,{fmt,signed,dir}) {
    const check=document.getElementById('investor-check'), input=document.getElementById('investor-file');
    const result=document.getElementById('investor-result');
    if (!input) return;
    check.onchange=()=>{ input.disabled=!check.checked; input.value=''; result.textContent=''; };
    function row(label,r) {
      const value=n=>'<td class="'+dir(n)+'">'+signed(n,0,'')+'</td>';
      return '<tr><th scope="row">'+label+'</th>'+value(r.foreign)+value(r.institution)+'</tr>';
    }
    const table=body=>'<table><thead><tr><th>기간</th><th>외국인(주)</th><th>기관(주)</th></tr></thead><tbody>'+body+'</tbody></table>';
    input.onchange=async()=>{
      const file=input.files[0];
      result.textContent='';
      if (!check.checked || !file) return;
      try {
        if (file.size>4*1024*1024) throw Error('4MB 이하의 CSV를 선택하세요.');
        const text=decode(await file.arrayBuffer());
        if (!input.isConnected || input.files[0]!==file) return;
        result.innerHTML=parse(text,file.name,today()).map(({ticker,rows,totals,full,coded})=>
          '<article><h3>'+companies[ticker]+' · '+ticker+'</h3><small>'+rows[0].date+'까지 '+fmt(rows.length,0)+'개 날짜 · '+
          (coded?'종목코드 열':'파일명 기준')+' · '+(full?'투자자 합계 확인':'전체 합계 미확인')+'</small>'+
          table(totals.map(r=>row(r.n===1?'마지막 날':r.n+'일 합계<small>'+r.start+'부터</small>',r)).join(''))+
          '<details><summary>최근 '+Math.min(20,rows.length)+'개 날짜 보기</summary>'+table(rows.slice(0,20).map(r=>row(r.date,r)).join(''))+'</details></article>'
        ).join('')+'<p class="src">파일에 있는 날짜만 더했습니다. 빠진 거래일, 당일 잠정치, KRX 공식 수치와의 일치 여부는 직접 확인하세요. 음수는 순매도입니다.</p>';
      } catch (error) { if (input.files[0]===file) result.textContent=error.message; }
    };
  }
  return {parse, decode, panel, mount};
})();
if (typeof module!=='undefined') module.exports=InvestorFlows;
