"""Starters (OL, defense), kicker, punter and jersey numbers for two teams from the latest roster + snap counts."""
import sys, json, pandas as pd
from pathlib import Path
RAW = Path(__file__).resolve().parents[1] / 'data' / 'raw'
season, home, away, out = int(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
s = pd.read_parquet(RAW / f'snap_counts_{season}.parquet')
r = pd.read_parquet(RAW / f'roster_weekly_{season}.parquet'); r = r[r.week == r.week.max()]
L, ids = {}, {}
for t in (home, away):
    st = s[(s.team == t) & (s.week == s[s.team == t].week.max())]
    def jn(row):
        m = r[(r.team == t) & (r.pfr_id == row.pfr_player_id)]
        if m.empty: m = r[(r.team == t) & (r.full_name == row.player)]
        return int(m.jersey_number.iloc[0]) if not m.empty and pd.notna(m.jersey_number.iloc[0]) else None
    ol = st[st.position.isin(['T', 'G', 'C', 'OL', 'OT', 'OG'])].sort_values('offense_snaps', ascending=False).head(5)
    de = st.sort_values('defense_snaps', ascending=False).head(11)
    rt = r[(r.team == t) & (r.status == 'ACT')]
    k = rt[rt.position == 'K'].jersey_number.dropna(); p = rt[rt.position == 'P'].jersey_number.dropna()
    L[t] = {'ol': [(x.player, x.position, jn(x)) for x in ol.itertuples()], 'def': [(x.player, x.position, jn(x)) for x in de.itertuples()],
            'k': int(k.iloc[0]) if len(k) else 1, 'p': int(p.iloc[0]) if len(p) else 2, 'snap_week': int(st.week.max())}
    for x in r[r.team == t].itertuples():
        if pd.notna(x.jersey_number): ids[x.gsis_id] = (int(x.jersey_number), x.full_name, x.position, t)
    print(t, L[t])
json.dump(L, open(f'{out}/lineups.json', 'w')); json.dump(ids, open(f'{out}/jerseys.json', 'w'))
