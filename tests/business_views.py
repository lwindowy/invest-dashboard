"""Optional offline test for every business and legacy issuer on a Pages copy.

python tests/business_views.py --data site/data [--chromium /usr/bin/chromium]
"""

import argparse
from pathlib import Path

from browser_smoke import Snapshot
from playwright.sync_api import sync_playwright

# Mount into a detached node, one issuer at a time. The PC and phone layout,
# navigation, actual downloads and interactions are covered by browser_smoke.
RENDER = r"""async () => {
  const read=async name=>{
    const response=await fetch('data/'+name+'.json');
    if (!response.ok) throw Error('Missing '+name);
    return response.json();
  };
  const d=await read('dashboard'),book=await read('market-list'),m=d.marketResearch;
  if (!m.business || !MarketScreen.current(book,m)) throw Error('Inconsistent business snapshot');
  const host=document.createElement('div'),seen=new Set();
  let cases=0,files=0;
  const esc=x=>String(x??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;');
  const csvBtn=(id,head,rows)=>{
    if (rows.some(r=>r.length!==head.length)) throw Error('Inconsistent CSV columns in '+id);
    files++;
    return '';
  };
  const options={esc,icon:()=>'',saved:()=>[],toggle:()=>null,csvBtn};
  for (let i=0;i<m.buckets;i++) {
    // Small offline fixtures need not fill every bucket.
    if (!Object.values(book.rows).some(x=>x.cik%m.buckets===i)) continue;
    const chunk=await read('market-detail-'+String(i).padStart(2,'0'));
    for (const t of Object.keys(chunk.rows)) {
      const r=MarketScreen.detail(chunk,book,t);
      if (seen.has(r.cik)) throw Error('Duplicate issuer '+t);
      seen.add(r.cik);
      for (const modern of [true,false]) {
        try {
          host.replaceChildren();
          MarketCompany.mount(host,r,book,d,{...options,modern});
          if (!host.querySelector('.mk-issuer') || !host.querySelector('[data-m-save]'))
            throw Error('Missing detail or save action');
          if (/\b(?:undefined|NaN|Infinity|Invalid Date)\b|\[object Object\]|null%/.test(host.textContent))
            throw Error('Invalid displayed value');
          if (modern && (!host.querySelector('[data-bs-checks]') || !host.querySelector('.bs-context') ||
              host.querySelectorAll('.bs-pass').length!==BusinessScreen.memberships(book.rows[t]).length))
            throw Error('Membership differs from index');
          cases++;
        } catch (e) {
          throw Error(t+' ('+(modern?'business':'SIC')+'): '+e.message);
        }
      }
    }
  }
  return {issuers:seen.size,cases,files};
}"""


def check(data, chromium):
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=chromium)
        try:
            snap = Snapshot(browser, data, 390)
            snap.visit("opportunities/review/market", "[data-bs-count]")
            result = snap.page.evaluate(RENDER)
            snap.check()
            total = snap.data["marketResearch"]["total"]
            assert result["issuers"] == total and result["cases"] == total * 2, result
            print(f"상세 화면 {total * 2:,}개 · CSV 열 검사 {result['files']:,}개 통과")
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--chromium")
    check(**vars(parser.parse_args()))
