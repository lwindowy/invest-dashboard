'use strict';
// A watchable research list, never an approval for the public weekly picks.
const MarketScreen=(()=>{
  const base='#opportunities/review/market',study='#opportunities/history/market';
  const statuses={candidate:'저평가 후보',growth:'가격 부담',turn:'회복 관찰',observe:'조건 미달',risk:'위험 점검',hold:'비교 보류'};
  const tags={compound:'꾸준한 성장',accelerate:'성장 가속',recovery:'매출 회복',profit:'흑자 전환',margin:'마진 개선',
    cash:'현금흐름 전환',edge:'동종 대비 우위',discount:'배수 할인',roe:'자기자본 성장'};
  const moves={rebound:'매출 반등',breakeven:'적자 개선',trough:'감소 폭 축소',step:'성장 가속',capital:'자본 성장'};
  const phases={relative:'가격 조건 통과',unpriced:'가격 대조 보류',risk:'희석·조달 점검',cash:'현금 확인 필요',premium:'가격 부담'};
  const cycles={expanding:'확장',mixed:'혼재',fading:'위축',insufficient:'근거 부족'};
  const flowType=c=>c?.field==='capex'?'설비투자':'매출';
  const flowFilters={demand:'구매 업종 확장',slower:'구매 확장 · 자체 성장 10% 미만',peers:'동종 실적 확산'};
  const steps={pass:'연속 성장과 가격',risk:'재무 위험',cash:'현금·부채 대조 전',unknown:'비교 근거 부족',price:'필요 이익 부담'};
  const reasons={
    noSales:'최근 분기의 매출 항목을 확인할 수 없습니다. 매출을 0으로 계산하지 않으며 가격 비교와 순위는 보류합니다.',
    outlay:'설비투자 지출 부호가 불명확합니다. 해당 지출과 잉여현금을 이용한 계산은 보류합니다.',
    annualQuarter:'연간 공시와 네 분기의 합계를 대조한 실적입니다. 분기 주식 수의 기준이 불명확해 주당 지표와 가격 순위를 보류합니다.',
    discrepancy:'같은 공시를 읽은 두 자료의 금액이 달라 순위와 동종 비교를 보류했습니다.',
    price:'같은 날짜에 확인한 종가가 없습니다.',identity:'종목과 발행사, 가격의 연결을 확인해야 합니다.',
    scope:'사업회사 여부나 업종 분류가 불분명합니다.',filing:'가격일 이후에 접수됐거나 결산한 지 150일이 지난 자료입니다.',
    shares:'희석주식 수 또는 전년 대비 변화를 확인하지 못했습니다.',scale:'시가총액과 주식 수가 맞지 않거나 주식 수가 급변했습니다.',
    size:'주가 1달러, 추정 시가총액 1억 달러, 하루 거래대금 25만 달러 기준 중 하나를 충족하지 못했습니다.',
    history:'최근 6분기 연속 실적과 전년비, 최근 4분기 순이익을 모두 확인할 수 없습니다.',
    base:'전년 동기 매출 1천만 달러와 최근 4분기 매출 4천만 달러 기준을 확인하지 못했습니다.',
    capital:'비교할 자기자본이나 전년 동기 흑자 기준이 부족합니다.',
    broad:'넓은 산업군은 참고용입니다. 같은 세부 업종의 기업 5곳이 필요합니다.',
    peers:'비교할 수 있는 동종 기업 5곳이 모이지 않았습니다.',reit:'리츠는 부동산 영업현금과 순자산가치를 확인할 때까지 보류합니다.',
    mixed:'서로 다른 사업이 같은 업종 코드에 섞여 있어 배수 비교를 보류합니다.',
    loss:'최근 4분기 순이익이 0 이하입니다. 매출이 이익과 현금으로 이어지는지 확인하세요.',
    notice:'파산 또는 재무제표 신뢰 철회 공시를 먼저 확인하세요.',
    exit:'동종 흑자 기업의 PER 또는 3년 후 수익성 가정을 정하기 어렵습니다.',
    evidence:'수익성·재무·현금의 필수 항목 또는 자료 확인 비중이 부족합니다.',
    trend:'최근 전년비 8%, 직전 분기 전년비 0%, 주당 성장 5% 중 일부가 미달입니다.',
    quality:'수익성·현금·재무 또는 보수적 시나리오에서 위험이 확인됐습니다.',
    relative:'동종 기업보다 충분히 싼 근거가 부족합니다.',
    hurdle:'기준 가정으로는 원하는 연 15% 수익에 필요한 이익 성장에 못 미칩니다.',
    score:'성장과 가격 외의 지표를 합친 점수가 60점 미만입니다.',
    passed:'성장·가격·재무 기준과 연 15% 수익에 필요한 성장 조건을 함께 충족했습니다.',
    absent:'이전 기업을 이번 자료에서 확인할 수 없습니다.'};
  const flags={dilution:'주식 수 증가',perShare:'주당 성장 정체',base:'낮은 기저',thin:'자본 여력 감소',debt:'유동성·부채 부담',
    sbc:'주식보상 부담',funding:'현금 여력 1년 미만',margin:'수익성 후퇴',stock:'매출보다 빠른 재고·채권 증가',
    earnings:'이익의 현금 전환 확인',burn:'잉여현금 적자',owner:'주식보상 차감 후 적자',downside:'하락 가정 손실 35% 초과',peak:'이익 고점 가능성'};
  const num=Number.isFinite;
  const count=x=>num(x)?x.toLocaleString('ko-KR'):'–';
  const percent=(x,n=1)=>num(x)?x.toFixed(n).replace('-','−')+'%':'–';
  const delta=x=>num(x)?(x>=.05?'+':'')+percent(x):'–';
  const points=x=>num(x)?delta(x)+'p':'–';
  const times=x=>num(x)?x.toFixed(x<1?2:1)+'배':'–';
  const iso=s=>/^\d{4}-\d\d-\d\d$/.test(s)?s.replaceAll('-','.').slice(2):'미확인';
  const link=t=>base+'/company/'+encodeURIComponent(t);
  const valid=t=>typeof t==='string' && /^[A-Z]{1,5}$/.test(t);
  const pick=(map,k,missing='')=>Object.hasOwn(map,k)?map[k]:missing;
  const unsafe=r=>!!(r.modern && r.business?.stop) || !!r.partial || ['filing','identity','price','scale','shares','notice','mixed','reit','scope','discrepancy'].includes(r.reason);
  const baseCase=r=>unsafe(r)?undefined:(r.case??r.model?.cases?.[1]);
  const displayScore=r=>unsafe(r)?null:r.score;
  const lists=r=>[r.status==='candidate'&&'저평가',r.early?.stage==='relative'&&'전환',r.step==='pass'&&'성장'].filter(Boolean).join(' · ');
  const showGrowth=r=>baseCase(r)?.mode==='profit'?baseCase(r):{};
  const describe=r=>r.early?pick(moves,r.early.code):r.status==='candidate'?
    (pick(tags,r.tags?.[0]) || '가격 비교'):pick(statuses,r.status,'확인 필요');
  function current(book,summary) {
    return !!(book?.version===1 && book.generated===summary?.generated && book.asof===summary.asof &&
      (!summary.buckets || (summary.buckets===32 && book.digest===summary.digest)) &&
      book.rows && Object.keys(book.rows).length===summary.total &&
      Object.entries(book.rows).every(([t,r])=>valid(t) && r?.t===t && Number.isSafeInteger(r.cik) && r.cik>0) &&
      (!summary.business || BusinessScreen.valid(book,summary)));
  }
  function detail(part,index,t) {
    const listed=index.rows[t],r=part?.rows?.[t];
    if (part?.version!==1 || part.digest!==index.digest || part.generated!==index.generated || part.asof!==index.asof ||
      !listed || part.bucket!==listed.cik%32 || r?.t!==t || r?.cik!==listed.cik || r?.acc!==listed.acc || r?.status!==listed.status ||
      (index.business && (!r?.business || r.business.id!==listed.business?.id ||
        r.business.priceMetric!==listed.business.priceMetric || r.business.priceGap!==listed.business.priceGap ||
        r.business.n!==listed.business.n || r.business.stop!==listed.business.stop ||
        JSON.stringify(r.business.checks)!==JSON.stringify(listed.business.checks) ||
        JSON.stringify(r.business.related)!==JSON.stringify(listed.business.related) ||
        JSON.stringify(r.business.lanes||[])!==JSON.stringify(BusinessScreen.memberships(listed)) ||
        JSON.stringify(r.business.ranks)!==JSON.stringify(listed.business.ranks))))
      throw Error('기업 상세와 목록의 기준이 다릅니다.');
    return r;
  }
  function flowMatch(r,type) {
    const p=r.pulse;
    if (!p || Object.hasOwn(r,'wait')) return false;
    if (type==='peers') return (p.breadth || p.peers?.phase)==='expanding';
    if (type==='demand') return p.phase==='expanding';
    if (type==='slower') return p.phase==='expanding' && !!p.slower;
    return !!p.driver && type==='driver-'+p.driver;
  }
  function select(rows,filters) {
    const query=filters.query.trim().toLowerCase();
    return rows.filter(r=>(
      filters.mode==='all' || (filters.mode==='picks' && r.status==='candidate') ||
      (filters.mode==='early' && r.early?.stage==='relative') ||
      (filters.mode==='room' && r.step==='pass') || (filters.mode==='sustained' && r.step) ||
      (filters.mode==='change' && r.early) || (filters.mode==='saved' && filters.mine.has(r.t))
    ) && (!filters.sector || r.industry===filters.sector)
      && (!filters.type || r.tags?.includes(filters.type) || r.early?.code===filters.type || r.status===filters.type ||
          r.reference?.grade===filters.type || filters.type==='alerts'&&r.attention?.length || filters.type==='basket'&&r.slot ||
          filters.type==='union'&&lists(r) ||
          filters.type==='operatingLoss'&&r.startLoss || filters.type==='operatingProfit'&&r.startLoss===false ||
          filters.type==='discrepancy'&&r.reason==='discrepancy' || flowMatch(r,filters.type) || MarketRecovery.member(r,filters.type) ||
          filters.type==='partial'&&r.partial || filters.type==='noSales'&&r.partial==='noSales' ||
          (filters.type.startsWith('step-')&&r.step===filters.type.slice(5)))
      && (!query || [r.t,r.name,r.industry,r.sic,...(r.evidence?.themes || [])].join(' ').toLowerCase().includes(query)))
      .sort((a,b)=>{
        const order=r=>filters.sort==='gap'?showGrowth(r).gap:filters.sort==='growth'?r.growth:filters.sort==='score'?displayScore(r):
          filters.sort==='cash'?(r.family==='business'&&!unsafe(r)?r.cashYield:null):filters.sort==='discount'&&!unsafe(r)?-(r.gaps?.pe??NaN):
          filters.sort==='discount'?null:MarketRecovery.member(r,filters.type)?r.recovery.level:
          filters.mode==='room'||filters.mode==='sustained'?
          (r.step==='pass'?1000:0)+(r.scale?.known&&num(r.scale.reached)?100*r.scale.reached/r.scale.known:-1):
          r.rank?1e5-r.rank:r.early?.stage==='relative'?1000+(r.score || 0):displayScore(r);
        const x=order(a),y=order(b);
        return (num(y)?y:-Infinity)-(num(x)?x:-Infinity) || a.t.localeCompare(b.t);
      });
  }

  function coverage(rows) {
    const groups=new Map();
    for (const r of rows) {
      const sector=r.industry;
      if (!groups.has(sector)) groups.set(sector,{sector,total:0,comparable:0,picks:0,early:0,room:0,basket:0,overlap:0,unique:0});
      const g=groups.get(sector),a=r.status==='candidate',b=r.early?.stage==='relative',c=r.step==='pass';
      g.total++;
      if (!Object.hasOwn(r,'wait')) g.comparable++;
      if (a) g.picks++;
      if (b) g.early++;
      if (c) g.room++;
      if (a||b||c) g.unique++;
      if (Number(a)+Number(b)+Number(c)>1) g.overlap++;
      if (r.slot) g.basket++;
    }
    return [...groups.values()].sort((a,b)=>b.picks-a.picks || b.early-a.early || a.sector.localeCompare(b.sector,'ko'));
  }

  function create({readData,esc,csvBtn,saved,toggle,today,store}) {
    const {icon}=DashboardUI;
    const business=BusinessScreen.create({esc,icon,saved,csvBtn});
    const labels={picks:'저평가',early:'실적 전환',change:'전환 전체',room:'연속 성장',sustained:'성장 전체',all:'전체',saved:'관심·보관'};
    const memo=new Map();
    let filter={mode:'picks',query:'',sector:'',sort:'',type:''},offset=0,backTo='',selectedT='',data;
    const page=16;
    const group=(k,n='')=>`<button type="button" class="mk-pick" data-m-mode="${k}" aria-pressed="${filter.mode===k}">${labels[k]}${n!==''?` <span>${count(n)}</span>`:''}</button>`;
    async function request(path,key=path) {
      if (!memo.has(key)) memo.set(key,readData(path).catch(e=>{memo.delete(key);throw e;}));
      return memo.get(key);
    }
    function header(d,history=false) {
      const m=d.marketResearch;
      if (!m && !history) return '';
      const lag=m?.lag || m?.failed;
      if (history) return `<a class="od-pane mk-launch" href="${m?.business||m?.businessLedger?BusinessScreen.research:study}"><i>${icon('history',21)}</i>
        <span><b>저평가 성장주 검증</b><small>과거 선별 결과와 놓친 기업 · 실제 추적</small></span>
        <span class="mk-go">기록 보기 ${icon('right',16)}</span></a>`;
      const n=m.count?.candidate;
      const caption=m.digest&&m.business?`${count(m.business.sectors)}개 산업 · 저평가 ${count(m.business.counts.value)}곳 · 관찰 포함 ${count(m.business.selected)}곳`:
        m.digest?`${count(m.sectors)}개 산업군 · 저평가 ${count(n||0)}곳 · 전환 ${count(m.relative)}곳${num(m.room)?' · 성장 '+count(m.room)+'곳':''}`:'자료 갱신 대기 · 과거 검증 보기';
      return `<a class="od-pane mk-launch" href="${m.digest?base:study}"><i>${icon('chart',21)}</i>
        <span><b>전 산업 성장주 발굴</b>${lag?'<em>갱신 대기</em>':''}<small>${caption}</small></span>
        <span class="mk-go">${m.digest?'후보 보기':'검증 보기'} ${icon('right',16)}</span></a>`;
    }
    function panel() {
      return '<section class="mk-panel" id="mk" aria-label="전 산업 성장주 발굴"><p class="mk-loading" role="status">자료를 대조하고 있습니다.</p></section>';
    }
    function issue(host,again) {
      if (!host.isConnected) return;
      host.innerHTML=`<div class="od-pane mk-block"><p role="status">분석 자료를 불러오지 못했거나 배포 시점이 다릅니다. 다시 받아 주세요.</p>
        <div class="mk-tools"><button type="button" class="btn" data-m-retry>다시 받기</button>
        <a href="#opportunities/review" class="ui-link">기업 검토</a><a href="${study}" class="ui-link">과거 검증</a></div></div>`;
      host.querySelector('[data-m-retry]').onclick=again;
    }
    const opts=(choices,current)=>Object.entries(choices).map(([k,v])=>`<option value="${esc(k)}" ${k===current?'selected':''}>${esc(v)}</option>`).join('');
    function summary(m) {
      return `<div class="mk-heading"><div><h2>전 산업 성장주 발굴</h2>
        <p>미국 공시 ${count(m.total)}곳 중 ${count(m.comparable)}곳 비교 · ${iso(m.asof)} 종가</p></div>
        <a class="ui-link" href="${study}">${icon('history',16)} 검증 기록</a></div>
        ${m.failed || m.lag?'<p class="mk-warning">새 자료를 기다리고 있습니다. 표시된 기준일 이후로 신규 기록과 알림을 보류합니다.</p>':''}`;
    }
    function distribution(rows,book) {
      const asof=book.asof;
      const stats=coverage(rows),n=stats.filter(r=>r.picks).length;
      const fields=['산업','전체','비교','저평가','전환','성장','중복 제외','분산 선정'];
      const values=r=>[r.sector,r.total,r.comparable,r.picks,r.early,r.room,r.unique,r.basket];
      const download=csvBtn('mk-industries',['기준일',...fields],stats.map(r=>[asof,...values(r)]),'industry-coverage');
      const entries=stats.map(r=>{
        const jump=(mode,name,value)=>{
          const label=name?`${count(value)} · ${esc(r.sector)} ${name} 기업 수`:`${esc(r.sector)} · 전체 ${count(value)}곳 보기`;
          return `<button type="button" class="ui-link" data-m-sector="${esc(r.sector)}" data-m-target="${mode}" aria-label="${label}">${name?count(value):esc(r.sector)}</button>`;
        };
        return [jump('all','',r.total),count(r.total),count(r.comparable),r.picks?jump('picks','저평가',r.picks):'0',
          r.early?jump('early','실적 전환',r.early):'0',r.room?jump('room','연속 성장',r.room):'0',count(r.unique),count(r.basket)];
      });
      return `<details class="mk-distribution"><summary>산업별 분포 <span>${count(stats.length)}개 중 ${count(n)}개 산업에 저평가 후보</span></summary>
        ${MarketAccess.report(book,csvBtn)}
        <div class="mk-tools mk-count"><span>산업명을 누르면 보류 기업도 볼 수 있습니다.</span>${download}</div>
        ${MarketCompany.table('산업별 분포',fields,entries)}
        <p class="mk-caption">필터 적용 전 기준입니다. 비교는 기본 시세와 재무가 연결된 기업입니다. 전환과 성장은 각 가격 조건도 통과한 기업입니다. ${count(stats.reduce((n,g)=>n+g.overlap,0))}곳이 두 목록 이상에 포함돼 중복 제외 시 ${count(stats.reduce((n,g)=>n+g.unique,0))}곳입니다.</p></details>`;
    }
    function drivers(rows,book) {
      const channels=Object.entries(book.channels||{});
      if (!channels.length) return '';
      const groups=channels.map(([k,c])=>{
        const n=rows.filter(r=>flowMatch(r,'driver-'+k)).length;
        const v=num(c.median)?delta(c.median):'';
        return `<li><button type="button" data-m-demand="driver-${esc(k)}" ${n?'':'disabled'}>
          <span><b>${esc(c.source)}</b> · ${flowType(c)}<small>${esc(c.target)} ${count(n)}곳 ${n?'→':''}</small></span>
          <span>${pick(cycles,c.phase)} ${v}<small>${count(c.n)} / ${count(c.total)}곳 비교</small></span>
        </button></li>`;
      });
      const csv=csvBtn('mk-drivers',['기준일','구매 업종','지표','비교','전체','증가','중앙값 %','합계 변화 %','최대 기업 비중 %','흐름','관련 공급 분야','기본 비교 가능 공급사'],
        channels.map(([k,c])=>[book.asof,c.source,flowType(c),c.n,c.total,c.growing,c.median,c.overall,c.largest,pick(cycles,c.phase),
          c.target,rows.filter(r=>flowMatch(r,'driver-'+k)).length]),'industry-demand');
      return `<details class="mk-demand"><summary>구매 업종으로 찾기 <span>${count(channels.length)}개 연결 · ${count(channels.filter(([,c])=>c.phase==='expanding').length)}개 확장</span></summary>
        <p class="mk-caption">구매 업종의 최근 4분기 지표를 직전 4분기와 비교합니다. 행을 누르면 관련 공급 분야 중 시세와 재무가 연결된 기업을 봅니다. 실제 거래처나 수주가 확인된 것은 아닙니다.</p>
        <div class="mk-tools">${Object.entries(flowFilters).map(([type,label])=>`<button type="button" class="ui-link" data-m-demand="${type}">${label} ${count(rows.filter(r=>flowMatch(r,type)).length)}곳</button>`).join('')}${csv}</div>
        <ul>${groups.join('')}</ul>
        <p class="mk-caption">증가율 중앙값 10% 이상에 60% 이상이 늘면 확장, 중앙값이 음수에 증가 기업이 40% 이하면 위축입니다. 5곳 또는 전체의 3분의 1에 못 미치면 판단을 보류합니다. 순위에 가산하지 않습니다.
          <a href="${study}/demand" class="ui-link">과거 실적과 수익률 검증 →</a></p></details>`;
    }
    function lookup(host,book,m) {
      const rows=Object.values(book.rows),groups=[...new Set(rows.map(r=>r.industry))].sort((a,b)=>a.localeCompare(b,'ko'));
      const codes=new Set([...saved(),...(data.watchlist?.us || []).map(s=>s.ticker)]);
      const mine=MarketAccess.matched(book,data,codes);
      const demandTypes=book.channels?{...flowFilters,...Object.fromEntries(Object.entries(book.channels).map(([k,c])=>['driver-'+k,c.source+' 관련']))}:{};
      const types=()=>filter.mode==='all'?{union:'세 목록 합산',...statuses,...MarketRecovery.groups,partial:'일부 공시만 대조',noSales:'최근 매출 미확인',discrepancy:'공시 금액 불일치',...demandTypes}:filter.mode==='early'||filter.mode==='change'?moves:
        ['room','sustained'].includes(filter.mode)?{operatingLoss:'순이익 0 이하',operatingProfit:'순이익 흑자',
          ...(filter.mode==='sustained'?Object.fromEntries(Object.entries(steps).map(([k,v])=>['step-'+k,v])):{})}:
        {basket:'분산 선정',alerts:'공시 점검',support:'과거 달성 50% 이상',stretch:'과거 달성 25% 미만',...tags};
      host.innerHTML=`<div class="mk-tools mk-back"><a href="#opportunities/review" class="ui-link">${icon('back',16)} 기존 검토 목록</a>
         <a class="ui-link" href="${study}/follow">추적 ${count(m.tracked)}곳 · 변경 내역 ${icon('right',15)}</a></div>
        ${m.business?`<div class="mk-tools mk-back">${BusinessScreen.switcher(false)}<span class="mk-muted">SEC 업종코드 기준</span></div>`:''}
        <div class="od-pane mk-block mk-board">${summary(m)}
        ${distribution(rows,book)}${drivers(rows,book)}
        <div class="mk-modes" role="group" aria-label="후보 분류">${group('picks',m.count.candidate || 0)}${group('early',m.relative)}${num(m.room)?group('room',m.room):''}${group('all')}${group('saved')}</div>
        <div class="mk-controls">
          <label class="od-search">${icon('search',16)}<input type="search" autocomplete="off" aria-label="전체 기업 검색" value="${esc(filter.query)}" placeholder="티커 · 기업명" data-m-field="query"></label>
          <select aria-label="산업군" data-m-field="sector">${opts({'':'모든 산업',...Object.fromEntries(groups.map(s=>[s,s]))},filter.sector)}</select>
          <select aria-label="조건" data-m-field="type">${opts({'':'모든 유형',...types()},filter.type)}</select>
          <select aria-label="정렬" data-m-field="sort">${opts({'':'기본 순서',gap:'성장 여유순',growth:'성장률순',score:'점수순',cash:'현금 수익률순',discount:'PER 할인순'},filter.sort)}</select>
        </div>
        <div data-m-list></div></div><div data-m-rules></div>`;
      const region=host.querySelector('[data-m-list]');
      function paint() {
        const results=select(rows,{...filter,mine});
        if (offset>=results.length) offset=0;
        const start=offset+1, end=Math.min(offset+page,results.length);
        const early=['early','change'].includes(filter.mode);
        const combined=filter.type==='union';
        const losses=Object.hasOwn(MarketRecovery.groups,filter.type);
        const growth=['room','sustained'].includes(filter.mode);
        const target=filter.type.startsWith('driver-')?book.channels?.[filter.type.slice(7)]:null;
        const guide=target?`${esc(target.source)} ${flowType(target)} · ${pick(cycles,target.phase)}. ${esc(target.target)} 분야로 연결한 가설입니다. 실제 거래는 공시와 대조하세요.`:
          losses?MarketRecovery.caption(filter.type):
          combined?'저평가·실적 전환·연속 성장 중 가격 조건까지 통과한 기업을 한 번씩 담았습니다.':
          filter.type==='peers'?'같은 업종에서 본인을 빼고 매출 또는 금융사 순이익이 늘어난 기업이 60% 이상이며 성장률 중앙값이 10% 이상입니다.':
          filter.type==='partial'||filter.type==='noSales'?'재무와 자금 조달을 확인하기 위한 목록입니다. 매출 미확인은 매출이 없다는 뜻이 아닙니다. 저평가 후보 선정에서 제외합니다.':
          ['demand','slower'].includes(filter.type)?'구매 업종의 투자나 매출이 늘어난 경우입니다. 자체 성장은 최근 4분기 매출 증가율입니다. 공급사의 수주와 이익을 따로 확인하세요.':
          growth?'두 분기 연속 성장한 회사입니다. 과거 달성은 지금 가격에 필요한 이익을 낸 유사 기업 수입니다. 적자 출발 사례의 성과는 검증이 부족합니다.':
          ['support','stretch'].includes(filter.type)?'비슷했던 과거 기업 중 필요한 3년 순이익 성장을 달성한 비율입니다. 해당 주식의 상승 확률과 다릅니다.':
          filter.mode==='picks'?'동종 대비 가격과 연 15% 수익에 필요한 이익 성장 조건을 통과했습니다.':
          early?'실적이 개선되는 기업입니다. 과거 결과를 보고 추가한 조건으로, 향후 성과는 검증 중입니다.':
          '기업을 누르면 통과·보류 이유와 사용한 공시를 확인할 수 있습니다.';
        const toggleEarly=early||growth?`<button type="button" class="ui-link" data-m-more>${['early','room'].includes(filter.mode)?'가격 미통과·미확인 포함 '+count(growth?m.sustained:m.early)+'곳':'가격 조건 통과만 보기'}</button>`:'';
        const output=results.length?csvBtn('mk-current',['기준일','종목','기업','산업','분류','SIC','점수','확인 비중 %','전년비 %','현재 PER','동종 PER','필요 성장 %','가정 성장 %','성장 여유 %p','전환','전환 가격 조건','유사 사례 확인','성장률 달성 건수','연속 성장','기준 항목','100달러당 필요 이익','확인 사례','필요 금액 달성','사유','공시','동종 실적','구매 업종 가설','구매 흐름','자체 매출 성장 10% 미만 확인','매출 배수',...MarketRecovery.headers,'선정 목록'],
          results.map(r=>[book.asof,r.t,r.name,r.industry,pick(statuses,r.status),r.sic,displayScore(r),r.coverage,r.growth,unsafe(r)?null:r.pe,unsafe(r)?null:r.peer?.pe,
            showGrowth(r).need,showGrowth(r).growth,showGrowth(r).gap,pick(moves,r.early?.code),pick(phases,r.early?.stage),
            r.reference?.known,r.reference?.reached,pick(steps,r.step),r.scale?(r.scale.unit==='equity'?'자기자본':'매출'):'',
            r.scale?.need,r.scale?.known,r.scale?.reached,pick(reasons,r.reason),MarketCompany.source(r.cik,r.acc),
            pick(cycles,r.pulse?.breadth||r.pulse?.peers?.phase),book.channels?.[r.pulse?.driver]?.source,pick(cycles,r.pulse?.phase),r.pulse?.slower?'해당':'',unsafe(r)?null:r.ps,...MarketRecovery.csv(r),lists(r)]),'market-research'):'';
        const skipped=MarketAccess.missing(book,data,filter,codes,!results.length,esc);
        region.innerHTML=`${skipped}<div class="mk-hint"><span>${guide}</span>${toggleEarly}
          ${losses?`<a href="${study}/recovery" class="ui-link" data-m-loss-study>흑자 전 기업의 실제 성과와 실패 사례 →</a>`:
            early||filter.mode==='all'&&!filter.type&&!filter.query?'<button type="button" class="ui-link" data-m-losses>흑자 전 기업 찾기 →</button>':''}
          ${combined?`<a href="${study}/union" class="ui-link" data-m-combined>합산 3년·5년 검증과 놓친 기업 ${icon('right',14)}</a>`:
            filter.mode==='picks'?`<a href="${study}" class="ui-link" data-m-caveat>과거 분산 선정 결과와 손실 사례 ${icon('right',14)}</a>`:''}</div>
          <div class="mk-tools mk-count"><strong role="status">${losses?MarketRecovery.groups[filter.type]:combined?'세 목록 합산':labels[filter.mode]} ${count(results.length)}곳</strong>
            <div class="mk-tools">${filter.type||filter.query||filter.sector||filter.sort?'<button class="ui-link" type="button" data-m-reset>조건 초기화</button>':''}${output}</div></div>
          ${results.length?`<div class="mk-result-head mk-cols"><span>기업 · 산업</span><span>분기 전년비</span><span>${losses?'매출 배수 / 동종':growth?'필요 이익 / $100':'PER / 동종'}</span><span>${losses?'영업이익률 변화':growth?'과거 달성':'성장 여유'}</span><span>점수</span><span></span></div>
            ${results.slice(offset,end).map(r=>line(r,mine)).join('')}
            ${results.length>page?`<div class="mk-pager"><button type="button" class="btn small" data-m-page="-1" ${!offset?'disabled':''}>이전</button>
            <span>${count(start)}–${count(end)} / ${count(results.length)}</span>
            <button type="button" class="btn small" data-m-page="1" ${end>=results.length?'disabled':''}>다음</button></div>`:''}`:
            '<div class="mk-empty">조건에 맞는 기업이 없습니다. <button type="button" class="ui-link" data-m-reset>전체에서 찾기</button></div>'}
          <p class="mk-caption">전년비는 매출 성장률이며 금융사는 순이익 기준입니다. ${losses?'영업이익률 변화는 전년 동기와 비교합니다. 기본 순서는 확인한 단계별 종목 코드순입니다.':growth?'현재 매출 또는 금융 자기자본 100달러당 3년 뒤에 필요한 순이익을 과거 기업과 대조합니다.':'성장 여유는 3년간 가정한 연 순이익 성장률에서 필요한 성장률을 뺀 값입니다.'} 확정 수익이나 매수 추천을 뜻하지 않습니다.</p>`;
        const link=region.querySelector('[data-m-caveat]');
        if (link) request('studies/market-validation.json').then(report=>{
          const a=report?.horizons?.[36]?.groups?.basket;
          if (link.isConnected && report?.version===1 && num(a?.excess) && a?.known>0)
            link.textContent=`과거 분산 선정 3년 · SPY 대비 ${points(a.excess)} (${count(a.known)}건 확인) →`;
        }).catch(()=>{ /* The link remains usable when the separate study is offline. */ });
      }

      function sync() {
        host.querySelectorAll('[data-m-mode]').forEach(el=>el.setAttribute('aria-pressed',
          el.dataset.mMode===filter.mode || (el.dataset.mMode==='early' && filter.mode==='change') ||
          (el.dataset.mMode==='room' && filter.mode==='sustained')));
        host.querySelector('[data-m-field="type"]').innerHTML=opts({'':'모든 유형',...types()},filter.type);
        for (const el of host.querySelectorAll('[data-m-field]')) {
          if (el.value!==filter[el.dataset.mField]) el.value=filter[el.dataset.mField];
        }
        paint();
      }
      host.oninput=e=>{
        const k=e.target.dataset.mField;
        if (!k || k!=='query') return;
        filter.query=e.target.value;
        if (filter.query.trim() && filter.mode!=='all') Object.assign(filter,{mode:'all',type:''});
        offset=0;
        sync();
      };
      host.onchange=e=>{
        const k=e.target.dataset.mField;
        if (!k || k==='query') return;
        filter[k]=e.target.value;
        offset=0; paint();
      };
      host.onclick=e=>{
        const a=e.target.closest('[data-m-ticker]');
        if (a) {backTo=a.dataset.mTicker;return;}
        const b=e.target.closest('button');
        if (!b) return;
        if (b.dataset.mPage) {
          offset+=page*Number(b.dataset.mPage);
          paint();
          region.querySelector('[data-m-ticker]')?.focus({preventScroll:true});
          region.scrollIntoView({block:'start'});
          return;
        }
        if (b.hasAttribute('data-m-losses')) {
          Object.assign(filter,{mode:'all',type:'preProfit',query:'',sort:''});
        } else if (b.dataset.mDemand) {
          Object.assign(filter,{mode:'all',sector:'',type:b.dataset.mDemand,query:'',sort:''});
          b.closest('details').open=false;
        } else if (b.dataset.mSector) {
          Object.assign(filter,{mode:b.dataset.mTarget,sector:b.dataset.mSector,type:'',query:'',sort:''});
          b.closest('details').open=false;
        } else if (b.dataset.mMode) Object.assign(filter,{mode:b.dataset.mMode,type:'',query:''});
        else if (b.hasAttribute('data-m-more')) Object.assign(filter,{mode:({early:'change',change:'early',room:'sustained',sustained:'room'})[filter.mode],type:''});
        else if (b.hasAttribute('data-m-reset')) {
          Object.assign(filter,{query:'',sector:'',type:'',sort:''});
          if (b.closest('.mk-empty')) filter.mode='all';
        } else return;
        offset=0;sync();
        if (b.dataset.mSector || b.dataset.mDemand) {
          host.querySelector(b.dataset.mDemand?'[data-m-field="type"]':'[data-m-field="sector"]').focus({preventScroll:true});
          host.querySelector('.mk-heading').scrollIntoView({block:'start'});
        }
        if (b.hasAttribute('data-m-more')) host.querySelector('[data-m-more]')?.focus({preventScroll:true});
        if (b.hasAttribute('data-m-losses')) host.querySelector('[data-m-field=type]')?.focus({preventScroll:true});
        if (b.hasAttribute('data-m-reset')) host.querySelector('input').focus({preventScroll:true});
      };
      host.querySelector('[data-m-rules]').innerHTML=rules(m,book);
      sync();
      if (valid(backTo)) {
        const target=region.querySelector('[data-m-ticker="'+backTo+'"]');
        if (target) { target.focus({preventScroll:true});target.scrollIntoView({block:'nearest'}); }
        backTo='';
      }
    }
    function line(r,mine) {
      const gap=showGrowth(r).gap;
      const losses=MarketRecovery.member(r,filter.type);
      const growth=['room','sustained'].includes(filter.mode),s=r.scale;
      const label=r.reason==='discrepancy'?'금액 불일치':r.attention?.length?'공시 점검':r.partial?pick({noSales:'매출 미확인',outlay:'지출 점검',annualQuarter:'주식 수 보류'},r.partial,'비교 보류'):growth?(r.step==='pass'?(r.startLoss?'적자·손익분기':'흑자'):pick(steps,r.step)):
        losses?MarketRecovery.label(r):filter.type==='union'?lists(r):filter.mode==='all' || filter.mode==='saved'?pick(statuses,r.status):describe(r);
      const price=unsafe(r)?'–':times(r.pe);
      return `<a class="mk-line mk-cols" href="${link(r.t)}${data.marketResearch?.business?'/'+r.cik+'/sic':''}" data-m-ticker="${esc(r.t)}">
        <span class="mk-symbol"><span><b>${esc(r.t)}</b>${mine.has(r.t)?icon('star',14):''}<span class="mk-company">${esc(r.name)}</span></span>
          <small>${esc(r.reason==='mixed'?'혼합 업종':r.industry)} · ${esc(label)}</small></span>
        <span class="mk-measure">${delta(r.growth)}<small>${r.family==='business'?'매출':r.family==='finance'?'순이익':'리츠 순이익'}</small></span>
        ${losses?`<span class="mk-peer">${times(r.ps)} <small>/ ${times(r.recovery.peer)}</small></span>
        <span class="mk-measure">${points(r.recovery.improvement)}</span>`:growth?`<span class="mk-peer">${MarketCompany.price(s?.need)}</span>
        <span class="mk-measure">${num(s?.reached)?count(s.reached)+' / '+count(s.known):'–'}</span>`:
          `<span class="mk-peer">${price} <small>${price!=='–'?' / '+times(r.peer?.pe):''}</small></span>
          <span class="mk-measure ${gap>=0&&num(gap)?'mk-positive':''}">${points(gap)}</span>`}
        <span class="mk-score">${num(displayScore(r))?Math.round(r.score):'–'}</span>${icon('right',16)}</a>`;
    }
    function rules(m,book) {
      const reasons=Object.entries(m.waiting||{}).sort((a,b)=>b[1]-a[1]).map(([k,v])=>
        `<li><b>${count(v)}곳</b> ${pick(MarketScreen.reasons,k)}</li>`).join('');
      const excluded=Object.values(book.excluded||{}).reduce((n,v)=>n+v,0);
      return `<details class="od-pane mk-block mk-rules"><summary>어떻게 골랐나요</summary>
        <h3>가격과 성장의 차이</h3>
        <p>매출이나 금융사 순이익이 최근 분기에 8% 이상, 주당으로는 5% 이상 늘고 직전 분기에도 줄지 않은 기업을 찾습니다. 동종 흑자 기업의 PER보다 10% 이상 싸거나, PER 할증이 10% 이내이면서 다른 가격 조건도 만족해야 합니다.</p>
        <p>분기 성장과 최근 4분기 추세를 동종 기업의 성장률 쪽으로 낮추거나 높입니다. 이익률과 주식 수가 바뀌는 효과까지 반영해 연 15% 수익에 필요한 3년 성장과 비교합니다. 일반 기업은 영업이익과 잉여현금 흑자, 금융은 자기자본이익률과 자본 비중을 봅니다.</p>
        <h3>별도로 검증 중인 두 목록</h3>
        <p>연속 성장은 최근·직전 분기에 전년 대비 15%·10% 이상 성장하고 주당 10% 이상, 희석 10% 이하여야 합니다. 영업흑자 또는 이익률 3%p 개선, 금융은 자본 유지와 수익성을 봅니다. 현금·부채 위험을 거르고 비슷했던 과거 기업이 필요한 순이익을 얼마나 자주 냈는지 봅니다. 확인한 사례의 3분의 1 이상, 미확인을 포함한 전체의 4분의 1 이상이 달성한 경우를 추립니다.</p>
        <p>실적 전환은 반등·적자 개선·감소 폭 축소·성장 가속·금융 자본 성장을 따로 찾습니다. 가격 조건은 매출 배수 또는 금융 PBR이 동종 중앙값 이하거나 일반 기업의 현금 수익률이 1%p 이상 높은 경우입니다. 추가로 현금·희석 위험을 점검합니다. 두 목록은 겹칠 수 있습니다.</p>
        <p>성장과 가격은 각 20, 산업과 경쟁력은 각 15, 재무와 자본 배분은 각 10의 비중입니다. 확인한 항목으로 환산한 점수 60점 이상, 자료 확인 비중 70% 이상이 저평가 조건입니다. 경영진과 주문은 시점별 기록이 부족해 별도 근거로 표시합니다.</p>
        <h3>자료 범위와 제한</h3>
        <p>미국 10-Q·10-K를 제출하고 종목 코드가 있는 기업을 조사합니다. ${count(excluded)}곳은 오래된 자료 또는 발행사·결산 대조 등의 문제로 조사표에서 제외했습니다. 산업별 모든 상장사를 다룬다는 뜻은 아닙니다.</p>
        <p>재무 자료 ${iso(book.accounts)} · 가격 ${iso(book.asof)} · ${count(m.priced)}곳 가격 연결. 시가총액은 종가와 최근 분기 가중평균 희석주식 수로 근사합니다. 동종 비교는 기업을 뺀 같은 SIC 4~2자리 중 5곳 이상인 집단을 씁니다.</p>
        <ul>${reasons}</ul>
        <div class="mk-tools"><a class="ui-link" href="https://github.com/loosygoosie/sec-dataset" target="_blank" rel="noopener noreferrer">SEC 공시 재가공 ↗</a>
        <a class="ui-link" href="https://github.com/thecaliskan/stock-data" target="_blank" rel="noopener noreferrer">일별 종가 ↗</a>
        <a class="ui-link" href="https://github.com/iamping/us-stock-data" target="_blank" rel="noopener noreferrer">가격 대조 ↗</a>
        <a class="ui-link" href="https://github.com/fcesterbics/Data_Stock" target="_blank" rel="noopener noreferrer">선행 PER 대조 ↗</a>
        <a class="ui-link" href="${study}">과거 성과 보기</a></div></details>`;
    }

    async function mount(d,history) {
      const host=document.getElementById('mk');
      data=d;
      selectedT='';
      if (!host) return;
      const parts=location.hash.split('/').slice(3);
      const m=d.marketResearch || {};
      const retry=()=>{memo.clear();mount(d,history);};
      const u={esc,csvBtn,icon,saved,toggle,request,today,store};
      try {
        if (history) {
          if (parts[0]==='business') {
            await BusinessStudy.mount(host,m,parts[1],u);
            return;
          }
          await MarketValidation.mount(host,m,parts[0],u);
          return;
        }
        if (!m.digest) {issue(host,retry);return;}
        const key='market-'+m.digest;
        for (const k of memo.keys()) if (k.startsWith('market-') && k!==key && !k.startsWith(key+'/')) memo.delete(k);
        const book=await request(m.buckets?'data/market-list.json':'data/market-research.json',key);
        if (!host.isConnected) return;
        if (!current(book,m)) {memo.delete(key);issue(host,retry);return;}
        if (parts[0]==='company') {
          const t=parts[1];
          if (!valid(t)||!Object.hasOwn(book.rows,t)||(parts[2] && String(book.rows[t].cik)!==parts[2])) {
            host.innerHTML=`<div class="od-pane mk-block"><p>현재 대조한 기업 목록에 없는 종목입니다.</p>
              <a class="ui-link" href="${base}">발굴 목록으로</a></div>`;
            return;
          }
          let row=book.rows[t];
          if (m.buckets) {
            const bucket=String(row.cik%m.buckets).padStart(2,'0');
            const part=await request('data/market-detail-'+bucket+'.json',key+'/'+bucket);
            if (!host.isConnected) return;
            row=detail(part,book,t);
            const keys=[...memo.keys()].filter(k=>k.startsWith(key+'/'));
            while (keys.length>5) memo.delete(keys.shift());
          }
          selectedT=t;
          const modern=!!m.business&&parts[3]!=='sic';
          MarketCompany.mount(host,row,book,d,{...u,modern,back:modern?business.back():m.business?BusinessScreen.legacy:base});
        } else if (m.business && parts[0]!=='sic') business.mount(host,book,d,parts[0]==='line'?parts[1]:'');
        else lookup(host,book,m);
      } catch (error) {
        if (host.isConnected) {
          console.warn('전 산업 분석 표시 실패',error.message);
          issue(host,retry);
        }
      }
    }
    const updates=m=>(m?.businessChanges?.length?BusinessStudy.alert(m,store):'')+
      (m?.events?.length?MarketValidation.alert(m,store):'');
    return {header,panel,mount,updates,visibleTicker:()=>document.getElementById('mk')?selectedT:''};
  }
  return {base,study,link,current,detail,valid,select,coverage,statuses,tags,flags,reasons,moves,phases,steps,cycles,flowType,flowFilters,num,count,percent,delta,points,times,iso,pick,unsafe,baseCase,create};
})();
if (typeof module!=='undefined') module.exports=MarketScreen;
