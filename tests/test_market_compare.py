import unittest

import market_compare as compare
import market_pairs as pairs


def row(n, cap, **edits):
    return dict(dict(cik=n, cap=cap, industry="전자", family="business", sic="3710", net=5000), **edits)


class PriorSelection(unittest.TestCase):
    def test_requires_three_distinct_similar_companies_without_outcomes(self):
        start = row(1, 100)
        others = [
            start,
            row(2, 400),
            row(3, 25),
            row(4, 401),
            row(5, 24),
            row(6, 101, net=-1),
            row(7, 100, sic="3810"),
            row(8, 100, family="finance"),
        ]
        self.assertEqual(pairs.matches(start, others), [])
        others.extend([row(9, 150, sic="3722", futureReturn=-100), row(10, 200, futureReturn=9999)])
        expected = [[9, 150], [10, 200], [2, 400]]
        self.assertEqual(pairs.matches(start, others), expected)
        others[-1]["futureReturn"] = -100
        self.assertEqual(pairs.matches(start, reversed(others)), expected)
        with self.assertRaises(ValueError):
            pairs.matches(start, others + [row(10, 220)])

    def test_no_later_winner_replaces_missing_first_selection(self):
        early = dict(day="2022-03-10", cik=5, m36="absent")
        current = dict(early, day="2022-06-10", m36=[500, -20])
        picks = compare.first([current, early])
        self.assertEqual(picks, [early])
        stats = compare.first_stats(picks, 36, {early["day"]: 10})
        self.assertEqual((stats["known"], stats["five"], stats["lower"]), (0, 0, -110))

    def test_missing_control_excludes_whole_comparison_but_does_not_disappear(self):
        controls = [dict(cik=i, m36=[r]) for i, r in enumerate((0, 20, 40), 1)]
        a = dict(cik=4, m36=[30], controls=controls)
        b = dict(cik=5, m36="unlinked", controls=controls)
        c = dict(cik=6, m36=[40], controls=[b, *controls[:2]])
        data = compare.compare([a, b, c], 36)
        self.assertEqual((data["complete"], data["placed"], data["wins"], data["gap"]), (1, 3, 1, 10))
        self.assertAlmostEqual(data["bothMissingLost"], (10 - 120 + 40 + 80 / 3) / 3, places=3)

    def test_selected_stock_cannot_control_itself(self):
        g = dict(day="2021-02-12", total=1, rows=[[1, 3, 200, [[1, 200], [2, 170], [3, 185]]]])
        audit = dict(
            columns=["day", "cik", "slot", "rank", "stage", "step", "sic"],
            rows=[[g["day"], 1, 1, 1, None, None, "3613"]],
        )
        with self.assertRaisesRegex(ValueError, "control mismatch"):
            compare.keyed([g], audit)
