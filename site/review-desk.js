// Read-only study cards for the existing queue. No scores and no changes to approvals.
'use strict';
function createReviewDesk({esc, fmt, money, signed, peerPrice, impliedGrowth, getScreen, hypothesisButton}) {
  const status = {queue:'정성 검토', conditional:'조건부 검토'};
  const topicQuestions = {
    '가격':'단가나 할인 폭이 달라졌나요? 매출총이익률과 함께 확인하세요.',
    '도입':'시범 사용이 언제 유료 재계약으로 전환됐나요?',
    '공급':'주문이 실제 출하와 현금 수취로 이어졌나요?',
    '성능':'성능 개선이 같은 비용에서 더 많은 유료 사용으로 이어졌나요?',
    '안정성':'서비스 장애나 결함 관련 비용과 고객 이탈이 늘었나요?'
  };
  const number = (v, unit='%') => Number.isFinite(v) ? fmt(v,1)+unit : '미확인';
  const change = (v, unit='%') => Number.isFinite(v) ? signed(v,1,unit) : '미확인';
  const usd = v => Number.isFinite(v) ? v===0 ? '0 달러' : money(v, 'USD') : '미확인';
  const metric = (label, value) => '<div><span>'+label+'</span><strong>'+value+'</strong></div>';
  const external = (url, label) => '<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(label)+' ↗</a>';
  const source = (item) => {
    if (!Number.isSafeInteger(item.cik) || !/^\d{10}-\d{2}-\d{6}$/.test(item.acc)) return '';
    const acc = item.acc.replace(/-/g,'');
    return external('https://www.sec.gov/Archives/edgar/data/'+item.cik+'/'+acc+'/'+item.acc+'-index.htm','분기 공시');
  };

  const filingPattern=/^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\/(\d+)\/\d{18}\/[\w.-]+\.html?$/i;
  // Older queues retained only the ticker and accession. Never infer the issuer from
  // the accession prefix (which may belong to a filing agent), or from a ticker alone.
  function identify(item, refs, listed) {
    if ((item.cik && item.end) || !listed || !refs.length) return item;
    const records=listed.get(item.ticker)?.filter(r=>r.acc===item.acc);
    if (records?.length!==1) return item;
    const {cik,end,name}=records[0];
    if (!Number.isSafeInteger(cik) || cik<=0 || !end || (item.cik && item.cik!==cik) ||
        (item.end && item.end!==end) || !refs.some(x=>x.row.scale?.end===end)) return item;
    for (const {row} of refs) {
      const annual=filingPattern.exec(row.annual?.url);
      if ((annual && Number(annual[1])!==cik) || (row.cik && row.cik!==cik) ||
          (row.scale?.end && row.scale.end!==end)) return item;
    }
    return {...item,cik,end,name:item.name || name};
  }
  function entries(data, rows) {
    const d=data.dailyReview || {}, groups=d.bySector || {}, result=[], seen=new Set();
    const listed=rows && new Map();
    if (listed) for (const row of rows) {
      if (!listed.has(row.t)) listed.set(row.t,[]);
      listed.get(row.t).push(row);
    }
    const sectors = new Map((data.sectors || []).map(s=>[s.name,s]));
    for (const key of Object.keys(status)) {
      for (const item of d[key] || []) {
        if (!item?.ticker || !item.acc || seen.has(item.ticker)) continue;
        seen.add(item.ticker);
        const matches = r => r && r.ticker===item.ticker && r.acc===item.acc && r.status===status[key] &&
          (!r.cik || !item.cik || r.cik===item.cik) && (!r.scale?.end || !item.end || r.scale.end===item.end);
        const refs = [];
        for (const [name,batch] of Object.entries(groups)) {
          const row = batch.results?.find(matches);
          if (row) refs.push({name,date:batch.date,row,group:sectors.get(name)});
        }
        const note = d.notes?.[item.acc];
        if (!refs.length && matches(note)) refs.push({name:note.sector,date:note.date,row:note,group:sectors.get(note.sector)});
        result.push({...identify(item,refs,listed),key,refs});
      }
    }
    return result;
  }

  function prices(data, item) {
    const scr=getScreen();
    const asOf=data.reviewDay || data.generated_at?.slice(0,10);
    const live = r => {
      const age = (Date.parse(asOf)-Date.parse(r.asof))/86400000;
      return !r.stale && age>=0 && age<=7;
    };
    const own = scr?.rows?.find(r=>r.ticker===item.ticker);
    if (!own || !live(own)) return null;
    const byTicker=Object.fromEntries(scr.rows.filter(r=>r.asof===own.asof && live(r)).map(r=>[r.ticker,r]));
    byTicker[item.ticker]=own;
    const rows=Object.values(data.industry?.groups || {}).flatMap(g=>g.rows || []);
    const group=rows.find(g=>g.members?.some(m=>m.symbol===item.ticker));
    const row=group && {...group,members:Array.from(new Map(group.members.map(m=>[m.symbol,m])).values())};
    const p=row ? peerPrice(row,own,byTicker) : {count:0};
    const peers = (row?.members || []).filter(m=>m.symbol!==item.ticker && byTicker[m.symbol]?.fpe>0).map(m=>m.symbol);
    return {own,group:row?.name,peers,...p};
  }

  function priceCard(data,item) {
    const p=prices(data,item);
    if (!p) return '<p>최근 7일 안의 유효한 스크리너 가격을 확인할 수 없습니다. 가격 비교를 보류합니다.</p>';
    const {own, median, group, peers, gap}=p;
    const pe=own.fpe>0 ? own.fpe : null;
    const headline='<div class="rd-numbers">'+metric('선행 PER',number(pe,'배'))+metric('비교 중앙값',number(median,'배'))+
      metric('중앙값 대비',change(gap))+metric('FCF 수익률',number(own.fcf_yield))+'</div>';
    const compare = '<small>Yahoo Finance · '+esc(own.asof)+(group?' · '+esc(group):'')+' · 같은 날짜의 다른 기업 '+fmt(peers.length)+'곳'+
      (peers.length?' ('+esc(peers.join(', '))+')':'')+'</small>';
    if (gap==null) return headline+compare+'<p>본인과 비교 기업 3곳 이상의 양수 선행 PER이 있어야 역산할 수 있습니다.</p>';
    return headline+compare+'<p>3년 뒤 선행 PER이 이 중앙값이 되고 주가가 그대로라면, 필요한 연평균 예상 주당순이익(EPS) 변화는 <b>'+
      change(impliedGrowth(pe,median,3,0))+'</b>입니다. 배당·세금은 제외한 가정입니다.</p><p>'+
      (gap<0 ? '낮은 배수에 고객 이탈이나 투자비 증가가 반영됐을까요? 다음 실적에서 반복 주문과 현금 전환이 함께 유지되는지 보세요.' :
        '같거나 높은 배수를 유지하려면 어떤 비용 절감과 반복 매출이 필요할까요? 다음 실적에서 주당 이익과 주식 수를 함께 보세요.')+'</p>';
  }

  function financials(item, row) {
    const m=row.metrics || {}, s=row.scale || {}, a=m.flows, t=item.ttm;
    const blocks = [[a,'누적'], [t,'최근 4개 분기']].filter(([x])=>x?.end && x.end===(item.end || s.end)).map(([x,label])=>
      '<div class="rd-period"><small>'+label+' · '+esc(x.start?x.start+' ~ '+x.end:x.end+' 종료')+'</small>'+
      '<div class="rd-numbers">'+metric('영업현금흐름',usd(x.cash))+metric('설비투자',usd(x.capex))+
      metric('잉여현금흐름',usd(x.fcf))+metric('현금 전환율',number(x.conversion))+metric('매출 대비 투자',number(x.intensity))+'</div></div>').join('');
    return '<small>SEC · '+esc(s.end || item.end || '분기 미확인')+' · 변화는 전년 동기 대비</small>'+
      '<div class="rd-numbers">'+metric('매출 증가율',change(s.growth))+metric('영업이익률',number(s.margin))+
      metric('영업이익률 변화',change(s.change,'%p'))+metric('매출총이익률 변화',change(m.margin,'%p'))+
      metric('주식 수 변화',change(m.dilution))+metric('유동비율',number(m.liquidity,'배'))+'</div>'+
      (blocks || '<p>누적 영업현금흐름 <b>'+usd(m.cash)+'</b> · 같은 기간의 설비투자와 순이익 자료를 더 확인해야 합니다.</p>')+
      '<small>주식 수는 분기 기본 가중평균입니다. 현금 전환율은 영업현금흐름을 양수인 순이익으로 나눈 값이며, 잉여현금흐름은 영업현금흐름에서 설비투자를 뺀 값입니다.</small>';
  }

  function excerpts(item, ref) {
    const a = ref.row.annual || {};
    const url=filingPattern.exec(a.url);
    if (!url || (item.cik && Number(url[1])!==item.cik) || !(Date.parse(a.filed)<=Date.parse(ref.date))) {
      return '<p>이 심사와 연결된 연차보고서를 확인하지 못했습니다.</p>';
    }
    const checks = a.checks || {};
    const lines = [['출시·납품 등 실행',checks.execution],['경쟁우위',checks.moat],['반복 매출·취소 조건',checks.repeat],
      ['고객 집중',checks.customer],['사업 내용',a.evidence?.find(x=>x.kind===0)?.text],['위험 요인',a.evidence?.find(x=>x.kind===2)?.text]]
      .filter(([,v])=>v);
    return '<p>'+external(a.url,a.filed+' · '+(a.form || '연차보고서'))+'</p>'+
      (lines.length ? lines.map(([label,v],i)=>{
        const quote='<blockquote lang="en">'+esc(v)+'</blockquote>';
        return i ? '<details><summary>'+label+'</summary>'+quote+'</details>' : '<b>'+label+'</b>'+quote;
      }).join('') : '<p>확인된 발췌문이 없습니다.</p>')+
      '<small>자동으로 찾은 문장입니다. 주체와 제품이 이 산업에 해당하는지, 실제 매출이 발생했는지 원문에서 확인하세요.</small>';
  }

  function discussion(row) {
    const h=row.hn;
    const topics=Object.keys(topicQuestions).filter(k=>h?.topics?.[k]>0 && /^\d+$/.test(h.links?.[k]));
    if (!topics.length) return '';
    const link = (key,label) => external('https://news.ycombinator.com/item?id='+h.links[key],label);
    const sides = [['good','긍정 표현'],['bad','우려 표현']].filter(([k])=>/^\d+$/.test(h.links[k])).map(([k,l])=>link(k,l));
    return '<details class="rd-discussion"><summary>해외 댓글에서 나온 검증 질문 · '+topics.length+'개</summary>'+
      '<p>Hacker News · '+esc(topics.join(' · '))+'</p>'+topics.map(t=>'<p>'+link(t,t)+' '+topicQuestions[t]+'</p>').join('')+
      '<p>'+sides.join(' · ')+'</p><small>최근 14일 검색 결과 일부에서 찾은 표현입니다. 감정이나 인기도로 기업의 우열을 정하지 않습니다.</small></details>';
  }

  function card(data, item, ref) {
    const t=item.ticker, stock=data.stocks?.[t], next=stock?.fund?.earnings?.next;
    const head='<header class="rd-title"><div><h3>'+esc(t)+' <span>'+esc(item.name || stock?.name)+'</span></h3>'+
      '<small>'+status[item.key]+(ref?' · '+esc(ref.date)+' 심사':'')+' · '+esc(item.acc)+'</small></div>'+
      '<div class="rd-links">'+source(item)+(stock?'<a href="#stocks/'+encodeURIComponent(t)+'">종목 분석 →</a>':'')+hypothesisButton(t)+'</div></header>';
    if (!ref) return head+'<p>같은 기업과 접수번호의 상세 심사 기록이 없습니다. 분기 공시를 다시 확인하세요.</p>';
    const {row,group:g}=ref, c=row.comparison || {}, firm=g?.firms?.find(x=>x.t===t);
    const question = c.counter || g?.radar?.invalid || g?.risk;
    const m=row.metrics || {};
    const check = m.dilution>10 ? '주식 수 증가가 주당 이익 성장을 상쇄하는지 보세요.' :
      m.cash!=null && m.cash<=0 ? '영업현금흐름이 양수로 돌아오는지, 추가 자금 조달이 필요한지 확인하세요.' :
      m.margin < -2 ? '가격 인하나 원가 상승이 매출총이익률을 계속 낮추는지 확인하세요.' :
      '매출 증가가 마진 개선과 주당 현금 창출로 이어지는지 확인하세요.';
    return head+'<p class="rd-reason">'+esc(row.reason)+
      (item.key==='conditional'?' · 변동 원인과 회복 근거를 추가로 확인해야 합니다.':'')+'</p>'+
      '<div class="rd-sides"><section><h4>수요와 병목 가설</h4>'+
      '<p><b>비용 부담</b> '+esc(g?.radar?.buyer || '미확인')+'</p><p>'+esc(g?.demand)+'</p><p><b>제약</b> '+
      esc(c.need || g?.now || '미확인')+'</p><p>'+esc(firm?.edge || g?.value)+'</p></section>'+
      '<section><h4>반론과 재검토 조건</h4><p>'+esc(g?.risk || '위험 요인을 원문에서 확인하세요.')+'</p>'+
      (question && question!==g?.risk?'<p><b>재검토</b> '+esc(question)+'</p>':'')+
      '<p>'+check+'</p><small>'+(next && next>=data.generated_at?.slice(0,10)?esc(next)+' 실적 발표 예정 · 변경 가능':'다음 실적 발표일 미확인')+'</small></section></div>'+
      '<div class="rd-sides rd-facts"><section><h4>성장이 현금으로 남았나</h4>'+financials(item,row)+'</section>'+
      '<section><h4>가격에는 얼마나 반영됐나</h4><div data-rd-price>'+priceCard(data,item)+'</div>'+
      (Number.isFinite(c.discount)?'<small>심사 당시 '+esc(c.group)+' 그룹의 다른 기업 대비 주가매출비율(P/S) 차이 '+
        change(-c.discount)+' · '+esc(c.peers?.find(p=>p.t===t)?.date)+'</small>':'')+'</section></div>'+
      '<section class="rd-evidence"><h4>공시에서 확인할 문장</h4>'+excerpts(item,ref)+'</section>'+discussion(row);
  }

  return {entries,prices,card,priceCard};
}
if (typeof module!=='undefined') module.exports = createReviewDesk;
