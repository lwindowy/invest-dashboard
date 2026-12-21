/* Optional OpenDART observations. No browser requests or client credentials. */
function dartPanel(data, onlyTicker, {box, esc, fmt, csvBtn}) {
  const watched = (data.watchlist?.kr || []).filter(s =>
    (['005930.KS','000660.KS'].includes(s.ticker) || data.dart?.[s.ticker]) && (!onlyTicker || s.ticker===onlyTicker));
  if (!watched.length) return '';
  const title='국내 공시와 연결 실적 · DART';
  if (!data.dart) {
    return onlyTicker ? '' : box(title,
      '<p class="empty">공시 수집 대기 중입니다. OpenDART 키를 등록한 뒤 갱신하면 정기공시와 주요사항보고서를 볼 수 있습니다.</p>',
      '<a href="https://dart.fss.or.kr/" target="_blank" rel="noopener noreferrer">전자공시 직접 검색 ↗</a>');
  }
  function link(r) {
    return '<a href="https://dart.fss.or.kr/dsaf001/main.do?rcpNo='+encodeURIComponent(r.receipt)+
      '" target="_blank" rel="noopener noreferrer">'+esc(r.title)+' ↗</a>';
  }
  function items(list) {
    return list.map(r=>'<li><time>'+esc(r.date)+'</time>'+link(r)+'</li>').join('');
  }
  function annualTable(t, annual) {
    if (!annual) return '<p class="src">연결 손익 대기 · 최신 사업보고서와 같은 접수번호인 3개년 수치를 확인하지 못했습니다.</p>';
    const csv=csvBtn('dart-'+t,['회계연도','매출액(원)','영업이익(원)','당기순이익(원)','공시일','접수번호'],
      annual.rows.map(r=>[r.year,r.sales,r.operating,r.net,annual.date,annual.receipt]), t+'-dart');
    return '<div class="card-head"><h3>연결 손익 <small>억원</small></h3>'+csv+'</div>'+
      '<table><thead><tr><th>연도</th><th>매출</th><th>영업이익</th><th>순이익</th></tr></thead><tbody>'+
      annual.rows.map(r=>'<tr><th scope="row">'+esc(r.year)+'</th>'+
        [r.sales,r.operating,r.net].map(n=>'<td>'+fmt(n/1e8,0)+'</td>').join('')+'</tr>').join('')+
      '</tbody></table><small>'+link(annual)+' · '+esc(annual.date)+' 접수</small>';
  }
  const cards=watched.map(stock=>{
    const t=stock.ticker, info=data.dart[t];
    const name='<a href="#stocks/'+encodeURIComponent(t)+'">'+esc(stock.name)+'</a>';
    if (!info?.periodic?.length) return '<article><h3>'+name+'</h3><p class="empty">정기공시를 받지 못했습니다.</p></article>';
    const stamp=info.checked.slice(0,16).replace('T',' ');
    let material='<p class="src">주요사항보고서 확인 대기</p>';
    if (info.material) material=info.material.length ? '<ul>'+items(info.material)+'</ul>' : '<p class="src">해당 기간 공시 없음</p>';
    return '<article><div class="card-head"><h3>'+name+'</h3><small>'+
      (info.stale?'<strong>이전 자료 · </strong>':'')+esc(stamp)+' 기준</small></div>'+
      '<h4>정기공시</h4><ul>'+items(info.periodic.slice(0,2))+'</ul>'+
      (info.periodic.length>2 ? '<details><summary>이전 공시 '+(info.periodic.length-2)+'건</summary><ul>'+
        items(info.periodic.slice(2))+'</ul></details>' : '')+
      '<h4>주요사항보고서 · 기준일 포함 30일</h4>'+material+annualTable(t,info.annual)+'</article>';
  }).join('');
  return box(title,'<div class="dart-grid">'+cards+'</div>',
    '금융감독원 OpenDART · 한국 시간 기준입니다. 정정은 별도 공시로 표시합니다. 연결 손익은 한 사업보고서의 비교 수치를 억원 단위로 반올림했습니다. CSV에는 원 단위로 저장됩니다.');
}
