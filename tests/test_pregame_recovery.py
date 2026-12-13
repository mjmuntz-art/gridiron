import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch, Mock
from pathlib import Path
import tempfile

from scripts.pregame import eligible, select_games


class PregameTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 13, 18, 0, tzinfo=timezone.utc)
        self.past = SimpleNamespace(game_id="past", gameday="2026-12-13", gametime="13:00")
        self.late = SimpleNamespace(game_id="late", gameday="2026-12-13", gametime="16:25")
        self.mon = SimpleNamespace(game_id="mon", gameday="2026-12-14", gametime="20:15")
        self.unknown = SimpleNamespace(game_id="bad", gameday="2026-12-13", gametime=None)

    def test_cutoff_and_slate(self):
        rows = [self.past, self.late, self.mon, self.unknown]
        self.assertEqual(select_games(rows, self.now, "sun"), {"late"})
        self.assertEqual(select_games(rows, self.now, "mon"), {"mon"})
        self.assertEqual(select_games(rows, self.now, "all", set()), set())
        self.assertFalse(eligible(self.past, self.now))
        self.assertFalse(eligible(self.unknown, self.now))

    def test_empty_selection_does_not_simulate_all(self):
        from gridiron import report
        with patch.object(report, "Context", side_effect=AssertionError("must not initialize")):
            self.assertEqual(report.run(2026, 14, only=set(), pregame_only=True), [])

    def test_missing_early_picks_and_odds_failure_nonfatal(self):
        from scripts import ledger_week
        from gridiron import odds
        with tempfile.TemporaryDirectory() as td:
            close = Path(td) / "close.parquet"
            close.touch()
            picks = Path(td) / "picks.csv"
            picks.write_text("season,week,pick_id\n2026,14,example\n")
            with patch.object(ledger_week, "PICKS", picks), \
                 patch.object(ledger_week, "run") as simulate, \
                 patch.object(ledger_week, "site") as site, \
                 patch.object(odds, "snap_sgo", side_effect=SystemExit("unavailable")) as snap, \
                 patch.object(odds, "snap_path", return_value=close), \
                 patch.object(odds, "clv", side_effect=FileNotFoundError("missing early pointer")):
                ledger_week.final(2026, 14, 10000, slate="mon")
            self.assertIn("--slate", simulate.call_args.args[0])
            self.assertEqual(simulate.call_args.args[0][-1], "mon")
            self.assertEqual([c.kwargs["alts"] for c in snap.call_args_list], [True, False])
            self.assertTrue(all(c.kwargs["pregame_only"] for c in snap.call_args_list))
            site.assert_called_once_with(2026, 14)


    def test_frozen_ledger_clv_without_pointer_excludes_late_prices(self):
        from gridiron import odds
        import pandas as pd
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            snap = root / "close.parquet"
            rows = [
                {"event_id": "a", "player": "Test Player", "stat": "rec", "line": 4.5,
                 "book": "fanduel", "side": side, "odds": price, "alt": False,
                 "captured_at": "2026-12-13T17:00:00Z", "commence": "2026-12-13T18:00:00Z"}
                for side, price in [("OVER", -120), ("UNDER", 100)]
            ]
            rows.append(dict(rows[0], odds=-1000, captured_at="2026-12-13T19:00:00Z"))
            pd.DataFrame(rows).to_parquet(snap)
            frozen = pd.DataFrame([{"player": "Test Player", "stat": "rec", "side": "OVER",
                                   "line": 4.5, "book": "fanduel", "odds": -110,
                                   "implied": 110 / 210, "edge": .07, "alt": False}])
            with patch.object(odds, "PICK_DIR", root), patch.object(odds, "snap_path", return_value=snap):
                result = odds.clv(2026, 14, "early", "close_sun", frozen_picks=frozen)
            self.assertAlmostEqual(result.iloc[0].close_fair, 0.5217, places=4)
            self.assertFalse((root / "2026_wk14_early_picks_latest.txt").exists())
            self.assertTrue((root / "2026_wk14_early_ledger_clv.csv").exists())

    def test_report_checkpoint_keeps_older_game_rows(self):
        from gridiron import report
        import json
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            old = {"game_id": "2026_14_OLD", "forecast_generated_at": "original"}
            (out / "slate.json").write_text(json.dumps({"rows": [old]}))
            new = {"game_id": "2026_14_NEW", "forecast_generated_at": "new"}
            with patch.object(report, "OUT", out):
                report._write_report(2026, 14, 10000, [new], (("slate", [new]),), merge=True)
            self.assertEqual(json.loads((out / "slate.json").read_text())["rows"], [old, new])

    def test_early_freeze_cannot_overwrite_existing_week(self):
        from scripts import ledger_week
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "data" / "raw").mkdir(parents=True)
            (root / "data" / "raw" / "games.csv").write_text(
                "season,week,game_type,gameday,gametime\n2099,14,REG,2099-12-13,13:00\n")
            games = root / "games.csv"
            games.write_text("season,week\n2099,14\n")
            with patch.object(ledger_week, "ROOT", root), patch.object(ledger_week, "GAMES", games), \
                 patch.object(ledger_week, "PICKS", root / "picks.csv"), patch.object(ledger_week, "run") as simulate:
                with self.assertRaisesRegex(RuntimeError, "existing frozen week"):
                    ledger_week.early(2099, 14, 10000)
                simulate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
