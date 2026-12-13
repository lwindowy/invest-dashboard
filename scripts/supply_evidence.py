"""Collect short operating excerpts from already fetched SEC reports."""
import re
from urllib.parse import urljoin

MAKER = (r"\b(?:we (?:currently |also |design and |develop and )?(?:manufacture|produce|sell|supply|ship|provide)\b"
         r"|our [\w -]{1,55}manufacturing (?:line|facilit\w+)|our [\w -]{1,40}subsidiaries sell\b)")
EXPAND = r"\b(?:we (?:are investing|continue to expand|are expanding|have expanded|expanded)|expanding our)\b.{0,120}\bcapacity\b"
ORDER = (r"\b(?:purchase commitment with|orders? from (?:our )?customers?|customer purchase commitments?"
         r"|contract awarded to us|we (?:received|secured|won) (?:an? |new )?(?:purchase order|contract))\b")
RISK = r"\b(?:revenue (?:declined|decreased)|decreased demand|export (?:permits?|controls?|restrictions?)|unable to ship|order cancellations?|excess inventory|reduced sales|lower demand)\b"
UNCERTAIN = r"\b(?:no|not|never|without|cannot|ceased|stopped|discontinued|could|might|would|may|if|expect|intend|plan|plans|previously|historically|formerly|terminated|cancelled|canceled)\b|n['’]t\b"
RULES={"production":MAKER,"expansion":EXPAND,"orders":ORDER,"risk":RISK}

def extract(lines,raw,url):
    out={}
    for key,rule in RULES.items():
        matches=[]
        for line in lines:
            if not re.search(rule,line,re.I):
                continue
            if key!="risk" and re.search(UNCERTAIN,line,re.I):
                continue
            if key=="orders" and re.search(r"\b(?:vendors?|suppliers?|our purchase|we purchased|shares|securities|stock|cancel\w*|slowdown|declin\w*|loss|reduc\w*|delays?|past|decreas\w*)\b",line,re.I):
                continue
            matches.append(line)
        if key=="risk":
            matches.sort(key=lambda x:not re.search(r"revenue (?:declined|decreased)|unable to ship",x,re.I))
        out[key]=matches[:10]
    # Only accept an Exhibit 21 in this filing's own SEC directory.
    for href in re.findall(rb'href=["\x27]([^"\x27]+)["\x27]',raw,re.I):
        target=urljoin(url,href.decode("ascii","ignore"))
        if target.rsplit("/",1)[0]==url.rsplit("/",1)[0] and re.fullmatch(
                r"[\w.-]*(?:ex(?:hibit)?[-_.]?21|subsidiar)[\w.-]*\.html?",target.split("/")[-1],re.I):
            out["exhibit"]=target
            break
    return out
