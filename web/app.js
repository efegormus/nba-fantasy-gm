// The board. Data comes from the local API when a token is known, otherwise from sample.json.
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
  "FG%": "Field goals", "FT%": "Free throws", "3PM": "Threes", PTS: "Points", REB: "Rebounds",
  AST: "Assists", STL: "Steals", BLK: "Blocks", TO: "Turnovers, low wins",
};
// Categories given up by choice, and those that still count.
const punted = (n) => data.punt.includes(n);
const fought = () => data.categories.filter((n) => !punted(n));
const spokenList = (names) => names.map((n) => SPOKEN[n][0]).join(" and ");
const capital = (s) => s[0].toUpperCase() + s.slice(1);

// Every page, in the order of the menu: what it shows on the court, and what it is for.
const PAGES = {
  matchup: { list: "advice", name: "Matchup", what: "Your chance in all nine categories this week, and the coach's advice for the close ones." },
  pickups: { list: "pickups", name: "Pickups", what: "Whom to add and whom to drop, best first." },
  trades: { list: "trades", name: "Trades", what: "Trades that help you and that the other team could accept." },
  team: { name: "My team", what: "Who plays on which day, who is out, and your strategy: give up a category or fight for all nine." },
  standings: { name: "Standings", what: "How the table should end, and this week's matchups.", league: true },
  playoffs: { name: "Playoffs", what: "The bracket round by round, up to the champion.", league: true },
  categories: { name: "Categories", what: "Where every team stands in points, rebounds and the rest.", league: true },
  setup: { name: "Setup and help", what: "Connect your league, get the latest games, and learn to read the board." },
};
let page = "matchup";
let data, tab = "advice", picked = null, token = "", whose = "ours";

function surname(name) {
  const words = name.split(" ");
  const keep = /^(Jr\.?|Sr\.?|I{2,3}|IV)$/.test(words.at(-1)) ? 2 : 1;
  return words.length > keep ? words.slice(words.length > 2 && keep === 1 ? 1 : -keep).join(" ") : name;
}

// Advice and pickups are about this week, trades about the next four.
const weekly = () => tab !== "trades";

// Where things stand now: the sides before and after the picked play.
function sides() {
  const base = weekly() ? data.week : data.month;
  return picked ? { was: picked.before ?? base, now: picked.after } : { was: base, now: base };
}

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
  const all = [data.week, data.month, ...[...data.advice, ...data.pickups, ...data.trade_advice, ...data.trades].flatMap((m) => [m.before, m.after])];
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
    <path class="floor" d="M${g.x - 46 * k} ${g.y - 22 * k}H${g.x + 46 * k}" style="stroke:#5a6b75;stroke-width:5"/>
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
  const kind = punted(name) ? "given" : s.chance > 0.55 ? "win" : s.chance < 0.45 ? "lose" : "even";
  const fill = { win: "#1f5fd0", lose: "#d63a22", even: "#f2b211", given: "#8b989f" }[kind];
  return `<g class="${kind}" data-i="${i}" transform="translate(${s.x} ${s.y})"><g>
    <circle cx="1.5" cy="3.5" r="${g.r}" fill="#22313a" opacity=".22"/><circle r="${g.r}" fill="${fill}"/>
    <path d="M${-g.r * 0.68} ${-g.r * 0.3}A${g.r * 0.76} ${g.r * 0.76} 0 0 1 ${g.r * 0.1} ${-g.r * 0.74}" fill="none" stroke="#fff" stroke-opacity=".55" stroke-width="${g.r / 9}" stroke-linecap="round"/>
    <text class="name" y="${g.small ? 4 : 6}">${esc(name)}</text>
    <text class="odds" y="${g.odds}">${esc(pct(s.chance))}</text></g></g>`;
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
    + `<text class="tip" x="${g.x + g.even * 0.16}" y="${g.small ? 18 : g.y - 12}">sure win</text>`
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

// A category that is gone is worth saying too: it frees the move for another one.
function letGo(side) {
  const gone = data.opponent ? fought().filter((n) => side.chance[n] < 0.03) : [];
  return gone.length ? ` Forget ${gone.slice(0, 2).map((n) => SPOKEN[n][0]).join(" and ")}, ${gone.length > 1 ? "they are" : `${SPOKEN[gone[0]][1] === "is" ? "it is" : "they are"}`} gone.` : "";
}

// Why the other team might say yes.
function theirSide(tip) {
  if (tip.partner_category) return ` They're ${ordinal(tip.partner_place)} in ${SPOKEN[tip.partner_category][0]}, so they should listen.`;
  return tip.partner_gain >= 0 ? " It helps them too." : " It's about even for them, so ask nicely.";
}

function coachSays() {
  const { was, now } = sides();
  if (!picked && !weekly()) {
    const tip = data.trade_advice[0];
    if (!tip) return data.complete ? "No fair trade helps us right now. Keep your players." : "I need to see every team before I talk trades.";
    return `We're only ${ordinal(tip.place)} in ${SPOKEN[tip.category][0]}. Offer ${nameOf(tip.leaves)} to ${tip.partner} for ${tip.joins.name}.${theirSide(tip)}`;
  }
  if (!picked && tab === "pickups" && data.pickups[0]) {
    const best = data.pickups[0];
    return `Start with ${best.joins.name}. He has ${games(best.joins)}, and ${nameOf(best.leaves)} can go.`;
  }
  if (!picked) {
    const [a, b] = fought().sort((x, y) => was.chance[x] - was.chance[y]);
    if (weekly() && data.advice.length) {
      const tip = data.advice[0], [word, verb] = SPOKEN[tip.category];
      return `${capital(word)} ${verb} close. Drop ${nameOf(tip.leaves)}, pick up ${tip.joins.name}.${letGo(was)}`;
    }
    if (weekly() && data.opponent) {
      const open = fought().filter((n) => was.chance[n] > 0.25 && was.chance[n] < 0.75);
      if (!open.length) return "This week is mostly decided. Think about the next one.";
      return `${capital(SPOKEN[open[0]][0])} ${SPOKEN[open[0]][1]} close, but nobody free helps. Set your lineup every day.`;
    }
    const worst = was.chance[a];
    if (worst >= 0.5) return "Ahead everywhere. Don't get comfortable.";
    return `We're getting beat on ${SPOKEN[a][0]} and ${SPOKEN[b][0]}. Pick a play.`;
  }
  const change = (n) => now.chance[n] - was.chance[n];
  const order = fought().sort((x, y) => change(y) - change(x));
  const [best, worst] = [picked.category ?? order[0], order.at(-1)];
  const [word, verb] = SPOKEN[best];
  const taken = was.chance[best] < 0.5 && now.chance[best] >= 0.5;
  const gain = best === "TO" ? "That keeps the ball in our hands."
    : taken ? `${capital(word)} ${verb} ours now.` : `That helps our ${word}.`;
  const cost = change(worst) <= -0.05
    ? worst === "TO" ? " But take care of the ball." : ` It costs us ${SPOKEN[worst][0]}.`
    : " And it costs us next to nothing.";
  const worse = data.punt.filter((n) => change(n) <= -0.05);
  const given = worse.length ? ` ${capital(spokenList(worse))} ${worse.length > 1 || SPOKEN[worse[0]][1] === "are" ? "get" : "gets"} worse, but we gave that up.` : "";
  if (weekly()) return gain + cost + given;
  return gain + cost + given + theirSide(picked);
}

function show(name, v) {
  if (v === null) return "none";
  if (name.endsWith("%")) return (v * 100).toFixed(1);
  return name === "TO" || v >= 30 ? String(Math.round(v)) : v.toFixed(1);
}

function headline() {
  const { was, now } = sides(), won = total(now).toFixed(1), of = data.categories.length;
  const week = data.opponent && weekly() ? ` against ${data.opponent}` : " this week";
  $("title").textContent = picked
    ? `${surname(picked.joins.name)} makes it ${won} of ${of}`
    : `You should win ${won} of ${of}${tab === "trades" ? " in a normal week" : week}`;
  const before = total(was).toFixed(1);
  $("under").textContent = `${!picked ? "" : won === before ? "About the same as before. " : `${Number(won) > Number(before) ? "Up" : "Down"} from ${before}. `}The closer to the rim, the surer the category.${
    data.punt.length ? ` We gave up ${spokenList(data.punt)}.` : ""}`;
  $("says").textContent = coachSays();
  $("wipe").disabled = !picked;
  takenLine();
}

/* ---------- lists and tables ---------- */

const games = (p) => { const n = p.days.filter((on, i) => on && !later(i)).length; return `${n} ${n === 1 ? "game" : "games"}${data.opponent ? " left" : ""}`; };

const SHOWN = 6; // as many as fit beside the court
const PLAYS = { advice: "Coach's advice", pickups: "Pickups", trades: "Trades" };

function list() {
  const names = Object.fromEntries(data.roster.map((p) => [p.id, p.name]));
  const against = data.opponent ? ` against ${data.opponent}` : "";
  const tip = (m) => {
    const [word, verb] = SPOKEN[m.category], was = data.week.chance[m.category], now = m.after.chance[m.category];
    return `<b>${capital(word)} ${verb} close</b><small>Drop ${esc(names[m.leaves])}<br>Add ${esc(m.joins.name)}</small>
      <i class="odds-change">${esc(pct(was))} <span>to</span> ${esc(pct(now))}</i>`;
  };
  const pickup = (m) => `<b>Add ${esc(m.joins.name)}</b><small>${esc(m.joins.nba_team)}, ${games(m.joins)}<br>Drop ${esc(names[m.leaves])}</small><i>+${m.gain.toFixed(2)}</i>`;
  const trade = (m) => `<b>Get ${esc(m.joins.name)}</b><small>Give ${esc(names[m.leaves])}<br>${esc(m.partner)}${
    m.category ? `, for ${SPOKEN[m.category][0]}` : ""}</small><i>+${m.gain.toFixed(2)}</i>`;
  const draw = { advice: tip, pickups: pickup, trades: trade }[tab];
  const moves = plays();
  $("plays-title").textContent = PLAYS[tab];
  $("list").innerHTML = moves.map((m, i) => `<li><button data-i="${i}" aria-pressed="${m === picked}">${draw(m)}</button></li>`).join("");
  const none = { advice: "No close category that a free agent would swing.", pickups: "No free agent helps you this week.",
    trades: data.complete ? "No fair trade helps you right now." : "Trades need every team in the league, which comes with Yahoo." };
  const unit = { advice: `One move for each close category${against}. Tap one to see it on the court.`,
    pickups: data.opponent ? `Extra categories${against}, ${data.days_left === 1 ? "on the last day" : `with ${data.days_left} days left`}` : "Extra categories over the next seven days",
    trades: "Extra categories a week, over the next four weeks. The coach's picks come first." };
  const without = data.punt.length && tab !== "advice" ? ` ${capital(spokenList(data.punt))} not counted.` : "";
  $("unit").textContent = moves.length ? unit[tab].replace(/([^.])$/, without ? "$1." : "$1") + without : none[tab];
  $("more").innerHTML = (tab === "advice" ? `<a href="#pickups">All pickups</a> <a href="#trades">Trade ideas</a> ` : "")
    + `<a href="#team" data-to="strategy">${data.punt.length ? "Change strategy" : "Strategy: balanced"}</a>`;
}

// The coach's trades lead the list, followed by the others.
function plays() {
  if (tab !== "trades") return data[tab].slice(0, SHOWN);
  const key = (m) => `${m.leaves} ${m.joins.id}`, first = new Set(data.trade_advice.map(key));
  return data.all_trades ??= [...data.trade_advice, ...data.trades.filter((m) => !first.has(key(m)))].slice(0, SHOWN);
}

// A message to send, so that an idea becomes an offer.
function deal() {
  $("deal").hidden = !picked || weekly();
  if ($("deal").hidden) return;
  const give = nameOf(picked.leaves), get = picked.joins.name;
  const best = Object.entries(picked.partner_changes).sort((a, b) => b[1] - a[1])[0];
  const why = best[1] >= 0.02 ? ` It would help you in ${SPOKEN[best[0]][0]}.` : "";
  const text = `Hey, would you trade ${get} for ${give}?${why}`;
  $("deal").innerHTML = `<p>${esc(text)}</p><button type="button">Copy this message</button>`;
  $("deal").querySelector("button").addEventListener("click", async (e) => {
    try { await navigator.clipboard.writeText(text); e.target.textContent = "Copied"; } catch { e.target.textContent = "Select the text above to copy it"; }
  });
}

// Without the whole league nobody knows who is free, so the person says it.
function takenLine() {
  deal();
  const ask = picked && weekly() && !data.sample;
  $("taken").hidden = !ask;
  const undo = (label, people, kind) => (people?.length ? `${label}: ${people.map((p) => `${esc(p.name)} <button type="button" data-kind="${kind}" data-id="${esc(p.id)}">undo</button>`).join(" ")}<br>` : "");
  $("gone").innerHTML = undo("Taken", data.taken, "taken") + undo("Marked by you", data.marked_free, "mark");
  $("gone").hidden = !weekly() || !$("gone").innerHTML;
  if (ask) $("taken").innerHTML = `${data.complete ? "" : "Check in Yahoo that he is free. Only players who usually are get suggested. "}<button type="button">${esc(surname(picked.joins.name))} is taken</button><button type="button" data-out>He is hurt</button>`;
}
$("taken").addEventListener("click", async (e) => {
  const b = e.target.closest("button");
  if (!b || !picked) return;
  const player_id = picked.joins.id;
  change(() => ("out" in b.dataset ? call("/api/v1/availability", "PUT", { player_id, mark: { status: "out" } })
    : call("/api/v1/taken", "PUT", { player_id })));
});
$("gone").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (b) change(() => (b.dataset.kind === "mark" ? call("/api/v1/availability", "PUT", { player_id: b.dataset.id, mark: null })
    : call("/api/v1/taken", "PUT", { player_id: b.dataset.id, taken: false })));
});

// Saves something and redraws. The board fades while it works, and problems appear on top of it.
async function change(action) {
  document.body.classList.add("busy");
  try { await action(); await reload(); } catch (error) { notice(esc(error.message)); if (data) roster(); }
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

function numbers() {
  $("scores-hint").textContent = !weekly() ? "An average week over the next four. Crossed-out numbers are without the trade."
    : data.opponent ? `What both teams should have on Sunday night, counting everything since Monday.${picked ? " Crossed-out numbers are without the move." : ""}`
      : `The next seven days against an average team of your league.${picked ? " Crossed-out numbers are without the move." : ""}`;
  const { was, now } = sides();
  $("numbers").tHead.rows[0].cells[2].textContent = data.opponent && weekly() ? data.opponent : "Others";
  $("numbers").tBodies[0].innerHTML = data.categories.map((n) => {
    const [a, b] = [show(n, was.you[n]), show(n, now.you[n])], c = now.chance[n];
    return `<tr class="${punted(n) ? "given" : ""}"><td>${esc(n)}<small>${punted(n) ? "Given up" : FULL[n] ?? ""}</small></td><td class="hand">${a === b ? a : `<s>${a}</s>${b}`}</td><td>${show(n, now.them[n])}</td>
      <td class="hand ${c > 0.55 ? "win" : c < 0.45 ? "lose" : ""}">${esc(pct(c))}</td></tr>`;
  }).join("");
  $("hold").hidden = !data.held_injured.length;
  $("hold").innerHTML = `<b>Don't drop</b> ${esc(data.held_injured.join(", "))}. Likely out now, but better than the free agents when healthy.`;
}

// Crosses drawn by hand, so that no two neighbours are the same.
const CROSS = [
  "M5 6C10 11 15 16 20 21M19 4C15 10 9 16 5 20", "M4 5C9 9 16 15 21 19M20 5C14 10 10 17 4 21",
  "M6 4C10 10 14 17 19 21M21 7C15 11 9 15 3 19", "M4 7C10 11 15 15 22 20M17 3C14 11 10 15 7 22",
  "M5 4C9 12 16 16 20 22M20 6C16 9 8 17 5 19", "M3 6C11 10 14 16 20 20M19 5C13 12 11 15 6 21",
];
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
  const row = (p, kind, r) => {
    const out = p.chance < 0.5 && !p.marked;
    const last = p.reported && !p.marked ? `Yahoo says ${esc(p.reported)}` : p.last_played ? `last played ${short(p.last_played, { month: "short", day: "numeric" })}` : "no game this season";
    return `<tr class="${kind}${out ? " faint" : ""}"><td><b>${esc(p.name)}</b>${out && kind !== "gone" ? `<small>${last}</small>` : ""}${kind === "gone" ? "" : marker(p)}</td>${
      p.days.map((on, i) => `<td class="d${later(i)}">${on ? `<svg viewBox="0 0 26 26" role="img" aria-label="plays"><path d="${CROSS[(r * 3 + i * 5) % 6]}"/></svg>` : ""}</td>`).join("")
    }<td class="g hand">${p.days.filter((on, i) => on && !later(i)).length}</td></tr>`;
  };
  $("roster").tBodies[0].innerHTML = theirs ? data.opponent_roster.map((p, r) => row(p, "", r)).join("") : data.roster.map((p, r) => row(p, "", r)).join("");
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
  $("plans").tBodies[0].innerHTML = order.map((p) => `<tr class="${p === chosen ? "ours" : ""}"><td>${p.punt.length ? `Give up ${esc(p.punt.join(" and "))}` : "Balanced"}</td><td class="hand">${p.expected.toFixed(2)}</td></tr>`).join("");
  $("plans-note").textContent = `Of nine, after your best ${result.moves} moves under each plan, if the other teams agree. Today it is ${result.now.toFixed(2)}. Plans less than 0.1 apart are a tie. In replays of two real seasons, giving up a category did not win more than staying balanced.${data.sample ? " This sample only has plans for its weakest categories." : ""}`;
}
$("punts").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  const n = b.dataset.n, punt = punted(n) ? data.punt.filter((c) => c !== n) : [...data.punt, n];
  // The sample league has the plays of a few plans with it, one category at a time.
  if (data.sample) { Object.assign(data, data.plays[punted(n) ? "" : n], { all_trades: null }); picked = null; strategy(); return; }
  change(() => call("/api/v1/strategy", "PUT", { punt })).then(() => $("punts").querySelector(`[data-n="${CSS.escape(n)}"]`)?.focus({ preventScroll: true }));
});

function render(animate = false) {
  list(); headline(); numbers(); drawCourt(animate);
}

function pick(move) {
  picked = move;
  for (const b of $("list").querySelectorAll("button")) b.setAttribute("aria-pressed", plays()[b.dataset.i] === picked);
  headline(); numbers(); drawCourt(true);
  const coach = document.querySelector(".coach");
  coach.classList.remove("tap");
  void coach.offsetWidth; // restarts the animation
  coach.classList.add("tap");
}

$("list").addEventListener("click", (e) => {
  const b = e.target.closest("button");
  if (b) pick(plays()[b.dataset.i] === picked ? null : plays()[b.dataset.i]);
});
$("wipe").addEventListener("click", () => { pick(null); $("says").textContent = "Clean board. Go again."; });
new ResizeObserver(() => { if (Math.round($("court").getBoundingClientRect().width) !== drawn) drawCourt(false); }).observe($("court"));

/* ---------- league ---------- */

const ROUND = { 1: "Final", 2: "Semifinals", 4: "Quarterfinals", 8: "Round of 16" };
const TROPHY = `<svg viewBox="0 0 104 104" aria-hidden="true"><path d="M29 12h46c2 26-4 46-23 49-19-3-25-23-23-49z" fill="#f2b211"/><path d="M58 12h17c2 26-4 46-23 49 10-10 9-30 6-49z" fill="#d99a06"/><path d="M29 20C12 16 10 42 34 45M75 20c17-4 19 22-5 25" fill="none" stroke="#d99a06" stroke-width="6" stroke-linecap="round"/><path d="M47 60h10l3 20H44z" fill="#d99a06"/><path d="M32 80h40v13H32z" fill="#39474f"/><path d="M37 20c0 12 2 21 7 28" fill="none" stroke="#fff3c9" stroke-width="5" stroke-linecap="round"/></svg>`;
const ordinal = (n) => `${n}${n % 100 > 10 && n % 100 < 14 ? "th" : ["th", "st", "nd", "rd"][n % 10] ?? "th"}`;
let forecast = null;

// The same coach stands next to the league board.
const twin = document.querySelector(".coach svg").cloneNode(true);
for (const el of twin.querySelectorAll("[id]")) el.removeAttribute("id");
$("league-coach").after(twin);
$("plan-says").after(twin.cloneNode(true));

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
  $("standings").tBodies[0].innerHTML = season.table.map((t) => {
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
    for (const el of document.querySelectorAll('[data-on="standings"] .split, [data-on="categories"] .scroll')) el.hidden = true;
  };
  if (data?.sample) forecast = data.forecast;
  else {
    if (!forecast) message("Playoffs", "Playing 10,000 seasons. This takes a few seconds.");
    try { forecast = await call("/api/v1/league/forecast"); } catch (error) { message("Playoffs", error.message); return; }
  }
  if (forecast.status !== "ready") {
    message("Playoffs", `${forecast.reason} Connect Yahoo under Setup and help, and this page fills up.`);
    forecast = null;
    return;
  }
  for (const el of document.querySelectorAll('[data-on="standings"] .split, [data-on="categories"] .scroll')) el.hidden = false;
  leagueTables();
  if (!forecast.season) {
    message("Playoffs", forecast.why_no_season);
    document.querySelector('[data-on="categories"] .scroll').hidden = false;
    $("leaders-note").textContent = "";
    return;
  }
  const { season } = forecast;
  $("standings-lead").textContent = `After week ${season.week - 1}, and how it should look when the playoffs begin. The best ${season.playoff_teams} teams get in, above the red line.`;
  const mine = forecast.teams.find((t) => t.mine), by = [...forecast.categories].sort((a, b) => mine.places[a] - mine.places[b]);
  $("leaders-note").textContent = `You are best in ${SPOKEN[by[0]][0]} (${ordinal(mine.places[by[0]])}) and weakest in ${SPOKEN[by.at(-1)][0]} (${ordinal(mine.places[by.at(-1)])}).`;
  playoffs();
}

// One address per page, so that links and the back button work.
const OLD = { week: "matchup", league: "standings" };
function view() {
  const asked = location.hash.slice(1);
  page = PAGES[asked] ? asked : OLD[asked] ?? "matchup";
  const next = PAGES[page].list;
  if (next && next !== tab) { tab = next; picked = null; }
  for (const el of document.querySelectorAll("[data-on]")) el.hidden = !el.dataset.on.split(" ").includes(page);
  for (const a of document.querySelectorAll("nav a")) {
    if (a.hash === `#${page}`) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  document.title = `${PAGES[page].name}, Fantasy Board`;
  // Without a league the other pages are empty, so go to the steps that fill them.
  const empty = !data && page !== "setup" && page !== "matchup";
  document.body.classList.toggle("nothing", empty);
  if (empty) { location.hash = "#setup"; return; }
  if (!data) $("scores").hidden = true;
  else if (next) render();
  else if (page === "team") { roster(); strategy(); }
  if (page === "setup") setup();
  if (PAGES[page].league) league();
}
let target = null; // the part of the next page that a link asked for
document.addEventListener("click", (e) => { target = e.target.closest("a[data-to]")?.dataset.to ?? null; });
window.addEventListener("hashchange", () => {
  view();
  if (target) $(target).scrollIntoView(); else window.scrollTo(0, 0);
  target = null;
});

/* ---------- loading ---------- */

function blank(title, text, says) {
  data = null;
  notice("");
  document.querySelector(".board").classList.add("empty");
  $("title").textContent = title;
  $("under").textContent = text;
  $("next").replaceChildren();
  $("says").textContent = says;
  $("wipe").disabled = true;
}

function showBoard(loaded) {
  const before = picked && { joins: picked.joins.id, leaves: picked.leaves };
  data = loaded;
  // The play someone is looking at stays picked if it is still on the list.
  picked = (before && plays().find((m) => m.joins.id === before.joins && m.leaves === before.leaves)) || null;
  document.querySelector(".board").classList.remove("empty");
  $("next").replaceChildren();
  const through = short(data.data_through, { month: "long", day: "numeric", year: "numeric" });
  $("source").textContent = data.stale ? `Last box score is from ${through}. Update the data.` : `Box scores up to ${through}`;
  $("about").innerHTML = data.sample
    ? "<b>This is a sample league.</b> The players and box scores are real, the teams are made up. To see your own league, start the app on your computer: <code>python scripts/start.py</code>."
    : `<b>${esc(data.team)}.</b> ${data.opponent ? "Yahoo only counts players who were in the lineup, so its score can differ." : "Without an opponent, you are compared with the average of your league."}${data.unmatched.length ? ` Without NBA data, and counted as zero: ${esc(data.unmatched.join(", "))}.` : ""}`;
  if (data.sample) notice("You are looking at a sample league. Start the app to see your own team.");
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
      blank("Nothing on the board yet", board.source ? board.reason : configured ? "Connect Yahoo, and the coach reads your whole league." : "Add your players and your opponent's, and the coach will have a plan.", "No roster, no game plan.");
      button(configured ? "Connect Yahoo" : "Add players", sheetButton);
    }
  } catch (error) {
    if (error.status === 401) {
      try { localStorage.removeItem("token"); } catch { /* nothing was stored */ }
      blank("This link has expired", "Start the app again to open your board.", "Back to the locker room.");
    } else blank("The app is not answering", "Start it with: python scripts/start.py", "I can't coach an empty gym.");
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
  $("steps").innerHTML = steps.map((s, i) => `<li class="${s.done ? "done" : ""}"><span class="tick" aria-hidden="true">${s.done ? `<svg viewBox="0 0 26 26"><path d="M4 14C7 16 9 19 11 22C14 14 18 8 23 4"/></svg>` : i + 1}</span>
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
  b.style.marginRight = "12px";
  b.addEventListener("click", async () => {
    b.disabled = true;
    try { await action(); } catch (error) { $("under").textContent = error.message; }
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

load().then(view).catch(() => blank("The board could not load", "Reload the page to try again.", "Shake it off."));
