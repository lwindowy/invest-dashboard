"""Extract reviewable filing evidence. No quality score or investment verdict."""
import re

# Prefer concrete wording. The passage may describe a risk or a competitor.
RULES = {
    "moat": [r"switching costs?|costs? (?:of|to) (?:switching|switch|changing suppliers)\b|barriers to entry",
             r"design wins?|qualification process|customer qualifications?",
             r"\bour (?:own )?(?:proprietary|intellectual property|patents?)|we (?:hold|own) .*patents?"],
    "customer": [r"(?:customers?|distributors?).{0,115}(?:accounted for|represented|generated|comprised).{0,45}\d+(?:\.\d+)?\s*%",
                 r"\d+(?:\.\d+)?\s*%.{0,80}(?:revenues?|sales).{0,80}(?:customers?|distributors?)",
                 r"customer concentration|limited number of (?:direct )?customers|substantial portion of our (?:net )?revenue"],
    "repeat": [r"renewal rate|net retention|recurring revenues?|subscription revenues?",
               r"minimum purchase (?:commitments?|obligations?)|take.or.pay|non.cancelable (?:orders|contracts)",
               r"purchase orders?.{0,90}(?:cancel|reschedule)|no long.term (?:purchase|commitments?|contracts?)"],
    "execution": [r"\bwe (?:have |successfully )?(?:shipped|delivered|launched|commercialized|deployed|introduced)\b",
                  r"began (?:shipping|production|commercial)|entered (?:volume|mass) production|received (?:FDA|regulatory) approval"],
}


def evidence(lines):
    found={}
    for key, patterns in RULES.items():
        for pattern in patterns:
            matches=[]
            for line in lines:
                if not re.search(pattern,line,re.I):
                    continue
                if key=="execution" and re.search(r"\b(?:if|might|may|could|expect|intend|plan|will|would|unless|not)\b",line,re.I):
                    continue
                if key=="customer" and re.search(r"receivables?|accounts payable|no other|no single|no individual",line,re.I):
                    continue
                if key=="moat" and re.search(r"competitors?.{0,45}(?:their|have|hold|may)",line,re.I):
                    continue
                matches.append(line)
            if matches:
                found[key]=max(matches,key=lambda x:(key=="customer" and bool(re.search(r"top |largest |major customer",x,re.I)),bool(re.search(r"20[12]\d",x)),bool(re.search(r"revenue|sales|production",x,re.I)),-len(x)))
                break
    return found


def scale(r):
    if (not r or r.get("scopeConflict") or r.get("tag") == "partial"
            or not r.get("sales") or not r.get("base") or min(r["sales"], r["base"]) <= 0):
        return {}
    result=dict(end=r["end"],growth=r.get("growth"))
    if r.get("op") is not None and r.get("old") is not None:
        margin=100*r["op"]/r["sales"]
        before=100*r["old"]/r["base"]
        result.update(margin=round(margin,1),before=round(before,1),change=round(margin-before,1))
    return result
