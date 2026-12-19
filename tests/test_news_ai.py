import datetime as dt
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import fetch_data
import news_ai as news

NOW = dt.datetime(2026,12,20,5,0,tzinfo=news.KST)


def item(name="one", ticker="TEST", **changes):
    data = dict(ticker=ticker, title="title "+name, url="https://example.org/"+name,
                title_ko="제목", publisher="test", at="2026-12-10T19:30+09:00",
                importance=1, type="실적", event="earnings")
    data.update(changes)
    return news.news_id(data["url"], ticker), data


def monthly(ids):
    return {"TEST":{"month":"2026-12", "lines":[{"text":"요약","sources":ids}]}}


class Validation(unittest.TestCase):
    def test_history_is_checked_at_merge_but_never_authorizes_unqueued_changes(self):
        old_id, old = item()
        new_id, new = item("two")
        data = {"items":{new_id:new}, "monthly":monthly([old_id])}
        known = {new_id:new}
        pending = []
        checked, errors = news.validate(data,known,pending=pending)
        self.assertTrue(pending)
        self.assertFalse(errors)
        self.assertFalse(checked["monthly"])
        merged, errors = news.merge({"items":{old_id:old}}, data, known, NOW)
        self.assertFalse(errors)
        self.assertEqual(merged["monthly"]["TEST"]["lines"][0]["sources"], [old_id])
        data["items"][old_id] = dict(old,importance=4)
        merged, errors = news.merge({"items":{old_id:old}}, data, known, NOW)
        self.assertTrue(errors)
        self.assertEqual(merged["items"][old_id]["importance"], 1)

    def test_month_and_issuer_crosscheck_in_korean_time(self):
        rows = dict([item("late",at="2026-11-30T15:00+00:00"),
                     item("other",ticker="OTHER"),item("previous",at="2026-11-30T14:59+00:00"),
                     item("ancient",at="2026-09-01T00:00+09:00")])
        data = {"monthly":monthly([*rows,*rows])}
        result, _ = news.merge({"items":rows},data,{},NOW)
        self.assertEqual(len(result["items"]),3)
        self.assertEqual(result["monthly"]["TEST"]["lines"][0]["sources"],[next(iter(rows))])
        rejected, errors = news.merge({"items":rows},{"monthly":monthly(["a"*12])},{},NOW)
        self.assertFalse(rejected["monthly"])
        self.assertTrue(errors)

    def test_changed_title_and_time_do_not_inherit_trust(self):
        i, row = item()
        for override in (dict(title="made up"),dict(publisher="other"),dict(at="2026-12-20T00:00+09:00"),
                         dict(importance=True),dict(event=[]),dict(url="javascript:bad")):
            checked, problems = news.validate({"items":{i:{**row,**override}}}, {i:row})
            self.assertTrue(problems)
            self.assertFalse(checked["items"])
        self.assertFalse(news.validate({"items":{i:row}}, {})[0]["items"])

    def test_invalid_sections_and_translation_are_isolated(self):
        for bad in ([], {"items":[]}, {"items":{"id":None}}, {"monthly":{"TEST":[]}},
                    {"monthly":{"TEST":{"month":"2026-12","lines":[3,{"text":"t","sources":[{}]}]}}}):
            self.assertTrue(news.validate(bad)[1])
        i, row = item(title_ko="English")
        o, issues = news.validate({"items":{i:row}})
        self.assertTrue(issues)
        self.assertIsNone(o["items"][i]["title_ko"])
        data = {"stocks":{"TEST":{"news":{"items":[dict(row,at=NOW.isoformat())]*2}}}}
        self.assertEqual(news.build_queue(data,o,NOW)["count"],1)

    def test_duplicates_and_translated_title_replacement(self):
        i, row = item(title="기사 하나",at=NOW.isoformat())
        _, second = item("two",title="기사 둘",at=NOW.isoformat())
        data = {"stocks":{"TEST":{"news":{"items":[dict(row),dict(second),dict(second)]}}}}
        news.apply(data,{})
        rows = data["stocks"]["TEST"]["news"]["items"]
        self.assertEqual(len(rows),2)
        self.assertFalse(any("dup_of" in n for n in rows))
        news.apply(data,{"items":{i:dict(row,title="before changes")}})
        self.assertNotIn("title_ko",rows[0])
        self.assertEqual(news.build_queue(data,{"items":{i:dict(row,title="before changes")}},NOW)["count"],2)

    def test_missing_queue_does_not_write_untrusted_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("in","out","old"):
                (folder/name).write_text("{}")
            cmd = [sys.executable, news.__file__, "merge", "old", "in", "--queue", "missing", "-o", "out"]
            result = subprocess.run(cmd,cwd=tmp,capture_output=True)
            self.assertNotEqual(result.returncode,0)
            self.assertEqual((folder/"out").read_text(),"{}")


class Titles(unittest.TestCase):
    def test_company_phrases_short_codes_and_explicit_aliases(self):
        for t, name, good, bad in [
            ("RKLB","Rocket Lab Corporation","Rocket Lab shares rise","SpaceX rocket launches"),
            ("AMD","Advanced Micro Devices, Inc.","Advanced Micro Devices expands","Advanced packaging demand"),
            ("SPCX","Space Exploration Technologies Corp.","SpaceX to launch","Space stocks"),
            ("MP","MP Materials Corp.","(MP) earnings","Local MP to retire"),
            ("A",None,"$A stock","A daily report"),
            ("000660.KS","SK hynix Inc.","SK hynix falters","SK Telecom rises")]:
            matches=fetch_data.title_matcher({"ticker":t,"news_keywords":["SpaceX"] if t=="SPCX" else []},name)
            self.assertTrue(matches(good),good)
            self.assertFalse(matches(bad),bad)

    def test_unique_results_keep_related_fallback_separate(self):
        base=dict(title="SpaceX rocket",link="https://example.org",providerPublishTime=1,relatedTickers=["RKLB"])
        with patch.object(fetch_data.yf,"Search") as search:
            search.return_value.news=[base,base,dict(base,link="javascript:bad"),
                                      dict(base,title="Rocket Lab",link="https://example.org/2")]
            rows=fetch_data.stock_news({"ticker":"RKLB"},None,"Rocket Lab Corporation")["items"]
            self.assertEqual(len(rows),2)
            self.assertTrue(rows[0]["named"])
            self.assertNotIn("named",rows[1])
