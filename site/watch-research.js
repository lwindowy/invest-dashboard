'use strict';
// Analysis is available even if the first price download failed.
function createWatchResearch({esc,fmt,money,signed}) {
  const {icon}=DashboardUI;
  const names={quarter:'매출 성장',cash:'현금흐름',shares:'주당 성장',years:'3개년 투자',value:'가치 지표',filings:'공시',profile:'기업 소개'};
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
    if (item.ticker===stock.ticker && item.market===stock.market) return item;
  }
  function status(item,asof) {
    const r=item.report || {}, f=r.financial || {};
    const label=(text,kind='')=>`<span class="wr-badge ${kind}">${text}</span>`;
    if (item.interrupted) return label('분석 재시도','wr-warn');
    if (r.state==='hold') return label('검증 보류','wr-warn');
    if (f.aged || f.newer || f.mismatch) return label(f.aged?'오래된 실적':f.newer?'새 실적 대기':'수치 확인 중','wr-warn');
    if (r.state==='ready') return label('주요 자료 확인','wr-ok');
    if (!item.firstReport && Date.parse(asof)>=Date.parse(item.deadline)) return label('첫 분석 지연','wr-warn');
    return label(r.state==='partial'?'일부 자료 대기':'분석 준비 중');
  }
  function queue(data,visible,opened) {
    const rows=visible.map(stock=>[stock,find(data,stock)]).filter(([,x])=>x);
    if (!rows.length) return '';
    const asof=data.generated_at;
    const n=rows.filter(([,x])=>x.report?.state==='ready' && !x.interrupted).length;
    const pending=rows.filter(([,x])=>!x.firstReport).length;
    const rank=x=>x.interrupted || x.report?.state==='hold'?0:!x.firstReport?1:x.report?.state==='partial'?2:3;
    rows.sort(([,a],[,b])=>rank(a)-rank(b));
    return `<details class="card wr-queue"${opened?' open':''}>
      <summary><strong>기업 심층 분석</strong><span>${n}개 주요 자료 확인${pending?' · '+pending+'개 준비 중':''}${rows.length-pending-n?' · '+(rows.length-pending-n)+'개 보완 중':''}</span>${icon('down',17)}</summary>
      <div class="wr-list">${rows.map(([s,x])=>`<a href="#stocks/${encodeURIComponent(s.ticker)}/research">
        <b>${esc(s.name)}</b>${status(x,asof)}<small>${x.firstReport?(x.report?.financial?.end?date(x.report.financial.end)+' 결산':'최근 분석 '+time(x.evaluated)):'목표 '+time(x.deadline)}</small></a>`).join('')}</div>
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
  function progress(x,r) {
    const f=r.financial || {}, feed=x.feed || {};
    const pairs=Object.entries(r.coverage || {});
    const pending=pairs.filter(([,got])=>!got).map(([k])=>names[k]).join(' · ');
    return group('분석 진행 상황과 자료 기준',`<div class="wr-timing">
      ${stats([['추적 시작',time(x.started)],['24시간 목표',time(x.deadline)],['첫 분석',x.firstReport?time(x.firstReport):'대기 중'],['최근 평가',time(x.evaluated)]])}
      <p>${pending?'아직 확인할 항목은 '+pending+'입니다.':'주요 항목을 확인했습니다.'}</p>
      ${x.market==='us'?`<p>공시 목록은 ${kinds[feed.kind] || '수집 대기'}${feed.checked?' · '+time(feed.checked)+' 확인':''}${feed.issue?' · '+(feed.issue==='network'?'연결 실패':'자료 대조 필요'):''}${feed.next?' · '+time(feed.next)+' 이후 다시 확인':''}.</p>`:''}
      <p class="wr-foot">한국 시각 기준입니다. 첫 분석은 최근 분기 자료에서 시작합니다. 전체 자료 확보 시점은 공시·실적 공개와 수집 상태에 따라 달라집니다. ${x.firstComplete?'주요 항목 최초 확인 '+time(x.firstComplete)+'.':''} ${f.fetched?'재무 자료 기준일 '+date(f.fetched)+'.':''}</p>
    </div>`,!x.firstReport,'wr-progress');
  }
  function alerts(x,f) {
    const why={identity:'종목 코드와 공시 기업이 일치하지 않아 보류했습니다.',currency:'공시와 주가의 통화가 달라 계산을 보류했습니다.',correction:'정정 공시나 재무제표 신뢰성 문제를 확인해야 합니다.'};
    const messages=[x.interrupted?'분석 중 오류가 발생했습니다. 이전 결과가 있으면 그대로 표시합니다.':'',
      why[f.blocked], f.newer?date(f.newer)+' 결산 공시를 확인했습니다. 새 수치를 대조할 때까지 이전 분석입니다.':'',
      f.mismatch?'자료별 매출 수치가 달라 교차 비교를 보류했습니다.':'',
      f.aged?'결산 후 150일이 지났습니다. 다음 실적 자료를 기다립니다.':''];
    return messages.filter(Boolean).map(s=>`<p class="wr-alert">${s}</p>`).join('');
  }
  function receipt(f) {
    if (!f.kind) return '';
    return `<p class="wr-foot">${kinds[f.kind]}${f.retained?' · 이전 수집본':''}${f.document?' · '+link(f.document.url,f.document.form+' 원문'):''}${f.yearKind?' · 연간 자료는 '+kinds[f.yearKind]:''}</p>`;
  }
  function summary(f) {
    const q=f.quarters?.at(-1);
    if (!q) return '';
    return stats([['매출 전년비',pct(q.growth)],['주당 매출 전년비',pct(q.perGrowth)],['영업이익률',rate(q.margin)],['잉여현금흐름',money(q.fcf,f.currency)]]);
  }
  function filings(r) {
    if (!r.filings?.length) return '';
    return group('최근 공시 원문',r.filings.map(d=>`<p class="wr-row">${date(d.date)} ${link(d.url,d.form)} ${esc(d.codes?.join(' · '))}</p>`).join(''));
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
        ${alerts(x,f)}${summary(f)}${receipt(f)}
        ${progress(x,r)}${filings(r)}
      </div></details>`;
  }
  return {queue,card};
}
