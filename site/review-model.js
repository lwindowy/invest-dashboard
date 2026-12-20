// Presentation only. The collector owns the queue, statuses and financial tests.
'use strict';
const ReviewModel = (() => {
  // Korean display names are keyed by SEC issuer, not by re-usable ticker symbols.
  const names={
    1045810:'엔비디아',2488:'AMD',1321655:'팔란티어',1596532:'아리스타 네트웍스',
    1835632:'마벨 테크놀로지',1561550:'데이터독',1280452:'모놀리식 파워',827054:'마이크로칩 테크놀로지',
    855658:'래티스 반도체',1441816:'몽고DB',927003:'어드밴스드 에너지',704532:'온투 이노베이션',
    789019:'마이크로소프트',1318605:'테슬라',858877:'시스코',97476:'텍사스 인스트루먼트',
    707549:'램리서치',1035267:'인튜이티브 서지컬',1477333:'클라우드플레어',1640147:'스노우플레이크',
    1121788:'가민',1713683:'지스케일러',1660134:'옥타',1736297:'아스테라 랩스',1699150:'잉거솔 랜드',
    48898:'허벨',1807794:'크레도 테크놀로지',1451809:'사이타임',864749:'트림블',
    851205:'코그넥스',1039399:'폼팩터',29002:'다이오드',1668243:'유로젠 파마',1842566:'에어십 AI'
  };
  function label(data, item) {
    const t=item.ticker;
    const firm=item.refs.flatMap(r=>r.group?.firms || []).find(f=>f.t===t);
    return data.stocks?.[t]?.name || names[item.cik] || firm?.name || item.name || t;
  }
  function reference(item, sector) {
    return item.refs.find(r=>r.name===sector) || item.refs[0];
  }
  function filter(items, {query,sector,stage,only,sort}, saved) {
    const normalize=x=>String(x ?? '').toLowerCase().replace(/\s+/g,'');
    const text=normalize(query);
    const all=items.filter(x=>(!only || saved.includes(x.ticker)) &&
      (!sector || x.refs.some(r=>r.name===sector)) &&
      (!text || [x.ticker,x.label,x.name].some(v=>normalize(v).includes(text))));
    const list=all.filter(x=>!stage || stage===x.key);
    const ref=x=>reference(x,sector);
    const growth=x=>ref(x)?.row.scale?.growth;
    const value=x=>Number.isFinite(growth(x)) ? growth(x) : -Infinity;
    if (sort==='growth') list.sort((a,b)=>value(b)-value(a));
    if (sort==='name') list.sort((a,b)=>a.label.localeCompare(b.label,'ko'));
    if (sort==='date') list.sort((a,b)=>(ref(b)?.date || '').localeCompare(ref(a)?.date || ''));
    return {all,list};
  }
  // Form questions from the selected sector's evidence. Do not reuse another
  // sector's narrative, even if the same company occurred in both batches.
  function question(item, ref) {
    if (!ref) return {topic:'상세 심사 기록 미확인'};
    const q=item.research?.question;
    if (q && q.cik===item.cik && item.research.acc===item.acc && item.research.end===item.end &&
        ref.row.ticker===item.ticker && ref.row.acc===item.acc &&
        ['topic','title','idea','risk','next'].every(k=>typeof q[k]==='string' && q[k].trim())) {
      return {...q,specific:true};
    }
    return industryQuestion(item,ref);
  }
  function industryQuestion(item,ref) {
    const {row,group={}}=ref, firm=group.firms?.find(f=>f.t===item.ticker);
    const c=row.comparison || {}, m=row.metrics || {}, s=row.scale || {};
    const chip=firm?.test?.includes('자체 칩 전환') && c.counter?.includes('자체 칩');
    const conditional=item.key==='conditional';
    let topic=c.group || '매출과 영업이익률', title=group.study || '매출이 늘면 이익도 늘어날까?';
    let next='다음 분기의 매출 증가율과 영업이익률을 함께 확인합니다.';
    if (Number.isFinite(s.change) && s.change<0) {
      topic='영업이익률 하락';
      title='매출에서 남는 이익이 줄어든 이유는 뭘까?';
      next='일회성 비용을 빼도 영업이익률이 낮아졌는지 확인합니다.';
    } else if (Number.isFinite(m.margin) && m.margin<0) {
      topic='매출총이익률 하락';
      title='원가가 올랐을까, 판매 가격이 내렸을까?';
      next='제품별 판매 가격과 원가가 매출총이익률에 미친 영향을 확인합니다.';
    } else if (Number.isFinite(s.margin) && s.margin<0) {
      topic='영업 적자';
      title='매출이 더 늘면 영업 적자를 줄일 수 있을까?';
      next='매출 증가와 함께 영업 손실과 현금 유출이 줄었는지 확인합니다.';
    } else if (Number.isFinite(m.dilution) && m.dilution>10) {
      topic='주식 수 증가';
      title='주식 수가 늘어도 한 주당 이익이 커질까?';
      next='주식 보상과 증자를 반영한 희석 주당순이익을 확인합니다.';
    } else if (Number.isFinite(m.cash) && m.cash<=0) {
      topic='영업현금흐름';
      title='매출이 언제 현금으로 들어올까?';
      next='매출채권과 영업현금흐름, 추가 자금 조달 계획을 확인합니다.';
    } else if (c.need) {
      title='이 문제를 해결하면 고객이 더 지불할까?';
      next=c.need+' 문제를 해결한 뒤 실제 수주가 늘었는지 확인합니다.';
    } else if (conditional) {
      topic='회복 근거';
      title='이번 분기 변화가 일시적이라고 볼 근거가 있을까?';
      next='실적 변동의 원인과 다음 분기에 회복할 근거를 공시에서 확인합니다.';
    }
    if (firm?.test) {
      topic=firm.test.split(/와 |과 |, /)[0];
      title=chip?'고객이 직접 칩을 만들면 수요가 줄어들까?':group.study || title;
      if (chip) topic='자체 칩 전환';
      next=firm.test;
    }
    const idea=firm?.edge || group.demand || group.value || '연결된 산업 가설이 없습니다.';
    const risk=chip?'클라우드 기업이 자체 칩을 쓰면 외부 가속기 주문이 줄 수 있습니다.':
      c.counter || group.risk || '가격과 고객 이탈 위험을 공시에서 확인하세요.';
    return {topic,title,idea,risk,next};
  }

  // At least five consecutive quarters to compare the latest to the same quarter
  // last year. A gap, mixed currency or missing value is never drawn as zero.
  function history(financials,end,cik) {
    const rows=financials?.quarterly;
    if (financials?.currency!=='USD' || !end || !Array.isArray(rows) || !Number.isSafeInteger(cik) || cik<=0) return [];
    // The exported stock file identifies the issuer in its SEC filing index link.
    try {
      const link=new URL(financials.sec_filings);
      const ids=link.searchParams.getAll('CIK');
      if (link.origin!=='https://www.sec.gov' || ids.length!==1 || !/^\d+$/.test(ids[0]) || Number(ids[0])!==cik) return [];
    } catch { return []; }
    const series=rows.filter(q=>q?.end<=end).slice(-8);
    const day=86400000;
    if (series.length<5 || series.at(-1).end!==end || !series.every((q,i)=>{
      const start=Date.parse(q.start), days=(Date.parse(q.end)-start)/day+1;
      return days>=80 && days<=101 && Number.isFinite(q.revenue) && q.revenue>=0 &&
        (!q.currency || q.currency==='USD') && (!i || start-Date.parse(series[i-1].end)===day);
    })) return [];
    return series;
  }
  return {label,reference,filter,question,industryQuestion,history};
})();
if (typeof module!=='undefined') module.exports=ReviewModel;
