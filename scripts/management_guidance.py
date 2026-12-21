"""Strict extraction of USD revenue ranges from issuer-specific 8-K exhibits.

These are disclosure templates, not a free-form search for any two numbers.
Quarter/year, consolidated scope, unit, dates and source are mandatory.
"""
import calendar
from datetime import date, timedelta
from decimal import Decimal
import re

ISSUERS = {
    # CIK, fiscal year-end month. Special 52/53-week calendars are handled below.
    "PLTR": (1321655, 12), "NVDA": (1045810, 1), "RKLB": (1819994, 12), "AMD": (2488, 12),
    "NET": (1477333, 12), "FTNT": (1262039, 12), "PANW": (1327567, 7), "DDOG": (1561550, 12),
    "OKTA": (1660134, 1), "HUBS": (1404655, 12), "ZS": (1713683, 7), "SNDK": (2023554, 6),
    "ALAB": (1736297, 12), "MDB": (1441816, 1), "NTRA": (1604821, 12), "CRWV": (1769628, 12),
    "AMZN": (1018724, 12), "META": (1326801, 12), "ANET": (1596532, 12), "ABNB": (1559720, 12),
    "PINS": (1506293, 12), "RDDT": (1713445, 12), "INTC": (50863, 12), "CSCO": (858877, 7),
    "TEAM": (1650372, 6), "VRT": (1674101, 12), "VEEV": (1393052, 1), "GDDY": (1609711, 12),
    "AMGN": (318154, 12), "RBRK": (1943896, 1), "ZM": (1585521, 1), "MPWR": (1280452, 12),
    "CRDO": (1807794, 4), "ADBE": (796343, 11),
}
ORDINALS = ["first", "second", "third", "fourth"]
Q = r"(?P<quarter>first|second|third|fourth)"
Y = r"(?P<year>20[0-9]{2})"
MONTH = r"(?P<closing>[A-Za-z]+ [0-9]{1,2})"
N = r"[0-9]+(?:\.[0-9]+)?"
RANGE = re.compile(rf"\$({N})(?: (million|billion))? (?:and|to|[-–—]) \$({N}) (million|billion)\b", re.I)
POINT = re.compile(rf"\$({N}) billion,? plus or minus (?:({N})%|\$({N}) million)", re.I)
QUARTER = {
    "NVDA": rf"outlook for the {Q} quarter of fiscal {Y}(?:, which includes an additional week,)? is as follows: •Revenue is expected to be ",
    "AMD": rf"For the {Q} quarter of {Y}, AMD expects revenue to be approximately ",
    "PLTR": rf"For Q(?P<q>[1-4]) {Y}, we expect: •Revenue of between ",
    "RKLB": rf"For the {Q} quarter (?:of )?{Y}, Rocket Lab expects: •Revenue between ",
    "DDOG": rf"{Q} Quarter {Y} Outlook: •Revenue between ",
    "HUBS": rf"{Q} Quarter {Y}: •Total revenue is expected to be in the range of ",
    "ALAB": rf"{Q} Quarter (?:of )?Fiscal {Y} Financial Outlook [^•]{{0,240}}•Revenue within a range of ",
    "MDB": rf"financial guidance for the {Q} quarter fiscal {Y}\. Revenues are expected to be in the range of: (?:\| )?",
    "SNDK": rf"Business Outlook for Fiscal {Q} Quarter of {Y} (?P<head>.{{1,140}}?)Revenue(?: \(\$(?P<scale>[BM])\))? (?:\| )?",
    "AMZN": rf"{Q} Quarter {Y} Guidance •Net sales are expected to be between ",
    "META": rf"We expect {Q} quarter {Y} total revenue to be in the range of ",
    "ANET": rf"For the {Q} quarter of {Y}, we expect: •Revenue (?:between|of) ",
    "ABNB": rf"(?:For )?Q(?P<q>[1-4]) {Y}(?:,| ¦) we expect to (?:deliver|generate) revenue of ",
    "PINS": rf"For Q(?P<q>[1-4]) {Y}, we expect revenue to be in the range of ",
    "RDDT": rf"In the {Q} quarter of {Y}, we estimate: •Revenue in the range of ",
    "INTC": rf"Q(?P<q>[1-4]) {Y} (?:\| )?GAAP\*? (?:\| )?Non-GAAP\*? Revenue (?:\| )?",
    "CSCO": rf"•Q(?P<q>[1-4]) FY {Y} Guidance(?: \(1\))?: •Revenue: ",
    "TEAM": rf"{Q} Quarter Fiscal Year {Y}: •Total revenue is expected to be in the range of ",
    "VRT": rf"{Q} Quarter {Y} Guidance(?:\(\d\)){{0,2}} Net sales \| ",
    "VEEV": rf"guidance for its fiscal {Q} quarter ending {MONTH}, {Y} as follows: •Total revenues between ",
    "GDDY": rf"For the {Q} quarter ending {MONTH}, {Y}, GoDaddy expects total revenue in the range of ",
    "RBRK": rf"{Q} Quarter Fiscal {Y} Outlook: •Revenue of ",
    "ZM": rf"{Q} Quarter Fiscal Year {Y}: Total revenue is expected to be between ",
    "MPWR": rf"{Q} quarter (?:ending {MONTH}, {Y}:|of (?P<fy>20\d\d) ending (?P<close>[A-Za-z]+ \d\d?), we are forecasting:) •Revenue in the range of ",
    "CRDO": rf"{Q} Quarter of Fiscal (?:Year )?{Y} Financial Outlook •Revenue is expected to be between ",
    "ADBE": rf"{Q} quarter (?:fiscal year |FY){Y} targets(?:, which assumes current macroeconomic conditions)?[12]?: Total revenue (?:\| )?",
}
YEAR = {
    "PLTR": rf"For full year {Y}(?:, we expect: •Revenue of between|: •We are (?:raising|lowering|maintaining) our revenue guidance to between) ",
    "DDOG": rf"(?:Full|Fiscal) Year {Y} Outlook: •Revenue between ",
    "HUBS": rf"Full Year {Y}: •Total revenue is expected to be in the range of ",
    "MDB": rf"financial guidance for the full year fiscal {Y}\. Revenues are expected to be in the range of: (?:\| )?",
    "NTRA": rf"Natera anticipates {Y} total revenue of ",
    "CRWV": rf"full year {Y} revenue guidance to a range of ",
    "CSCO": rf"•FY {Y} Guidance(?: \(1\))?: •Revenue: ",
    "VRT": rf"(?<!Previous )Full Year {Y} Guidance(?:\(\d\)){{0,2}} Net sales \| ",
    "VEEV": rf"guidance for its fiscal year ending {MONTH}, {Y} as follows: •Total revenues between ",
    "AMGN": rf"For the full year {Y}, the Company (?:now )?expects: •Total revenues in the range of ",
    "RBRK": rf"Full (?:Fiscal )?Year {Y} Outlook: •Subscription ARR between [^•]{{1,80}}•Revenue of ",
    "ZM": rf"Full Fiscal Year {Y}: Total revenue is expected to be between ",
    "ADBE": rf"(?:Adobe[’']s fiscal year |Adobe[’']s FY){Y} targets(?:, which assumes current macroeconomic conditions)?[12]?: Total revenue (?:\| )?",
}
for ticker, subject, line in [
    ("FTNT", "Fortinet currently expects", "Revenue in the range of"),
    ("NET", "we expect", "Total revenue of"),
    ("PANW", "we expect", "Total revenue in the range of"),
    ("OKTA", r"the Company (?:now )?expects", "Total revenue of"),
    ("ZS", r"(?:the Company|we) (?:now )?expects?", r"Revenue of(?: approximately)?"),
]:
    # ARR, deferred revenue, RPO or billings can precede total revenue in this list.
    skip = (r"(?:•(?:Next-Generation Security ARR|Annual Recurring Revenue|ARR|Remaining performance "
            r"obligations?|Total billings|Billings) [^•]{1,150}){0,3}")
    after = rf", {subject}: {skip}•{line} "
    QUARTER[ticker] = rf"For the (?:fiscal )?{Q} quarter (?:of )?(?:fiscal )?{Y}"+after
    YEAR[ticker] = rf"For the (?:full year (?:of )?fiscal|fiscal year|full year) {Y}"+after


def fiscal_end(ticker, year, q):
    if ticker in ("AMD", "INTC", "NVDA", "SNDK", "CSCO", "CRDO", "ADBE"):
        def fy(y):
            # Last specified weekday on or before each issuer's fiscal boundary.
            month, day, weekday = {"SNDK": (7, 3, 4), "CSCO": (7, 31, 5), "CRDO": (5, 3, 5),
                                   "ADBE": (12, 3, 4), "NVDA": (1, 31, 6)}.get(ticker, (12, 31, 5))
            end = date(y, month, day)
            return end-timedelta(days=(end.weekday()-weekday)%7)
        # SanDisk FY26 and Credo FY25 have their long quarter first.
        if ticker in ("SNDK", "CRDO"):
            return fy(year)-timedelta(weeks=13*(4-q))
        return fy(year) if q == 4 else fy(year-1)+timedelta(weeks=13*q)
    month = ISSUERS[ticker][1]-3*(4-q)
    if month <= 0:
        year, month = year-1, month+12
    return date(year, month, calendar.monthrange(year, month)[1])


def values(ticker, match, rest):
    if ticker in ("NVDA", "AMD"):
        m = POINT.match(rest)
        if not m:
            return
        center = Decimal(m[1])*1000
        delta = Decimal(m[3]) if m[3] else center*Decimal(m[2])/100
        if 0 < delta < center:
            return center-delta, center+delta
    elif ticker == "SNDK":
        scale = match["scale"] or ("M" if "in millions" in match["head"].lower() else "")
        m = re.match(rf"\$({N}) (?:-|to) \$({N})(?![0-9.])", rest)
        if m and scale:
            unit = 1000 if scale.upper() == "B" else 1
            return Decimal(m[1])*unit, Decimal(m[2])*unit
    elif ticker == "VRT":
        m = re.match(rf"\$({N})M [-–—] \$({N})M\b", rest, re.I)
        if m:
            return Decimal(m[1]), Decimal(m[2])
    elif ticker in ("META", "ANET", "INTC") and (m := re.match(rf"\$({N})[-–—]\$?({N}) billion\b", rest, re.I)):
        return Decimal(m[1])*1000, Decimal(m[2])*1000
    elif m := RANGE.match(rest):
        if not m[2] or m[2].lower() == m[4].lower():
            unit = 1000 if m[4].lower() == "billion" else 1
            return Decimal(m[1])*unit, Decimal(m[3])*unit


def sec_link(cik, url):
    return isinstance(url, str) and bool(re.fullmatch(
        rf"https://www\.sec\.gov/Archives/edgar/data/{cik}/[0-9]{{18}}/[A-Za-z0-9_-][A-Za-z0-9_.-]*\.html?", url))


def extract(ticker, cik, filed, url, text):
    if (ticker not in ISSUERS or ISSUERS[ticker][0] != cik or not sec_link(cik, url)
            or not isinstance(text, str) or not isinstance(filed, str)):
        return []
    try:
        issued = date.fromisoformat(filed)
    except ValueError:
        return []
    if str(issued) != filed:
        return []
    body = " ".join(text.split())
    body = re.sub(r"(?<=\d),(?=\d{3}M?\b)", "", body)
    body = re.sub(r"[•◦●▪]\s*", "•", body)
    found = {}
    if ticker == "MDB":
        # Earlier exhibits printed two columns under one heading. One
        # filing disagrees with itself about the quarter. Skip both columns.
        heading = rf"{Q} Quarter Fiscal {Y} Full Year Fiscal (?P=year) Revenue \| "
        for m in re.finditer(heading, body, flags=re.I):
            intro = body[max(0, m.start()-550):m.start()]
            if not re.search(rf"guidance for the {m['quarter']} quarter and full year fiscal {m['year']}\b", intro, re.I):
                continue
            a = RANGE.match(body, m.end())
            if not a or body[a.end():a.end()+3] != " | ":
                continue
            for kind, q, start in (("quarter", ORDINALS.index(m["quarter"].lower())+1, m.end()),
                                   ("year", 4, a.end()+3)):
                end = fiscal_end(ticker, int(m["year"]), q)
                values_found = values(ticker, m, body[start:start+100])
                if (values_found and 0 < values_found[0] < values_found[1] < 10**7
                        and 1 <= (end-issued).days <= (450 if kind == "year" else 180)):
                    found.setdefault((kind, str(end)), set()).add(tuple(map(float, values_found)))
    for kind, patterns in (("quarter", QUARTER), ("year", YEAR)):
        if ticker not in patterns:
            continue
        for m in re.finditer(patterns[ticker], body, flags=re.I):
            if not (pair := values(ticker, m, body[m.end():m.end()+120])):
                continue
            low, high = pair
            fields = m.groupdict()
            q = 4 if kind == "year" else int(m["q"]) if fields.get("q") else ORDINALS.index(m["quarter"].lower())+1
            year = int(fields.get("year") or fields["fy"])
            closing = fields.get("closing") or fields.get("close")
            if closing:
                # The explicit calendar year in "quarter ending" can differ
                # from the fiscal year, e.g. April is Q1 of the next Veeva FY.
                matches = [fiscal_end(ticker, y, q) for y in (year, year+1)]
                exact = [d for d in matches if d.year == year and
                         f"{calendar.month_name[d.month]} {d.day}".lower() == closing.lower()]
                if len(exact) != 1:
                    continue
                end = exact[0]
            else:
                end = fiscal_end(ticker, year, q)
            if not 1 <= (end-issued).days <= (450 if kind == "year" else 180):
                continue
            if 0 < low < high < 10**7:
                found.setdefault((kind, str(end)), set()).add((float(low), float(high)))
    return [(kind, [filed, end, *next(iter(pairs)), url]) for (kind, end), pairs in found.items() if len(pairs) == 1]


def exhibit_text(release):
    """The watch feed can join earnings slides to the primary press release."""
    text = release.get("text") or ""
    files = release.get("files") or []
    if files:
        if files[0] != release.get("url") or not text.startswith(f"=== {files[0].split('/')[-1]} ==="):
            return ""
    return text.split("\n=== ", 1)[0]


def latest(ticker, company):
    release = company.get("release") or {}
    issued, url = release.get("date"), release.get("url")
    if (not issued or not isinstance(url, str) or company.get("currency") != "USD"
            or not re.fullmatch(r"[0-9]{10}-[0-9]{2}-[0-9]{6}", str(release.get("acc")))
            or "/"+release["acc"].replace("-", "")+"/" not in url):
        return []
    return extract(ticker, company.get("cik"), issued, url, exhibit_text(release))
