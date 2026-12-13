"""Fail-closed kickoff checks for prospective forecasts (NFL schedule is Eastern time)."""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
DAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def kickoff(row):
    try:
        return datetime.fromisoformat(f"{row.gameday} {row.gametime}").replace(tzinfo=ET).astimezone(timezone.utc)
    except (AttributeError, TypeError, ValueError):
        return None


def eligible(row, now=None, slate="all"):
    now = now or datetime.now(timezone.utc)
    k = kickoff(row)
    return bool(k and k > now and (slate == "all" or k.astimezone(ET).weekday() == DAYS[slate]))


def select_games(rows, now=None, slate="all", requested=None):
    return {r.game_id for r in rows if eligible(r, now, slate)
            and (requested is None or r.game_id in requested)}
