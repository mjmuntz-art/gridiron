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


if __name__ == "__main__":
    unittest.main()
