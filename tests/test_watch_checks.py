import json
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import ai_export
import refresh_check
import watch_checks
from test_refresh_check import snapshot
from test_watch_history import report
from test_watch_sources import REG, T


def first():
    obj = report()
    row = dict(ticker=T, name=T, market="us", currency="USD", error=True, price=None, addedAt=REG)
    return dict(
        snapshot(),
        generated_at=obj["asOf"],
        watchResearch=obj,
        watchlist=dict(us=[row], kr=[]),
        stocks={},
        site=dict(repo="example/example"),
    )


class Publication(unittest.TestCase):
    def test_all_charts_missing_needs_a_matching_report_and_error_for_every_row(self):
        data = first()
        self.assertTrue(watch_checks.no_quotes(data))
        watch_checks.verify({}, data)
        with TemporaryDirectory() as temp:
            path = Path(temp) / "dashboard.json"
            path.write_text(json.dumps(data))
            self.assertEqual(refresh_check.load_dashboard(path), data)
            for key, value in [("price", 0), ("error", False), ("ticker", "OTHER"), ("market", "kr")]:
                bad = deepcopy(data)
                bad["watchlist"]["us"][0][key] = value
                path.write_text(json.dumps(bad))
                with self.assertRaises(ValueError):
                    refresh_check.load_dashboard(path)
            older = deepcopy(data)
            del older["watchResearch"]
            self.assertFalse(watch_checks.no_quotes(older))
            with self.assertRaises(ValueError):
                watch_checks.verify(data, older)

    def test_first_seen_deadline_history_and_status_cannot_be_relabelled(self):
        data = first()
        for key, value in [
            ("ticker", "X"),
            ("started", "2026-12-21T03:15:00+00:00"),
            ("market", "kr"),
            ("deadline", "2026-12-23T20:30:00+09:00"),
            ("firstReport", None),
            ("firstComplete", "2026-12-23T20:30:00+09:00"),
            ("revision", 10),
            ("history", []),
            ("evaluated", "2026-12-24T10:00:00+09:00"),
        ]:
            bad = deepcopy(data)
            bad["watchResearch"]["items"][T][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                watch_checks.verify(data, bad)
        bad = deepcopy(data)
        bad["watchResearch"]["items"][T]["report"]["state"] = "ready"
        with self.assertRaises(ValueError):
            watch_checks.verify({}, bad)
        bad = deepcopy(data)
        bad["watchResearch"]["items"][T]["history"][0]["changes"][0]["text"] = "revised"
        with self.assertRaises(ValueError):
            watch_checks.verify(data, bad)

    def test_unpriced_ai_input_cannot_supply_a_price_or_mismatch(self):
        data = first()
        with TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "brief.json").write_text(json.dumps(dict(generated_at=data["generated_at"])))
            ai_export.write(data, {}, root / "ai", {T: data["watchlist"]["us"][0]})
            refresh_check.verify_stock_files(root, data)
            path = root / "ai" / ai_export.file_name(T)
            body = json.loads(path.read_text())
            body["price"]["price"] = 100
            path.write_text(json.dumps(body))
            with self.assertRaises(ValueError):
                refresh_check.verify_stock_files(root, data)

    def test_after_delete_and_first_scheduled_retry(self):
        data = first()
        next_book = report(1, data["watchResearch"])
        after = dict(data, generated_at=next_book["asOf"], watchResearch=next_book)
        watch_checks.verify(data, after)
        gone = dict(after, watchlist=dict(us=[], kr=[]), watchResearch=dict(next_book, items={}))
        watch_checks.verify(after, gone)
        with self.assertRaises(ValueError):
            watch_checks.verify(after, dict(gone, watchResearch=next_book))

    def test_operation_counts_registered_users_not_the_initial_catchup(self):
        data = first()
        with self.assertRaises(ValueError):
            watch_checks.summary(snapshot())
        initial = deepcopy(data)
        initial["watchlist"]["us"][0].pop("addedAt")
        text = watch_checks.summary(initial)
        self.assertIn("신규 등록이 없어", text)
        self.assertNotIn(T, text)
        self.assertIn("신규 등록 1곳은 아직", watch_checks.summary(data))
        self.assertIn("기한 내 | 진행 중", watch_checks.summary(data))
        item = data["watchResearch"]["items"][T]
        data["generated_at"] = item["deadline"]
        text = watch_checks.summary(data)
        self.assertIn("24시간이 지난 1곳의 기한 내 첫 분석은 1곳, 주요 항목 확인은 0곳", text)
        self.assertIn("기한 내 | 기한 경과", text)
        item["firstComplete"] = item["deadline"]
        self.assertNotIn("| " + T + " |", watch_checks.summary(data))
        item["firstComplete"] = "2026-12-23T00:00:00+09:00"
        self.assertIn("기한 내 | 기한 초과", watch_checks.summary(data))
