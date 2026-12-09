/* Gridiron box scores: median box + four real single sims (most likely, flip side, blowout, upset).
   Data comes from data/report/boxscores.json, embedded in each game page as window.BOX / window.BOXMETA. */
(function () {
  const D = window.BOX, M = window.BOXMETA, root = document.getElementById('bx');
  if (!D || !root) return;
  const H = D.home, A = D.away, N = D.N.toLocaleString();
  const pct = x => Math.round(x * 100) + '%';
  const col = t => M.colors[t] || '#445';
  const nick = t => (M.nick[t] || t).toUpperCase();
  const ti = t => (t === H ? 0 : 1);
  const TABS = [
    {k: 'median', t: 'Median box', s: 'Every player’s typical line'},
    {k: 'typical', t: 'Most likely', s: D.fav + '’s most common winning score'},
    {k: 'flip', t: 'Flip side', s: D.dog + ' wins — the typical way'},
    {k: 'blowout', t: 'Blowout', s: D.fav + ' runs away with it'},
    {k: 'upset', t: 'Upset', s: D.dog + '’s biggest realistic win'}];
  const EXP = {
    median: () => `Median of all ${N} sims for each player. Small grey numbers = 80% range. Medians don’t add up to team totals — that’s normal.`,
    typical: g => g.score_share != null
      ? `${D.fav} wins ${pct(g.fav_win)} of sims, and this is its most common winning score (${(g.score_share * 100).toFixed(1)}% of all sims). Sim #${g.sim + 1} is the most typical game that ended this way.`
      : `Sim #${g.sim + 1}: the single game closest to the middle of all ${N}.`,
    flip: g => `${D.dog} wins in ${pct(g.like)} of sims. This is the most typical of those games.`,
    blowout: g => `${D.fav} wins by ${Math.round(D.blow_cut)}+ in ${pct(g.like)} of sims. The most typical of those — possible, not expected.`,
    upset: g => `${D.dog} wins by ${Math.round(D.up_cut)}+ in ${pct(g.like)} of sims — the underdog’s best realistic day.`};
  const CHIP = {median: () => 'Median of ' + N, typical: g => 'Sim #' + (g.sim + 1)};
  let cur = 'median', qsel = 1;

  function logo(t, cls) {
    const u = M.logos[t], bg = col(t), c = cls || '';
    if (!u) return `<div class="bx-logo bx-fb ${c}" style="background:${bg}">${t}</div>`;
    const fb = `var q=this.parentNode;q.classList.add('bx-fb');q.style.background='${bg}';q.innerHTML='${t}'`;
    return `<div class="bx-logo ${c}"><img src="${u}" alt="${t}" onerror="${fb}"></div>`;
  }
  function shot(p) {
    const u = M.shots[p.pid], ini = (p.name || '?').split(' ').map(x => x[0]).join('').slice(0, 2);
    return u ? `<img class="bx-hs" src="${u}" alt="" loading="lazy" onerror="this.outerHTML='<span class=bx-hs>${ini}</span>'">` : `<span class="bx-hs">${ini}</span>`;
  }
  const fmt = (v, med) => { if (med) { const r = Math.round(v * 2) / 2; return Number.isInteger(r) ? r : r.toFixed(1); } return Math.round(v); };
  const el = id => root.querySelector('[data-bx="' + id + '"]');

  function render() {
    const med = cur === 'median', g = med ? D.median : D.games[cur];
    el('tabs').innerHTML = TABS.map(t => {
      const sc = (t.k === 'median' ? D.median : D.games[t.k]).score;
      return `<button class="bx-tab ${t.k === cur ? 'on' : ''}" data-k="${t.k}"><div class="t">${t.t}</div><div class="s">${t.s}</div><div class="p">${A} ${Math.round(sc[1])} – ${H} ${Math.round(sc[0])}</div></button>`;
    }).join('');
    el('tabs').querySelectorAll('.bx-tab').forEach(b => b.onclick = () => { cur = b.dataset.k; qsel = 1; render(); });
    const sc = g.score;
    let mid = `<div class="lbl">${med ? 'Median score' : TABS.find(t => t.k === cur).t}</div>`;
    if (!med) {
      const L = g.line, ot = L[H].length > 4;
      mid += `<table class="bx-ls"><tr><th></th>${['1', '2', '3', '4'].concat(ot ? ['OT'] : []).map(x => `<th class=lbl>${x}</th>`).join('')}<th class=lbl>T</th></tr>` +
        [A, H].map(t => `<tr><td class=c>${t}</td>${L[t].map(v => `<td>${v}</td>`).join('')}<td class=t>${sc[ti(t)]}</td></tr>`).join('') + `</table>`;
    } else mid += `<div class="ledw" style="font-size:24px;margin-top:10px">${H} WINS ${pct(D.homewin)}</div><div class="lbl" style="margin-top:6px">${A} WINS ${pct(1 - D.homewin)}</div>`;
    el('board').innerHTML = `<div class="bx-tm">${logo(A)}<div class="bx-nm"><div class="lbl">${M.city[A] || ''}</div><div class="cond" style="font-size:30px">${nick(A)}</div></div><div class="led bx-big" style="margin-left:auto">${Math.round(sc[1])}</div></div>
      <div class="bx-mid">${mid}</div>
      <div class="bx-tm r">${logo(H)}<div class="bx-nm"><div class="lbl">${M.city[H] || ''}</div><div class="cond" style="font-size:30px">${nick(H)}</div></div><div class="led bx-big" style="margin-right:auto">${Math.round(sc[0])}</div></div>`;
    el('exp').innerHTML = EXP[cur](g);
    el('chip').textContent = (CHIP[cur] || (x => pct(x.like) + ' of sims'))(g);
    const T = g.team, rows = [['Total yards', [0, 1].map(i => T.pass_yds[i] + T.rush_yds[i])], ['Passing', T.pass_yds], ['Rushing', T.rush_yds],
      ['First downs', T.first_downs], ['Plays', T.plays], ['Turnovers', T.turnovers], ['Sacks taken', T.sacks]];
    el('ts').innerHTML = rows.map(([k, v]) => { const a = v[1], h = v[0], s = (a + h) || 1;
      return `<div class="v l">${Math.round(a)}</div><div class="k"><div class="lbl" style="font-size:13px">${k}</div><div class="bx-bar"><div style="width:${a / s * 100}%;background:${col(A)};border-right:2px solid var(--bg)"></div><div style="flex:1;background:${col(H)}"></div></div></div><div class="v">${Math.round(h)}</div>`; }).join('');
    el('two').innerHTML = [A, H].map(t => teamBox(t, g, med)).join('');
    scoring(g, med); pbp(g, med);
  }

  function teamBox(t, g, med) {
    const P = g.players.filter(p => p.team === t), r = v => fmt(v, med);
    const rg = (p, k) => med && p.rng ? `<span class="bx-rg">${p.rng[k][0]}–${p.rng[k][1]}</span>` : '';
    const pass = P.filter(p => p.pass_att > 0).sort((a, b) => b.pass_att - a.pass_att);
    const rush = P.filter(p => p.carries > 0).sort((a, b) => b.carries - a.carries);
    const rec = P.filter(p => p.targets > 0).sort((a, b) => b.targets - a.targets);
    const nmc = (p, pos) => `<td><div class="bx-pl">${shot(p)}<span>${p.name}${pos ? `<span class=bx-pos>${pos}</span>` : ''}</span></div></td>`;
    const tdc = (p, k) => med ? `<td>${pct(p.td)}</td>` : `<td>${p[k]}</td>`;
    let h = `<div class="card"><div class="bx-thead">${logo(t, 'sm')}<div class="n">${nick(t)}</div></div>`;
    h += `<div class="bx-sec">PASSING</div><table class="bx-t"><tr><th>Player</th><th>C/ATT</th><th>YDS</th><th>TD</th><th>INT</th><th>SCK</th></tr>` +
      pass.map(p => `<tr>${nmc(p)}<td class="n2">${r(p.cmp)}/${r(p.pass_att)}</td><td class="y">${r(p.pass_yds)}${rg(p, 'pass_yds')}</td><td>${r(p.pass_td)}</td><td>${r(p.int)}</td><td>${r(p.sacks)}</td></tr>`).join('') + `</table>`;
    h += `<div class="bx-sec">RUSHING</div><table class="bx-t"><tr><th>Player</th><th>CAR</th><th>YDS</th><th>AVG</th><th>${med ? 'ANY TD' : 'TD'}</th></tr>` +
      rush.map(p => `<tr>${nmc(p)}<td class="n2">${r(p.carries)}</td><td class="y">${r(p.rush_yds)}${rg(p, 'rush_yds')}</td><td>${p.carries ? (p.rush_yds / p.carries).toFixed(1) : '–'}</td>${tdc(p, 'rush_td')}</tr>`).join('') +
      (med ? '' : `<tr class="tot"><td>Team</td><td>${g.team.rush_att[ti(t)]}</td><td>${g.team.rush_yds[ti(t)]}</td><td></td><td>${g.team.rush_td[ti(t)]}</td></tr>`) + `</table>`;
    h += `<div class="bx-sec">RECEIVING</div><table class="bx-t"><tr><th>Player</th><th>REC</th><th>TGT</th><th>YDS</th><th>${med ? 'ANY TD' : 'TD'}</th></tr>` +
      rec.map(p => `<tr>${nmc(p)}<td class="n2">${r(p.rec)}</td><td>${r(p.targets)}</td><td class="y">${r(p.rec_yds)}${rg(p, 'rec_yds')}</td>${tdc(p, 'rec_td')}</tr>`).join('') + `</table>`;
    const k = g.kicking[t];
    h += `<div class="bx-sec">KICKING</div><table class="bx-t"><tr><th>Player</th><th>FG</th>${med ? '<th>2+ FG</th>' : '<th>LNG</th>'}<th>XP</th><th>PTS</th></tr><tr>${nmc(k)}<td class="n2">${r(k.fg)}/${r(k.fga)}</td><td>${med ? pct(k.p2fg) : (k.lng || '–')}</td><td class="n2">${r(k.xp)}/${r(k.xpa)}</td><td class="y">${r(k.pts)}</td></tr><tr class="tot"><td>Punts</td><td></td><td></td><td></td><td>${r(k.punts)}</td></tr></table>`;
    const all = g.defense[t] || [], df = med ? all.slice(0, 6) : all.filter((p, i) => i < 6 || p.sk > 0 || p.int > 0);
    h += `<div class="bx-sec">DEFENSE</div><table class="bx-t"><tr><th>Player</th><th>TKL</th><th>SCK</th><th>${med ? 'INT %' : 'INT'}</th></tr>` +
      df.map(p => `<tr>${nmc(p, p.grp)}<td class="n2">${r(p.tk)}</td><td>${med ? (p.sk >= .05 ? p.sk.toFixed(2) : '–') : (p.sk ? p.sk : '–')}</td><td>${med ? (p.p_int >= .03 ? pct(p.p_int) : '–') : (p.int || '–')}</td></tr>`).join('') +
      `<tr class="tot"><td>Team</td><td></td><td>${r(g.team.sacks[1 - ti(t)])}</td><td>${r(g.team.int[1 - ti(t)])}</td></tr></table>`;
    h += `<div class="bx-foot">${med ? 'Shows players who touch the ball in at least 25% of sims. ANY TD = share of sims with a rushing or receiving TD. Defense: median tackles, average sacks, chance of an INT.' : 'Defense shows the top 6 tacklers plus anyone with a sack or INT.'}</div>`;
    return h + `</div>`;
  }

  function scoring(g, med) {
    const e = el('scoring');
    if (med) {
      e.innerHTML = `<div class="lbl" style="margin-bottom:12px">Most common final scores</div><div class="bx-cs">` +
        D.median.common.map(c => `<div class="tile"><div class="ledw" style="font-size:28px">${A} ${c[1]} – ${H} ${c[0]}</div><div class="led" style="font-size:22px;margin-top:6px">${(c[2] * 100).toFixed(1)}%</div></div>`).join('') +
        `</div><div class="bx-foot">Exact final scores are rare — even the most common one shows up in only about 1 of every 100 sims. Pick a game tab to see scoring plays and play-by-play.</div>`;
      return;
    }
    e.innerHTML = `<div class="lbl" style="margin-bottom:6px">Scoring plays</div>` + g.scoring.map(s =>
      `<div class="bx-sp"><div class="q">${s.q > 4 ? 'OT' : 'Q' + s.q}</div><div class="c">${s.clk}</div>${logo(s.tm, 'xs')}<div>${s.txt}</div><div class="sc">${A} ${s.a} – ${H} ${s.h}</div></div>`).join('');
  }

  function pbp(g, med) {
    const e = el('pbp');
    if (med) { e.style.display = 'none'; return; }
    e.style.display = '';
    const qs = [...new Set(g.plays.map(p => p.q))];
    let h = `<div class="bx-explain" style="margin-bottom:10px"><div class="lbl">Play-by-play</div><div class="bx-qbar">` +
      qs.map(q => `<button class="bx-qb ${q === qsel ? 'on' : ''}" data-q="${q}">${q > 4 ? 'OT' : 'Q' + q}</button>`).join('') +
      `<button class="bx-qb ${qsel === 0 ? 'on' : ''}" data-q="0">ALL</button></div></div><div class="bx-pbp">`;
    let last = null;
    g.plays.forEach(p => {
      if (qsel && p.q !== qsel) return;
      if (p.note) { h += `<div class="bx-kick">${p.note.replace(p.tm, M.nick[p.tm] || p.tm)}</div>`; return; }
      if (p.new || p.tm !== last) { h += `<div class="bx-drive">${logo(p.tm, 'xs')}${nick(p.tm)} BALL</div>`; last = p.tm; }
      h += `<div class="bx-pr ${p.score ? 'hit' : ''}"><div class="c">${p.clk}</div><div class="dd">${p.dd}</div><div>${p.txt}</div><div class="s">${p.a}–${p.h}</div></div>`;
    });
    e.innerHTML = h + `</div>`;
    e.querySelectorAll('.bx-qb').forEach(b => b.onclick = () => { qsel = +b.dataset.q; pbp(g, false); });
  }

  render();
})();
