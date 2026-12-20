// Prospective comparison only. This module has no path to the approval or alert feeds.
'use strict';
function signalStudyPanel(study, {esc, fmt, csvBtn}) {
  if (study?.version !== 1 || !study.stats?.groups) return '';
  const s = study.stats, entries = Object.entries(s.weeks);
  const percent = (n, d) => d ? fmt(n * 100 / d, 1) + '%' : '미산출';
  const names = {base:'기본 순서', execution:'실행 문장 있음', pool:'비교 대상 전체'};
  const groups = Object.keys(names).map(key => {
    const g = s.groups[key], missing = g.due - g.observed;
    const result = g.observed ? fmt(g.doubled)+'/'+fmt(g.observed)+'건 · '+percent(g.doubled, g.observed) :
      g.due ? '후속 매출 미확인' : '평가 대기';
    return '<section><b>'+names[key]+'</b><strong>'+result+'</strong><small>누적 '+fmt(g.count)+'건 · 1년 경과 '+fmt(g.due)+'건</small>'+
      (g.due ? '<small>후속 누락 '+fmt(missing)+'건 ('+percent(missing,g.due)+')'+
        (key !== 'pool' ? ' · 놓친 2배 성장 '+fmt(s.groups.pool.doubled-g.doubled)+'건' : '')+'</small>' : '')+'</section>';
  }).join('');
  const rows = [], recent = [];
  for (const [start, w] of entries) {
    const state = !w.closed ? '진행 중' : w.days === 7 ? '완료' : '불완전';
    const seen = new Set();
    for (let i = 0; i < 7; i++) {
      const day = new Date(Date.parse(start) + i * 86400000).toISOString().slice(0,10);
      if (day > study.asOf) break;
      const batch = study.days[day];
      const prefix = [start, state, day, batch ? batch.complete ? '확인' : '불완전' : '미확인', batch?.sector, batch?.reviewed];
      if (!batch?.eligible.length) rows.push([...prefix, ...Array(17).fill(null)]);
      for (const r of batch?.eligible || []) {
        const dup = r.cik != null && seen.has(r.cik);
        seen.add(r.cik);
        const label = r.execution == null ? '미확인' : r.execution ? '있음' : '찾지 못함';
        const pool = !dup && w.pool?.includes(r.acc);
        const outcome = pool && w.due <= study.asOf ? study.outcomes[r.acc] : null;
        const mark = key => pool ? w[key].includes(r.acc) ? '포함' : '제외' : null;
        rows.push([...prefix,r.ticker,r.cik,r.acc,r.status,r.end,r.tag,r.sales,r.filed,r.url,label,
          dup?'주간 중복':r.sales==null || r.execution==null?'자료 미확인':pool?'비교 대상':null,
          mark('base'), mark('execution'), w.due, outcome?.seen, outcome?.end, outcome?.sales]);
        if (start === entries.at(-1)[0] && recent.length < 4) {
          const link = /^https:\/\/www\.sec\.gov\/Archives\/edgar\/data\//.test(r.url) ?
            '<a href="'+esc(r.url)+'" target="_blank" rel="noopener noreferrer">'+esc(r.filed)+' 원문 ↗</a>' : '';
          recent.push('<li><b>'+esc(r.ticker)+'</b><span>실행 문장 '+label+(dup?' · 중복':'')+'</span>'+link+'</li>');
        }
      }
    }
  }
  const csv = rows.length ? csvBtn('signal-study',
    ['주 시작','주 상태','심사일','심사 상태','산업','미국 심사 수','종목','CIK','접수번호','심사','기준 분기말','매출 항목','기준 매출(USD)',
      '연차보고서 제출일','SEC 원문','실행 문장','비교 구분','기본 순서','실행 문장 있음','평가 시작일','후속 확인일','후속 분기말','후속 매출(USD)'],
    rows, 'signal_study') : '';
  const latest = entries.at(-1), n = s.eligible - s.duplicates;
  const progress = latest ? '<div class="study-current"><b>'+esc(latest[0])+' 시작 · '+fmt(latest[1].days)+'/7일 확인</b>'+
    '<p>미국 심사 '+fmt(latest[1].reviewed)+'건 중 정성·조건부 검토 '+fmt(latest[1].eligible)+'건 · 중복 '+fmt(latest[1].duplicates)+
    '건 · 근거 미확인 '+fmt(latest[1].unknown)+'건</p>'+
    (recent.length ? '<ul>'+recent.join('')+'</ul><small>이번 주 심사 순서로 최대 4건을 표시합니다. 전체 기록은 CSV에 있습니다.</small>' : '')+'</div>' : '';
  const firstDue = entries.find(([, w]) => w.pool?.length)?.[1].due;
  return '<details id="signal-study" class="study-panel"><summary>공시 문장과 1년 뒤 매출 비교 · '+fmt(s.complete)+'주 확보</summary>'+
    '<div class="card-head"><p>출시·납품·양산 등을 언급한 기업을 고르면 다음 해 같은 분기 매출이 2배가 된 비율이 달라질까요?</p>'+csv+'</div>'+
    '<div class="study-groups">'+groups+'</div>'+
    '<p>'+esc(study.asOf)+' 기준 · 7일 모두 확인한 주 '+fmt(s.complete)+'개 · 불완전 '+fmt(s.incomplete)+'주 제외 · 1년 경과 '+fmt(s.mature)+'주</p>'+
    (s.complete ? '<p>완료 주 미국 심사 '+fmt(s.reviewed)+'건 중 검토 대상 '+fmt(s.eligible)+'건 · 주간 중복 '+fmt(s.duplicates)+'건 · 기준 매출 또는 공시 미확인 '+
      fmt(s.unknown)+'건'+(n?' ('+percent(s.unknown,n)+')':'')+' · 두 방식 공통 '+fmt(s.overlap)+'건</p>' : '')+
    (!s.mature ? '<small>'+(firstDue?'첫 평가 가능일 '+esc(firstDue):'월~일을 모두 확인하고 해당 주가 끝나야 비교 대상이 정해집니다.')+
      ' 아직 성과를 판단할 수 없습니다.</small>' : '')+progress+
    '<details><summary>비교 방법과 한계</summary>'+
    '<p>미국 일일 심사에서 정성·조건부 검토 대상이 된 기업만 봅니다. 주마다 같은 발행사(CIK)의 첫 심사만 남기고 당시 매출이나 연차보고서 분석이 없으면 양쪽에서 제외합니다.</p>'+
    '<p>기본 방식은 심사 순서대로 최대 3곳, 다른 방식은 같은 순서에서 실행 문장을 찾은 최대 3곳입니다. 문장을 찾지 못해도 실제로 실행하지 않았다는 뜻은 아닙니다.</p>'+
    '<p>그 주 일요일에서 1년 뒤부터 같은 CIK·매출 항목의 분기말 차이 365일 ±10일인 첫 후속 매출을 비교합니다. 누락은 비율에서 제외합니다. 놓친 성장은 비교 대상 중 매출이 2배가 됐으나 해당 방식에 포함되지 않은 건입니다.</p>'+
    '<p>같은 기업이 다른 주에 반복될 수 있습니다. 전체 시장으로 일반화할 수 없으며, 실제 승인·주식 수익률과 별개인 연구 가설입니다.</p></details></details>';
}
if (typeof module !== 'undefined') module.exports = signalStudyPanel;
