// What every page of the Marketing OS shares (NFR-07, FR-27): finding and building elements, calling the API, the
// icons, the status of every kind of thing a page shows, the loading, empty and error states, rows that open, and
// the shell: the brand's logo, the product's name, the apps the selected team sees and the "View as" selector.
// Every text from a run, a request, a source or a signal is inserted as text, never as HTML, because it comes from
// the week's files, which are untrusted data. Icons are built shape by shape, for the same reason.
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

// The icons are Lucide's (lucide.dev, release 1.84.0, ISC licence), copied unchanged into app/web/icons/ with
// their licence: only the ones the pages use. Each is written here as its list of SVG shapes, so an icon is built
// shape by shape, with no request and no HTML read; a test checks this table against the files. A status is never
// shown by its colour alone: it always has its icon (an octagon, a triangle, an "i", a tick) and its word.
const ICONS = {
  "red": [["path", {"d": "M12 16h.01"}], ["path", {"d": "M12 8v4"}], ["path", {"d": "M15.312 2a2 2 0 0 1 1.414.586l4.688 4.688A2 2 0 0 1 22 8.688v6.624a2 2 0 0 1-.586 1.414l-4.688 4.688a2 2 0 0 1-1.414.586H8.688a2 2 0 0 1-1.414-.586l-4.688-4.688A2 2 0 0 1 2 15.312V8.688a2 2 0 0 1 .586-1.414l4.688-4.688A2 2 0 0 1 8.688 2z"}]],  // octagon-exclamation-point
  "amber": [["path", {"d": "m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3"}], ["path", {"d": "M12 9v4"}], ["path", {"d": "M12 17h.01"}]],  // triangle-exclamation-point
  "warning": [["circle", {"cx": "12", "cy": "12", "r": "10"}], ["path", {"d": "M12 16v-4"}], ["path", {"d": "M12 8h.01"}]],  // info
  "green": [["circle", {"cx": "12", "cy": "12", "r": "10"}], ["path", {"d": "m16 9-5.5 5.5L8 12"}]],  // circle-check
  "neutral": [["circle", {"cx": "12", "cy": "12", "r": "10"}], ["path", {"d": "M8 12h8"}]],  // circle-minus
  "arrow": [["path", {"d": "M5 12h14"}], ["path", {"d": "m12 5 7 7-7 7"}]],  // arrow-right
  "refresh": [["path", {"d": "M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8"}], ["path", {"d": "M21 3v5h-5"}], ["path", {"d": "M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16"}], ["path", {"d": "M8 16H3v5"}]],  // refresh-cw
  "file": [["path", {"d": "M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z"}], ["path", {"d": "M14 2v5a1 1 0 0 0 1 1h5"}], ["path", {"d": "M10 9H8"}], ["path", {"d": "M16 13H8"}], ["path", {"d": "M16 17H8"}]],  // file-text
  "bell": [["path", {"d": "M10.268 21a2 2 0 0 0 3.464 0"}], ["path", {"d": "M3.262 15.326A1 1 0 0 0 4 17h16a1 1 0 0 0 .74-1.673C19.41 13.956 18 12.499 18 8A6 6 0 0 0 6 8c0 4.499-1.411 5.956-2.738 7.326"}]],  // bell
  "inbox": [["polyline", {"points": "22 12 16 12 14 15 10 15 8 12 2 12"}], ["path", {"d": "M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z"}]],  // inbox
  "clock": [["circle", {"cx": "12", "cy": "12", "r": "10"}], ["path", {"d": "M12 6v6l4 2"}]],  // clock
  "mail": [["path", {"d": "m22 7-8.991 5.727a2 2 0 0 1-2.009 0L2 7"}], ["rect", {"x": "2", "y": "4", "width": "20", "height": "16", "rx": "2"}]],  // mail
  "lock": [["rect", {"width": "18", "height": "11", "x": "3", "y": "11", "rx": "2", "ry": "2"}], ["path", {"d": "M7 11V7a5 5 0 0 1 10 0v4"}]],  // lock
  "external": [["path", {"d": "M15 3h6v6"}], ["path", {"d": "M10 14 21 3"}], ["path", {"d": "M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"}]],  // external-link
  "check": [["path", {"d": "M20 6 9 17l-5-5"}]],  // check
  "work": [["path", {"d": "M13 5h8"}], ["path", {"d": "M13 12h8"}], ["path", {"d": "M13 19h8"}], ["path", {"d": "m3 17 2 2 4-4"}], ["path", {"d": "m3 7 2 2 4-4"}]],  // list-checks
  "approvals": [["path", {"d": "M14 13V8.5C14 7 15 7 15 5a3 3 0 0 0-6 0c0 2 1 2 1 3.5V13"}], ["path", {"d": "M20 15.5a2.5 2.5 0 0 0-2.5-2.5h-11A2.5 2.5 0 0 0 4 15.5V17a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1z"}], ["path", {"d": "M5 22h14"}]],  // stamp
  "send": [["path", {"d": "M14.536 21.686a.5.5 0 0 0 .937-.024l6.5-19a.496.496 0 0 0-.635-.635l-19 6.5a.5.5 0 0 0-.024.937l7.93 3.18a2 2 0 0 1 1.112 1.11z"}], ["path", {"d": "m21.854 2.147-10.94 10.939"}]],  // send
  "calendar": [["path", {"d": "M8 2v3"}], ["path", {"d": "M16 2v3"}], ["rect", {"x": "3", "y": "3", "width": "18", "height": "18", "rx": "2"}], ["path", {"d": "M3 9h18"}]],  // calendar
  "link": [["path", {"d": "M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"}], ["path", {"d": "M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"}]],  // link
  "search": [["path", {"d": "m21 21-4.34-4.34"}], ["circle", {"cx": "11", "cy": "11", "r": "8"}]],  // search
  "target": [["circle", {"cx": "12", "cy": "12", "r": "10"}], ["circle", {"cx": "12", "cy": "12", "r": "6"}], ["circle", {"cx": "12", "cy": "12", "r": "2"}]],  // target
  "chevron": [["path", {"d": "m9 18 6-6-6-6"}]],  // chevron-right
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

// Approval requests by sentence, one group per run, sentence and owner, as the inbox groups its cards: a sentence can
// carry two claims, and its owner decides them together. My work, the email app and the inbox count and list them so.
function bySentence(requests) {
  const groups = new Map();
  for (const request of requests) {
    const key = `${request.run.id}\u0000${request.sentence}\u0000${request.owner}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(request);
  }
  return [...groups.values()];
}

// Where a sentence stands: waiting while any of its claims waits on a decision; "no_team" when what is left waits on
// no one, its owner being no team or the team that writes the email (D-49); otherwise rejected if any claim was,
// approved if every open one was, closed when its run was approved without them. The inbox and the email app use it.
function sentenceStanding(group) {
  const statuses = group.map((request) => request.status);
  if (group.some((request) => request.status === "pending" && !request.no_team)) return "pending";
  if (statuses.includes("pending")) return "no_team";
  if (statuses.includes("rejected")) return "rejected";
  return statuses.includes("approved") ? "approved" : "closed";
}

// How every status a page shows looks: its tone, its word and its icon. Written as data (a test reads it), so each
// status the server can send has all three; the "check" words are view.py's STATUS_WORDS, which a test keeps in
// step. An overdue source is a warning: it never blocks anything.
const STATES = {
  "check": {"red": ["red", "Must change", "red"], "amber": ["amber", "Needs approval", "amber"], "warning": ["warning", "To check", "warning"], "green": ["green", "Passes", "green"]},
  "work": {"no_draft": ["red", "No draft", "red"], "draft_ready": ["warning", "Ready for review", "mail"], "waiting_on_others": ["amber", "Waiting on others", "clock"], "waiting_on_you": ["amber", "Waiting for you", "clock"], "approved": ["green", "Approved", "green"]},
  "request": {"pending": ["amber", "Waiting", "clock"], "approved": ["green", "Approved", "green"], "rejected": ["red", "Rejected", "red"], "closed": ["neutral", "Closed", "neutral"]},
  "freshness": {"current": ["green", "Current", "green"], "due": ["neutral", "Due soon", "clock"], "overdue": ["warning", "Overdue", "warning"], "unknown": ["neutral", "Unknown", "neutral"]},
  "severity": {"high": ["red", "High", "red"], "medium": ["amber", "Medium", "amber"], "low": ["warning", "Low", "warning"]}
};

function stateOf(kind, key) { return (STATES[kind] || {})[key] || ["neutral", String(key), "neutral"]; }

// A status: its icon and its word, in its tone's colour. `kind` is a key of STATES; `words` replaces the word.
function chip(kind, key, words = "") {
  const [tone, word, iconName] = stateOf(kind, key);
  return el("span", { class: `status tone-${tone}` }, icon(iconName), el("span", {}, words || word));
}

// A message for the whole screen: a model failure, little evidence, a note. Its title is bold words, not a heading,
// so the page's headings stay in order.
function callout(tone, title, text, ...more) {
  return el("div", { class: `callout tone-${tone}`, role: tone === "red" ? "alert" : null }, icon(tone),
    el("div", { class: "callout-body" }, el("p", {}, title ? el("b", {}, `${title} `) : null, text || null), more));
}

// The sources a sentence cites, folded: their labels, and their text when opened. `iconName` puts an icon in front
// of the labels, for a row of its own (an approval request's sources).
function sourceList(sources, open = false, iconName = "") {
  if (!sources.length) return el("p", { class: "muted small" }, "Cites no source.");
  return el("details", { class: `disclosure sources${iconName ? " source-row" : ""}`, open },
    el("summary", {}, iconName ? icon(iconName) : null, el("span", {}, `Sources: ${sources.map((source) => source.label).join(" · ")}`)),
    el("div", { class: "disclosure-body stack" }, sources.map((source) => el("div", {}, el("div", { class: "small muted" }, source.label), source.text ? el("blockquote", {}, source.text) : null))));
}

// One piece of a page's meta line, with its icon in front: the date a run is for, its files, the button's link.
function metaItem(iconName, ...text) { return el("span", { class: "meta-item" }, icon(iconName), el("span", {}, text)); }

// Tabs: buttons with role "tab" in a "tablist", each showing the panel its aria-controls names. A click picks one;
// left and right arrows, Home and End move between them, as a tab list does.
function selectTab(tab, focus = false) {
  tab.closest("[role=tablist]").querySelectorAll("[role=tab]").forEach((other) => {
    const chosen = other === tab;
    other.setAttribute("aria-selected", String(chosen));
    other.tabIndex = chosen ? 0 : -1;
    $(other.getAttribute("aria-controls")).hidden = !chosen;
  });
  if (focus) tab.focus();
}

function setUpTabs(list) {
  const tabs = () => [...list.querySelectorAll("[role=tab]")].filter((tab) => !tab.hidden);
  list.querySelectorAll("[role=tab]").forEach((tab) => tab.addEventListener("click", () => selectTab(tab)));
  list.addEventListener("keydown", (event) => {
    const shown = tabs();
    const at = shown.indexOf(document.activeElement);
    const next = { ArrowRight: at + 1, ArrowLeft: at - 1, Home: 0, End: shown.length - 1 }[event.key];
    if (at < 0 || next === undefined) return;
    event.preventDefault();
    selectTab(shown[(next + shown.length) % shown.length], true);
  });
}

// A table row that opens a second row under it, for what a person reads only when they ask: a source's notes, a
// signal's evidence. The opener is a button in the first cell, so it works by keyboard.
let openers = 0;
function rowThatOpens(label, cells, details, columns) {
  const id = `opened-${++openers}`;
  const detailRow = el("tr", { class: "details", id, hidden: true }, el("td", { colspan: columns }, details));
  const button = el("button", { type: "button", class: "opener", "aria-expanded": "false", "aria-controls": id, onclick: () => {
    const open = button.getAttribute("aria-expanded") !== "true";
    button.setAttribute("aria-expanded", String(open));
    detailRow.hidden = !open;
    row.classList.toggle("opened", open);
  } }, icon("chevron"), el("span", {}, label));
  const row = el("tr", {}, el("td", {}, button, cells[0]), cells.slice(1).map((cell) => el("td", {}, cell)));
  return [row, detailRow];
}

// ------------------------------------------------------------------ loading, empty and error states

function skeleton(lines = 6, words = "Loading…") {
  return el("div", { class: "panel", role: "status" }, el("span", { class: "visually-hidden" }, words),
    el("div", { class: "skeleton", "aria-hidden": "true" }, Array.from({ length: lines }, () => el("span"))));
}

function emptyState({ iconName = "check", title, text, actions = [], heading = "h2" }) {
  return el("div", { class: "state panel" }, icon(iconName), el(heading, {}, title),
    text ? el("p", {}, text) : null, actions.length ? el("div", { class: "row" }, actions) : null);
}

function errorState({ title, text, retry, heading = "h2" }) {
  return el("div", { class: "state state-error panel", role: "alert" }, icon("red"), el(heading, {}, title), el("p", {}, text),
    retry ? el("div", { class: "row" }, el("button", { type: "button", class: "button button-ghost button-small", onclick: retry }, icon("refresh"), "Try again")) : null);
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

const capitalised = (text) => text.charAt(0).toUpperCase() + text.slice(1);

// ------------------------------------------------------------------ the shell

// The pages of the Marketing OS, in the order the sidebar shows them, each with its icon and its group, written as
// data (a test reads it). The groups follow the case's four promises (D-48): My work on top, for the work and its
// hand-offs; the team's own apps, which guide a process; and the pages every app shares, the sources with their owners
// and the signals that need action. Which ones a team sees comes from the teams configuration, through /api/teams; an
// app's name there wins over the label.
const APPS = [
  {"id": "my_work", "label": "My work", "href": "/my-work", "icon": "work", "group": ""},
  {"id": "weekly_email", "label": "Weekly Insights", "href": "/", "icon": "mail", "group": "apps"},
  {"id": "approvals", "label": "Approvals", "href": "/inbox", "icon": "approvals", "group": "apps"},
  {"id": "sources", "label": "Sources", "href": "/sources", "icon": "file", "group": "shared"},
  {"id": "signals", "label": "Signals", "href": "/signals", "icon": "bell", "group": "shared"}
];
const GROUPS = {"": "", "apps": "Your apps", "shared": "Shared"};
const TEAM_KEY = "marketing-os-team";  // the team this browser last viewed as
const RUN_KEY = "marketing-os-run";  // the run this tab last opened in Weekly Insights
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

// A link inside the Marketing OS that keeps the selected team. Anything that is not a path of this site ("//…",
// "https:…", "javascript:…") is refused: it becomes a link to nowhere.
function withTeam(href) {
  if (typeof href !== "string" || !href.startsWith("/") || href.startsWith("//")) return "#";
  if (!shell.team) return href;
  const [path, hash = ""] = href.split("#");
  const params = new URLSearchParams(hash);
  if (!params.has("team")) params.set("team", shell.team.id);
  return `${path}#${params}`;
}

// The query part of an API call for the selected team: "?team=…", or "" when no team is known.
function teamQuery() { return shell.team ? `?team=${encodeURIComponent(shell.team.id)}` : ""; }

function rememberTeam(id) { try { localStorage.setItem(TEAM_KEY, id); } catch { /* no storage: the address keeps it */ } }
function rememberedTeam() { try { return localStorage.getItem(TEAM_KEY) || ""; } catch { return ""; } }

// The run this tab has open, so that "Weekly Insights" in the sidebar brings the owner back to it, from any page and
// from the review screen itself (where a link that only kept the team would drop the run from the address).
function rememberRun(runId, folder) {
  try { sessionStorage.setItem(RUN_KEY, new URLSearchParams({ run: runId, folder }).toString()); } catch { /* the link opens the start */ }
  const link = $("nav-weekly_email");
  if (link) link.href = withTeam(`/#${new URLSearchParams({ run: runId, folder })}`);
}
function rememberedRun() { try { return sessionStorage.getItem(RUN_KEY) || ""; } catch { return ""; } }

// Draw the sidebar, then read the brand and the teams. `app` is the page's app id, `title` its name, and `onTeam`
// is called with the selected team, or null when the teams could not be read, each time it is chosen. The sidebar
// holds the brand, the team the pages are viewed as (a button that opens the list of teams, like a workspace
// switcher) and the pages that team sees; under 1024 px it folds to its icons and the team's avatar, each keeping its
// name for screen readers and as a tooltip.
function startShell({ app, title, onTeam }) {
  Object.assign(shell, { app, onTeam });
  document.title = `${title} · ${shell.product}`;
  const button = el("button", { type: "button", class: "switcher-button", id: "view-as", disabled: true,
    "aria-haspopup": "listbox", "aria-expanded": "false", "aria-controls": "team-menu", "aria-labelledby": "view-as-label team-name",
    onclick: () => (menuOpen() ? closeMenu(false) : openMenu()), onkeydown: buttonKeys },
    el("span", { class: "avatar", id: "team-short", "aria-hidden": "true" }), el("span", { class: "switcher-name", id: "team-name" }, "Loading teams…"),
    el("span", { class: "switcher-chevron", "aria-hidden": "true" }, icon("chevron")));
  fill($("shell"),
    el("a", { class: "shell-brand", href: "/my-work", id: "shell-home" }, el("span", { class: "shell-logo", id: "shell-logo" }),
      el("span", { class: "shell-product", id: "shell-product" }, shell.product)),
    el("div", { class: "switcher", title: "Viewing as" }, el("span", { class: "switcher-label", id: "view-as-label" }, "Viewing as"), button,
      el("ul", { class: "switcher-menu", id: "team-menu", role: "listbox", "aria-labelledby": "view-as-label", hidden: true, onkeydown: menuKeys })),
    el("nav", { class: "shell-nav", "aria-label": "Pages", id: "shell-apps" }));
  const page = document.querySelector("main .page");
  if (page) page.prepend(el("p", { class: "shell-note", id: "shell-note", role: "status", hidden: true }));
  window.addEventListener("hashchange", () => {
    const wanted = hashParams().get("team");
    if (wanted && shell.team && wanted !== shell.team.id && shell.teams.some((team) => team.id === wanted)) switchTeam(wanted);
  });
  api("GET", "/api/brand").then(showBrand).catch(() => { /* the product's name stays, without a logo */ });
  api("GET", "/api/teams").then(showTeams).catch(teamsFailed);
}

// The logo the brand file names for a light background, or the company's name when it names none or it fails.
function showBrand(brand) {
  if (brand.product) shell.product = brand.product;
  $("shell-product").textContent = shell.product;
  document.title = `${document.title.split(" · ")[0]} · ${shell.product}`;
  const name = brand.name ? `${brand.name}, ${shell.product} home` : `${shell.product} home`;
  $("shell-home").title = name;
  const source = (brand.logos || {}).light_background || Object.values(brand.logos || {})[0];
  const text = el("span", { class: "shell-name" }, brand.name);
  if (!source) { if (brand.name) fill($("shell-logo"), text); return; }
  const logo = el("img", { src: source, alt: name, height: 22 });
  logo.addEventListener("error", () => fill($("shell-logo"), text));
  fill($("shell-logo"), logo);
}

function teamsFailed(error) {
  note(`${error.message} Every app is shown meanwhile.`);
  $("team-name").textContent = "Every team";
  drawApps(null);
  if (shell.onTeam) shell.onTeam(null);
}

function showTeams(data) {
  shell.teams = data.teams || [];
  if (!shell.teams.length) { teamsFailed(new Error("The teams configuration names no team.")); return; }
  shell.names = Object.fromEntries((data.apps || []).map((app) => [app.id, app.name]));
  const known = (id) => shell.teams.some((team) => team.id === id);
  const asked = hashParams().get("team") || "";
  const id = [asked, rememberedTeam(), data.default_team].find((candidate) => candidate && known(candidate)) || shell.teams[0].id;
  if (asked && !known(asked)) note(`There is no team “${asked}”, so the page shows ${shell.teams.find((team) => team.id === id).name}.`);
  $("view-as").disabled = false;
  chooseTeam(id);
  const from = hashParams().get("from");  // the app a team that does not use it was sent away from (`guard`)
  if (from) {
    writeHash({ from: null });
    if (shell.app === "my_work" && shell.team && !shell.team.apps.includes(from)) note(`${appName(from)} is not one of ${shell.team.name}'s apps, so its My work opened.`);
  }
}

function chooseTeam(id) {
  shell.team = shell.teams.find((team) => team.id === id) || null;
  if (!shell.team) return;
  $("team-name").textContent = shell.team.name;
  $("view-as").closest(".switcher").title = `Viewing as ${shell.team.name}`;
  $("team-short").textContent = initials(shell.team.name);
  writeHash({ team: id });
  rememberTeam(id);
  drawApps(shell.team);
  if (guard() && shell.onTeam) shell.onTeam(shell.team);
}

// Another team, chosen in "Viewing as" or in the address: its My work opens, from any page, because each team's
// pages are its own (D-48). On My work itself, the page reads its data again for that team.
function switchTeam(id) {
  if (shell.app === "my_work") { chooseTeam(id); return; }
  rememberTeam(id);
  location.assign(`/my-work#${new URLSearchParams({ team: id })}`);
}

// A team's name in two or three letters, for the folded sidebar: "Demand Generation" is "DG". The chooser, a button
// that opens a list, keeps the full name for screen readers, and its tooltip says it.
function initials(name) {
  const words = name.split(/\s+/).filter((word) => word && !["and", "of", "the", "&"].includes(word.toLowerCase()));
  return words.slice(0, 3).map((word) => word[0].toUpperCase()).join("");
}

// ------------------------------------------------------------------ the "Viewing as" menu

// A button that opens the list of teams (a listbox): each with its avatar and name, a tick on the one chosen. Arrow
// keys, Home and End move in the list, Enter or Space chooses, Escape closes it with the focus back on the button,
// and a click outside closes it. The list is fixed to the window, under the button or, on the folded sidebar, beside
// it, so the sidebar's own scroll never clips it.
function menuOpen() { return !$("team-menu").hidden; }

function openMenu(atLast = false) {
  const menu = $("team-menu");
  const button = $("view-as");
  if (button.disabled) return;
  fill(menu, shell.teams.map(teamOption));
  const box = button.getBoundingClientRect();
  const folded = matchMedia("(max-width: 1023px)").matches;
  Object.assign(menu.style, { top: `${folded ? box.top : box.bottom + 6}px`, left: `${folded ? box.right + 8 : box.left}px`, width: `${folded ? 248 : Math.max(box.width, 248)}px` });
  menu.hidden = false;
  button.setAttribute("aria-expanded", "true");
  const options = [...menu.querySelectorAll("[role=option]")];
  (atLast ? options[options.length - 1] : options.find((option) => option.getAttribute("aria-selected") === "true") || options[0]).focus();
  document.addEventListener("pointerdown", clickOutside, true);
  window.addEventListener("resize", closeQuietly);
}

function closeMenu(focusButton = true) {
  if (!menuOpen()) return;
  $("team-menu").hidden = true;
  $("view-as").setAttribute("aria-expanded", "false");
  document.removeEventListener("pointerdown", clickOutside, true);
  window.removeEventListener("resize", closeQuietly);
  if (focusButton) $("view-as").focus();
}

function closeQuietly() { closeMenu(false); }
function clickOutside(event) { if (!event.target.closest(".switcher")) closeMenu(false); }

function teamOption(team) {
  const chosen = Boolean(shell.team && shell.team.id === team.id);
  return el("li", { role: "option", "aria-selected": String(chosen), tabindex: "-1", "data-team": team.id, onclick: () => pickTeam(team.id) },
    el("span", { class: "avatar", "aria-hidden": "true" }, initials(team.name)), el("span", { class: "option-name" }, team.name), chosen ? icon("check") : null);
}

function pickTeam(id) {
  closeMenu(true);
  if (!shell.team || id !== shell.team.id) switchTeam(id);
}

// Enter and Space open the list as the button's own click; the arrows open it too, on the first or the last team.
function buttonKeys(event) {
  if (event.key === "ArrowDown" || event.key === "ArrowUp") { event.preventDefault(); openMenu(event.key === "ArrowUp"); }
}

function menuKeys(event) {
  const options = [...$("team-menu").querySelectorAll("[role=option]")];
  const at = options.indexOf(document.activeElement);
  const next = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: options.length - 1 }[event.key];
  if (next !== undefined) { event.preventDefault(); options[Math.max(0, Math.min(options.length - 1, next))].focus(); }
  else if (event.key === "Enter" || event.key === " ") { event.preventDefault(); if (at >= 0) pickTeam(options[at].dataset.team); }
  else if (event.key === "Escape") { event.preventDefault(); closeMenu(true); }
  else if (event.key === "Tab") closeMenu(false);
}

function appName(id) { return shell.names[id] || (APPS.find((app) => app.id === id) || {}).label || id; }

// The pages the team sees, or every page when the teams could not be read, in their groups, each with its icon, its
// name and, once known, how many things wait on the team there. A group's quiet label names it; folded, a thin line
// stands for it. Weekly Insights opens the run this tab last had open.
function drawApps(team) {
  const shown = APPS.filter((app) => !team || team.apps.includes(app.id));
  const href = (app) => {
    const run = app.id === "weekly_email" ? rememberedRun() : "";
    const path = run ? `/#${run}` : app.href;
    return team ? withTeam(path) : path;
  };
  const link = (app) => el("li", {},
    el("a", { href: href(app), "aria-current": app.id === shell.app ? "page" : null, id: `nav-${app.id}`, title: appName(app.id) },
      icon(app.icon), el("span", { class: "nav-label" }, appName(app.id)), el("span", { class: "nav-count", id: `nav-count-${app.id}`, hidden: true })));
  fill($("shell-apps"), Object.entries(GROUPS).map(([group, label]) => {
    const pages = shown.filter((app) => app.group === group);
    if (!pages.length) return null;
    const id = `nav-group-${group || "top"}`;
    return el("div", { class: "nav-group" }, label ? el("p", { class: "nav-group-label", id }, label) : null,
      el("ul", { "aria-labelledby": label ? id : null }, pages.map(link)));
  }));
  $("shell-home").href = team ? withTeam("/my-work") : "/my-work";
  if (team) refreshCounts();
}

// How many things wait on the team in each app: sentences to approve, its signals, and in My work the lines of
// "Waiting for you". Shown only above zero; optional, so a failed count leaves the sidebar as it is.
async function refreshCounts() {
  const team = shell.team;
  if (!team) return;
  const query = `?team=${encodeURIComponent(team.id)}`;
  const [work, signals] = await Promise.all([api("GET", `/api/my-work${query}`).catch(() => null), api("GET", `/api/signals${query}`).catch(() => null)]);
  if (shell.team !== team) return;
  const approvals = work ? work.for_you.filter((entry) => entry.kind === "approval").reduce((sum, entry) => sum + entry.count, 0) : 0;
  const own = signals ? (signals.counts || {})[team.id] || 0 : 0;
  const waiting = work ? work.for_you.length + (own ? 1 : 0) : 0;
  const counts = { approvals, signals: own, my_work: waiting };
  for (const [id, words] of [["approvals", "sentence to approve|sentences to approve"], ["signals", "signal|signals"], ["my_work", "thing waiting|things waiting"]]) {
    const badge = $(`nav-count-${id}`);  // "nav-": a page's own counts are named count-…
    if (!badge) continue;
    const [one, more] = words.split("|");
    fill(badge, counts[id] ? [el("span", { class: "visually-hidden" }, ", "), String(counts[id]), el("span", { class: "visually-hidden" }, ` ${counts[id] === 1 ? one : more}`)] : null);
    badge.hidden = !counts[id];
    $(`nav-${id}`).title = counts[id] ? `${appName(id)}: ${counted(counts[id], one, more)}` : appName(id);
  }
}

// A team never enters an app it does not use (FR-27, D-48): a page of such an app (a bookmark, say) is not shown,
// and the team's My work opens instead, saying why. My work is every team's. Returns whether the page is the team's.
function guard() {
  const content = $("page-content");
  if (!content || !shell.app || !shell.team) return true;
  const allowed = shell.app === "my_work" || shell.team.apps.includes(shell.app);
  content.hidden = !allowed;
  if (!allowed) location.replace(`/my-work#${new URLSearchParams({ team: shell.team.id, from: shell.app })}`);
  return allowed;
}

function note(text) {
  const line = $("shell-note");
  if (!line) return;
  fill(line, icon("warning"), el("span", {}, text));
  line.hidden = false;
}
