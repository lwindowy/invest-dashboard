import unittest
from copy import deepcopy

import market_analogs as evidence


class HistoricalNeighbours(unittest.TestCase):
    def setUp(self):
        self.row = dict(
            t="EXAMPLE",
            cik=900,
            family="business",
            sic="2134",
            growth=23,
            prior=18,
            annual=22,
            dilution=2,
            sales=150e6,
            net=8e6,
            improvement=3,
            ttmMargin=8,
            netMargin=5,
            liabilities=30,
            cashMargin=7,
            model=dict(cases=[{}, dict(mode="profit", need=15, growth=20)]),
        )
        self.kind, self.point = evidence.vector(self.row)
        self.library = dict(
            version=1,
            asof="2026-09-30",
            columns=list(evidence.COLUMNS),
            rows=[
                [2018, cik, "2134", self.kind, self.point, "from", "to", 2 if cik < 11 else 1, 8]
                for cik in range(1, 41)
            ],
        )

    def test_wait_for_the_whole_vintage_and_skip_self(self):
        self.library["rows"].append([2018, 900, "2134", self.kind, self.point, "from", "to", 10, 25])
        before = evidence.Reference(self.library, "2021-09-29")
        self.assertIsNone(before.inspect(self.row))
        after = evidence.Reference(self.library, "2021-09-30")
        row = after.inspect(self.row)
        self.assertEqual((row["known"], row["reached"], row["grade"]), (40, 10, "mixed"))
        self.assertEqual(row["guard"], 0)

    def test_duplicate_neighbour_and_excluding_later_disclosures(self):
        source = self.library["rows"]
        self.library["rows"] += deepcopy(source) + [
            [2019, 71, "2134", self.kind, self.point, "from", "to", 1000, 70]
        ]
        early = evidence.Reference(self.library, "2022-08-05")
        self.assertEqual(early.inspect(self.row)["known"], 40)
        late = evidence.Reference(self.library, "2022-09-30")
        self.assertEqual(late.inspect(self.row)["known"], 41)
        self.assertIsNone(late.inspect(dict(self.row, net=-4)))
        self.assertIsNone(late.inspect(dict(self.row, reason="notice")))
        self.assertIsNone(late.inspect(dict(self.row, sic="6199")))

    def test_neighbour_choice_is_blind_to_missing_and_adverse_outcomes(self):
        rows = self.library["rows"]
        rows += [[2018, k, "2110", self.kind, self.point, "from", "to", 30, 100] for k in range(50, 110)]
        for r in rows[:40]:
            r[7] = None
        ref = evidence.Reference(self.library, "2022-01-28")
        result = ref.inspect(self.row)
        self.assertEqual((result["n"], result["known"], result["grade"]), (60, 20, "short"))
        for r in rows[:40]:
            r[7] = -3
        out = ref.inspect(self.row, examples=True)
        self.assertEqual(out["known"], 60)
        self.assertEqual(out["reached"], 20)
        self.assertNotIn("median", out)
        self.assertFalse(out["examples"][0]["positive"])

    def test_published_library_contains_unique_issuer_years_and_respects_its_cutoff(self):
        import re

        data = evidence.load()
        unique = set()
        for year, cik, sic, kind, features, acc, end, profit, sales in data["rows"]:
            self.assertTrue(evidence.cutoff(year) <= data["asof"])
            self.assertNotIn((year, cik), unique)
            unique.add((year, cik))
            self.assertTrue(re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc))
            self.assertEqual(end is not None, profit is not None)
            self.assertEqual(len(features), len(evidence.FINANCE if kind[0] == "f" else evidence.BUSINESS) + 1)
        self.assertGreater(len(unique), 9000)
