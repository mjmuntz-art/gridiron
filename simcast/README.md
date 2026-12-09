# SimCast video builder

Makes a 5-minute broadcast-style video (Option D layout) of the median simulated game for one matchup.

    mkdir -p games/DAL_SEA
    python3 build_game.py 10000 2026 13 SEA DAL games/DAL_SEA          # 10,000 sims; picks the median game out of all of them
    python3 prep_lineups.py 2026 SEA DAL games/DAL_SEA                  # starters, kicker, punter, jersey numbers
    # write games/DAL_SEA/meta.json: {"stadium": "...", "sub": "Week 13 · ...", "vegas": "Vegas: ..."}
    python3 build_events.py 1000 games/DAL_SEA                          # live win and prop chances: 1,000 sims from every snap
    DIR=games/DAL_SEA python3 render.py part games/DAL_SEA/a.mp4 0 150
    DIR=games/DAL_SEA python3 render.py part games/DAL_SEA/b.mp4 150 300   # run both halves at once, then join with ffmpeg concat

Needs: skia-python, ffmpeg, Barlow / Barlow Condensed fonts (see FONTS in render.py). Team colors live in TEAMS in render.py.
