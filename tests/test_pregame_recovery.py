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
            with patch.object(ledger_week, "run") as simulate, \
                 patch.object(ledger_week, "site") as site, \
                 patch.object(odds, "snap_sgo", side_effect=SystemExit("unavailable")) as snap, \
                 patch.object(odds, "snap_path", return_value=close), \
                 patch.object(odds, "clv", side_effect=FileNotFoundError("missing early pointer")):
                ledger_week.final(2026, 14, 10000, slate="mon")
            self.assertIn("--slate", simulate.call_args.args[0])
            self.assertEqual(simulate.call_args.args[0][-1], "mon")
            self.assertTrue(snap.call_args.kwargs["alts"])
            self.assertTrue(snap.call_args.kwargs["pregame_only"])
            site.assert_called_once_with(2026, 14)


if __name__ == "__main__":
    unittest.main()
