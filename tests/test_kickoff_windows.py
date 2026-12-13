import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from scripts.kickoff_windows import windows, window_id, state_key, due_window, active_group, record_attempt

CT = ZoneInfo("America/Chicago")


class WindowTests(unittest.TestCase):
    def setUp(self):
        self.rows = [SimpleNamespace(game_id=str(i), kick=datetime(2026, 12, d, h, m, tzinfo=CT))
                     for i, (d, h, m) in enumerate([(13, 12, 0), (13, 12, 0), (13, 15, 5),
                                                  (13, 15, 25), (13, 19, 20), (14, 19, 15)])]
        self.groups = windows(self.rows)

    def test_distinct_windows(self):
        self.assertEqual([len(g) for g in self.groups], [2, 2, 1, 1])

    def test_sunday_evening_not_blocked_by_noon(self):
        state = {}
        record_attempt(state, state_key(2026, 14, self.groups[0]), self.rows[0].kick, True)
        group = due_window(self.groups, self.rows[4].kick - timedelta(minutes=80), 2026, 14, state)
        self.assertEqual(group, self.groups[2])
        self.assertEqual(due_window(self.groups, self.rows[5].kick - timedelta(minutes=80), 2026, 14, state), self.groups[3])

    def test_bounded_retry_and_success(self):
        g = self.groups[2]
        now = g[0].kick - timedelta(minutes=75)
        state, key = {}, state_key(2026, 14, g)
        record_attempt(state, key, now, False)
        self.assertEqual(due_window(self.groups, now, 2026, 14, state), g)
        record_attempt(state, key, now, False)
        self.assertIsNone(due_window(self.groups, now, 2026, 14, state))
        state = {}
        record_attempt(state, key, now, True)
        self.assertIsNone(due_window(self.groups, now, 2026, 14, state))

    def test_expired_window_never_reopened(self):
        g = self.groups[0]
        self.assertEqual(active_group(self.groups, window_id(g), g[0].kick), [])
        self.assertIsNone(due_window(self.groups, g[0].kick + timedelta(minutes=1), 2026, 14, {}))

    def test_international_and_flex_kickoffs(self):
        earlier = SimpleNamespace(game_id="international", kick=datetime(2026, 12, 13, 8, 30, tzinfo=CT))
        groups = windows([earlier] + self.rows)
        self.assertEqual(len(groups), 5)
        self.assertEqual(due_window(groups, earlier.kick - timedelta(minutes=80), 2026, 14, {}), [earlier])


    def test_planner_targets_night_after_legacy_sunday_flag(self):
        from scripts import auto_run
        from unittest.mock import patch
        from pathlib import Path
        import pandas as pd
        import tempfile
        data = pd.DataFrame([{"week": 14, "game_id": r.game_id, "kick": r.kick}
                             for r in self.rows])
        now = self.rows[4].kick - timedelta(minutes=80)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "RULES.json").write_text("{}")
            with patch.object(auto_run, "LEDGER", root), \
                 patch.object(auto_run, "schedule", return_value=data), \
                 patch.object(auto_run, "state", return_value={"final": {"14_sun": "old"}}):
                self.assertEqual(auto_run.plan(now=now),
                                 ("final-window-" + window_id(self.groups[2]), 14))

    def test_odds_capture_only_selected_window(self):
        from gridiron import odds
        from unittest.mock import patch
        from pathlib import Path
        import pandas as pd
        import tempfile
        start = "2099-12-13T18:00:00Z"
        later = "2099-12-13T23:00:00Z"
        def event(event_id, time):
            return {"eventID": event_id, "status": {"startsAt": time},
                    "odds": {"x": {"statID": "passing_yards", "statEntityID": "TEST_PLAYER_1_NFL",
                                   "periodID": "game", "betTypeID": "ou", "sideID": "over",
                                   "byBookmaker": {"fanduel": {"odds": -110, "overUnder": 250.5,
                                    "altLines": [{"odds": -200, "overUnder": 200.5}]}}}}}
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with patch.object(odds, "SNAP_DIR", root), \
                 patch.object(odds, "sgo_key", return_value="test"), \
                 patch.object(odds, "week_games", return_value=pd.DataFrame({"gameday": ["2099-12-13"]})), \
                 patch.object(odds, "sgo_get", return_value={"data": [event("selected", start), event("other", later)]}) as api:
                rows = odds.snap_sgo(2099, 14, "close_sun", alts=True, pregame_only=True,
                                     kickoff_times=[start])
            self.assertEqual(set(rows.event_id), {"selected"})
            self.assertEqual(len(rows), 2)
            self.assertTrue(rows.alt.any())
            self.assertEqual(api.call_args.args[0]["includeAltLines"], "true")
            self.assertEqual(api.call_args.args[0]["startsAfter"], "2099-12-13T17:59:00Z")

    def test_grade_scores_preserves_prediction_columns(self):
        from scripts import auto_run
        from unittest.mock import patch
        from pathlib import Path
        import pandas as pd
        import tempfile
        now = datetime(2026, 12, 13, 17, 0, tzinfo=CT)
        data = pd.DataFrame([{"week": 14, "game_id": "past", "kick": self.rows[0].kick,
                              "home_score": 31, "away_score": 24},
                             {"week": 14, "game_id": "live", "kick": self.rows[2].kick,
                              "home_score": 7, "away_score": 3}])
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pd.DataFrame([{"season": 2026, "week": 14, "game_id": gid, "home_score": None,
                           "away_score": None, "proj_margin": 10.1} for gid in ("past", "live")]).to_csv(root / "games.csv", index=False)
            with patch.object(auto_run, "LEDGER", root):
                self.assertEqual(auto_run.pending_game_results(data, 14, now), {"past": (31, 24)})


if __name__ == "__main__":
    unittest.main()
