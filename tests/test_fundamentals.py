import unittest

from filing_review import enrich
from fundamentals import evidence, scale


class Fundamentals(unittest.TestCase):
    def test_false_positive(self):
        self.assertEqual(evidence(["The costs of replacement under product warranty are significant.",
                                   "We might announce a new product if we launched the pilot.",
                                   "No other customers represented 10% of revenue.",
                                   "One customer accounted for 17% of accounts receivable."]), {})

    def test_evidence(self):
        lines=["Our top three customers accounted for 50% of our sales in 2025.",
               "We launched our commercial product in Asia in 2025.",
               "A design win may not result in sales.",
               "We report recurring revenue annually."]
        self.assertEqual(set(evidence(lines)),{"customer","execution","moat","repeat"})

    def test_scale(self):
        facts=dict(end="2026-09-30",growth=100,sales=200,base=100,old=-10,op=-5)
        self.assertEqual(scale(facts)["change"],7.5)
        self.assertNotIn("change",scale(dict(facts,old=None)))
        self.assertEqual(scale(dict(facts,base=0)),{})

    def test_upgrade_cached(self):
        row=dict(ticker="A",acc="x",annual=dict(url="https://www.sec.gov/Archives/edgar/data/1/2/a.htm", evidence=[]))
        d=dict(dailyReview=dict(results=[row],sector="S",bySector={"S":{}}))
        calls=[]
        def get(url):
            calls.append(url)
            return b"<p>In 2025, we launched our latest product for enterprise customers in the US.</p>"
        for _ in range(2):
            enrich(d,dict(rows=[]),None,lambda _:self.fail(),get)
        self.assertEqual(len(calls),1)
        self.assertIn("execution",row["annual"]["checks"])
