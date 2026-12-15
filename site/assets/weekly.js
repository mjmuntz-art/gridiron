/* Homepage presentation only. Time passage never manufactures final scores. */
(function () {
  "use strict";
  function pools(games, now) {
    const pending = games.filter(g => !g.final);
    const upcoming = pending.filter(g => Number.isFinite(g.kick) && g.kick > now).sort((a,b) => a.kick-b.kick);
    return {pending, upcoming, rotation: upcoming.length ? upcoming : pending.length ? pending : games};
  }
  if (typeof module !== "undefined") module.exports = {pools};
  if (typeof document === "undefined") return;
  const root = document.getElementById("weekly-center");
  if (!root) return;
  const get = id => document.getElementById(id);
  const games = Array.from(root.querySelectorAll(".feature-panel")).map(el => ({
    el, index: Number(el.dataset.game), kick: Date.parse(el.dataset.kick), final: el.dataset.final === "1",
    label: el.dataset.label, edge: el.dataset.edge === "" ? NaN : Number(el.dataset.edge),
    margin: Number(el.dataset.margin), upset: el.dataset.upset === "1", stamp: Date.parse(el.dataset.stamp)
  }));
  if (!games.length) return;
  const buttons = Array.from(root.querySelectorAll("[data-select]"));
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let paused = reduced, selected = null, manual = false, last = Date.now();
  const fmt = ms => Number.isFinite(ms) ? new Intl.DateTimeFormat("en-US",{timeZone:"America/Chicago",weekday:"short",hour:"numeric",minute:"2-digit"}).format(ms) : "—";
  const put = (id, value) => { get(id).textContent = value; };
  function show(g) {
    if (!g) return;
    selected = g;
    games.forEach(x => x.el.hidden = x !== g);
    buttons.forEach(b => b.setAttribute("aria-pressed", String(Number(b.dataset.select) === g.index)));
    put("feature-label", g.final ? "Completed matchup · archived forecast" : Number.isFinite(g.kick) && g.kick <= Date.now() ? "Kickoff passed · awaiting final" : "Featured matchup");
  }
  function pause(value) {
    paused = value; put("feature-play", paused ? "Resume rotation" : "Pause rotation");
    get("feature-play").setAttribute("aria-pressed", String(paused));
  }
  function step(delta) {
    const list = pools(games,Date.now()).rotation;
    const i = list.indexOf(selected);
    show(list[i < 0 ? (delta > 0 ? 0 : list.length-1) : (i+delta+list.length)%list.length]);
  }
  function refresh() {
    const now = Date.now(), {pending,upcoming,rotation} = pools(games,now), next = upcoming[0];
    put("week-status", pending.length ? "Weekly forecast dashboard" : "Week complete · results recorded");
    put("week-remaining", String(pending.length));
    put("week-next", next ? next.label+" · "+fmt(next.kick) : pending.length ? "Awaiting final scores or kickoff data" : "Week complete");
    if (next) {
      const sec = Math.max(0,Math.floor((next.kick-now)/1000));
      put("week-countdown", Math.floor(sec/86400)+"d "+Math.floor(sec/3600)%24+"h "+Math.floor(sec/60)%60+"m "+sec%60+"s");
    } else put("week-countdown","");
    const candidates = upcoming.length ? upcoming : pending;
    const edge = candidates.filter(g => Number.isFinite(g.edge)).sort((a,b)=>b.edge-a.edge)[0];
    const close = candidates.filter(g => Number.isFinite(g.margin)).sort((a,b)=>a.margin-b.margin)[0];
    put("week-edge", edge ? edge.label+" · "+edge.edge.toFixed(1)+" pts" : "—");
    put("week-close", close ? close.label+" · "+close.margin.toFixed(1)+" pts" : "—");
    put("week-upsets", candidates.length ? String(candidates.filter(g=>g.upset).length) : "—");
    put("week-update", fmt(Math.max(...games.map(g=>g.stamp).filter(Number.isFinite))));
    if (!selected || (!manual && !rotation.includes(selected))) { show(rotation[0]); last=now; }
    if (!paused && !document.hidden && !root.contains(document.activeElement) && now-last>=12000) {
      manual=false; step(1); last=now;
    }
    if (selected && !selected.final && Number.isFinite(selected.kick) && selected.kick <= now) put("feature-label","Kickoff passed · awaiting final");
  }
  buttons.forEach(b=>b.addEventListener("click",()=>{manual=true;pause(true);show(games[Number(b.dataset.select)]);}));
  get("feature-prev").addEventListener("click",()=>{manual=true;pause(true);step(-1);});
  get("feature-next").addEventListener("click",()=>{manual=true;pause(true);step(1);});
  get("feature-play").addEventListener("click",()=>{pause(!paused);manual=paused;last=Date.now();refresh();});
  pause(paused);refresh();setInterval(refresh,1000);
})();
