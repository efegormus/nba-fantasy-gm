// The website. Data comes from the local API when a token is known, otherwise from sample.json.
"use strict";

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
// Nothing is certain before Sunday night.
const pct = (v) => (v < 0.01 ? "<1%" : v > 0.99 ? ">99%" : `${Math.round(v * 100)}%`);
const total = (side) => Object.values(side.chance).reduce((a, b) => a + b, 0);
const still = matchMedia("(prefers-reduced-motion: reduce)");

// How the coach says each category, and whether it takes "is" or "are".
const SPOKEN = {
  "FG%": ["shooting", "is"], "FT%": ["free throws", "are"], "3PM": ["threes", "are"],
  PTS: ["points", "are"], REB: ["rebounds", "are"], AST: ["assists", "are"],
  STL: ["steals", "are"], BLK: ["blocks", "are"], TO: ["turnovers", "are"],
};
const FULL = {
  "FG%": "Field goal %", "FT%": "Free throw %", "3PM": "Threes", PTS: "Points", REB: "Rebounds",
  AST: "Assists", STL: "Steals", BLK: "Blocks", TO: "Turnovers",
};
// Categories given up by choice, and those that still count.
const punted = (n) => data.punt.includes(n);
const fought = () => data.categories.filter((n) => !punted(n));
const spokenList = (names) => names.map((n) => SPOKEN[n][0]).join(" and ");
const capital = (s) => s[0].toUpperCase() + s.slice(1);

// Every page with its section and what it is for. Sections with several pages show them as tabs.
const PAGES = {
  matchup: { of: "week", name: "Matchup", what: "The score you can expect this week, the coach's best move, and your chance in all nine categories." },
  pickups: { of: "moves", name: "Pickups", what: "Whom to add and whom to drop, best first." },
  trades: { of: "moves", name: "Trades", what: "Trades that help you and that the other team could accept." },
  team: { of: "team", name: "Roster", what: "Who plays on which day. Mark players who are out here." },
  strategy: { of: "team", name: "Strategy", what: "Fight for all nine categories, or give one up." },
  standings: { of: "league", name: "Standings", what: "How the table should end, and this week's matchups.", league: true },
  playoffs: { of: "league", name: "Playoffs", what: "The bracket round by round, up to the champion.", league: true },
  categories: { of: "league", name: "Categories", what: "Where every team stands in points, rebounds and the rest.", league: true },
  setup: { of: "setup", name: "Setup", what: "Connect your league and get the latest games." },
};
// A category can still turn while both sides have a real chance. The same limits as the coach's.
const AHEAD = 0.75, BEHIND = 0.25;
const standing = (n, c) => (punted(n) ? "given" : c >= AHEAD ? "ahead" : c <= BEHIND ? "behind" : "close");
let page = "matchup";
// picked is the move that the matchup page is trying out.
let data, picked = null, token = "", whose = "ours";

function surname(name) {
  const words = name.split(" ");
  const keep = /^(Jr\.?|Sr\.?|I{2,3}|IV)$/.test(words.at(-1)) ? 2 : 1;
  return words.length > keep ? words.slice(words.length > 2 && keep === 1 ? 1 : -keep).join(" ") : name;
}

// Where this week stands, before and after the picked move.
const sides = () => ({ was: data.week, now: picked ? picked.after : data.week });

/* ---------- court ---------- */

// Drawn to the width it gets. The rim is a sure win and the three-point line is a coin toss.
function geometry(width) {
  const small = width < 560;
  const scale = width / 1200;
  const g = small
    ? { x: width / 2, y: 40, sure: 58, even: width * 0.335, lost: width * 0.86, from: 27, r: 17, odds: 30 }
    : { x: width / 2, y: 66 * scale + 10, sure: 128 * scale, even: 370 * scale, lost: 740 * scale, from: 19, r: 27, odds: 46 };
  g.width = width;
  g.small = small;
  return g;
}

function spot(g, angle, chance) {
  const a = (angle * Math.PI) / 180;
  const wall = (g.width / 2 - g.r - 6) / Math.max(Math.abs(Math.cos(a)), 0.001);
  const far = Math.max(g.even, Math.min(g.lost, wall));
  const r = chance >= 0.5
    ? g.even - (chance - 0.5) * 2 * (g.even - g.sure)
    : g.even + (0.5 - chance) * 2 * (far - g.even);
  return { x: g.x + r * Math.cos(a), y: g.y + r * Math.sin(a), angle, chance };
}

// One lane per category from left to right. Magnets that touch push each other along.
function place(g, chance) {
  const names = data.categories;
  const step = (180 - 2 * g.from) / (names.length - 1);
  const spots = names.map((n, i) => spot(g, 180 - g.from - i * step, chance[n]));
  const wide = g.r * 2 + (g.small ? 3 : 8), tall = g.r + g.odds + 4;
  for (let round = 0; round < 240; round++) {
    for (let i = 0; i < spots.length; i++) {
      for (let j = i + 1; j < spots.length; j++) {
        const [a, b] = [spots[i], spots[j]];
        if (Math.abs(a.x - b.x) < wide && Math.abs(a.y - b.y) < tall) {
          spots[i] = spot(g, Math.min(a.angle + 0.5, 176), a.chance);
          spots[j] = spot(g, Math.max(b.angle - 0.5, 4), b.chance);
        }
      }
    }
  }
  return spots;
}

// Deep enough for the weakest category of every play, so the board never jumps between plays.
function depth(g) {
  const all = [data.week, ...[...data.advice, ...data.pickups].map((m) => m.after)];
  const lowest = Math.max(...all.filter(Boolean).flatMap((side) => place(g, side.chance).map((s) => s.y)));
  return Math.max(lowest, g.y + g.even) + g.odds + 14;
}

function floor(g) {
  const k = g.even / 370;
  const key = 128 * k, deep = 300 * k, side = g.even * Math.cos(0.24), drop = g.even * Math.sin(0.24);
  return `
    <rect class="paint" x="${g.x - key}" y="2" width="${key * 2}" height="${g.y + deep}"/>
    <path class="floor" d="M${g.x - key} 2V${g.y + deep + 2}H${g.x + key}V2"/>
    <circle class="floor" cx="${g.x}" cy="${g.y + deep}" r="${92 * k}"/>
    <path class="floor" d="M${g.x - side} 2V${g.y + drop}A${g.even} ${g.even} 0 0 0 ${g.x + side} ${g.y + drop}V2"/>
    <path class="floor" d="M2 ${g.height}V2H${g.width - 2}V${g.height}"/>
    <path class="floor" d="M${g.x - 46 * k} ${g.y - 22 * k}H${g.x + 46 * k}" style="stroke:var(--ink);stroke-width:4"/>
    <circle class="rim" cx="${g.x}" cy="${g.y}" r="${20 * k}"/>`;
}

// A hand-drawn run: bends a little, and ends in an open arrowhead just short of the magnet.
function route(a, b, g, i) {
  const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy);
  const u = { x: dx / d, y: dy / d };
  const stop = g.r + 6 + Math.max(0, -u.y) * (g.odds - g.r + 4); // leave the number under a magnet free
  if (d < stop + g.r) return "";
  const bend = (i % 2 ? 1 : -1) * Math.min(26, d * 0.16);
  const end = { x: b.x - u.x * stop, y: b.y - u.y * stop };
  const mid = { x: (a.x + end.x) / 2 - u.y * bend, y: (a.y + end.y) / 2 + u.x * bend };
  const t = Math.atan2(end.y - mid.y, end.x - mid.x), h = g.small ? 8 : 13;
  const wing = (off) => `${end.x - h * Math.cos(t + off)} ${end.y - h * Math.sin(t + off)}`;
  return `<path class="route ${b.chance > a.chance ? "up" : "down"}" pathLength="1" d="M${a.x} ${a.y}Q${mid.x} ${mid.y} ${end.x} ${end.y}M${wing(0.5)}L${end.x} ${end.y}L${wing(-0.55)}"/>`;
}

function magnet(name, s, g, i) {
  return `<g class="magnet ${standing(name, s.chance)}" data-i="${i}" transform="translate(${s.x} ${s.y})"><g>
    <circle r="${g.r}"/><text class="name" y="${g.small ? 3.5 : 5}">${esc(name)}</text>
    <text class="odds" y="${g.odds - 3}">${esc(pct(s.chance))}</text></g></g>`;
}

let drawn = 0;
function drawCourt(animate) {
  const width = Math.round($("court").getBoundingClientRect().width);
  if (!data?.week || !width) return;
  drawn = width;
  const g = geometry(width), { was, now } = sides();
  g.height = depth(g);
  const before = place(g, was.chance), spots = place(g, now.chance);
  const moved = data.categories.map((n) => picked && Math.abs(now.chance[n] - was.chance[n]) >= 0.02);
  const line = g.x - g.even * Math.cos(0.24);
  $("court").setAttribute("viewBox", `0 0 ${g.width} ${g.height}`);
  $("court").innerHTML = floor(g)
    + `<text class="tip" x="${g.x + g.even * 0.346 + 8}" y="${g.small ? 18 : 28}" text-anchor="start">sure win</text>`
    + `<text class="tip" x="${line - 8}" y="${g.small ? 18 : 28}" text-anchor="end">${g.small ? "50%" : "coin toss"}</text>`
    + (g.small ? "" : `<text class="tip" x="${g.width - 18}" y="${g.height - 12}" text-anchor="end">long shot</text>`)
    + before.map((s, i) => (moved[i] ? `<circle class="ghost" cx="${s.x}" cy="${s.y}" r="${g.r - 2}"/>` : "")).join("")
    + before.map((s, i) => (moved[i] ? route(s, spots[i], g, i) : "")).join("")
    + spots.map((s, i) => magnet(data.categories[i], s, g, i)).join("");
  if (!animate || still.matches) return;
  for (const el of $("court").querySelectorAll("[data-i]")) {
    const a = before[el.dataset.i], b = spots[el.dataset.i];
    if (a.x !== b.x || a.y !== b.y) {
      el.firstElementChild.animate(
        [{ transform: `translate(${a.x - b.x}px, ${a.y - b.y}px)` }, { transform: "none" }],
        { duration: 520, easing: "cubic-bezier(.3,.9,.3,1)" },
      );
    }
  }
  for (const el of $("court").querySelectorAll(".route")) {
    el.animate([{ strokeDasharray: "1 1", strokeDashoffset: 1 }, { strokeDasharray: "1 1", strokeDashoffset: 0 }], { duration: 520 });
  }
}

/* ---------- words ---------- */

const nameOf = (id) => data.roster.find((p) => p.id === id)?.name ?? "";
const games = (p) => { const n = p.days.filter((on, i) => on && !later(i)).length; return `${n} ${n === 1 ? "game" : "games"}${data.opponent ? " left" : ""}`; };
const isOne = (n) => SPOKEN[n][1] === "is";

// Every category that a move changes, the biggest change first.
const changes = (before, after) => data.categories
  .map((n) => ({ n, was: before.chance[n], now: after.chance[n], by: after.chance[n] - before.chance[n] }))
  .filter((c) => Math.abs(c.by) >= 0.03).sort((a, b) => b.by - a.by);
const goes = (c) => `${capital(SPOKEN[c.n][0])} ${isOne(c.n) ? "goes" : "go"} from ${pct(c.was)} to ${pct(c.now)}`;

// What the coach thinks of the week: where it is decided, and what is gone.
function coachSays() {
  const c = data.week.chance;
  const open = fought().filter((n) => standing(n, c[n]) === "close").sort((a, b) => Math.abs(c[a] - 0.5) - Math.abs(c[b] - 0.5));
  const gone = data.opponent ? fought().filter((n) => c[n] < 0.03) : [];
  const first = open.length ? `${capital(spokenList(open.slice(0, 2)))} ${open.length > 1 || !isOne(open[0]) ? "are" : "is"} close. That's where we ${data.opponent ? "win this week" : "can gain"}.`
    : data.opponent ? "This week is mostly decided. Think about the next one." : "Nothing is close here. Solid is fine.";
  return first + (gone.length ? ` Forget ${spokenList(gone.slice(0, 2))}.` : "");
}

// Why the other team might say yes.
function theirSide(tip) {
  if (tip.partner_category) return `They are ${ordinal(tip.partner_place)} in ${SPOKEN[tip.partner_category][0]}, so they should listen.`;
  return tip.partner_gain >= 0 ? "It helps them too." : "It is about even for them, so ask nicely.";
}

function show(name, v) {
  if (v === null) return "none";
  if (name.endsWith("%")) return (v * 100).toFixed(1);
  return name === "TO" || v >= 30 ? String(Math.round(v)) : v.toFixed(1);
}

/* ---------- this week ---------- */

function score() {
  const won = total(sides().now), of = data.categories.length;
  const side = (name, n, who) => `<span class="${who}"><small>${esc(name)}</small><b>${n.toFixed(1)}</b></span>`;
  $("score").innerHTML = side(data.team, won, "us") + side(data.opponent || "Average team", of - won, "them");
  const count = { ahead: 0, close: 0, behind: 0, given: 0 };
  for (const n of data.categories) count[standing(n, sides().now.chance[n])]++;
  const words = { ahead: "ahead", close: "close", behind: "behind", given: "given up" };
  const kinds = Object.keys(count).filter((k) => count[k]);
  const left = data.opponent ? (data.days_left === 1 ? "Last day of the week." : `${data.days_left} days left.`) : "The next seven days.";
  $("tally").innerHTML = `<span class="pips" aria-hidden="true">${kinds.map((k) => `<i class="${k}"></i>`.repeat(count[k])).join("")}</span><span>${
    kinds.map((k) => `${count[k]} ${words[k]}`).join(", ")}. ${left}</span>`;
}

// What the person can say about a free agent. Without the whole league nobody knows who is free.
const acts = (m) => (data.sample ? "" : `<button type="button" class="quiet" data-taken="${esc(m.joins.id)}">${esc(surname(m.joins.name))} is taken</button><button type="button" class="quiet" data-hurt="${esc(m.joins.id)}">He is hurt</button>`);

function bestMove() {
  const best = data.pickups[0];
  $("says").textContent = coachSays();
  if (!best) {
    $("move").textContent = "Keep your players";
    $("move-why").textContent = "No free agent makes you better this week. Set your lineup every day.";
    $("move-do").innerHTML = `<a class="main" href="#trades">Look at trades</a>`;
    return;
  }
  const up = changes(data.week, best.after).filter((c) => c.by > 0 && !punted(c.n));
  $("move").innerHTML = `Drop ${esc(nameOf(best.leaves))}, <span>add ${esc(best.joins.name)}</span>`;
  $("move-why").textContent = up.length ? `${goes(up[0])}${up[1] ? `, ${SPOKEN[up[1].n][0]} from ${pct(up[1].was)} to ${pct(up[1].now)}` : ""}.` : `He has ${games(best.joins)}.`;
  $("move-do").innerHTML = `<button type="button" class="main" data-try="pickups 0" aria-pressed="${picked === best}">${picked === best ? "Take it back" : "Try this move"}</button><a href="#pickups">All pickups</a>${acts(best)}`;
}

function numbers() {
  const { was, now } = sides();
  $("scores-hint").textContent = data.opponent ? `What both teams should have on Sunday night, counting everything since Monday.${picked ? " Crossed out is without the move." : ""}`
    : `The next seven days against an average team of your league.${picked ? " Crossed out is without the move." : ""}`;
  const groups = { ahead: "Ahead", close: "Close", behind: "Behind", given: "Given up" };
  const names = Object.keys(groups).map((k) => [k, data.categories.filter((n) => standing(n, now.chance[n]) === k).sort((a, b) => now.chance[b] - now.chance[a])]);
  $("numbers").tBodies[0].innerHTML = names.filter(([, list]) => list.length).map(([k, list]) => `<tr class="group ${k}"><th colspan="5">${groups[k]}</th></tr>`
    + list.map((n) => {
      const [a, b] = [show(n, was.you[n]), show(n, now.you[n])], c = now.chance[n];
      const i = data.advice.findIndex((m) => m.category === n), tip = data.advice[i];
      return `<tr class="${k}${tip ? " tipped" : ""}"><td>${FULL[n]}${n === "TO" ? "<small>fewer wins</small>" : ""}</td><td>${a === b ? a : `<s>${a}</s> ${b}`}</td><td><span class="bar"><i style="left:${(c * 100).toFixed(1)}%"></i></span></td><td>${show(n, now.them[n])}</td><td>${esc(pct(c))}</td></tr>${
        tip ? `<tr class="tip"><td colspan="5"><button type="button" data-try="advice ${i}" aria-pressed="${tip === picked}"><span>Add <b>${esc(tip.joins.name)}</b>, drop ${esc(nameOf(tip.leaves))}</span><em>${esc(pct(data.week.chance[n]))} to ${esc(pct(tip.after.chance[n]))}</em></button></td></tr>` : ""}`;
    }).join("")).join("");
}

function matchup(animate) {
  score(); bestMove(); numbers(); drawCourt(animate);
  $("under").textContent = picked ? `With ${picked.joins.name} instead of ${nameOf(picked.leaves)}.` : "The closer to the rim, the surer the category.";
  $("wipe").hidden = !picked;
}

/* ---------- moves ---------- */

const size = (gain) => (gain >= 0.3 ? "Big help" : gain >= 0.1 ? "Helps" : "Small help");

function effects(before, after) {
  const all = changes(before, after);
  const shown = [...all.filter((c) => c.by > 0).slice(0, 3), ...all.filter((c) => c.by < 0).slice(-2)];
  return `<ul class="effects">${shown.map((c) => `<li class="${punted(c.n) ? "given" : c.by > 0 ? "up" : "down"}"><b>${esc(c.n)}</b> ${esc(pct(c.was))} to ${esc(pct(c.now))}</li>`).join("")}</ul>`;
}

const without = () => (data.punt.length ? ` ${capital(spokenList(data.punt))} ${data.punt.length > 1 || !isOne(data.punt[0]) ? "are" : "is"} not counted, because you gave that up.` : "");

function pickups() {
  const list = data.pickups.slice(0, 6), best = list[0];
  $("pickups-says").textContent = best ? `Start with ${best.joins.name}. He has ${games(best.joins)}, and ${nameOf(best.leaves)} can go.` : "Nobody out there beats what we have. Sit tight.";
  $("pickups-lead").textContent = list.length ? `Pick one. These are alternatives, judged ${data.opponent ? `against ${data.opponent}` : "over the next seven days"}.${data.complete || data.sample ? "" : " Check in Yahoo that he is free."}${without()}` : "No free agent helps you this week.";
  $("pickups-list").innerHTML = list.map((m, i) => `<li>
    <p class="size">${size(m.gain)}${i ? "" : " <span>Coach's pick</span>"}</p>
    <div class="swap"><p><small>Drop</small><b>${esc(nameOf(m.leaves))}</b></p><p><small>Add</small><b>${esc(m.joins.name)}</b><em>${esc(m.joins.nba_team)}, ${games(m.joins)}</em></p></div>
    ${effects(data.week, m.after)}<div class="more"><p class="acts">${acts(m)}</p></div></li>`).join("");
  const undo = (label, people, kind) => (people?.length ? `${label}: ${people.map((p) => `${esc(p.name)} <button type="button" class="quiet" data-undo="${kind}" data-id="${esc(p.id)}">undo</button>`).join(" ")} ` : "");
  $("gone").innerHTML = undo("Taken", data.taken, "taken") + undo("Hurt", data.marked_free, "mark");
  $("gone").hidden = !$("gone").innerHTML;
  $("hold").hidden = !data.held_injured.length;
  $("hold").innerHTML = `<b>Don't drop ${esc(data.held_injured.join(", "))}.</b> Likely out now, but better than the free agents when healthy.`;
}

// A message to send, so that an idea becomes an offer.
function offer(m) {
  const best = Object.entries(m.partner_changes).sort((a, b) => b[1] - a[1])[0];
  return `Hey, would you trade ${m.joins.name} for ${nameOf(m.leaves)}?${best[1] >= 0.02 ? ` It would help you in ${SPOKEN[best[0]][0]}.` : ""}`;
}

// The coach's trades lead the list, followed by the others.
function offers() {
  const key = (m) => `${m.leaves} ${m.joins.id}`, first = new Set(data.trade_advice.map(key));
  return [...data.trade_advice, ...data.trades.filter((m) => !first.has(key(m)))].slice(0, 6);
}

function trades() {
  const list = offers(), tip = data.trade_advice[0];
  $("trades-says").textContent = tip ? `We're only ${ordinal(tip.place)} in ${SPOKEN[tip.category][0]}. ${tip.joins.name} helps there, and ${nameOf(tip.leaves)} is the price.`
    : data.complete ? "No trade fixes a weak spot without hurting us. Don't force it." : "I need to see every team before I talk trades.";
  $("trades-lead").textContent = list.length ? `Judged over the next four weeks.${without()}` : data.complete ? "No fair trade helps you right now." : "Trades need every team in the league, which comes with Yahoo.";
  $("trades-list").innerHTML = list.map((m, i) => `<li>
    <p class="size">${size(m.gain)}${m.category ? ` <span>Coach's pick for ${SPOKEN[m.category][0]}</span>` : ""}</p>
    <div class="swap"><p><small>Give</small><b>${esc(nameOf(m.leaves))}</b></p><p><small>Get</small><b>${esc(m.joins.name)}</b><em>from ${esc(m.partner)}</em></p></div>
    ${effects(m.before, m.after)}<div class="more"><p class="why">${esc(theirSide(m))}</p><p class="acts"><button type="button" class="quiet" data-copy="${i}">Copy an offer</button></p></div></li>`).join("");
}

$("trades-list").addEventListener("click", async (e) => {
  const b = e.target.closest("[data-copy]");
  if (!b) return;
  const text = offer(offers()[b.dataset.copy]), line = b.closest("li").querySelector(".why");
  line.textContent = `“${text}”`;
  try { await navigator.clipboard.writeText(text); b.textContent = "Copied"; } catch { b.textContent = "Select the text to copy it"; }
});

// Buttons about a move, wherever the move is shown.
document.addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  const { taken, hurt, undo, id } = b.dataset;
  if (b.dataset.try) {
    const [list, i] = b.dataset.try.split(" "), move = data[list][i];
    pick(picked === move ? null : move);
    document.querySelector(`[data-try="${b.dataset.try}"]`)?.focus({ preventScroll: true });
  } else if (taken) change(() => call("/api/v1/taken", "PUT", { player_id: taken }));
  else if (hurt) change(() => call("/api/v1/availability", "PUT", { player_id: hurt, mark: { status: "out" } }));
  else if (undo === "taken") change(() => call("/api/v1/taken", "PUT", { player_id: id, taken: false }));
  else if (undo === "mark") change(() => call("/api/v1/availability", "PUT", { player_id: id, mark: null }));
});

// Saves something and redraws. The board fades while it works, and problems appear on top of it.
async function change(action) {
  document.body.classList.add("busy");
  try { await action(); await reload(); } catch (error) { notice(esc(error.message)); if (data) view(); }
  document.body.classList.remove("busy");
}

function notice(html, ...actions) {
  $("notice").hidden = !html;
  $("notice").innerHTML = html ? `<span>${html}</span>` : "";
  for (const [text, action] of actions) {
    const b = Object.assign(document.createElement("button"), { type: "button", textContent: text });
    b.addEventListener("click", action);
    $("notice").append(b);
  }
}

const day = (iso) => { const [y, m, d] = iso.split("-").map(Number); return new Date(y, m - 1, d); };
const short = (iso, options) => day(iso).toLocaleDateString("en-US", options);

// What the person knows about a player: nothing, out, out until a date, or playing.
function marker(p) {
  if (data.sample || !p.nba_team) return "";
  const now = !p.marked ? "" : p.marked.status === "playing" ? "playing" : p.marked.back ? "until" : "out";
  const choice = (value, text) => `<option value="${value}"${value === now ? " selected" : ""}>${text}</option>`;
  const look = now === "playing" ? "on" : now ? "set" : "";
  return `<span class="mark" data-id="${esc(p.id)}"><select class="${look}" aria-label="Is ${esc(p.name)} playing?">${
    choice("", "Auto")}${choice("out", "Out")}${choice("until", "Out until")}${choice("playing", "Playing")}</select>${
    now === "until" ? `<input class="set" type="date" value="${p.marked.back}" aria-label="${esc(p.name)} is back on">` : ""}</span>`;
}

// Days after Sunday belong to the next matchup.
const later = (i) => (data.opponent && i >= data.days_left ? " later" : "");

function roster() {
  $("roster").tHead.innerHTML = `<tr><th>Player</th>${data.days.map((d, i) =>
    `<th class="d${later(i)}">${short(d, { weekday: "short" }).slice(0, 2)}<br>${day(d).getDate()}</th>`).join("")}<th class="g">${data.opponent ? "Games left" : "Games"}</th></tr>`;
  const theirs = whose === "theirs" && data.opponent;
  $("whose").hidden = !data.opponent_roster.length;
  $("theirs-tab").textContent = data.opponent || "";
  $("ours").setAttribute("aria-pressed", !theirs);
  $("theirs-tab").setAttribute("aria-pressed", Boolean(theirs));
  const row = (p) => {
    const out = p.chance < 0.5 && !p.marked;
    const last = p.reported && !p.marked ? `Yahoo says ${esc(p.reported)}` : p.last_played ? `last played ${short(p.last_played, { month: "short", day: "numeric" })}` : "no game this season";
    return `<tr class="${out ? "faint" : ""}"><td><b>${esc(p.name)}</b>${out ? `<small>${last}</small>` : ""}${marker(p)}</td>${
      p.days.map((on, i) => `<td class="d${later(i)}">${on ? '<i class="dot" role="img" aria-label="plays"></i>' : ""}</td>`).join("")
    }<td class="g">${p.days.filter((on, i) => on && !later(i)).length}</td></tr>`;
  };
  $("roster").tBodies[0].innerHTML = (theirs ? data.opponent_roster : data.roster).map(row).join("");
}

/* ---------- strategy ---------- */

let compared = 0;
async function strategy() {
  const full = data.punt.length >= 2;
  $("punts").innerHTML = data.categories.map((n) => {
    const on = punted(n), off = data.sample ? !data.plays[n] && !on : full && !on;
    return `<button type="button" data-n="${esc(n)}" aria-pressed="${on}"${off ? " disabled" : ""} aria-label="Give up ${SPOKEN[n][0]}"><b>${esc(n)}</b><small>${esc(pct(data.month.chance[n]))}</small></button>`;
  }).join("");
  $("plans").hidden = true;
  $("plans-note").textContent = "";
  $("plan-says").textContent = data.punt.length ? `We gave up ${spokenList(data.punt)}. Let me see what it costs.` : "Let me look at the other rosters.";
  const mine = ++compared;
  let result;
  try { result = data.sample ? data.strategy : await call("/api/v1/strategy"); } catch (error) { result = { reason: error.message }; }
  if (mine !== compared) return; // another choice was made meanwhile
  if (result.status !== "ready") {
    $("plan-says").textContent = data.punt.length ? `We gave up ${spokenList(data.punt)}. I won't bring it up again.` : "Without the other rosters I can't compare plans. You can still choose.";
    $("plans-note").textContent = result.reason;
    return;
  }
  const same = (a, b) => a.length === b.length && a.every((n) => b.includes(n));
  const balanced = result.plans.find((p) => !p.punt.length), chosen = result.plans.find((p) => same(p.punt, data.punt));
  const cheap = result.plans.filter((p) => p.punt.length === 1).sort((a, b) => b.expected - a.expected)[0];
  const cost = balanced.expected - (chosen ?? balanced).expected;
  $("plan-says").textContent = !data.punt.length
    ? `Stay balanced and keep all nine alive.${cheap ? ` If you want to give one up, make it ${SPOKEN[cheap.punt[0]][0]}. That costs the least.` : ""}`
    : cost >= 0.1 ? `Giving up ${spokenList(data.punt)} costs us about ${cost.toFixed(2)} categories a week. Balanced looks better.`
      : `Giving up ${spokenList(data.punt)} costs us next to nothing. I can work with that.`;
  $("plans").hidden = false;
  const order = [balanced, ...result.plans.filter((p) => p !== balanced).sort((a, b) => b.expected - a.expected)];
  $("plans").tBodies[0].innerHTML = order.map((p) => `<tr class="${p === chosen ? "ours" : ""}"><td>${p.punt.length ? `Give up ${esc(p.punt.join(" and "))}` : "Balanced"}</td><td>${p.expected.toFixed(2)}</td></tr>`).join("");
  $("plans-note").textContent = `Of nine, after your best ${result.moves} moves under each plan, if the other teams agree. Today it is ${result.now.toFixed(2)}. Plans less than 0.1 apart are a tie. In replays of two real seasons, giving up a category did not win more than staying balanced.${data.sample ? " This sample only has plans for its weakest categories." : ""}`;
}
$("punts").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  const n = b.dataset.n, punt = punted(n) ? data.punt.filter((c) => c !== n) : [...data.punt, n];
  // The sample league has the plays of a few plans with it, one category at a time.
  if (data.sample) { Object.assign(data, data.plays[punted(n) ? "" : n]); picked = null; strategy(); return; }
  change(() => call("/api/v1/strategy", "PUT", { punt })).then(() => $("punts").querySelector(`[data-n="${CSS.escape(n)}"]`)?.focus({ preventScroll: true }));
});

function pick(move) { picked = move; matchup(true); }
$("wipe").addEventListener("click", () => pick(null));
new ResizeObserver(() => { if (Math.round($("court").getBoundingClientRect().width) !== drawn) drawCourt(false); }).observe($("court"));

/* ---------- league ---------- */

const ROUND = { 1: "Final", 2: "Semifinals", 4: "Quarterfinals", 8: "Round of 16" };
const TROPHY = `<svg viewBox="0 0 64 64" aria-hidden="true"><path d="M18 8h28c1 17-3 29-14 31C21 37 17 25 18 8z" fill="#eab02c"/><path d="M18 13C8 11 8 27 21 28M46 13c10-2 10 14-3 15" fill="none" stroke="#eab02c" stroke-width="3.4"/><path d="M29 38h6l2 10H27z" fill="#c98f12"/><path d="M20 48h24v8H20z" fill="#124536"/></svg>`;
const ordinal = (n) => `${n}${n % 100 > 10 && n % 100 < 14 ? "th" : ["th", "st", "nd", "rd"][n % 10] ?? "th"}`;
let forecast = null;

// The same coach speaks on the other pages.
for (const spot of document.querySelectorAll(".face")) {
  const twin = document.querySelector(".coach svg").cloneNode(true);
  for (const el of twin.querySelectorAll("[id]")) el.removeAttribute("id");
  twin.setAttribute("viewBox", "84 6 204 204");
  spot.append(twin);
}

function teamLine(team, game) {
  if (!team) return "";
  const won = team.id === game.winner;
  const note = game.chance === null ? "bye" : won ? pct(game.chance) : "";
  return `<p class="${won ? "through" : "beaten"}${team.mine ? " ours" : ""}"><span>${esc(team.name)}</span><small>${esc(note)}</small></p>`;
}

function leagueTables() {
  const { season, teams: rows, categories } = forecast;
  $("leaders").tHead.innerHTML = `<tr><th>Team</th>${categories.map((c) => `<th title="${esc(FULL[c] ?? c)}">${esc(c)}</th>`).join("")}<th>Average</th></tr>`;
  $("leaders").tBodies[0].innerHTML = rows.map((t) => `<tr class="${t.mine ? "ours" : ""}"><td>${esc(t.name)}</td>${categories.map((c) => {
    const place = t.places[c], look = place <= 3 ? "top" : place > rows.length - 3 ? "low" : "";
    return `<td title="${esc(show(c, t.values[c]))} a week"><span class="p ${look}">${place}</span></td>`;
  }).join("")}<td class="avg">${t.average_place.toFixed(1)}</td></tr>`).join("");
  if (!season) return;
  $("final").tBodies[0].innerHTML = season.table.map((t) => {
    const look = [t.mine ? "ours" : "", t.place === season.playoff_teams ? "cut" : ""].join(" ");
    const record = (...parts) => parts.map(Math.round).join("-");
    return `<tr class="${look}"><td><i>${t.place}</i>${esc(t.name)}</td><td>${record(...(t.now[2] ? t.now : t.now.slice(0, 2)))}</td><td>${record(t.wins, t.losses)}</td><td>${esc(pct(t.playoffs))}</td><td>${esc(pct(t.champion))}</td></tr>`;
  }).join("");
  $("matchups-title").textContent = `Week ${season.week}`;
  $("matchups").innerHTML = season.matchups.map(({ teams: [a, b], won }) => {
    const side = (t, ahead) => `<span class="${ahead ? "ahead" : ""}${t.mine ? " ours" : ""}">${esc(t.name)}</span>`;
    return `<li>${side(a, won[0] > won[1])}<b>${won[0].toFixed(1)} : ${won[1].toFixed(1)}</b>${side(b, won[1] > won[0])}</li>`;
  }).join("");
}

function playoffs() {
  const { season } = forecast;
  if (!season) return;
  const byTitle = [...season.table].sort((a, b) => b.champion - a.champion), top = byTitle[0];
  const final = season.bracket.at(-1)[0], winner = season.table.find((t) => t.id === final.winner);
  const name = (t) => (t.mine ? "You" : t.name), next = byTitle[1];
  // Within three points nobody is the favourite, they just share the best chances.
  $("favourite").textContent = top.champion - next.champion < 0.03 ? `The title is between ${top.mine ? "you" : top.name} and ${next.mine ? "you" : next.name}`
    : top.mine ? "You are the title favourite" : `${top.name} is the title favourite`;
  $("favourite-why").textContent = `In 10,000 simulated seasons, ${name(top)} won ${pct(top.champion)} and ${name(next)} ${pct(next.champion)}. Below are the playoffs if every favourite wins, with the favourite's chance in each game.`;
  $("bracket").innerHTML = season.bracket.map((games) => `<div class="round"><h3>${ROUND[games.length] ?? "Round"}</h3><div>${
    games.map((g) => `<div class="game">${g.teams.map((t) => teamLine(t, g)).join("")}</div>`).join("")}</div></div>`).join("")
    + `<div class="champion">${TROPHY}${esc(winner.name)}<small>champion if every favourite wins</small></div>`;
  const me = season.table.find((t) => t.mine), mine = forecast.teams.find((t) => t.mine);
  const weak = forecast.categories.filter((n) => !punted(n)).sort((a, b) => mine.places[b] - mine.places[a])[0];
  $("league-coach").textContent = me.playoffs > 0.9 ? `We should finish ${ordinal(me.place)}. Now get better at ${SPOKEN[weak][0]}, where we are ${ordinal(mine.places[weak])}.`
    : `We're heading for ${ordinal(me.place)}, with a ${pct(me.playoffs)} chance of the playoffs. Start with ${SPOKEN[weak][0]}: we are ${ordinal(mine.places[weak])} there.`;
}

const LEAGUE_IDS = ["standings-lead", "favourite-why", "leaders-note"];
async function league() {
  const message = (title, text) => {
    $("favourite").textContent = title;
    for (const id of LEAGUE_IDS) $(id).textContent = text;
    $("bracket").replaceChildren();
    $("league-coach").textContent = "I coach teams, not guesses.";
    for (const el of document.querySelectorAll('[data-on="standings"] .pair, [data-on="categories"] .scroll')) el.hidden = true;
  };
  if (data?.sample) forecast = data.forecast;
  else {
    if (!forecast) message("Playoffs", "Playing 10,000 seasons. This takes a few seconds.");
    try { forecast = await call("/api/v1/league/forecast"); } catch (error) { message("Playoffs", error.message); return; }
  }
  if (forecast.status !== "ready") {
    message("Playoffs", `${forecast.reason} Connect Yahoo under Setup, and this page fills up.`);
    forecast = null;
    return;
  }
  for (const el of document.querySelectorAll('[data-on="standings"] .pair, [data-on="categories"] .scroll')) el.hidden = false;
  leagueTables();
  if (!forecast.season) {
    message("Playoffs", forecast.why_no_season);
    document.querySelector('[data-on="categories"] .scroll').hidden = false;
    $("leaders-note").textContent = "";
    return;
  }
  const { season } = forecast;
  $("standings-lead").textContent = `After week ${season.week - 1}, and how it should look when the playoffs begin. The best ${season.playoff_teams} teams get in, above the dark line.`;
  const mine = forecast.teams.find((t) => t.mine), by = [...forecast.categories].sort((a, b) => mine.places[a] - mine.places[b]);
  $("leaders-note").textContent = `You are best in ${SPOKEN[by[0]][0]} (${ordinal(mine.places[by[0]])}) and weakest in ${SPOKEN[by.at(-1)][0]} (${ordinal(mine.places[by.at(-1)])}).`;
  playoffs();
}

// One address per page, so that links and the back button work.
const OLD = { week: "matchup", league: "standings" };
function view() {
  const asked = location.hash.slice(1);
  page = PAGES[asked] ? asked : OLD[asked] ?? "matchup";
  // Without a league the other pages are empty, so go to the steps that fill them.
  if (!data && page !== "setup" && page !== "matchup") { location.replace("#setup"); return; }
  const { of, name, league: needsLeague } = PAGES[page];
  for (const el of document.querySelectorAll("[data-on]")) el.hidden = el.dataset.on !== page;
  for (const a of document.querySelectorAll("[data-of]")) {
    if (a.dataset.of === of) a.setAttribute("aria-current", a.hash === `#${page}` ? "page" : "true");
    else a.removeAttribute("aria-current");
  }
  const near = Object.entries(PAGES).filter(([, p]) => p.of === of);
  $("tabs").hidden = near.length < 2;
  $("tabs").innerHTML = near.map(([id, p]) => `<a href="#${id}"${id === page ? ' aria-current="page"' : ""}>${p.name}</a>`).join("");
  document.title = `${name}, Fantasy Board`;
  const draw = { matchup, pickups, trades, team: roster, strategy, setup }[page];
  if (draw && (data || page === "setup")) draw();
  if (needsLeague) league();
}
window.addEventListener("hashchange", () => { picked = null; view(); window.scrollTo(0, 0); });

/* ---------- loading ---------- */

function blank(title, text) {
  data = null;
  notice("");
  $("blank").hidden = false;
  $("game").hidden = true;
  $("blank-title").textContent = title;
  $("blank-text").textContent = text;
  $("next").replaceChildren();
}

function showBoard(loaded) {
  data = loaded;
  picked = null;
  $("blank").hidden = true;
  $("game").hidden = false;
  const through = short(data.data_through, { month: "long", day: "numeric", year: "numeric" });
  $("source").textContent = data.stale ? `Last box score is from ${through}. Update the data.` : `Box scores up to ${through}`;
  $("about").innerHTML = data.sample
    ? "<b>This is a sample league.</b> The players and box scores are real, the teams are made up. To see your own league, start the app on your computer: <code>python scripts/start.py</code>."
    : `<b>${esc(data.team)}.</b> ${data.opponent ? "Yahoo only counts players who were in the lineup, so its score can differ." : "Without an opponent, you are compared with the average of your league."}${data.unmatched.length ? ` Without NBA data, and counted as zero: ${esc(data.unmatched.join(", "))}.` : ""}`;
  document.body.classList.toggle("sample", Boolean(data.sample));
  if (data.sample) notice("This is a sample league with real players.");
  else if (data.new_week) {
    notice("It's a new week. Who are you playing?", ["Change opponent", () => (data.complete ? location.hash = "#setup" : sheetButton())], ["Same opponent", confirmRosters]);
  } else if (data.old) {
    notice(`Players entered on ${short(data.entered, { weekday: "long" })}. Still right?`, ["Yes", confirmRosters], ["Edit", sheetButton]);
  } else notice("");
}
// After every load the league is stale, so it is read again when it is looked at.
const reload = async () => { await load(); forecast = null; view(); };
const confirmRosters = () => change(() => call("/api/v1/rosters/confirm", "POST"));

async function call(path, method = "GET", body) {
  const headers = { Authorization: `Bearer ${token}` };
  if (body) headers["Content-Type"] = "application/json";
  const answer = await fetch(path, { method, headers, body: body && JSON.stringify(body) })
    .catch(() => { throw new Error("The app is not running. Start it again, then reload this page."); });
  const reply = await answer.json().catch(() => ({}));
  if (!answer.ok) {
    const detail = typeof reply.detail === "string" ? reply.detail : "That could not be saved.";
    throw Object.assign(new Error(detail), { status: answer.status });
  }
  return reply;
}

let asked = 0;
async function load() {
  const mine = ++asked; // only the latest answer may draw
  // The start script passes the token after #. Keep it in this browser and take it out of the address.
  if (/^#[\w-]{32,}$/.test(location.hash)) {
    token = location.hash.slice(1);
    history.replaceState(null, "", location.pathname);
    try { localStorage.setItem("token", token); } catch { /* private window: lasts until the tab reloads */ }
  } else {
    try { token = localStorage.getItem("token") || ""; } catch { /* private window */ }
  }
  if (!token) return showBoard(await (await fetch("sample.json")).json());
  try {
    const board = await call("/api/v1/board");
    if (mine !== asked) return;
    if (board.status === "ready") showBoard(board);
    else {
      const { configured } = await call("/api/v1/yahoo");
      blank("Who is on your team?", board.source ? board.reason : configured ? "Connect Yahoo, and the coach reads your whole league." : "Add your players and your opponent's, and the coach will have a plan.");
      button(configured ? "Connect Yahoo" : "Add players", sheetButton);
    }
  } catch (error) {
    if (error.status === 401) {
      try { localStorage.removeItem("token"); } catch { /* nothing was stored */ }
      blank("This link has expired", "Start the app again to open your board.");
    } else blank("The app is not answering", "Start it with: python scripts/start.py");
  }
}

// Setup: three steps, each with what is done and the button for it.
const plain = (text, action) => ({ text, action });
async function update(b) {
  await call("/api/v1/projections/refresh", "POST");
  if (data?.source === "yahoo" && (await call("/api/v1/yahoo")).connected) await readLeague(data.league_id);
  await reload();
}

async function setup() {
  const sample = !token;
  const yahoo = sample ? null : await call("/api/v1/yahoo").catch(() => null);
  $("setup-lead").textContent = sample ? "You are looking at a sample league. These are the steps once the app runs on your computer."
    : data ? "You are ready. Come back here to change something or to get last night's games." : "Three steps, and the coach can start.";
  const steps = [
    { title: "Your league", done: Boolean(data) && !sample,
      text: data && !sample ? (data.complete ? `${data.team}, read from ${data.source === "yahoo" ? "Yahoo" : "your file"}.` : `${data.roster.length} players on your team, ${data.opponent_roster.length} on your opponent's.`)
        : yahoo?.configured || sample ? "Sign in with Yahoo and choose your league. Private leagues work too." : "Type your players and your opponent's. Once Yahoo has approved the app, it reads them for you.",
      button: sample ? null : plain(yahoo?.configured ? (yahoo.connected ? "Read my league again" : "Connect Yahoo") : data ? "Change players" : "Add players", sheetButton) },
    { title: "This week's opponent", done: Boolean(data?.opponent) && !data?.new_week && !sample,
      text: data?.opponent && !sample ? `${data.opponent}. Yahoo's weeks run from Monday to Sunday.` : "The advice is about beating one team, so the board has to know which.",
      select: data && data.complete && !sample },
    { title: "Last night's games", done: Boolean(data) && !data.stale && !sample,
      text: data ? `Box scores up to ${short(data.data_through, { month: "long", day: "numeric" })}. Starting the app gets new ones by itself.` : "The app gets them when it starts.",
      button: sample ? null : plain("Get the latest games", update) },
  ];
  $("steps").innerHTML = steps.map((s, i) => `<li class="${s.done ? "done" : ""}"><span class="tick" aria-hidden="true">${s.done ? `<svg viewBox="0 0 26 26"><path d="M6 14l5 5L20 8"/></svg>` : i + 1}</span>
    <div><h3>${s.title}</h3><p>${esc(s.text)}</p>${s.select ? `<label for="opponent">Opponent</label> <select id="opponent">${options(data.teams, data.opponent_id, "Average of the league")}</select>` : ""}${
    s.button ? `<button type="button" class="main" data-i="${i}">${s.button.text}</button>` : ""}</div></li>`).join("");
  for (const b of $("steps").querySelectorAll("button")) {
    b.addEventListener("click", async () => {
      const label = b.textContent, { action } = steps[b.dataset.i].button;
      b.disabled = true;
      if (action === update) b.textContent = "Getting the games";
      try { await action(); } catch (error) { notice(esc(error.message)); }
      if (b.isConnected) { b.disabled = false; b.textContent = label; }
    });
  }
  $("opponent")?.addEventListener("change", (e) => change(() => call("/api/v1/opponent", "PUT", { team_id: e.target.value || null })));
}
$("guide").innerHTML = Object.entries(PAGES).filter(([id]) => id !== "setup")
  .map(([id, p]) => `<dt><a href="#${id}">${p.name}</a></dt><dd>${esc(p.what)}</dd>`).join("");

for (const [id, side] of [["ours", "ours"], ["theirs-tab", "theirs"]]) {
  $(id).addEventListener("click", () => { whose = side; roster(); });
}

$("roster").addEventListener("change", async (e) => {
  const box = e.target.closest(".mark");
  if (!box) return;
  const choice = box.querySelector("select").value;
  let mark = null;
  if (choice === "until") {
    let date = box.querySelector("input");
    if (!date) {
      // Ask for the day first. Nothing changes until there is one.
      date = Object.assign(document.createElement("input"), { type: "date", className: "set", min: data.days[1] });
      date.setAttribute("aria-label", "Back on");
      box.append(date);
      date.focus();
      return;
    }
    if (!date.value) return;
    if (date.value < data.days[1]) { notice("Choose a day after today, or set him to Playing."); return; }
    mark = { status: "out", back: date.value };
  } else if (choice) mark = { status: choice };
  const id = box.dataset.id;
  await change(() => call("/api/v1/availability", "PUT", { player_id: id, mark }));
  document.querySelector(`.mark[data-id="${CSS.escape(id)}"] select`)?.focus({ preventScroll: true });
});

/* ---------- rosters ---------- */

const options = (teams, chosen, none) => (none ? `<option value="">${none}</option>` : "")
  + teams.map((t) => `<option value="${esc(t.id)}"${t.id === chosen ? " selected" : ""}>${esc(t.name)}</option>`).join("");

function button(text, action) {
  const b = Object.assign(document.createElement("button"), { textContent: text, className: "main" });
  b.addEventListener("click", async () => {
    b.disabled = true;
    try { await action(); } catch (error) { $("blank-text").textContent = error.message; }
    b.disabled = false;
  });
  $("next").append(b);
}

const SIDES = ["mine", "theirs"];
let people = [], teams = { mine: [], theirs: [] }, opened = "", warned = false;
const draft = () => JSON.stringify([teams, $("rival").value.trim()]);

function wrong(text) { $("wrong").textContent = text; }

// Runs a button's work with the button off, and shows what went wrong next to it.
async function work(b, label, action) {
  const before = b.textContent;
  b.disabled = true;
  b.textContent = label;
  wrong("");
  try { await action(); } catch (error) { wrong(error.message); }
  b.disabled = false;
  b.textContent = before;
}

async function getPeople() {
  const ask = () => call("/api/v1/players");
  return (await ask().catch(async (error) => {
    if (error.status !== 409) throw error;
    await call("/api/v1/projections/refresh", "POST"); // first use: names come from the box scores
    return ask();
  })).players;
}

async function openSheet() {
  $("sheet").showModal();
  warned = false;
  opened = draft();
  wrong("");
  const fields = [$("add-mine"), $("add-theirs"), $("go")];
  for (const f of fields) f.disabled = true; // a name typed before the list is here would be lost
  $("lead").textContent = "Getting the players. The first time this takes up to a minute.";
  const [saved, yahoo] = await Promise.all([call("/api/v1/rosters"), call("/api/v1/yahoo")]);
  showYahoo(yahoo).catch((error) => wrong(error.message));
  // With Yahoo there is nothing to type. Typing two teams is only for the wait until then.
  $("pair").classList.toggle("yahoo-only", yahoo.configured);
  $("sheet-title").textContent = yahoo.configured ? "Your league" : "Who's playing?";
  if (yahoo.configured) { $("lead").textContent = ""; opened = draft(); return; }
  people = await getPeople();
  teams = { mine: [...saved.matchup.mine], theirs: [...saved.matchup.theirs] };
  $("rival").value = saved.complete === false ? saved.teams.find((t) => t.id === saved.opponent_id)?.name.replace(/^Opponent$/, "") ?? "" : "";
  opened = draft();
  $("lead").textContent = "Just this matchup: your players and your opponent's. Type a few letters and press Enter.";
  for (const side of SIDES) drawTeam(side);
  for (const f of fields) f.disabled = false;
  $("add-mine").focus();
}
const sheetButton = () => openSheet().catch((error) => { $("lead").textContent = ""; wrong(error.message); });

/* typing a name */

const plainText = (s) => s.normalize("NFKD").replace(/[\u0300-\u036f.'’]/g, "").replace(/-/g, " ").toLowerCase().replace(/ı/g, "i");

function matches(query) {
  const words = plainText(query).split(/\s+/).filter(Boolean);
  const used = new Set([...teams.mine, ...teams.theirs]);
  if (!words.length) return [];
  const fits = ({ parts }) => words.every((w) => parts.some((part) => part.startsWith(w)))
    || (words.length === 1 && parts.map((part) => part[0]).join("") === words[0]); // "sga"
  return people.map((p) => ({ p, parts: plainText(p.name).split(" ") })).filter(fits)
    .map(({ p }) => ({ ...p, used: used.has(p.id) })).sort((a, b) => a.used - b.used).slice(0, 6);
}

function drawTeam(side) {
  const names = Object.fromEntries(people.map((p) => [p.id, p.name]));
  const box = document.querySelector(`.team[data-side=${side}]`);
  box.querySelector("label").textContent = `${side === "mine" ? "My team" : "Opponent"}${teams[side].length ? `, ${teams[side].length} ${teams[side].length === 1 ? "player" : "players"}` : ""}`;
  box.querySelector("ol").innerHTML = teams[side].map((id) =>
    `<li>${esc(names[id] ?? id)}<button type="button" data-id="${id}" aria-label="Remove ${esc(names[id] ?? id)}">×</button></li>`).join("");
}

for (const side of SIDES) {
  const input = $(`add-${side}`), found = $(`found-${side}`);
  let options = [], at = 0;
  const draw = () => {
    const typed = input.value.trim() !== "";
    found.hidden = !typed;
    input.setAttribute("aria-expanded", options.length > 0);
    found.innerHTML = options.map((p, i) => `<li role="option" id="${side}-${i}" data-i="${i}" aria-selected="${i === at && !p.used}"${p.used ? ' class="empty-note" aria-disabled="true"' : ""}>${esc(p.name)}<small>${p.used ? "already added" : esc(p.team)}</small></li>`).join("")
      || '<li class="empty-note">Nobody by that name has played this season.</li>';
    if (options.length) input.setAttribute("aria-activedescendant", `${side}-${at}`);
    else input.removeAttribute("aria-activedescendant");
  };
  const look = () => { options = matches(input.value); at = 0; draw(); };
  const add = (p) => { if (!p || p.used) return; teams[side].unshift(p.id); input.value = ""; look(); drawTeam(side); input.focus(); };
  input.addEventListener("input", look);
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (options.length) at = (at + (e.key === "ArrowDown" ? 1 : options.length - 1)) % options.length;
      draw();
    } else if (e.key === "Enter") {
      e.preventDefault(); // Enter adds a player, it never sends the form
      add(options[at]);
    } else if (e.key === "Escape" && input.value) { e.preventDefault(); input.value = ""; look(); }
  });
  input.addEventListener("blur", () => { found.hidden = true; input.setAttribute("aria-expanded", false); });
  input.addEventListener("focus", look);
  found.addEventListener("pointerdown", (e) => {
    e.preventDefault(); // keeps the cursor in the field
    const li = e.target.closest("li");
    if (li?.dataset.i) add(options[li.dataset.i]);
  });
  document.querySelector(`.team[data-side=${side}] ol`).addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    teams[side] = teams[side].filter((id) => id !== Number(b.dataset.id));
    drawTeam(side);
  });
}

$("pair").addEventListener("submit", (e) => {
  e.preventDefault();
  work($("go"), "Saving", async () => {
    await call("/api/v1/matchup", "POST", { ...teams, opponent: $("rival").value.trim() || "Opponent" });
    $("sheet").close();
    await reload();
  });
});
// Closing with changes asks once, so that ten typed names are not lost to one key.
function leave(e) {
  if (draft() === opened || warned) { $("sheet").close(); return; }
  e.preventDefault();
  warned = true;
  wrong("Your changes are not saved. Close again to drop them.");
}
$("close").addEventListener("click", leave);
$("sheet").addEventListener("cancel", leave);

/* Yahoo */

async function showYahoo(state) {
  $("yahoo").hidden = !state.configured;
  $("yahoo-off").hidden = state.connected;
  $("yahoo-on").hidden = !state.connected;
  $("yahoo-code").hidden = true;
  if (!state.connected) return;
  const { leagues, current } = await call("/api/v1/yahoo/leagues");
  if (!leagues.length) throw new Error("This Yahoo account has no NBA league this season.");
  $("league").innerHTML = options(leagues, current);
}

$("connect").addEventListener("click", () => {
  const page = window.open("", "_blank"); // has to open in the click itself, or it is blocked
  work($("connect"), "Opening Yahoo", async () => {
    try {
      const { url } = await call("/api/v1/yahoo/start", "POST");
      if (page) { page.opener = null; page.location = url; } else location.href = url;
      $("yahoo-code").hidden = false;
      $("answer").focus();
    } catch (error) { page?.close(); throw error; }
  });
});
$("yahoo-code").addEventListener("submit", (e) => {
  e.preventDefault();
  work(e.submitter, "Checking", async () => {
    await call("/api/v1/yahoo/finish", "POST", { answer: $("answer").value });
    $("answer").value = "";
    await showYahoo(await call("/api/v1/yahoo"));
  });
});
const readLeague = (id) => call("/api/v1/yahoo/sync", "POST", { league_id: id });
$("sync").addEventListener("click", () => work($("sync"), "Reading your league", async () => {
  await getPeople();
  await readLeague($("league").value);
  $("sheet").close();
  await reload();
}));
$("leave").addEventListener("click", () => work($("leave"), "Disconnecting", async () => {
  await call("/api/v1/yahoo", "DELETE");
  await showYahoo({ configured: true, connected: false });
}));

load().then(view).catch(() => blank("The board could not load", "Reload the page to try again."));
