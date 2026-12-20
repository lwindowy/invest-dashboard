// Read-only study cards for the existing queue. No scores and no changes to approvals.
'use strict';
function createReviewDesk({esc, fmt, money, signed, peerPrice, impliedGrowth, getScreen, hypothesisButton, today}) {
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
        const company=identify(item,refs,listed), study=data.issuerResearch?.[item.ticker];
        const valid=study && Number.isSafeInteger(company.cik) && company.cik>0 && company.cik===study.cik &&
          company.end && study.end===company.end && study.acc===company.acc;
        result.push({...company,key,refs,research:valid?study:null});
      }
    }
    return result;
  }

  const positive=v=>Number.isFinite(v) && v>0;
  function matchTarget(data,item) {
    const snap=data.reviewPrices, g=snap?.targets?.[item.ticker];
    return g && snap.day===data.reviewDay && g.acc===item.acc && g.end===item.end &&
      Number.isSafeInteger(item.cik) && item.cik>0 && g.cik===item.cik ? g : null;
  }
  function prices(data, item) {
    const asOf=today?.() || data.reviewDay || data.generated_at?.slice(0,10);
    const live = r => {
      const age = (Date.parse(asOf)-Date.parse(r?.asof))/86400000;
      return !!r && !r.stale && age>=0 && age<=7;
    };
    const snap=data.reviewPrices, g=matchTarget(data,item);
    let own, members, group, byTicker;
    if (snap) {
      if (!g) return null;
      own=snap.quotes?.[item.ticker];
      if (!live(own) || own.cik!==g.cik || own.ticker!==item.ticker || !positive(own.price)) return null;
      members=[];
      byTicker=Object.create(null);
      const used=new Set([own.cik]);
      for (const symbol of g.peers || []) {
        const other=snap.quotes?.[symbol];
        if (symbol===item.ticker || !live(other) || other.ticker!==symbol || !positive(other.price) ||
            !Number.isSafeInteger(other.cik) || other.cik<=0 || used.has(other.cik) ||
            other.asof!==own.asof || g.peerIds?.[symbol]!==other.cik) continue;
        used.add(other.cik);
        byTicker[symbol]=other;
        members.push({symbol});
      }
      group=g.group;
    } else {
      // Compatibility with already published snapshots.
      const rows=getScreen()?.rows || [];
      own=rows.find(r=>r.ticker===item.ticker);
      if (!live(own)) return null;
      byTicker=Object.fromEntries(rows.filter(r=>r.asof===own.asof && live(r)).map(r=>[r.ticker,r]));
      const legacy=Object.values(data.industry?.groups || {}).flatMap(b=>b.rows || [])
        .find(r=>r.members?.some(m=>m.symbol===item.ticker));
      group=legacy?.name;
      members=[...new Map((legacy?.members || []).filter(m=>m.symbol!==item.ticker).map(m=>[m.symbol,m])).values()];
    }
    const p=peerPrice({members},own,byTicker);
    const peers=members.filter(m=>positive(byTicker[m.symbol]?.fpe)).map(m=>m.symbol);
    const ps=members.map(m=>byTicker[m.symbol]?.ps).filter(positive).sort((a,b)=>a-b);
    const mid=Math.floor(ps.length/2);
    const psMedian=ps.length<3?null:ps.length%2?ps[mid]:(ps[mid-1]+ps[mid])/2;
    return {own,group,peers,byTicker,psMedian,psCount:ps.length,...p};
  }
  function priceState(data,item) {
    const p=prices(data,item);
    return !p?'missing':Number.isFinite(p.gap)?'ready':'partial';
  }
  function groupTable(g, p) {
    if (!g?.peers?.length) return '';
    const multiple=v=>positive(v)?number(v,'배'):'–';
    const rows=g.peers.map(t=>{
      const q=p?.byTicker[t];
      return `<tr><th scope="row">${esc(t)}</th><td>${multiple(q?.fpe)}</td><td>${multiple(q?.ps)}</td></tr>`;
    }).join('');
    return `<details class="rd-sample"><summary>비교사 ${g.peers.length}곳 · ${esc(g.basis)}</summary>
      <table><thead><tr><th>기업</th><th>선행 PER</th><th>P/S</th></tr></thead><tbody>${rows}</tbody></table>
      <small>사업 구성이 다를 수 있습니다. 날짜가 다르거나 양수 배수를 확인하지 못하면 계산에서 제외합니다.</small></details>`;
  }
  function priceCard(data,item) {
    const p=prices(data,item), g=matchTarget(data,item);
    if (!p) {
      if (!data.reviewPrices) return '<p>최근 7일 안의 유효한 스크리너 가격을 확인할 수 없습니다. 가격 비교를 보류합니다.</p>';
      if (!g) return '<p>검토 당시의 기업 번호와 공시, 최근 상장 자료를 대조할 때까지 가격 비교를 보류합니다.</p>';
      const prior=data.reviewPrices.quotes?.[item.ticker];
      const stale=prior?.cik===g.cik && prior.ticker===item.ticker && positive(prior.price) && prior.asof<=data.reviewDay;
      const old=stale?`<small>이전 주가 $${fmt(prior.price,2)} · ${esc(prior.asof)} · 비교 제외</small>`:'';
      const market=g.market && positive(g.market.cap)?`<p>지도 기준 시가총액 <b>${usd(g.market.cap)}</b>
        <small> · ${esc(g.market.asof)} · S&amp;P 500 지도</small></p>`:'';
      return `<p>최근 7일 내 주가 미확인 · 가격 비교 보류</p>${old}${market}
        ${g.group?`<small>${esc(g.group)} · 비교 대상 ${esc(g.peers.join(', ') || '미확인')}</small>`:''}`;
    }
    const {own, median, group, peers, gap, psMedian, psCount}=p;
    const pe=positive(own.fpe)?own.fpe:null;
    const headline=`<small>Yahoo Finance · ${esc(own.asof)} · ${esc(own.source || '스크리너')}</small>
      <div class="rd-numbers">${metric('주가',positive(own.price)?'$'+fmt(own.price,2):'미확인')}${metric('선행 PER',number(pe,'배'))}
      ${metric('비교 중앙값',number(median,'배'))}${metric('중앙값 대비',change(gap))}
      ${metric('주가매출비율',number(positive(own.ps)?own.ps:null,'배'))}${metric('FCF 수익률',number(own.fcf_yield))}</div>`;
    const compare=`<small>${esc(group || '비교군 미확인')} · 같은 날짜 양수 선행 PER ${peers.length}곳${peers.length?' ('+esc(peers.join(', '))+')':''}</small>`;
    const ps=psMedian && positive(own.ps)?`<p>주가매출비율은 비교사 ${psCount}곳의 중앙값 ${number(psMedian,'배')} 대비
      <b>${change(100*(own.ps/psMedian-1))}</b>입니다. 이익률 차이도 확인하세요.</p>`:'';
    const verdict=gap==null?
      `<p>${pe?'같은 날짜에 양수 선행 PER을 확인한 비교사가 3곳 미만입니다.':'이 기업의 양수 선행 PER을 확인하지 못했습니다.'} 주당이익 역산은 보류합니다.</p>`:
      `<p>3년 뒤 선행 PER이 이 중앙값이 되고 주가가 그대로라면, 필요한 연평균 예상 주당순이익(EPS) 변화는
        <b>${change(impliedGrowth(pe,median,3,0))}</b>입니다. 배당·세금은 제외한 가정입니다.</p>
        <p>${gap<0?'낮은 배수에 고객 이탈이나 투자비 증가가 반영됐을까요? 다음 실적에서 반복 주문과 현금 전환이 함께 유지되는지 보세요.':
        '같거나 높은 배수를 유지하려면 어떤 비용 절감과 반복 매출이 필요할까요? 다음 실적에서 주당 이익과 주식 수를 함께 보세요.'}</p>`;
    return headline+compare+verdict+ps+groupTable(g,p);
  }

  function perShare(growth, shares) {
    if (!Number.isFinite(growth) || !Number.isFinite(shares) || shares<=-100 || growth< -100) return null;
    const result=100*((1+growth/100)/(1+shares/100)-1);
    return Number.isFinite(result)?result:null;
  }
  function disclosure(item,ref) {
    const doc=ref?.row.annual, research=item.research, summary=research?.evidence;
    if (!summary || research.cik!==item.cik || summary.cik!==item.cik || research.end!==item.end ||
        research.acc!==item.acc || ref.row.ticker!==item.ticker || ref.row.acc!==item.acc ||
        !doc || doc.url!==summary.url || doc.filed!==summary.filed || !summary.summary ||
        Number(filingPattern.exec(doc.url)?.[1])!==item.cik || !(Date.parse(doc.filed)<=Date.parse(ref.date))) return null;
    const text=summary.field==='business'?doc.evidence?.find(x=>x.kind===0)?.text:doc.checks?.[summary.field];
    return text && text===summary.text?summary:null;
  }
  function amounts(item) {
    const financial=item.research?.income, panel=item.research?.spending;
    let html='';
    if (positive(financial?.sales) && positive(financial.base)) {
      const {sales,base,op,old}=financial;
      let link='';
      if (Number.isFinite(op) && Number.isFinite(old)) {
        if (sales>base && op<old) link='매출이 늘었지만 영업이익은 감소했습니다. 원가와 판관비를 확인하세요.';
        else if (op>0 && old<=0) link='영업이익이 흑자로 전환됐습니다. 일회성 비용 변화를 확인하세요.';
        else if (op<=0 && old>0) link='영업이익이 사라졌습니다. 가격과 고정비를 확인하세요.';
        else if (sales>base && op>old && op/sales<old/base) link='영업이익이 늘었지만 매출 대비 이익률은 낮아졌습니다.';
        else if (sales>base && op>old && op/sales>old/base) link='매출과 영업이익률이 함께 올랐습니다. 가격·판매량·원가 중 무엇이 기여했는지 확인하세요.';
        else if (sales<base && op>old) link='매출이 줄었는데도 영업이익은 늘었습니다. 비용 절감의 지속성을 확인하세요.';
      }
      html+=`<details class="rd-sample rd-income"><summary>분기 매출 ${usd(sales)} · 이익과 비교</summary>
        <table><thead><tr><th>SEC</th><th>전년 동기</th><th>이번 분기</th></tr></thead>
        <tbody><tr><th>매출</th><td>${usd(base)}</td><td>${usd(sales)}</td></tr>
        <tr><th>영업이익</th><td>${usd(old)}</td><td>${usd(op)}</td></tr></tbody></table>
        ${link?`<p>${link}</p>`:''}<small>${esc(item.end)} 종료 분기 · ${source(item)}</small></details>`;
    }
    if (panel?.rows?.length===5 && new Set(panel.rows.map(r=>r.ticker)).size===5 &&
        panel.rows.every(r=>positive(r.before) && positive(r.now))) {
      const total=k=>panel.rows.reduce((n,r)=>n+r[k],0);
      const rows=[...panel.rows,{ticker:'합계',before:total('before'),now:total('now')}];
      html+=`<details class="rd-sample rd-spending"><summary>클라우드 5사 설비투자 ${change(100*(total('now')/total('before')-1))} · ${esc(panel.period)} 전년 동기 대비</summary>
        <p>장비 수요를 살펴보는 참고 자료입니다. 다섯 기업의 전체 투자액에서 ${esc(item.ticker)}에 지급한 금액은 확인되지 않습니다.</p>
        <table><thead><tr><th>기업</th><th>전년 동기</th><th>이번 분기</th></tr></thead><tbody>
        ${rows.map(r=>`<tr><th>${esc(r.ticker)}</th><td>${usd(r.before)}</td><td>${usd(r.now)}</td></tr>`).join('')}</tbody></table>
        <small>${esc(panel.period)} 분기 · 회계 분기 말은 3월·6월·9월·12월로 묶습니다. Yahoo Finance · ${esc(panel.fetched)} 수집</small></details>`;
    }
    return html;
  }
  function financials(item, row) {
    const m=row.metrics || {}, s=row.scale || {}, end=item.end || s.end;
    const extra=item.research?.capital || {};
    const enriched=extra.flows?.end===end && (m.cash==null || m.cash===extra.flows.cash);
    const a=m.flows?.end===end && m.flows?.start?m.flows:enriched?extra.flows:null;
    const t=item.ttm?.end===end?item.ttm:null;
    const per=perShare(s.growth,m.dilution);
    const dilution=m.dilutedChange ?? (enriched?extra.dilutedChange:null);
    const premium=m.dilutedPremium ?? (enriched?extra.dilutedPremium:null);
    const bridge=per==null?'':m.dilution>0?
      `기본 주식 수가 ${number(m.dilution)} 늘어 매출 증가율 ${change(s.growth)}에 비해 주당 매출 증가율은 ${change(per)}로 낮습니다.`:
      m.dilution<0?`기본 주식 수가 ${number(-m.dilution)} 줄어 주당 매출은 전년 동기 대비 ${change(per)} 변했습니다.`:
      '기본 주식 수 변화가 없어 매출과 주당 매출의 증가율이 같습니다.';
    const flows=x=>`<div class="rd-numbers">${metric('영업현금흐름',usd(x.cash))}${metric('설비투자',usd(x.capex))}
      ${metric('잉여현금흐름',usd(x.fcf))}${metric('현금 전환율',number(x.conversion))}${metric('매출 대비 투자',number(x.intensity))}
      ${Number.isFinite(x.sbc)?metric('주식 보상',usd(x.sbc)):''}${Number.isFinite(x.sbcPct)?metric('매출 대비 보상',number(x.sbcPct)):''}</div>`;
    const period=(x,label)=>`<div class="rd-period"><small>${label} · ${esc(x.start?x.start+' ~ '+x.end:x.end+' 종료')}</small>${flows(x)}</div>`;
    const prior=a?.prior;
    let cash='';
    if (Number.isFinite(a?.fcf) && Number.isFinite(prior?.fcf)) {
      const diff=a.fcf-prior.fcf;
      cash=`전년 동기보다 잉여현금흐름이 ${diff===0?'같습니다.':usd(Math.abs(diff))+(diff>0?' 늘었습니다.':' 줄었습니다.')}`;
    } else if (Number.isFinite(a?.fcf) && a.fcf<0 && a.cash>=0) cash='설비투자가 영업현금흐름을 넘어 잉여현금흐름이 음수입니다.';
    else if ((a?.cash ?? m.cash)<0) cash='영업활동에서 현금이 유출됐습니다. 매출채권 회수와 추가 자금 조달 필요성을 확인하세요.';
    const cashBlock=a?period(a,'공시 누적')+`<p>${cash}</p>`+
      (prior?`<details class="rd-sample"><summary>전년 동기 현금흐름</summary>${period(prior,'같은 공시의 비교 기간')}</details>`:''):
      `<p>누적 영업현금흐름 <b>${usd(m.cash)}</b> · 같은 기간의 설비투자와 순이익을 확인하지 못했습니다.</p>${cash?`<p>${cash}</p>`:''}`;
    return `<small>SEC · ${esc(end || '분기 미확인')} · 변화는 전년 동기 대비</small>
      <div class="rd-numbers">${metric('매출 증가율',change(s.growth))}${metric('주당 매출 증가율',change(per))}
      ${metric('영업이익률',number(s.margin))}${metric('영업이익률 변화',change(s.change,'%p'))}
      ${metric('매출총이익률 변화',change(m.margin,'%p'))}${metric('유동비율',number(m.liquidity,'배'))}
      ${metric('기본 주식 수 변화',change(m.dilution))}${metric('희석 주식 수 변화',change(dilution))}
      ${Number.isFinite(premium)?metric('기본 대비 희석 주식 수',change(premium)):''}</div>
      ${amounts(item)}${bridge?`<p>${bridge}</p>`:''}${cashBlock}${t?period(t,'최근 4개 분기'):''}
      <details class="rd-sample"><summary>계산 기준과 한계</summary>
        <p>주식 수는 분기 가중평균입니다. 주당 매출 증가율은 매출 증가 배율을 기본 주식 수 증가 배율로 나눈 뒤 1을 뺀 추정치입니다.</p>
        <p>희석 주식 수는 희석 주당순이익에 쓰이는 수량입니다. 적자 등으로 계산에서 제외된 잠재 주식이 있을 수 있습니다.</p>
        <p>현금 전환율은 영업현금흐름을 양수인 순이익으로 나눈 값이고, 잉여현금흐름은 영업현금흐름에서 설비투자를 뺀 값입니다. 공시 누적액은 분기 한 개보다 길 수 있습니다.</p>
      </details>`;
  }

  function excerpts(item, ref) {
    const a = ref.row.annual || {};
    const url=filingPattern.exec(a.url);
    if (!url || (item.cik && Number(url[1])!==item.cik) || !(Date.parse(a.filed)<=Date.parse(ref.date))) {
      return '<p>이 심사와 연결된 연차보고서를 확인하지 못했습니다.</p>';
    }
    const checks = a.checks || {};
    const constraint=a.constraints?.find(x=>x?.text && !x.relief);
    const relief=a.constraints?.find(x=>x?.text && x.relief);
    const seen=new Set();
    const lines = [['출시·납품 등 실행',checks.execution],['경쟁·고객 관련 표현',checks.moat],
      ['병목 관련 표현',constraint?.text],['병목 완화·부정 표현',relief?.text],
      ['반복 매출·취소 조건',checks.repeat],
      ['고객 집중',checks.customer],['사업 내용',a.evidence?.find(x=>x.kind===0)?.text],['위험 요인',a.evidence?.find(x=>x.kind===2)?.text]]
      .filter(([,v])=>typeof v==='string' && !!v && !seen.has(v) && seen.add(v));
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
    const profile=item.research?.question;
    const industry='<div class="rd-sides"><section><h4>수요와 병목 가설</h4>'+
      '<p><b>비용 부담</b> '+esc(g?.radar?.buyer || '미확인')+'</p><p>'+esc(g?.demand)+'</p><p><b>제약</b> '+
      esc(c.need || g?.now || '미확인')+'</p><p>'+esc(firm?.edge || g?.value)+'</p></section>'+
      '<section><h4>반론과 재검토 조건</h4><p>'+esc(g?.risk || '위험 요인을 원문에서 확인하세요.')+'</p>'+
      (question && question!==g?.risk?'<p><b>재검토</b> '+esc(question)+'</p>':'')+
      '<p>'+check+'</p><small>'+(next && next>=data.generated_at?.slice(0,10)?esc(next)+' 실적 발표 예정 · 변경 가능':'다음 실적 발표일 미확인')+'</small></section></div>';
    return head+'<p class="rd-reason">'+esc(row.reason)+
      (item.key==='conditional'?' · 변동 원인과 회복 근거를 추가로 확인해야 합니다.':'')+'</p>'+
      (profile && profile.cik===item.cik?`<details class="rd-sample"><summary>${esc(ref.name)} 수요 가설과 재검토 조건</summary>${industry}</details>`:industry)+
      '<div class="rd-sides rd-facts"><section><h4>성장이 현금으로 남았나</h4>'+financials(item,row)+'</section>'+
      '<section><h4>가격에는 얼마나 반영됐나</h4><div data-rd-price>'+priceCard(data,item)+'</div>'+
      (Number.isFinite(c.discount)?'<details class="rd-sample"><summary>심사 당시의 별도 비교</summary><small>'+
        esc(c.peers?.find(p=>p.t===t)?.date)+' · '+esc(c.group)+' 그룹의 다른 기업 대비 주가매출비율(P/S) 차이 '+
        change(-c.discount)+' · 당시 비교군과 기준일을 사용했습니다.</small></details>':'')+'</section></div>'+
      '<section class="rd-evidence"><h4>공시에서 확인할 문장</h4>'+excerpts(item,ref)+'</section>'+discussion(row);
  }

  return {entries,prices,priceState,card,priceCard,perShare,disclosure};
}
if (typeof module!=='undefined') module.exports = createReviewDesk;
