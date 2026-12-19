/* Local-only checks. A match is not proof of the official exchange close. */
const KrDisclosure = (() => {
  'use strict';
  const day = 86400000;
  const issuers={
    '005930.KS':{corp:'00126380',name:'삼성전자',template:'kr-disclosure-template.json'},
    '000660.KS':{corp:'00164779',name:'SK하이닉스',template:'kr-hynix-template.json'}
  };
  function validDate(s) {
    return typeof s === 'string' && /^\d{4}-\d\d-\d\d$/.test(s) &&
      Number.isFinite(Date.parse(s)) && new Date(s).toISOString().slice(0,10) === s;
  }
  function reference(chart, date, through) {
    if (!validDate(date) || !validDate(through) || date > through) return {error:'기준일을 확인하세요.'};
    const dates = chart?.dates;
    if (!dates?.length || dates.length !== chart.close?.length) return {error:'저장된 시세가 없습니다.'};
    if (!Array.isArray(dates) || dates.some((d,i)=>!validDate(d) || (i>0 && d<=dates[i-1]))) {
      return {error:'시세의 날짜가 중복됐거나 순서가 잘못됐습니다.'};
    }
    if (date < dates[0]) return {error:'기준일이 차트 범위보다 이릅니다. 중간에 빠진 거래일을 확인할 수 없습니다.'};
    const i = dates.findIndex(d => d > date && d <= through);
    if (i < 0) return {error:'기준일 이후에 저장된 시세가 없습니다.'};
    const price = chart.close[i];
    if (!Number.isFinite(price) || price <= 0) return {error:'다음 시세의 종가가 누락됐습니다.'};
    return {date:dates[i], price};
  }

  // Input is one DART list row and a normalized daily KRX extract. Never infer
  // a holiday or a suspension from a missing price, including on weekends.
  function check(input, through, ticker="005930.KS") {
    const f = input?.dart, rows = input?.krx;
    if (!validDate(through) || typeof f?.rcept_dt !== 'string' || typeof f.rcept_no !== 'string' ||
        !/^\d{8}$/.test(f?.rcept_dt) ||
        !/^\d{14}$/.test(f?.rcept_no) ||
        typeof f.report_nm !== 'string' || !f.report_nm.trim()) {
      return {error:'DART 접수일, 접수번호와 보고서명을 확인하세요.'};
    }
    const date = f.rcept_dt.replace(/^(\d{4})(\d\d)(\d\d)$/, '$1-$2-$3');
    const prefix = f.rcept_no.slice(0,8).replace(/^(\d{4})(\d\d)(\d\d)$/, '$1-$2-$3');
    if (!validDate(date) || !validDate(prefix) || prefix > date || date > through) {
      return {error:'접수일 또는 접수번호가 잘못됐거나 확인 기준일 이후입니다.'};
    }
    const issuer = issuers[ticker];
    if (!issuer?.corp || f.stock_code !== ticker.slice(0,6) || f.corp_cls !== 'Y' || f.corp_code !== issuer.corp) {
      return {error:'선택한 회사의 보통주와 유가증권시장 공시인지 확인하세요.'};
    }
    if (!Array.isArray(rows)) return {error:'KRX 일별 자료가 필요합니다.'};
    const byDate = new Map();
    for (const row of rows) {
      if (!validDate(row?.date)) return {error:'KRX 날짜 형식을 확인하세요.'};
      if (row.date < date || row.date > through) continue;
      byDate.set(row.date, byDate.has(row.date) ? null : row);
    }
    const result = {filed:date, report:f.report_nm, receipt:f.rcept_no, suspended:0, closed:0};
    for (let t=Date.parse(date); t<=Date.parse(through); t+=day) {
      const d = new Date(t).toISOString().slice(0,10);
      const row = byDate.get(d);
      if (!row) return {error:d+(row === null?' 자료가 중복됐습니다.':' 거래 상태가 누락됐습니다.')};
      if (row.code !== f.stock_code || row.market !== 'KOSPI' || row.corp_code !== f.corp_code) {
        return {error:d+' 법인·종목코드·시장이 일치하지 않습니다. 변경 이력을 확인하세요.'};
      }
      if (row.status === 'delisted') return {error:d+' 상장폐지로 비교를 중단합니다. 폐지 대가 확인이 필요합니다.'};
      if (!['closed','suspended','traded'].includes(row.status)) return {error:d+' 거래 상태를 확인하세요.'};
      if (d === date) continue;
      if (row.status !== 'traded') {
        result[row.status]++;
        continue;
      }
      if (!Number.isFinite(row.close) || row.close <= 0) return {error:d+' 첫 거래일 종가가 없습니다.'};
      return {...result,date:d,price:row.close};
    }
    return {error:'확인 기간에 접수일 이후 거래 가능한 날이 없습니다.'};
  }
  function compare(result, chart, through) {
    if (result?.error) return {error:result.error};
    const other = reference(chart,result.filed,through);
    if (other.error) return {error:other.error};
    const status=other.date!==result.date?'date':other.price!==result.price?'price':'match';
    return {...other,status};
  }
  return {reference,check,compare,issuers};
})();
if (typeof module !== 'undefined') module.exports = KrDisclosure;
