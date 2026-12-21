'use strict';
// Analysis is available even if the first price download failed.
function createWatchResearch({esc,fmt,money,signed}) {
  const {icon}=DashboardUI;
  const names={quarter:'매출 성장·이익률',cash:'현금·잉여현금',shares:'주당 성장',years:'3개년 현금',value:'가치 지표',filings:'공시',profile:'기업 소개',industry:'사업 분류',people:'경영진',operations:'사업 지표'};
  const kinds={sec:'SEC 원자료',public:'EDGAR 공개 재가공 자료',yahoo:'Yahoo Finance',retained:'이전 SEC 목록'};
  const number=Number.isFinite;
  const pct=v=>number(v)?signed(v,1,'%'):'–';
  const rate=v=>number(v)?fmt(v,1)+'%':'–';
  const multiple=v=>number(v)?fmt(v,2)+'배':'–';
  const date=v=>esc((v || '').slice(0,10).replaceAll('-','.'));
  function time(v) {
    const ms=Date.parse(v);
    if (!number(ms)) return '미확인';
    return new Date(ms+9*36e5).toISOString().slice(5,16).replace('-','.').replace('T',' ');
  }
  function link(url,text) {
    try {
      const u=new URL(url);
      if (u.protocol==='https:' && !u.username && !u.password) return `<a href="${esc(u.href)}" rel="noopener noreferrer" target="_blank">${esc(text)} ${icon('external',13)}</a>`;
    } catch {}
    return esc(text);
  }
  function find(data,stock) {
    const book=data.watchResearch;
    if (book?.version!==1 || !Object.hasOwn(book.items || {},stock.ticker)) return;
    const item=book.items[stock.ticker];
    if (item?.ticker===stock.ticker && item.market===stock.market) return item;
  }
  function withoutQuotes(data) {
    const rows=[...data.watchlist.us,...data.watchlist.kr];
    if (!rows.length || Object.keys(data.watchResearch?.items || {}).length!==rows.length ||
        new Set(rows.map(s=>s?.ticker)).size!==rows.length) return false;
    return ['us','kr'].every(m=>data.watchlist[m].every(s=>{
      if (!s?.ticker || s.market!==m || s.error!==true || s.price!==null) return false;
      const item=find(data,s);
      return !!(item?.report || item?.interrupted);
    }));
  }
  function status(item,asof) {
    const r=item.report || {}, f=r.financial || {};
    const label=(text,kind='')=>`<span class="wr-badge ${kind}">${text}</span>`;
    if (item.interrupted) return label('분석 재시도','wr-warn');
    if (r.state==='hold') return label('검증 보류','wr-warn');
    if (f.waiting) return label('이전 분석 유지','wr-warn');
    if (f.aged || f.newer || f.mismatch) return label(f.aged?'오래된 실적':f.newer?'새 실적 대기':'수치 확인 중','wr-warn');
    if (r.state==='ready') return label('주요 자료 확인','wr-ok');
    if (!item.firstReport && Date.parse(asof)>=Date.parse(item.deadline)) return label('첫 분석 지연','wr-warn');
    return label(r.state==='partial'?'일부 자료 대기':'분석 준비 중');
  }
  const reasons={first:'추적 시작',quarter:'실적 변경',report:'발표문 대조',profile:'기업 소개',filing:'공시 추가',
    people:'경영진 변경',calendar:'일정 변경',guidance:'목표·이행',benchmark:'이전 기준과 비교',price:'가격 변화',coverage:'자료 보완',
    hold:'검증 보류',delay:'첫 분석 지연',restore:'재개',complete:'자료 확인',weekly:'주간 점검',monthly:'월간 점검'};
  function freshChange(item,asof) {
    const h=item.history?.[0], kind=h?.changes?.[0]?.kind;
    const age=Date.parse(asof)-Date.parse(h?.at);
    return item.revision>1 && age>=0 && age<7*864e5 && !['first','weekly','monthly'].includes(kind)?reasons[kind]:'';
  }
  function schedule(item,asof) {
    const late=v=>Date.parse(v || asof)>Date.parse(item.deadline);
    const when=v=>v?time(v)+(late(v)?' · 목표 초과':' · 목표 이내'):Date.parse(asof)>=Date.parse(item.deadline)?'24시간 경과 · 확인 중':'자료 확인 중';
    return lines([['첫 분기 분석',when(item.firstReport)],['주요 항목 모두 확인',when(item.firstComplete)],
      ['다음 주간 점검',time(item.nextWeekly)],['다음 30일 점검',time(item.nextMonthly)]]);
  }
  function history(x,r) {
    const records=x.history;
    if (!records?.length) return '';
    const entries=records.map(h=>{
      const caption=h.number+'차 · '+date(h.at)+' '+time(h.at).slice(-5);
      const show=(h.changes || []).map(c=>{
        const bits=c.text.split(' · ');
        const lines=['quarter','benchmark'].includes(c.kind)?bits:[c.text];
        return `<li>${lines.map(esc).join('<br>')} ${c.url?link(c.url,'원문'):''}</li>`;
      }).join('');
      const kind=reasons[h.changes?.[0]?.kind] || '분석';
      const title=caption+' · '+kind;
      const body=`<ul class="wr-facts">${show}</ul>`+lines([['당시 요약',esc(h.summary)],
        ['위험',esc(h.challenges)],['재검토 기준',esc(h.tests)]]);
      return `<details class="wr-version"${h===records[0]?' open':''}><summary>${esc(title)}${icon('down',16)}</summary>
        <p class="wr-foot">${h.known}/${h.total} 항목 확인 ${h.quarter?.end?' · '+date(h.quarter.end)+' 결산':''}
        ${h.value?.asof?' · '+date(h.value.asof)+' 주가 '+fmt(h.value.price,h.value.currency==='USD'?2:0)+(h.value.currency==='KRW'?'원':'달러'):''}</p>${body}</details>`;
    }).join('');
    return group('이전 분석과 달라진 점 · '+x.revision+'회 기록',entries+
      '<p class="wr-foot">한국 시각 기준으로 첫 기록과 최근 15개 기록을 보존합니다. 주요 공시·실적·전망이 바뀌거나 이전 가격 기준에서 15% 이상 움직이면 따로 기록합니다. 매주와 30일마다 재점검합니다. 당시 확인한 수치는 나중에 정정될 수 있습니다.</p>',false,'wr-history');
  }
  function overview(x,r) {
    const signals=r.signals || [], h=x.history?.[0], diff=h?.changes?.[0];
    const checks=signals.map(s=>`<div><span>${esc(s.label)}</span>
      <b>${s.unit.startsWith('%')?signed(s.value,1,s.unit):amount(s.value,{currency:s.unit})}</b></div>`).join('');
    const reason=diff && x.revision>1?`<div class="wr-delta"><b>${esc(reasons[diff.kind])} · ${time(h.at)}</b>
      <p>${esc(diff.text.split(' · ').slice(0,2).join(' · '))}</p></div>`:'';
    const card=checks?`<div class="wr-pulse"><strong>전년 동기와 비교</strong>${checks}</div>`:'';
    if (!reason && !card) return thesis(r);
    return `<div class="wr-overview">${thesis(r)}<div class="wr-side">${reason}${card}</div></div>`;
  }
  function queue(data,visible,opened) {
    const rows=visible.map(stock=>[stock,find(data,stock)]).filter(([,x])=>x);
    if (!rows.length) return '';
    const asof=data.generated_at;
    const n=rows.filter(([,x])=>x.report?.state==='ready' && !x.interrupted).length;
    const pending=rows.filter(([,x])=>!x.firstReport).length;
    const changed=rows.filter(([,x])=>freshChange(x,asof)).length;
    const rank=x=>x.interrupted || x.report?.state==='hold'?0:!x.firstReport?1:freshChange(x,asof)?2:x.report?.state==='partial'?3:4;
    rows.sort(([,a],[,b])=>rank(a)-rank(b));
    return `<details class="card wr-queue"${opened?' open':''}>
      <summary><strong>기업 심층 분석</strong><span>${n}개 주요 자료 확인${pending?' · '+pending+'개 준비 중':''}${rows.length-pending-n?' · '+(rows.length-pending-n)+'개 보완 중':''}${changed?' · 일주일 내 '+changed+'개 변경':''}</span>${icon('down',17)}</summary>
      <div class="wr-list">${rows.map(([s,x])=>`<a href="#stocks/${encodeURIComponent(s.ticker)}/research">
        <b>${esc(s.name)}</b>${status(x,asof)}<small>${freshChange(x,asof)?freshChange(x,asof)+' · '+time(x.changed):x.firstReport?(x.report?.financial?.end?date(x.report.financial.end)+' 결산':'최근 분석 '+time(x.evaluated)):'목표 '+time(x.deadline)}</small></a>`).join('')}</div>
      <p class="wr-foot">종목을 누르면 분석과 근거가 열립니다. 목록에 보이는 기업만 표시합니다. 시각은 한국 기준입니다.</p>
    </details>`;
  }
  function group(label,body,open=false,cls='') {
    if (!body) return '';
    return `<details class="wr-group ${cls}"${open?' open':''}><summary>${esc(label)}${icon('down',16)}</summary>${body}</details>`;
  }
  function stats(pairs) {
    return `<dl class="wr-stats">${pairs.map(([k,v])=>`<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}</dl>`;
  }
  function progress(x,r,asof) {
    const f=r.financial || {}, feed=x.feed || {};
    const pairs=Object.entries(r.coverage || {});
    const pending=pairs.filter(([,got])=>!got).map(([k])=>names[k]).join(' · ');
    return group('분석 진행 상황과 자료 기준',`<div class="wr-timing">
      ${stats([['추적 시작',time(x.started)],['24시간 목표',time(x.deadline)],['첫 분석',x.firstReport?time(x.firstReport):'대기 중'],['최근 평가',time(x.evaluated)]])}
      <p>${!pairs.length?'자료를 대조하고 있습니다.':pending?'아직 확인할 항목은 '+pending+'입니다.':r.state==='ready'?'주요 항목을 확인했습니다.':'확보한 수치와 최신 공시를 다시 대조하고 있습니다.'}</p>
      ${schedule(x,asof)}
      ${x.market==='kr'?`<p>${r.domestic?.checked?'OpenDART 공시 · '+time(r.domestic.checked)+' 확인'+(r.domestic.stale?' · 이전 수집본':''):'국내 공시를 아직 받지 못했습니다. OpenDART 연결과 기업 고유번호가 확인되면 반영합니다.'}</p>`:''}
      ${x.market==='us'?`<p>공시 목록은 ${kinds[feed.kind] || '수집 대기'}${feed.checked?' · '+time(feed.checked)+' 확인':''}${feed.issue?' · '+(feed.issue==='network'?'연결 실패':'자료 대조 필요'):''}${feed.next?' · '+time(feed.next)+' 이후 다시 확인':''}.</p>`:''}
      <p class="wr-foot">한국 시각 기준입니다. 첫 분석은 최근 분기 자료에서 시작합니다. 전체 자료 확보 시점은 공시·실적 공개와 수집 상태에 따라 달라집니다. ${x.firstComplete?'주요 항목 최초 확인 '+time(x.firstComplete)+'.':''} ${f.fetched?'재무 자료 기준일 '+date(f.fetched)+'.':''}</p>
    </div>`,!x.firstReport,'wr-progress');
  }
  function alerts(x,f) {
    const why={identity:'종목 코드와 공시 기업이 일치하지 않아 보류했습니다.',currency:'공시와 주가의 통화가 달라 계산을 보류했습니다.',correction:'정정 공시나 재무제표 신뢰성 문제를 확인해야 합니다.'};
    const messages=[x.interrupted?'분석 중 오류가 발생했습니다. 이전 결과가 있으면 그대로 표시합니다.':'',
      why[f.blocked], f.newer?date(f.newer)+' 결산 공시를 확인했습니다. 새 수치를 대조할 때까지 이전 분석입니다.':'',
      f.mismatch?'자료별 매출 수치가 달라 교차 비교를 보류했습니다.':'',
      f.waiting?'이전보다 오래된 실적만 들어왔거나 자료가 누락돼 마지막으로 확인한 결산을 유지했습니다. 가치 비교는 갱신 후 재개합니다.':'',
      f.aged?'결산 후 150일이 지났습니다. 다음 실적 자료를 기다립니다.':''];
    return messages.filter(Boolean).map(s=>`<p class="wr-alert">${s}</p>`).join('');
  }
  function receipt(f) {
    if (!f.kind) return '';
    return `<p class="wr-foot">${kinds[f.kind]}${f.retained?' · 이전 수집본':''}${f.document?' · '+link(f.document.url,f.document.form+' 원문'):''}${f.yearKind?' · 연간 자료는 '+kinds[f.yearKind]+' '+date(f.yearFetched):''}</p>`;
  }
  function summary(f) {
    const q=f.quarters?.at(-1);
    if (!q) return '';
    return stats([['매출 전년비',pct(q.growth)],['주당 매출 전년비',pct(q.perGrowth)],['영업이익률',rate(q.margin)],['잉여현금흐름',money(q.fcf,f.currency)]]);
  }
  function amount(v,f) {
    if (!number(v)) return '–';
    return Math.abs(v)<10000?fmt(v)+(f.currency==='USD'?' 달러':'원'):money(v,f.currency);
  }
  function measure(f,v) {
    return number(v)?money(v,f.currency,true):'–';
  }
  function table(label,header,rows) {
    if (!rows.length) return '';
    return `<div class="wr-table ${header.length<=5?'wr-compact ':''}scroll-x" tabindex="0" role="group" aria-label="${esc(label)}">
      <table><thead><tr>${header.map(s=>`<th scope="col">${s}</th>`).join('')}</tr></thead>
      <tbody>${rows.map(cells=>'<tr><th scope="row"><span class="wr-key" aria-hidden="true">'+header[0]+'</span>'+cells[0]+'</th>'+cells.slice(1).map((s,i)=>'<td><span class="wr-key" aria-hidden="true">'+header[i+1]+'</span><span>'+s+'</span></td>').join('')+'</tr>').join('')}</tbody></table>
    </div>`;
  }
  function periods(f,key,title) {
    const rows=f[key];
    if (!rows?.length) return '';
    const head=['결산','매출','전년비','영업이익률','주당 매출 전년비','주식 수 전년비','영업현금','설비투자','잉여현금','주식 보상'];
    return group(title+' · '+rows.length+(key==='years'?'년':'분기'),
      `<p class="wr-foot">${kinds[key==='years'?f.yearKind || f.kind:f.kind]} · ${f.currency==='KRW'?'원':'달러'} 기준. 옆으로 밀어 보세요. ${rows.some(q=>q.derived)?'* 연간 매출과 4개 분기 합계가 일치하는 역산 분기.':''}</p>`+
      table(title,head,[...rows].reverse().map(q=>[date(q.end)+(q.derived?' *':''), measure(f,q.revenue),pct(q.growth),rate(q.margin),
        pct(q.perGrowth),pct(q.dilution),measure(f,q.ocf),measure(f,q.capex),measure(f,q.fcf),measure(f,q.sbc)])));
  }
  function efficiency(f) {
    const a=f.efficiency;
    if (!a?.rows?.length) return '';
    const labels={grossMargin:'매출총이익률',margin:'영업이익률',ocfMargin:'영업현금 / 매출',investmentPct:'설비투자 / 매출',researchPct:'연구개발 / 매출',collection:'대금 회수 추정',inventoryDays:'재고 보유 추정'};
    const days=x=>['collection','inventoryDays'].includes(x.key);
    const rows=a.rows.map(x=>{
      const show=v=>days(x)?fmt(v,1)+'일':rate(v);
      return [labels[x.key],show(x.prior),show(x.current),signed(x.change,1,days(x)?'일':'%p')];
    });
    const basis=a.rows.some(days)?'<p class="wr-foot">회수일은 기초·기말 평균 매출채권을 분기 매출로 나눈 뒤 분기 일수를 곱한 추정치입니다. 재고일은 평균 재고와 매출원가를 사용합니다. 계약 조건이나 계절성도 영향을 줍니다.</p>':'';
    return group('이익률·투자와 현금 회수',table('전년 동기와 영업 지표 대조',['항목',date(a.base),date(a.end),'차이'],rows)+basis,false,'wr-efficiency');
  }
  function capitalQuality(f) {
    const a=f.quality;
    if (!a) return '';
    const delta=x=>number(x)?(x>0?'+':'')+amount(x,f):'';
    const pairs=[
      ['총자산 변화',number(a.assetGrowth)?pct(a.assetGrowth):''],
      ['자기자본 비율',number(a.equityPct)?rate(a.equityPct):''],
      ['자기자본이익률',number(a.roe)?rate(a.roe):''],
      ['총자산이익률',number(a.roa)?rate(a.roa):''],
      ['총자산 회전율',number(a.turnover)?fmt(a.turnover,2)+'회':''],
      ['이자보상배율',number(a.coverage)?multiple(a.coverage):'']
    ].filter(([,v])=>v);
    const cash=[['현금 잔액 변화',delta(a.cashChange)],['잉여현금',delta(a.free)],
      ['나머지 현금 변동',delta(a.other)],['차입금 변화',delta(a.debtChange)]].filter(([,v])=>v);
    let body=`<p class="wr-foot">${date(a.start)} → ${date(a.end)} · 동일 출처의 연속 네 분기와 기초 잔액을 대조했습니다.</p>`;
    if (pairs.length) body+=stats(pairs);
    if (number(a.roa) || number(a.roe) || number(a.turnover)) body+='<p class="wr-foot">최근 1년 순이익을 기초와 기말의 평균 자기자본 또는 총자산으로 나눴습니다. 자산 회전율은 같은 기간 매출을 평균 총자산으로 나눈 값입니다. 자기자본 비율은 기말 장부 기준입니다.</p>';
    if (number(a.coverage)) body+=`<p class="wr-foot">영업이익 ÷ 이자비용 ${amount(a.interest,f)}. 1배보다 작으면 영업이익이 이자비용에 못 미칩니다.</p>`;
    if (cash.length) body+=stats(cash);
    if (number(a.other)) body+='<p class="wr-foot">나머지 현금 변동은 현금 잔액 변화에서 잉여현금을 뺀 값입니다. 투자자산 매매, 인수, 자금 조달, 주주 환원과 환율 효과 등이 섞입니다. 차입금 변화는 두 시점의 잔액 차이입니다.</p>';
    if (a.special) body+='<p class="wr-foot">금융·부동산 기업의 장부상 자기자본은 규제자본이나 보유 자산의 시가와 다를 수 있습니다.</p>';
    return group(a.special?'자본 구조와 수익성':'자본 효율과 현금 변동',body,false,'wr-quality');
  }
  function financial(f) {
    const q=f.quarters?.at(-1), a=f.capital || {}, y=f.ttm || {};
    if (!q) return periods(f,'years','연간 실적');
    const m=v=>amount(v,f);
    let body=stats([['분기 매출',m(q.revenue)],['직전 분기 대비',pct(q.sequential)],['성장률 변화',number(q.acceleration)?signed(q.acceleration,1,'%p'):'–'],
      ['연속 매출 성장',number(f.growthStreak)?f.growthStreak+'분기':'–'],['분기 영업이익',m(q.op_income)],['이익률 전년 차이',number(q.marginDelta)?signed(q.marginDelta,1,'%p'):'–'],
      ['희석주식 수 전년비',pct(q.dilution)],['주식 보상 / 매출',rate(f.sbcPct)]]);
    const shares={
      checked:'국내 주당 성장은 두 분기 모두 주식분할 기록이 없고 희석주식 수와 주당순이익의 곱이 보통주 귀속 순이익과 0.5% 이내로 일치할 때 계산합니다.',
      split:'비교 기간에 주식분할이 있거나 일별 분할 이력을 충분히 확인하지 못해 주당 비교를 보류했습니다.',
      missing:'희석 가중평균 주식 수와 순이익을 함께 확인할 수 없어 주당 비교를 보류했습니다.',
      period:'전년 같은 분기의 희석주식 수를 대조할 결산 자료가 부족합니다.',
      income:'희석주식 수와 주당순이익의 곱이 보통주 귀속 순이익과 0.5% 넘게 달라 주당 비교를 보류했습니다. 우선주 배분과 반올림 영향을 확인하세요.'
    };
    body+=`<p class="wr-foot">성장률 변화는 전년 동기 대비 성장률이 직전 분기보다 얼마나 바뀌었는지 나타냅니다. ${shares[f.shareCheck] || '주당 수치는 분할을 확인한 희석 가중평균 주식 수를 씁니다.'}</p>`;
    body+=`<h4>현금과 부채</h4>`+stats([['현금 및 현금성 자산',m(q.cash)],['단기 금융자산',m(q.short_investments)],['총차입금',m(q.debt)],
      ['유동비율',multiple(f.currentRatio)],['영업현금흐름',m(q.ocf)],['설비투자',m(q.capex)],['설비투자 / 매출',rate(f.capexPct)],['연구개발 / 매출',rate(f.rndPct)]]);
    if (number(f.cashLessDebt) || number(f.currentDebt)) body+=stats([['현금 − 총차입금',m(f.cashLessDebt)],['1년 내 차입금',m(f.currentDebt)],['현금 / 단기 차입금',multiple(f.debtCoverage)]]);
    if (number(f.equipment)) body+=`<p class="wr-foot">이번 분기 설비투자에 별도 장비 구입비 ${m(f.equipment)}를 포함했습니다.${f.kind==='public'?' 재가공 자료의 총부채는 차입금 범위가 달라 제외했습니다. 역산한 분기는 원공시의 반올림에 따라 차이가 날 수 있습니다.':''}</p>`;
    if (f.equipmentPending) body+='<p class="wr-alert">공시에서 별도 장비 구입비를 확인할 때까지 설비투자와 잉여현금 계산을 보류합니다.</p>';
    if (f.overlap) body+='<p class="wr-alert">현금과 단기 금융자산을 더하면 유동자산을 초과합니다. 두 항목의 범위가 확인될 때까지 합산하지 않습니다.</p>';
    if (y.end) {
      body+=`<p>최근 네 분기 영업현금은 <b>${m(y.ocf)}</b>, 설비투자는 <b>${m(y.capex)}</b>, 잉여현금은 <b>${m(y.fcf)}</b>입니다.</p>`;
      if (number(y.afterSbc)) body+=`<p class="wr-foot">주식 보상도 비용으로 보면 잉여현금에서 ${m(y.sbc)}를 뺀 ${m(y.afterSbc)}입니다. 희석 영향을 비교하는 별도 지표입니다.</p>`;
      if (number(f.months)) body+=`<p>최근 1년의 현금 유출 속도를 적용하면 보유 현금만으로 <b>${fmt(f.months,1)}개월</b>에 해당합니다.</p>
        <p class="wr-foot">현금 ÷ 최근 네 분기의 잉여현금 유출액 × 12. 단기 금융자산, 이후 자금 조달, 투자 일정과 만기 상환은 제외했습니다. 실제 자금 고갈 시점은 달라질 수 있습니다.</p>`;
    }
    if (a.end) {
      body+=`<h4>자본 배분 · ${date(a.start)} ~ ${date(a.end)} 결산</h4>`+
        stats([['3년 영업현금',m(a.ocf)],['3년 설비투자',m(a.capex)],['3년 잉여현금',m(a.fcf)],['3년 주식 보상',m(a.sbc)],
          ['3년 자사주 매입',m(a.buyback)],['3년 배당',m(a.dividends)],['매출 변화',pct(a.growth)],['주당 매출 변화',pct(a.perGrowth)]])+
        `<p class="wr-foot">금액은 3개 연도의 합계입니다. 변화율은 첫해와 마지막 해를 비교합니다. ${number(a.dilution)?'이 기간 희석주식 수는 '+pct(a.dilution)+'입니다.':''}</p>`;
    } else body+='<p>3개 연속 회계연도를 확보하면 누적 투자와 현금 창출을 비교합니다.</p>';
    body+=capitalQuality(f)+efficiency(f)+periods(f,'quarters','분기별 실적')+periods(f,'years','연간 실적');
    body+='<p class="wr-foot">잉여현금흐름은 영업현금흐름에서 설비투자를 뺍니다. 빈칸과 대시는 자료 미확인입니다. 누락액을 0으로 채우지 않습니다.</p>';
    return group('성장·재무·자본 배분',body,false,'wr-fin');
  }
  function market(r) {
    const v=r.valuation;
    const special=['finance','reit'].includes(r.industry?.key);
    const title=special?'가치 비교':'가치 비교와 3년 시나리오';
    const reason=r.industry?.key==='finance'?'조달·대출과 보험 지급이 영업현금에 섞입니다. 자본 비율과 자산 건전성을 함께 보세요.':'회계상 감가상각과 임대 수익의 차이가 큽니다. 보유 자산 가치와 임대 현금흐름을 함께 보세요.';
    const explanation=special?`<p>${reason} 일반 기업용 현금 수익률과 3년 배수 계산은 제외했습니다.</p>`:'';
    if (!v?.market_cap) return group(title,'<p>시가총액·재무 통화와 자료 기준일을 대조한 뒤 표시합니다.</p>'+explanation,false,'wr-value');
    let body=stats([['시가총액',amount(v.market_cap,v)],['선행 PER',v.forward_per>0?multiple(v.forward_per):'산출 불가'],
      ['매출 배수',multiple(v.salesMultiple ?? v.psr)],special?['시가총액 / 자기자본',multiple(v.priceBook)]:['잉여현금 수익률',rate(v.cashYield)]]);
    body+=`<p class="wr-foot">${v.source==='screen'?'미국 종목 스크리너 · ':''}Yahoo Finance · ${date(v.fetched)} 수집${v.asof?' · '+date(v.asof)+' 시세':''}${v.retained?' · 이전 수집본':''}. 매출 배수는 ${number(v.salesMultiple)?'시가총액 ÷ 최근 네 분기 매출':'Yahoo 제공값'}, 현금 수익률은 최근 네 분기 잉여현금 ÷ 시가총액입니다.</p>`;
    if (v.forward_per>100) body+='<p class="wr-alert">선행 PER이 100배를 넘습니다. 예상 이익이 조금만 달라져도 비교 결과가 크게 바뀔 수 있습니다.</p>';
    const labels={forward_per:'선행 PER',psr:'매출 배수',screenYield:'현금 수익률'};
    if (v.comparisons?.length) {
      body+='<h4>비슷한 기업과 비교</h4>'+table('동종사 가치 비교',['지표','회사','중앙값','차이','비교 기업'],v.comparisons.map(c=>{
        const cash=c.metric==='screenYield',format=cash?rate:multiple;
        return [labels[c.metric],format(c.me),format(c.median),cash?signed(c.gap,1,'%p'):pct(c.gap),c.n+'개'];
      }));
      body+=`<p class="wr-foot">같은 날 가격이 있는 3곳 이상을 비교합니다. 이 표는 Yahoo 기준으로 통일해 위의 공시 기준 수치와 차이가 날 수 있습니다. 사업 구성과 회계 기준도 함께 살펴보세요.</p>`;
      body+=group('비교 대상과 기준일',v.comparisons.map(c=>`<p class="wr-foot">${labels[c.metric]} · ${date(c.last)} · ${c.basis==='screen'?'나스닥 100·관심 종목 업종 ':'사업·업종 분류 '}${esc(c.group)}<br>${esc(c.peers.join(', '))}</p>`).join(''));
    } else body+='<p class="wr-foot">같은 날 비교할 수 있는 기업이 3곳 미만이거나 가격 기준이 불분명합니다.</p>';
    if (number(v.priceBook)) body+=`<p>시가총액 ÷ 기말 자기자본 ${multiple(v.priceBook)} · ${date(r.financial.end)} 결산 장부가 기준입니다. 우선주를 별도로 차감하지 않았습니다.</p>`;
    return group(title,body+(special?explanation:scenario(r.cases)),false,'wr-value');
  }
  function scenario(s) {
    if (!s?.examples?.length) return '<p>3년 시나리오 계산에 필요한 최근 연속 4개 분기 손익과 가격, 비교 가능성을 확인 중입니다.</p>';
    const profit=s.method==='profit', key=profit?'순이익':'매출', mult=profit?'PER':'매출 배수';
    const field=(id,label,v,lo,hi)=>`<label>${label}<input name="${id}" inputmode="decimal" type="number" min="${lo}" max="${hi}" step="any" required value="${v}"></label>`;
    const a=s.examples[1];
    return `<h4>3년 뒤 주당 가치 변화</h4><p>${profit?'최근 네 분기 순이익':'최근 네 분기 순손실 또는 손익분기 상태라 매출'}을 기준으로 계산합니다. 현재 ${mult}는 <b>${multiple(s.start)}</b>입니다.</p>
      ${table('3년 가정별 주당 가치 변화',[key+' 성장','최종 배수','누적 변화','연 환산'],s.examples.map(z=>[pct(z.growth),multiple(z.multiple),pct(z.change),pct(z.annual)]))}
      <p class="wr-foot">예시 가정입니다. ${key}의 연 성장률을 −5%, 10%, 25%로, 최종 배수를 현재의 70%, 100%, 130%로 뒀습니다. ${number(s.dilution)?'최근 희석주식 수 전년비 '+pct(s.dilution)+'를 0~30% 범위에 맞춰 적용했습니다.':'주식 수 자료가 없어 연 희석률을 0%로 가정했습니다.'}</p>
      <p class="wr-foot">세 경우 모두 연 주식 수 변화율은 ${rate(a.dilution)}입니다.</p>
      <fieldset class="wr-calc" data-base="${s.start}">
        <legend>내 가정으로 계산</legend>
        ${field('growth',key+' 연 성장률 (%)',a.growth,-99,300)}
        ${field('dilution','연 주식 수 변화 (%)',a.dilution,-50,200)}
        ${field('multiple','3년 후 '+mult,a.multiple,.0001,3000)}
        <output aria-live="polite"></output>
      </fieldset>
      <p class="wr-foot">주당 가치 배율은 [(1 + 성장률) ÷ (1 + 주식 수 변화율)]³ × 최종 배수 ÷ 현재 배수입니다. 배당·세금·환율과 추가 조달 조건은 제외했습니다. ${profit?'비경상 이익은 별도 조정하지 않았습니다.':'매출 증가가 수익성과 현금 확보로 이어질지는 따로 확인해야 합니다.'} 입력은 이 화면에서만 사용합니다.</p>`;
  }
  function mount() {
    const calc=document.querySelector('#wr-note .wr-calc');
    if (!calc) return;
    function update() {
      const out=calc.querySelector('output');
      const fields=[...calc.querySelectorAll('input')];
      if (fields.some(e=>!e.validity.valid)) {
        out.textContent='각 입력란에 허용 범위 안의 숫자를 적어 주세요.';
        return;
      }
      const [g,d,m]=fields.map(e=>e.valueAsNumber);
      const start=Number(calc.dataset.base);
      const annual=(1+g/100)/(1+d/100)*Math.cbrt(m/start);
      const need=110*(1+d/100)*Math.cbrt(start/m)-100;
      out.textContent='3년 누적 '+pct(100*(annual**3-1))+' · 연 환산 '+pct(100*(annual-1))+' · 연 10% 수익에 필요한 연 성장률 '+pct(need);
    }
    calc.oninput=update;
    update();
  }
  function facts(list,cls='') {
    return list?.length?`<ul class="wr-facts ${cls}">${list.map(text=>`<li>${esc(text)}</li>`).join('')}</ul>`:'';
  }
  function cited(x) {
    return x?.text?`${esc(x.text)} ${link(x.url,x.date?date(x.date):'근거')}`:'';
  }
  function lines(rows) {
    const entries=rows.filter(([,v])=>v);
    return !entries.length?'':`<dl class="wr-lines">${entries.map(([k,v])=>`<div><dt>${esc(k)}</dt><dd>${v}</dd></div>`).join('')}</dl>`;
  }
  function thesis(r) {
    const a=r.reading || {}, i=r.industry || {}, op=r.operations || {}, b=r.identity || {};
    if (r.state==='hold') return '';
    const basis=b.business?cited(b.business):[b.name,b.industry].filter(Boolean).map(esc).join(' · ');
    const test=op.evidence?.question || i.asset?.test || i.test;
    const why=op.evidence?.read;
    return `<div class="wr-lead">
      <p class="wr-label">${esc(i.name)}${b.outdated?' · 이전 기업 소개':b.retained?' · '+date(b.checked)+' 기업 소개 유지':''}</p>
      ${basis?`<p class="wr-intro">${basis}</p>`:''}
      ${a.summary?.length?`<p>${esc(a.summary.join(' '))}</p>`:''}
      ${why?`<p>${esc(why)} ${link(op.evidence.url,'발표 근거')}</p>`:''}
      ${a.challenges?.length?`<p class="wr-counter"><strong>주의할 점</strong> ${esc(a.challenges[0])}</p>`:''}
      ${test?`<p><strong>핵심 질문</strong> ${esc(test)}</p>`:''}
    </div>`;
  }
  function industry(r) {
    const i=r.industry, b=r.identity || {}, f=r.financial || {};
    if (!i || r.state==='hold') return '';
    const op=r.operations || {}, rel=op.release || {}, review=op.review || {};
    const stamped=x=>link(x.url,date(x.issued)+' 회사 발표');
    const m=v=>amount(v,f);
    const examples=review.metrics?.length;
    const metrics=rel.measures || [];
    const historical=review.archived || op.newRelease && op.newRelease.date>review.issued;
    const numbers=(pairs)=>`<div class="wr-indicators">${pairs.map(([k,label,value,hint])=>`<div>
      <span>${label.startsWith(k)?'':esc(k)+' · '}${esc(label)}</span><b>${esc(value)}</b>${hint?'<small>'+esc(hint)+'</small>':''}
    </div>`).join('')}</div>`;
    let body=`<p class="wr-chain">${esc(i.chain)}</p>`+lines([
      ['분석 기준',esc(i.name)+' · '+esc(i.classification)],
      ['주요 사업',i.asset?.asset?esc(i.asset.asset)+' '+link(i.asset.url,'근거'):null],
      ['현재 병목',esc(i.bottleneck)],['다음 병목',esc(i.next)],['경쟁우위 근거',cited(b.edge)],['검증할 가설',esc(i.asset?.edge || i.edge)],
      ['위험 요인',cited(b.risk)],['반대 근거',esc(i.stop)]]);
    const breadth=i.breadth;
    if (breadth) body+=`<p class="wr-foot">${esc(i.topic)} · ${date(breadth.start)}~${date(breadth.end)} 결산. 자료가 있는 ${breadth.n}곳 중 ${breadth.growing}곳에서 매출이 늘었습니다. 전년 동기 대비 증가율 중앙값은 ${pct(breadth.growth)}입니다.</p>`;
    const peers=i.growthPeers;
    if (peers?.peers?.length) {
      const caption=number(peers.median)?`매출 성장률은 ${pct(peers.me)}로 ${peers.n}개사 중앙값 ${pct(peers.median)}와 ${signed(peers.gap,1,'%p')} 차이입니다.`:'비교 가능한 기업이 3곳 미만이어서 중앙값 계산을 보류했습니다.';
      const explanation=peers.curated?'사업 분야가 유사한 기업입니다.':'공시 업종 코드가 같고 매출 규모가 가까운 최대 8개사입니다. 사업 구성이 다를 수 있습니다.';
      body+=group('매출 성장 비교 · '+peers.label,`<p>${caption}</p>`+
        table('기업별 매출 성장률',['종목','분기 결산','전년 동기 대비','출처'],peers.peers.map(x=>[esc(x.t),date(x.end),pct(x.growth),esc(kinds[x.kind])]))+
        `<p class="wr-foot">${explanation} 분기 말일 차이가 45일 이내인 자료만 대조합니다. 가치 비교에 쓰는 가격 기준과는 다를 수 있습니다.</p>`,false,'wr-peers');
    }
    if (op.newRelease) body+=`<p class="wr-alert">${link(op.newRelease.url,date(op.newRelease.date)+' 새 실적 발표')} · 원문 수치 대조 전입니다.</p>`;
    if (examples) {
      const data=review.metrics.map(([type,k,v,unit,hint])=>[type,k,v.toLocaleString('ko-KR',{maximumFractionDigits:4})+unit,hint]);
      body+=`<h4>${historical?'이전 발표':'사업 지표'} · ${date(review.end)} 결산</h4>${numbers(data)}<p>${esc(review.note)}</p><p class="wr-foot">${stamped(review)}</p>`;
    }
    if (metrics.length) {
      const data=metrics.map(x=>[x.stage,x.label,x.unit==='USD'?amount(x.value,{currency:'USD'}):x.value.toLocaleString('ko-KR',{maximumFractionDigits:4})+x.unit]);
      const block=numbers(data)+`<p class="wr-foot">${stamped(rel)} · 발표 문구에서 단위와 수치를 대조했습니다. 계약·시연과 매출 인식은 시점이 다를 수 있습니다.</p>`;
      const title=rel.archived?'이전 발표에서 확인한 수치':'실적 발표에서 읽은 수치';
      body+=examples?group(title,block):`<h4>${title}</h4>${block}`;
    }
    if (op.uncertain) body+='<p class="wr-alert">영업 지표의 원문 금액이나 변화율이 맞지 않아 해당 항목을 보류했습니다.</p>';
    const pair=op.balances;
    if (pair?.rows?.length) {
      const kr=pair.source==='yahoo', label=kr?'분기 재무상태표':'공시 영업 지표';
      const values=table(label,['항목',date(pair.base),date(pair.end),'전년비'],pair.rows.map(x=>[esc(x.label),m(x.prior),m(x.amount),pct(x.rate)]));
      const sources=kr?`<p class="wr-foot">${link(pair.url,'Yahoo Finance')} · ${date(pair.issued)} 수집. 재고는 평가충당금 등 조정 내역을 반영한 합계가 두 분기 모두 맞을 때 세부 금액을 표시합니다. 재고나 선수금 증가는 매출과 함께 확인하세요.</p>`:
        `<p class="wr-foot">${link(pair.priorUrl,'전년 공시')} · ${link(pair.url,date(pair.issued)+' 공시')}${pair.archive?' · 보관 원문':''}. 계약 잔액은 수익으로 인식되는 시점이 다를 수 있습니다. 재고·설비 증가는 수요와 함께 확인하세요.</p>`;
      const title=(pair.previous?'이전 ':'')+label+' · '+date(pair.end);
      body+=pair.previous || examples?group(title,values+sources,false,'wr-balances'):`<h4>${title}</h4>${values}${sources}`;
    }
    if (!examples && !metrics.length && !op.drivers && (!pair || pair.previous) && !op.orders && !op.deferred) body+='<p class="wr-foot">이 회사의 출하·가동·고객 지표는 아직 확인하지 못했습니다. 위의 업종별 항목은 다음 공시에서 검증할 가설입니다.</p>';
    if (op.drivers?.lines?.length) {
      const x=op.drivers;
      body+=`<h4>무엇이 매출을 바꿨나</h4>`+
        table('사업별 매출 기여도',[esc(x.axis),'매출','비중','전년 동기','성장 기여'],x.lines.map(s=>[esc(s.name),m(s.now),rate(s.weight),m(s.prior),signed(s.points,1,'%p')]))+
        `<p class="wr-foot">${date(x.filed)} 공시 · 두 기간의 부문 합계를 연결 매출과 대조했습니다. 기여도는 부문 매출 증감액 ÷ 전년 동기 전체 매출입니다.</p>`;
    }
    const a=op.deferred, bkg=op.orders;
    if (a) body+=`<h4>먼저 받은 대금과 매출</h4><p>유동 계약부채는 ${m(a.amount)}로 전년 동기 대비 ${pct(a.rate)}입니다. 계약 시점과 결제 조건에 따라 달라지므로 다음 분기 매출 인식액을 함께 보세요.</p>`;
    if (bkg) body+=`<p>미이행 계약액은 ${m(bkg.now)}로 전년 동기 대비 ${pct(bkg.rate)}입니다. 계약이 취소되거나 늦어질 수 있습니다.</p>`;
    return group('사업 경쟁력과 수요',body,false,'wr-business');
  }
  function reportingPeriod(x) {
    const key=x.fiscal===true?x.end:x.fiscal;
    if (!key) return date(x.end);
    const label=esc(key.slice(0,4))+'년 '+Number(key.slice(5,7))/3+'분기';
    return label+(number(x.actual)?' · '+date(x.end):'');
  }
  function targets(kind,b) {
    if (!b?.summary) return '';
    const a=b.summary;
    const state={inside:'범위 내',above:'상단 초과',below:'하단 미달',unknown:'실적 미확인',pending:'기한 전'};
    const millions=v=>number(v)?fmt(v,2):'–';
    let notes=a.n?`<p>${a.n}건 중 최초 목표 범위 안에 ${a.inside}건, 상단 초과 ${a.above}건, 하단 미달 ${a.below}건입니다. 하단 이상 달성률은 <b>${rate(100*(a.n-a.below)/a.n)}</b>입니다.</p>`:'';
    const rows=b.latest.map(x=>[reportingPeriod(x),link(x.url,date(x.issued)),millions(x.low)+'~'+millions(x.high),millions(x.actual),state[x.state] || '대조 대기']);
    notes+=table('최초 매출 목표와 실제 매출',['대상 결산','발표일','최초 범위','실제 매출','결과'],rows);
    if (b.observed) notes+='<p class="wr-foot">최초 범위는 확보한 발표문 중 가장 이른 수치입니다. 그보다 앞선 발표가 있을 수 있습니다.</p>';
    const changed=b.latest.flatMap(x=>(x.revisions||[]).map(y=>`<p class="wr-foot">${link(y.url,date(y.issued)+' 수정')} · ${reportingPeriod(x)} 전망 ${millions(y.low)}~${millions(y.high)}백만 달러</p>`));
    return `<h4>${kind} 매출 전망 · 백만 달러</h4>${notes}${changed.join('')}
      <p class="wr-foot">공시 원문과 연결한 전망 중 최근 ${rows.length}건을 표시합니다. 기한 전 ${a.pending}건과 실적 미확인 ${a.missing}건은 달성률에서 제외했습니다. ${a.changed}건 수정 중 ${a.cuts}건 하향. ${b.mirror?'실적 대조에 공개 재가공 자료를 포함했습니다.':''}</p>`;
  }
  function team(r) {
    const mg=r.leadership || {}, g=r.goals || {}, insider=mg.insider, p=mg.pay;
    let body=mg.verifyPeople?'<p class="wr-alert">최근 임원·보상 관련 공시가 있습니다. 아래 명단은 그 전 자료입니다.</p>':'';
    if (mg.people?.length) {
      body+=lines(mg.people.map(x=>[x.role,link(x.url,x.name)+' · '+date(x.asof)]));
    } else body+='<p>현재 경영진 명단을 확인 중입니다.</p>';
    body+=targets('분기',g.quarter)+targets('연간',g.year);
    const fresh=(g.recent||[]).filter(x=>!g[x.kind]?.latest?.some(z=>z.issued===x.issued && z.end===x.end));
    for (const x of fresh) body+=`<p>${link(x.url,date(x.issued)+' 매출 전망')} · ${reportingPeriod(x)} 결산 ${fmt(x.low,2)}~${fmt(x.high,2)}백만 달러</p>`;
    if (!g.quarter && !g.year) body+='<p class="wr-foot">비교 가능한 최초 매출 목표와 실적 기록이 부족해 달성률을 계산하지 않았습니다.</p>';
    body+='<h4>보상과 내부자 거래</h4>';
    if (p) body+=`<p>${esc(p.name)} · ${date(p.end)} 기준 총보상 ${money(p.total,'USD')}${p.metric?' · 성과 지표 '+esc(p.metric):''}. ${link(p.url,'위임장 공시')}</p>`;
    else body+='<p class="wr-foot">경영진 개인별 보상 근거는 아직 확보하지 못했습니다. 전사 주식 보상은 자본 배분에서 확인할 수 있습니다.</p>';
    if (insider) body+=`<p>최근 90일에 확인한 매수 ${insider.buy}건, 매도 ${insider.sell}건입니다. 매도 중 계획 표시 신고서는 ${insider.plan}건입니다.</p>
        <p class="wr-foot">${date(insider.fetched)} 수집 · SEC Form 4의 매수·매도 거래 일부입니다. 계획 표시는 신고서 단위입니다.</p>`;
    else if (r.financial?.currency!=='KRW') body+='<p class="wr-foot">최근 90일 내부자 거래를 확인할 수 있는 매수·매도 기록이 부족합니다.</p>';
    return group('경영진·목표 달성·보상',body,false,'wr-team');
  }
  function benchmarks(r) {
    const b=r.nextTest, a=r.priorTest;
    let html='';
    if (a) {
      const rows=[['매출',amount(a.actual,a)+' · 기준 대비 '+pct(a.gap)]];
      if (number(a.margin)) rows.push(['영업이익률','전년 동기 대비 '+signed(a.margin,1,'%p')]);
      if (number(a.fcf)) rows.push(['잉여현금','전년 동기 대비 '+(a.fcf>0?'+':'')+amount(a.fcf,a)]);
      html+=`<h4>지난 분석에서 정한 기준과 실제 실적</h4>
        <p>${date(a.setAt)}에 기록한 매출 기준은 ${amount(a.threshold,a)}입니다. ${date(a.end)} 결산과 대조했습니다.</p>${lines(rows)}
        <p class="wr-foot">당시 기준 ${kinds[a.priorSource]} · 실제 ${kinds[a.source]}</p>`;
    }
    if (r.revisedTest) html+='<p class="wr-foot">기준 매출이 수정돼 다음 분기 비교를 보류했습니다.</p>';
    if (!b) return html;
    const rule=b.growth>0?`최근 분기 성장률 ${pct(b.growth)}를 유지하려면`:'전년 동기 매출을 회복하려면';
    html+=`<h4>다음 분기 매출 기준</h4><p>${rule} <b>${amount(b.threshold,b)}</b>가 필요합니다.</p>`;
    const g=b.guidance;
    if (g?.url) {
      const message={above:'필요한 매출이 회사 전망 상단보다 높습니다.',below:'회사 전망 하단도 이 기준을 넘습니다.',within:'이 기준은 회사 전망 범위 안에 있습니다.'};
      html+=`<p>${link(g.url,date(g.issued)+' 회사 전망')} ${amount(g.low,b)}~${amount(g.high,b)} · 전년비 ${pct(g.lowGrowth)}~${pct(g.highGrowth)}. ${message[g.position]}</p>`;
    }
    const basis=[['매출',amount(b.prior,b)]];
    if (number(b.margin)) basis.push(['영업이익률',rate(b.margin)]);
    if (number(b.fcf)) basis.push(['잉여현금',amount(b.fcf,b)]);
    return html+`<p class="wr-foot">전년 동기인 ${date(b.base)} 결산 수치입니다.</p>${lines(basis)}
      <p class="wr-foot">${date(b.setAt)} 기록 · ${kinds[b.kind]}. 최근 매출 성장률과 0% 중 높은 쪽을 전년 동기 매출에 적용한 단순 비교 기준입니다. 회사 전망은 별도로 표시합니다. 결산 전에 기록한 기준만 다음 실적과 비교합니다.</p>`;
  }
  function follow(r) {
    const a=r.reading || {}, mg=r.leadership || {};
    let body=benchmarks(r);
    if (mg.events?.length) {
      body+='<h4>최근 120일 주요 공시</h4>'+mg.events.slice(0,5).map(x=>`<div class="wr-event">
        ${link(x.url,date(x.date)+' '+x.form)} <b>${esc(x.labels.join(' · '))}</b>${facts(x.checks)}</div>`).join('');
    }
    if (r.dates?.length) body+='<h4>일정과 회사 계획</h4>'+lines(r.dates.map(x=>[
       x.date?date(x.date)+(x.kst?' 한국':''):x.when,
       link(x.url,x.text)+(x.status?' · '+esc(x.status)+' ('+date(x.asof)+' 기준)':'')]));
    if (r.dates?.some(x=>x.kind==='milestone')) body+='<p class="wr-foot">계획은 당시 회사가 제시한 일정입니다. 기한이 지나도 이행 근거가 나오기 전까지 완료로 처리하지 않습니다.</p>';
    if (a.challenges?.length>1) body+='<h4>함께 볼 위험</h4>'+facts(a.challenges.slice(1));
    if (a.tests?.length) body+='<h4>다음 실적에서 확인할 것</h4>'+facts(a.tests);
    if (!body) return '';
    return group('투자 가설 점검과 다음 일정',body,false,'wr-follow');
  }
  function filings(r) {
    const documents=(r.filings||[]).map(d=>`<p class="wr-row">${date(d.date)} ${link(d.url,d.form)} ${esc(d.labels?.join(' · ') || d.codes?.join(' · '))}</p>`).join('');
    const news=(r.articles||[]).map(d=>`<p class="wr-row">${link(d.url,d.title)}<small>${esc(d.publisher)} · ${time(d.at)}</small></p>`).join('');
    return group('공시 원문과 관련 기사',documents+(news?'<h4>최근 일주일 기사 · 추가 확인용</h4>'+news:''));
  }
  function card(data,s,open) {
    const x=find(data,s);
    if (!x) return '';
    const r=x.report || {}, f=r.financial || {};
    const count=Object.values(r.coverage || {});
    const progressText=count.length?' · '+count.filter(Boolean).length+'/'+count.length+' 항목 확인':'';
    return `<details id="wr-note" class="card"${open?' open':''}>
      <summary><strong>기업 심층 분석</strong>${status(x,data.generated_at)}${icon('down',18)}
      <small>${f.end?date(f.end)+' 결산':'첫 분석 목표 '+time(x.deadline)}${progressText}</small></summary>
      <div class="wr-body">
        ${alerts(x,f)}${overview(x,r)}${summary(f)}${receipt(f)}
        ${history(x,r)}${industry(r)}${financial(f)}${r.state && r.state!=='hold'?team(r)+market(r):''}${follow(r)}${progress(x,r,data.generated_at)}${filings(r)}
      </div></details>`;
  }
  return {queue,card,mount,withoutQuotes};
}
if (typeof module!=='undefined') module.exports=createWatchResearch;
