import json
import unittest
import community as c


class Community(unittest.TestCase):
    def test_matching_and_periods(self):
        now = 2_000_000
        texts = ["AMD is faster", "AMD is faster", "AMDX is better",
                 "AMD is not reliable", "AMD is excellent but expensive",
                 "AMD is slower", "AMD is broken"]
        hits = [dict(objectID=str(i),created_at_i=now-age,comment_text=text)
                for i,(age,text) in enumerate(zip([1,2,3,4,5,604800,1209600],texts))]
        d = c.sample(dict(hits=hits),"AMD",now)
        self.assertEqual(d["weeks"],[dict(n=3,good=1,bad=0),dict(n=1,good=0,bad=1)])
        self.assertNotIn("faster",json.dumps(d))
        self.assertTrue(c.sample(dict(hits=hits[:2],nbHits=99),"AMD",now)["limited"])

    def test_resume_and_unlisted(self):
        rows = [dict(ticker=t) for t in "AMD NVDA INTC AVGO MSFT TSLA".split()]
        data = dict(dailyReview=dict(results=rows,bySector={"A":{}},sector="A"))
        calls = []
        def get(url):
            calls.append(url)
            if url.startswith(c.APE):
                return dict(current_page=1,pages=1,results=[dict(ticker="AMD",mentions="3",rank=2)])
            return dict(hits=[])
        for _ in range(3):
            c.update(data,dict(rows=[]),get,100)
        self.assertEqual(len(calls),7)
        self.assertIsNone(rows[0]["reddit"]["prev"])
        self.assertNotIn("n",rows[1]["reddit"])
        self.assertEqual(data["dailyReview"]["bySector"]["A"]["results"],rows)

    def test_error_is_not_zero(self):
        row = dict(ticker="AMD")
        data = dict(dailyReview=dict(results=[row],bySector={"A":{}},sector="A"))
        def fail(url):
            raise TimeoutError
        for _ in range(3):
            c.update(data,dict(rows=[]),fail)
        self.assertEqual((row["hnTries"],row["redditTries"]),(2,2))
        self.assertNotIn("reddit",row)
        self.assertNotIn("hn",row)
