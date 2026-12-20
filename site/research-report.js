'use strict';
// Export only public evidence panels and the selected scenario. No local storage or dashboard payload.
const ResearchReport = (() => {
  const elements=new Set('P BR SMALL B STRONG EM SPAN H4 H5 DL DT DD DIV SECTION TABLE CAPTION THEAD TBODY TR TH TD A LABEL OUTPUT UL LI'.split(' '));
  const styles=new Set('ig-tags ig-tag ig-stats rb-thesis rb-state ig-warning ig-box ig-dl rb-box rb-bar rb-proof ig-controls rs-head rs-common rs-status rs-values rs-input rs-test'.split(' '));
  const css=`
    *{box-sizing:border-box}
    body{background:#eef1f5;margin:0;color:#192D43;font:15px/1.72 system-ui,-apple-system,"Apple SD Gothic Neo","Malgun Gothic","Noto Sans CJK KR",sans-serif;word-break:keep-all;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
    article{max-width:890px;background:white;padding:clamp(16px,5vw,66px);margin:auto}
    header{border-top:5px solid #2456b9;padding-top:15px}
    .kicker{color:#27509b;font-weight:740;letter-spacing:.04em;font-size:13px}
    h1,h2,h3,h4,h5,p{margin:0 0 .65em}
    h1{font-size:clamp(24px,4vw,33px);line-height:1.26;margin:8px 0 12px}
    h2{margin-top:36px;padding:14px 0 8px;border-top:2px solid #213b62;font-size:21px}
    h3,h4,h5{font-size:16px;margin-top:22px}
    h2 span,h3 span{display:inline-block;color:#526784;font-size:.74em;font-weight:500;margin-left:8px}
    small{color:#4a617f;display:block;margin:6px 0 12px}
    a{color:#194aa0;text-underline-offset:3px}
    .ig-tag{display:inline-block;padding:3px 8px;background:#e6edfe;color:#264a8e;border-radius:5px;margin-right:5px}
    .ig-tags,footer{font-size:.91em}
    .ig-warning,.notice{color:#734100;background:#ffefca;padding:10px 14px;margin:14px 0}
    .ig-box,.rb-box,.rb-thesis,.rs-test,.rs-status{border-left:3px solid #3463bc;padding:12px 15px;background:#f1f5fc;margin:15px 0}
    .ig-box h4{margin-top:0}
    .ig-box p:last-child,.rb-box p:last-child{margin-bottom:0}
    .rb-state,.rb-bar label{display:block}
    .rb-bar,.rs-test>div, .rs-common label,.ig-controls label,.rs-head label{display:flex;justify-content:space-between;gap:16px}
    dl,.rs-common,.ig-controls{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:5px 18px;padding:12px 0;margin:0 0 13px}
    dl>div{display:flex;justify-content:space-between;align-items:center;gap:9px;border-bottom:1px solid #dfe6f0;padding:6px 0}
    dt{color:#415773;font-size:.92em}
    dd{margin:0;font-weight:720;text-align:right}
    .ig-stats{grid-template-columns:repeat(4,minmax(0,1fr));margin:10px 0}
    .ig-stats>div{display:block}
    .ig-stats dd{font-size:21px;text-align:left}
    table{width:100%;margin:14px 0 18px;border-collapse:collapse;table-layout:fixed;font-size:.92em}
    caption{text-align:left;color:#486182;font-size:.95em;margin-bottom:5px}
    th,td{padding:7px 5px;border-bottom:1px solid #dce4f0;text-align:right}
    th:first-child,td:first-child{text-align:left}
    thead{background:#eaf1fb;color:#294568}
    footer{border-top:1px solid #bdcada;padding-top:14px;margin-top:25px;color:#3d5475}
    @media screen and (max-width:620px){
      body{font-size:14px}table{font-size:12px}th,td{padding:6px 2px}
      dl,.rs-common,.ig-controls{grid-template-columns:1fr}.ig-stats{grid-template-columns:repeat(2,minmax(0,1fr))}
    }
    @page{size:A4;margin:15mm;@bottom-right{content:counter(page) " / " counter(pages);color:#526784;font:9pt sans-serif}}
    @media print{
      body{background:white;font-size:10pt;line-height:1.5;-webkit-print-color-adjust:exact;print-color-adjust:exact}
      article{padding:0;max-width:none}h2{font-size:15pt;margin-top:20px}h3,h4,h5{font-size:11pt}
      h1,h2,h3,h4,h5,caption,thead{break-after:avoid}
      tr,dl,.ig-stats,.ig-box,.rs-test,table,.rb-box,p,footer,small{break-inside:avoid}
      div:has(>.rs-values){break-inside:avoid;break-after:avoid}
      div:has(>.rs-input):has(>.rb-box){break-inside:avoid}
      .rs-head:has(+div>.rb-box){break-after:avoid}
      .rs-test,article>section:last-of-type,article>section:last-of-type>small:last-child{break-after:avoid}
      footer{break-before:avoid;margin-top:16px;padding-top:10px}
      dl{padding:7px 0;margin-bottom:10px}
      dl>div{padding:5px 0}
      th,td{padding:4px}
      .screen{display:none}
    }`;

  function build(host,r,g,q) {
    const doc=document.implementation.createHTMLDocument(`${r.t} 기업 분석 · ${g.day}`);
    doc.documentElement.lang='ko';
    doc.head.innerHTML=`<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
      <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">`;
    doc.title=`${r.t} 기업 분석 · ${g.day}`;
    const add=(parent,tag,text,cls)=>{
      const e=doc.createElement(tag);
      if (text!==undefined) e.textContent=text;
      if (cls) e.className=cls;
      parent.append(e);
      return e;
    };
    const ticker=r.t.replace(/[^A-Za-z0-9.-]/g,'');
    add(doc.head,'style',css+`@page{@bottom-left{content:"${ticker}    /    ${String(g.day).replace(/[^0-9-]/g,'')}";color:#526784;font:9pt sans-serif}}`);
    const page=add(doc.body,'article');
    const top=add(page,'header');
    add(top,'div','산업별 가치와 성장　 /　 기업 분석','kicker');
    add(top,'h1',host.querySelector('#ig-title').textContent.trim());
    add(top,'p',`${r.value.group || r.industry}　·　${r.end} 종료 분기　·　CIK ${r.cik}`);
    add(top,'small',`계산일 ${g.day}　·　SEC 수집 ${g.fetched || '미확인'}　·　시세 ${q.asof || '미확인'}`);
    if (!g.fresh) add(top,'div','SEC 최신 수집이 완료되지 않아 신규 판정을 보류한 자료입니다.','notice');

    function copy(node,parent) {
      if (node.nodeType===Node.TEXT_NODE) {
        parent.append(doc.createTextNode(node.data));
        return;
      }
      if (node.nodeType!==Node.ELEMENT_NODE ||
          node.matches('[hidden],.ig-personal,[data-ig-private],[data-rs-csv],[data-rs-hint],form,textarea,button')) return;
      if (node.matches('input[type=number]')) {
        add(parent,'b',node.validity.valid && Number.isFinite(node.valueAsNumber)?node.value:'미확인');
        return;
      }
      if (node.matches('select')) {
        add(parent,'b',node.selectedOptions[0]?.textContent||'미확인');
        return;
      }
      let tag=node.tagName;
      if (tag==='DETAILS') tag='SECTION';
      else if (tag==='SUMMARY') tag=node.parentNode.matches('[data-lens],[data-rs-model]')?'H2':'H3';
      else if (!elements.has(tag)) return;
      const cls=Array.from(node.classList).filter(k=>styles.has(k)).join(' ');
      const element=add(parent,tag,undefined,cls);
      if (tag==='A' && !/^https:\/\//i.test(node.getAttribute('href')||'')) {
        element.remove();
        return;
      }
      if (tag==='A') {
        element.href=node.href;
        element.rel='noreferrer noopener';
        element.target='_blank';
      }
      if (tag==='TH' && ['row','col'].includes(node.scope)) element.scope=node.scope;
      for (const child of node.childNodes) copy(child,element);
    }
    for (const el of host.querySelectorAll(':scope > :is(.ig-tags,.ig-stats,.rb-thesis,.ig-warning,.ig-box,[data-ig-brief],.ig-caution,[data-lens],[data-rs-model])')) copy(el,page);
    if (page.querySelectorAll('h2').length!==7) throw Error('분석 항목 누락');
    const foot=add(page,'footer');
    add(foot,'p','자료가 없는 항목은 미확인으로 남깁니다. 할인과 성장 조건은 탐색용으로 정한 기준입니다. 시나리오는 저장 시점의 입력값으로 계산한 가정입니다. 매수나 매도 의견이 아닙니다.');
    add(foot,'p','원문은 본문 링크에서 확인할 수 있습니다. 브라우저의 인쇄 메뉴로 PDF를 저장할 수 있습니다.','screen');
    return '<!doctype html>\n'+doc.documentElement.outerHTML;
  }

  function bind(host,r,g,q) {
    const trigger=host.querySelector('[data-rb-report]');
    if (!trigger) return;
    const status=host.querySelector('[data-report-state]');
    trigger.onclick=()=>{
      try {
        const file=new Blob([build(host,r,g,q)],{type:'text/html;charset=utf-8'});
        const a=document.createElement('a');
        const url=URL.createObjectURL(file);
        a.href=url;
        a.download=`research-${r.t}-${g.day}.html`.replace(/[^0-9a-zA-Z_.-]+/g,'_');
        host.append(a);
        a.click();
        a.remove();
        setTimeout(()=>URL.revokeObjectURL(url),30000);
        status.textContent='보고서 파일 다운로드를 요청했습니다. 열어서 인쇄하면 PDF로 저장할 수 있습니다. 개인 일지와 보관 기록은 포함하지 않습니다.';
      } catch {
        status.textContent='보고서를 만들지 못했습니다. 화면을 새로 열어 일곱 항목이 있는지 확인하세요.';
      }
    };
  }
  return {bind};
})();
