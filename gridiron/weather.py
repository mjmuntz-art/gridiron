"""Kickoff weather for upcoming outdoor games from Open-Meteo (free, no account).

Used automatically by forecasts when the schedule has no wind for a game. If the
service can't be reached, the forecast runs with average conditions and says so.
"""
import json
import urllib.request
from datetime import datetime

# Home stadium coordinates (lat, lon). Dome/closed-roof games skip the lookup.
STADIUMS = {
    "ARI": (33.528, -112.263), "ATL": (33.755, -84.401), "BAL": (39.278, -76.623), "BUF": (42.774, -78.787),
    "CAR": (35.226, -80.853), "CHI": (41.862, -87.617), "CIN": (39.095, -84.516), "CLE": (41.506, -81.700),
    "DAL": (32.748, -97.093), "DEN": (39.744, -105.020), "DET": (42.340, -83.046), "GB": (44.501, -88.062),
    "HOU": (29.685, -95.411), "IND": (39.760, -86.164), "JAX": (30.324, -81.638), "KC": (39.049, -94.484),
    "LA": (33.953, -118.339), "LAC": (33.953, -118.339), "LV": (36.091, -115.184), "MIA": (25.958, -80.239),
    "MIN": (44.974, -93.258), "NE": (42.091, -71.264), "NO": (29.951, -90.081), "NYG": (40.813, -74.074),
    "NYJ": (40.813, -74.074), "PHI": (39.901, -75.168), "PIT": (40.447, -80.016), "SEA": (47.595, -122.332),
    "SF": (37.403, -121.970), "TB": (27.976, -82.503), "TEN": (36.166, -86.771), "WAS": (38.908, -76.864),
}


def kickoff_weather(home_team, gameday, gametime, timeout=10):
    """Return (wind_mph, temp_f, rain_chance 0-1) averaged over the game window, or Nones."""
    if home_team not in STADIUMS:
        return None, None, None
    lat, lon = STADIUMS[home_team]
    url = ("https://api.open-meteo.com/v1/forecast?"
           f"latitude={lat}&longitude={lon}&hourly=temperature_2m,wind_speed_10m,precipitation_probability,precipitation"
           "&wind_speed_unit=mph&temperature_unit=fahrenheit&timezone=America%2FNew_York"
           f"&start_date={gameday}&end_date={gameday}")
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            d = json.load(r)
        hour = int(str(gametime).split(":")[0])
        hrs = d["hourly"]
        idx = [k for k, t in enumerate(hrs["time"]) if hour <= int(t[11:13]) <= hour + 3]  # game window
        if not idx:
            return None, None, None
        wind = sum(hrs["wind_speed_10m"][k] for k in idx) / len(idx)
        temp = sum(hrs["temperature_2m"][k] for k in idx) / len(idx)
        pcol = hrs.get("precipitation_probability") or [None] * len(hrs["time"])
        pp = [pcol[k] for k in idx if pcol[k] is not None]
        # chance it rains during the game: the highest hourly chance in the window
        rain = max(pp) / 100.0 if pp else None
        if temp is not None and temp <= 32 and rain is not None:
            rain = 0.0   # frozen precipitation: snow showed no reliable scoring effect
        return float(wind), float(temp), rain
    except Exception:
        return None, None, None
