// What every page of the Marketing OS shares (NFR-07, FR-27): finding and building elements, calling the API, the
// icons and status chips, the loading, empty and error states, and the shell: the brand's logo, the product's name,
// the apps the selected team sees and the "View as" selector.
// Every text from a run, a request, a source or a signal is inserted as text, never as HTML, because it comes from
// the week's files, which are untrusted data. Icons are built element by element, for the same reason.
"use strict";

const $ = (id) => document.getElementById(id);

// Build an element; strings become text nodes, so nothing from the data is ever read as HTML. Children may be nested
// lists (for example a list of [label, text] pairs), so they are flattened to any depth.
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value === true) node.setAttribute(key, "");
    else if (value !== false && value !== null && value !== undefined) node.setAttribute(key, value);
  }
  for (const child of children.flat(Infinity)) {
    if (child !== null && child !== undefined && child !== false) node.append(child);
  }
  return node;
}

// Put these children in an element instead of its own; like el(), it leaves out null, undefined and false, so a
// part that is not there is never shown as the word "null".
function fill(node, ...children) {
  node.replaceChildren(...children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false));
}

// Call the API. An answer that is not OK throws an error whose message is the server's plain words; a server that
// cannot be reached says so too.
async function api(method, url, body) {
  const options = { method };
  if (body instanceof FormData) options.body = body;
  else if (body !== undefined) { options.body = JSON.stringify(body); options.headers = { "Content-Type": "application/json" }; }
  let response;
  try {
    response = await fetch(url, options);
  } catch {
    throw Object.assign(new Error("The server could not be reached. Check that the app is running, then try again."), { status: 0, data: {} });
  }
  let data = {};
  try { data = await response.json(); } catch { data = {}; }
  if (!response.ok) {
    const message = data.message || (typeof data.detail === "string" ? data.detail : "The server could not do this. Try again.");
    throw Object.assign(new Error(message), { status: response.status, data });
  }
  return data;
}

// A status line under an action: what it is doing, that it worked, or why it could not.
function setStatus(id, text, kind = false) {
  const tone = kind === true ? "error" : kind || "";
  const line = $(id);
  line.classList.toggle("error", tone === "error");
  line.classList.toggle("done", tone === "done");
  fill(line, ...(text ? [tone ? icon(tone === "error" ? "red" : "green") : null, el("span", {}, text)] : []));
}

// ------------------------------------------------------------------ icons and status

// Each icon is a list of SVG shapes on a 24-pixel grid, drawn with a 2-pixel stroke. A status is never shown by its
// colour alone: it always has its icon (an octagon, a triangle, an "i" or a tick) and its word.
const ICONS = {
  red: [["path", { d: "M8.6 2.8h6.8l4.8 4.8v6.8l-4.8 4.8H8.6l-4.8-4.8V7.6z" }], ["path", { d: "M12 7.6v5.2" }], ["path", { d: "M12 16.4h.01" }]],
  amber: [["path", { d: "M10.3 4.3 2.7 17.5a2 2 0 0 0 1.7 3h15.2a2 2 0 0 0 1.7-3L13.7 4.3a2 2 0 0 0-3.4 0z" }], ["path", { d: "M12 9.5v4" }], ["path", { d: "M12 17.1h.01" }]],
  warning: [["circle", { cx: 12, cy: 12, r: 9 }], ["path", { d: "M12 11v5.4" }], ["path", { d: "M12 7.6h.01" }]],
  green: [["circle", { cx: 12, cy: 12, r: 9 }], ["path", { d: "m8 12.4 2.8 2.8 5.3-5.6" }]],
  neutral: [["circle", { cx: 12, cy: 12, r: 9 }], ["path", { d: "M8 12h8" }]],
  arrow: [["path", { d: "M5 12h14" }], ["path", { d: "m13 6 6 6-6 6" }]],
  back: [["path", { d: "M19 12H5" }], ["path", { d: "m11 6-6 6 6 6" }]],
  copy: [["rect", { x: 8, y: 8, width: 12, height: 12, rx: 2 }], ["path", { d: "M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" }]],
  download: [["path", { d: "M12 4v11" }], ["path", { d: "m7 10 5 5 5-5" }], ["path", { d: "M5 20h14" }]],
  upload: [["path", { d: "M12 16V4" }], ["path", { d: "m7 9 5-5 5 5" }], ["path", { d: "M5 20h14" }]],
  refresh: [["path", { d: "M20 12a8 8 0 1 1-2.4-5.7" }], ["path", { d: "M20 4v5h-5" }]],
  file: [["path", { d: "M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" }], ["path", { d: "M14 3v5h5" }]],
  bell: [["path", { d: "M6 16v-5a6 6 0 1 1 12 0v5l1.5 2h-15z" }], ["path", { d: "M10 21a2.2 2.2 0 0 0 4 0" }]],
  inbox: [["path", { d: "M3 13h5l2 3h4l2-3h5" }], ["path", { d: "M5.5 5h13l2.5 8v6a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-6z" }]],
  clock: [["circle", { cx: 12, cy: 12, r: 9 }], ["path", { d: "M12 7.5V12l3 2" }]],
  mail: [["rect", { x: 3, y: 5, width: 18, height: 14, rx: 2 }], ["path", { d: "m3.5 7 8.5 6 8.5-6" }]],
  lock: [["rect", { x: 5, y: 11, width: 14, height: 10, rx: 2 }], ["path", { d: "M8 11V8a4 4 0 0 1 8 0v3" }]],
  external: [["path", { d: "M14 4h6v6" }], ["path", { d: "M20 4 11 13" }], ["path", { d: "M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5" }]],
  check: [["path", { d: "m5 12.5 4.5 4.5L19 7.5" }]],
  users: [["circle", { cx: 9, cy: 8, r: 3.5 }], ["path", { d: "M3 20a6 6 0 0 1 12 0" }], ["path", { d: "M16 4.6a3.5 3.5 0 0 1 0 6.8" }], ["path", { d: "M21 20a6 6 0 0 0-3.5-5.4" }]],
  filter: [["path", { d: "M4 5h16l-6.2 7.5V19l-3.6 1.5v-8z" }]],
  sparkle: [["path", { d: "M12 3.5 13.9 10l6.6 2-6.6 2L12 20.5 10.1 14 3.5 12l6.6-2z" }]],
};

function icon(name, label = "") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  for (const [key, value] of Object.entries({ viewBox: "0 0 24 24", width: 20, height: 20, fill: "none", stroke: "currentColor", "stroke-width": 2, "stroke-linecap": "round", "stroke-linejoin": "round" })) svg.setAttribute(key, value);
  if (label) { svg.setAttribute("role", "img"); svg.setAttribute("aria-label", label); } else svg.setAttribute("aria-hidden", "true");
  for (const [tag, attrs] of ICONS[name] || ICONS.neutral) {
    const shape = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attrs)) shape.setAttribute(key, value);
    svg.append(shape);
  }
  return svg;
}

// A status chip: colour, icon and word together. `tone` is red, amber, warning, green or neutral.
function chip(tone, words, iconName = tone) {
  return el("span", { class: `chip tone-${tone}` }, icon(iconName), el("span", {}, words));
}

// A message for the whole screen: a model failure, little evidence, a note.
function callout(tone, title, text, ...more) {
  return el("div", { class: `callout tone-${tone}`, role: tone === "red" ? "alert" : null }, icon(tone),
    el("div", { class: "callout-body" }, title ? el("h3", {}, title) : null, text ? el("p", {}, text) : null, more));
}

// ------------------------------------------------------------------ loading, empty and error states

function loadingState(words) {
  return el("div", { class: "state", role: "status" }, el("div", { class: "spinner", "aria-hidden": "true" }), el("p", {}, words));
}

function skeleton(lines = 6, words = "Loading…") {
  return el("div", { class: "card", role: "status" }, el("span", { class: "visually-hidden" }, words),
    el("div", { class: "skeleton", "aria-hidden": "true" }, Array.from({ length: lines }, () => el("span"))));
}

function emptyState({ iconName = "check", title, text, actions = [], heading = "h2" }) {
  return el("div", { class: "state" }, el("div", { class: "state-icon" }, icon(iconName)), el(heading, {}, title),
    text ? el("p", {}, text) : null, actions.length ? el("div", { class: "row" }, actions) : null);
}

function errorState({ title, text, retry, heading = "h2" }) {
  return el("div", { class: "state state-error", role: "alert" }, el("div", { class: "state-icon" }, icon("red")),
    el(heading, {}, title), el("p", {}, text),
    retry ? el("div", { class: "row" }, el("button", { type: "button", class: "button button-ghost", onclick: retry }, icon("refresh"), "Try again")) : null);
}

// ------------------------------------------------------------------ dates and counts

const DATE = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", year: "numeric" });
const DATE_SHORT = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", year: "numeric" });
const TIME = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "UTC" });

// A date as "14 March 2025", or "14 Mar 2025" when short. A date alone ("2025-03-14") is that day wherever the
// browser is.
function formatDate(iso, short = false) {
  if (!iso) return "";
  const date = /^\d{4}-\d{2}-\d{2}$/.test(iso) ? new Date(`${iso}T12:00:00`) : new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : (short ? DATE_SHORT : DATE).format(date);
}

// A moment as "14 Mar, 09:30 UTC": in UTC, as the server words its own times, so a page never shows two clocks.
function formatTime(iso) {
  const date = new Date(iso);
  return iso && !Number.isNaN(date.getTime()) ? `${TIME.format(date)} UTC` : iso || "";
}

function counted(number, one, more) { return `${number} ${number === 1 ? one : more}`; }

// ------------------------------------------------------------------ the shell

// The apps of the Marketing OS, in the order the navigation shows them. Which ones a team sees comes from the teams
// configuration, through /api/teams; an app's name there wins over the label here.
const APPS = [
  { id: "my_work", label: "My work", href: "/my-work" },
  { id: "weekly_email", label: "Weekly Insights", href: "/" },
  { id: "approvals", label: "Approvals", href: "/inbox" },
  { id: "sources", label: "Sources", href: "/sources" },
  { id: "signals", label: "Signals", href: "/signals" },
];
const TEAM_KEY = "marketing-os-team";  // the team this browser last viewed as
const shell = { team: null, teams: [], names: {}, product: "Marketing OS", app: "", onTeam: null };

// The address keeps the selected team (#team=…) beside what a page keeps there itself (#run=…), so each change
// merges into it instead of replacing it.
function hashParams() { return new URLSearchParams(location.hash.slice(1)); }

function writeHash(changes) {
  const params = hashParams();
  for (const [key, value] of Object.entries(changes)) {
    if (value === null || value === undefined || value === "") params.delete(key); else params.set(key, value);
  }
  const hash = params.toString();
  history.replaceState(null, "", location.pathname + location.search + (hash ? `#${hash}` : ""));
}

// A link inside the Marketing OS that keeps the selected team.
function withTeam(href) {
  if (!shell.team || !href.startsWith("/")) return href;
  const [path, hash = ""] = href.split("#");
  const params = new URLSearchParams(hash);
  if (!params.has("team")) params.set("team", shell.team.id);
  return `${path}#${params}`;
}

// The query part of an API call for the selected team: "?team=…", or "" when no team is known.
function teamQuery() { return shell.team ? `?team=${encodeURIComponent(shell.team.id)}` : ""; }

function rememberTeam(id) { try { localStorage.setItem(TEAM_KEY, id); } catch { /* no storage: the address keeps it */ } }
function rememberedTeam() { try { return localStorage.getItem(TEAM_KEY) || ""; } catch { return ""; } }

// Draw the shell, then read the brand and the teams. `app` is the page's app id, `title` its name, and `onTeam` is
// called with the selected team, or null when the teams could not be read, each time it is chosen.
function startShell({ app, title, onTeam }) {
  Object.assign(shell, { app, onTeam });
  document.title = `${title} · ${shell.product}`;
  const logo = el("img", { src: "/brand/logo/light_background", alt: "", width: 120, height: 24 });
  logo.addEventListener("error", () => logo.replaceWith(el("span", { class: "shell-name", id: "shell-name" })));
  const select = el("select", { id: "view-as", disabled: true, onchange: (event) => chooseTeam(event.target.value) }, el("option", {}, "Loading teams…"));
  fill($("shell"),
    el("div", { class: "shell-bar" },
      el("a", { class: "shell-brand", href: "/my-work", id: "shell-home" }, logo, el("span", { class: "shell-product", id: "shell-product" }, shell.product)),
      el("nav", { class: "shell-nav", "aria-label": "Apps" }, el("ul", { id: "shell-apps" })),
      el("div", { class: "shell-team" }, el("label", { for: "view-as" }, "View as"), select)),
    el("p", { class: "shell-note", id: "shell-note", role: "status", hidden: true }));
  window.addEventListener("hashchange", () => {
    const wanted = hashParams().get("team");
    if (wanted && shell.team && wanted !== shell.team.id && shell.teams.some((team) => team.id === wanted)) chooseTeam(wanted);
  });
  api("GET", "/api/brand").then(showBrand).catch(() => { /* the logo and the product's name stay as they are */ });
  api("GET", "/api/teams").then(showTeams).catch((error) => {
    note(`${error.message} Every app is shown meanwhile.`);
    fill($("view-as"), el("option", {}, "Every team"));
    drawApps(null);
    if (shell.onTeam) shell.onTeam(null);
  });
}

function showBrand(brand) {
  if (brand.product) shell.product = brand.product;
  $("shell-product").textContent = shell.product;
  document.title = `${document.title.split(" · ")[0]} · ${shell.product}`;
  const logo = document.querySelector(".shell-brand img");
  if (logo) logo.alt = brand.name ? `${brand.name}, ${shell.product} home` : `${shell.product} home`;
  const name = $("shell-name");
  if (name) name.textContent = brand.name;
}

function showTeams(data) {
  shell.teams = data.teams || [];
  shell.names = Object.fromEntries((data.apps || []).map((app) => [app.id, app.name]));
  const known = (id) => shell.teams.some((team) => team.id === id);
  const asked = hashParams().get("team") || "";
  const remembered = rememberedTeam();
  const id = [asked, remembered, data.default_team].find((candidate) => candidate && known(candidate)) || (shell.teams[0] || {}).id;
  if (asked && !known(asked)) note(`There is no team “${asked}”, so the page shows ${shell.teams.find((team) => team.id === id).name}.`);
  fill($("view-as"), ...shell.teams.map((team) => el("option", { value: team.id }, team.name)));
  $("view-as").disabled = !shell.teams.length;
  if (id) chooseTeam(id);
}

function chooseTeam(id) {
  shell.team = shell.teams.find((team) => team.id === id) || null;
  if (!shell.team) return;
  $("view-as").value = id;
  writeHash({ team: id });
  rememberTeam(id);
  drawApps(shell.team);
  guard();
  if (shell.onTeam) shell.onTeam(shell.team);
}

function appName(id) { return shell.names[id] || (APPS.find((app) => app.id === id) || {}).label || id; }

// The navigation: the apps the team sees, or every app when the teams could not be read.
function drawApps(team) {
  const shown = APPS.filter((app) => !team || team.apps.includes(app.id));
  fill($("shell-apps"), ...shown.map((app) => el("li", {},
    el("a", { href: team ? withTeam(app.href) : app.href, "aria-current": app.id === shell.app ? "page" : null, id: `nav-${app.id}` }, appName(app.id)))));
  $("shell-home").href = team ? withTeam("/my-work") : "/my-work";
  if (team && team.apps.includes("signals")) countSignals(team);
}

// The number of signals for the team, beside "Signals". Optional: without it the link still works.
function countSignals(team) {
  api("GET", `/api/signals?team=${encodeURIComponent(team.id)}`).then((data) => {
    const count = (data.counts || {})[team.id];
    const link = $("nav-signals");
    if (!link || !count || shell.team !== team) return;
    link.append(el("span", { class: "shell-count", "aria-label": counted(count, "signal", "signals") + " for your team" }, String(count)));
  }).catch(() => { /* no count shown */ });
}

// A page of an app the selected team does not see shows who uses it instead (FR-27).
function guard() {
  const blocked = $("shell-blocked");
  const content = $("page-content");
  if (!blocked || !content || !shell.app) return;
  const allowed = shell.team.apps.includes(shell.app);
  content.hidden = !allowed;
  blocked.hidden = allowed;
  if (allowed) { fill(blocked); return; }
  const users = shell.teams.filter((team) => team.apps.includes(shell.app));
  fill(blocked, el("div", { class: "state state-blocked" }, el("div", { class: "state-icon" }, icon("lock")),
    el("h1", {}, `${shell.team.name} does not use ${appName(shell.app)}`),
    el("p", {}, users.length ? `${appName(shell.app)} is used by ${users.map((team) => team.name).join(", ")}. View it as that team, or go back to your work.` : "No team uses this app yet."),
    el("div", { class: "row" },
      users.map((team) => el("button", { type: "button", class: "button button-secondary", onclick: () => chooseTeam(team.id) }, `View as ${team.name}`)),
      el("a", { class: "button button-ghost", href: withTeam("/my-work") }, "Go to My work"))));
}

function note(text) {
  const line = $("shell-note");
  fill(line, icon("warning"), el("span", {}, text));
  line.hidden = false;
}
