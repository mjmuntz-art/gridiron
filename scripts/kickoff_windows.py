"""Pure kickoff-window scheduling helpers. No network or simulation dependencies."""
from datetime import timedelta, timezone


def windows(games):
    """Group kickoffs within 45 minutes of the first game in a window."""
    groups = []
    for row in sorted(games, key=lambda r: r.kick):
        if not groups or row.kick - groups[-1][0].kick > timedelta(minutes=45) or row.kick.date() != groups[-1][0].kick.date():
            groups.append([])
        groups[-1].append(row)
    return groups


def window_id(group):
    return group[0].kick.astimezone(timezone.utc).strftime("%Y%m%dT%H%MZ")


def state_key(season, week, group):
    return f"{season}_{week}_{window_id(group)}"


def due_window(groups, now, season, week, state):
    for group in groups:
        first = group[0].kick
        minutes = (first - now).total_seconds() / 60
        status = state.get(state_key(season, week, group), {})
        if status.get("complete") or status.get("attempts", 0) >= 2:
            continue
        # 85 minutes allows a nine-game window to finish; later retries are bounded.
        if 20 <= minutes <= 85:
            return group
    return None


def active_group(groups, ident, now):
    for group in groups:
        if window_id(group) == ident:
            return [r for r in group if r.kick > now]
    return []


def record_attempt(state, key, now, odds_ok):
    previous = state.get(key, {})
    state[key] = {"attempts": previous.get("attempts", 0) + 1,
                  "complete": bool(odds_ok), "last_attempt": now.isoformat()}
