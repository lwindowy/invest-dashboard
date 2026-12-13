import unittest
from pathlib import Path
from unittest.mock import patch
import filing_review as f


class TestReview(unittest.TestCase):
    def test_batch_retry_and_resume(self):
        state=dict(index=0,sector="A",results=[dict(acc=i) for i in range(7)],bySector={"A":{}})
        universe=dict(rows=[dict(acc=i,cik=i) for i in range(7)])
        def run():
            f.enrich(dict(dailyReview=state),universe,Path("."),lambda _:None)
        with patch.object(f,"annual",side_effect=TimeoutError):
            run()
            self.assertEqual(sum(r.get("attempts",0) for r in state["results"]),5)
        with patch.object(f,"annual",return_value=dict(evidence=[])) as search:
            run()
            self.assertEqual(search.call_args_list[0].args[0],5)
            run()
            run()
            self.assertEqual(search.call_count,7)
        self.assertEqual(state["bySector"]["A"]["results"],state["results"])

    def test_missing_report(self):
        self.assertIn("error",f.annual(123,0,None,lambda _: b'{"filings":{"recent":{"form":["8-K"]}}}'))
