// JobScanner front end. Plain ES modules, no build step.
import { $, esc, reduceMotion, api, toast } from "./util.js";
import { renderWizard } from "./wizard.js";
import { loadSystem, tabSystem, watchScan } from "./system.js";

const STATUS = {
  to_review: { label: "To Review", icon: "tray" },
  reviewed: { label: "Reviewed", icon: "eye" },
  applied: { label: "Applied", icon: "check-circle" },
  ignore_similar: { label: "Ignore Similar", icon: "copy", help: "Hide this role and future roles with a near-identical title" },
  ignore_location: { label: "Ignore Location", icon: "map-pin-line", help: "Hide this role and others listed in this location" },
  ignore_company: { label: "Ignore Company", icon: "prohibit", help: "Hide this firm's roles and stop scanning it" },
};
const VIEWS = {
  inbox: { title: "To Review", icon: "tray", empty: ["Inbox zero", "Every matching role has been reviewed. New ones appear after the next scan."] },
  reviewed: { title: "Reviewed", icon: "eye", empty: ["Nothing reviewed yet", "Roles you mark as Reviewed collect here."] },
  applied: { title: "Applied", icon: "check-circle", empty: ["No applications yet", "Mark a role as Applied to track it here."] },
  ignored: { title: "Ignored", icon: "eye-slash", empty: ["Nothing ignored", "Roles you ignore, and roles hidden by your ignore rules, show up here."] },
  all: { title: "All Roles", icon: "squares-four", empty: ["No roles yet", "Run a scan to pull roles from your companies."] },
};
const WORK = {
  remote: { label: "Remote", icon: "house-line" },
  hybrid: { label: "Hybrid", icon: "arrows-left-right" },
  onsite: { label: "On-site", icon: "buildings" },
  unknown: { label: "Not stated", icon: "question" },
};
const MATCH_LABEL = { High: "High match", Medium: "Medium match", Low: "Low match" };

// The last region viewed is remembered on this device (localStorage can be unavailable: then it's per visit).
const REGION_KEY = "jobscanner.region";
function loadRegion() { try { return localStorage.getItem(REGION_KEY) || ""; } catch { return ""; } }
function saveRegion(r) { try { r ? localStorage.setItem(REGION_KEY, r) : localStorage.removeItem(REGION_KEY); } catch { /* ignore */ } }
function regionNames() {
  const items = state.settings?.locations?.items || [];
  return [...new Set(items.map((i) => (i.region || i.label || "").trim()).filter(Boolean))];
}
function regionOptions() {
  return [...regionNames().map((n) => [n, n]), ["remote", "Remote"], ["other", "Other locations"]];
}

const state = {
  route: "inbox", sub: null,
  filters: { match: [], work_type: [], company: "", q: "", sort: "score", region: loadRegion() },
  jobs: [], selected: new Set(), counts: {}, companies: [], atsTypes: [], settings: null, rules: [], runs: [], scanning: false, canScan: true,
  loading: false, error: null,
};

// ------------------------------------------------------------------ helpers
function ago(iso) {
  if (!iso) return "";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  const d = Math.round(s / 86400);
  return d < 30 ? `${d}d ago` : new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}
const when = (iso) => { const d = new Date(iso); const midnight = !d.getHours() && !d.getMinutes();
  return d.toLocaleString(undefined, { month: "short", day: "numeric", year: "numeric", ...(midnight ? {} : { hour: "numeric", minute: "2-digit" }) }); };
const isNew = (j) => Date.now() - new Date(j.firstSeenAt).getTime() < 86400e3 && j.status === "to_review";
const matchBadge = (m) => `<span class="match ${esc(m)}">${esc(MATCH_LABEL[m] || m)}</span>`;

function withTransition(fn) {
  if (document.startViewTransition && !reduceMotion()) return document.startViewTransition(fn);
  fn();
}

// ------------------------------------------------------------------ routing
function parseRoute() {
  const [r, sub] = location.hash.replace(/^#\/?/, "").split("/");
  state.route = r || "inbox";
  state.sub = sub || null;
}
window.addEventListener("hashchange", () => { parseRoute(); closeSheet(); render(true); });

function renderNav() {
  const c = state.counts;
  const item = (key, icon, label, count) =>
    `<a href="#/${key}" ${state.route === key ? 'aria-current="page"' : ""}><i class="ph ph-${icon}"></i>${label}${
      count != null ? `<span class="count num">${count}</span>` : ""}</a>`;
  $("#nav").innerHTML =
    item("inbox", "tray", "To Review", c.inbox) + item("reviewed", "eye", "Reviewed", c.reviewed) +
    item("applied", "check-circle", "Applied", c.applied) + item("ignored", "eye-slash", "Ignored", c.ignored) +
    item("all", "squares-four", "All Roles", c.all) +
    `<div class="nav-group">Manage</div>` + item("settings", "sliders-horizontal", "Settings") + item("scans", "arrows-clockwise", "Scans");
  const m = (key, icon, label, full = label) =>
    `<a href="#/${key}" aria-label="${full}" ${state.route === key ? 'aria-current="page"' : ""}><i class="ph ph-${icon}"></i><span>${label}</span></a>`;
  $("#mobile-bar").innerHTML = m("inbox", "tray", "Review", "To Review") + m("reviewed", "eye", "Reviewed") +
    m("applied", "check-circle", "Applied") + m("ignored", "eye-slash", "Ignored") + m("all", "squares-four", "All", "All Roles") +
    m("scans", "arrows-clockwise", "Scans") + m("settings", "sliders-horizontal", "Settings");
  const last = state.runs[0];
  $("#last-scan").textContent = last ? `Scanned ${ago(last.finished_at || last.started_at)}` : "";
}

// ------------------------------------------------------------------ main render
async function render(changedView = false) {
  document.body.classList.toggle("onboarding", state.route === "welcome");
  if (state.route === "welcome") return renderWizard(() => { location.hash = "#/scans"; watchScan(); });
  if (state.route === "settings") return renderSettings();
  if (state.route === "scans") return renderScans();
  if (!VIEWS[state.route]) state.route = "inbox";
  if (changedView) state.selected.clear();
  renderJobsShell();
  await loadJobs(changedView);
}

// ------------------------------------------------------------------ salary
const kUSD = (v) => `$${Math.round(v / 1000).toLocaleString()}K`;
function payLabel(sal) {
  if (!sal) return "";
  return sal.min === sal.max || sal.max == null ? kUSD(sal.min ?? sal.max) : `${kUSD(sal.min)}–${kUSD(sal.max)}`;
}
function salaryFloor() {
  const s = state.settings?.salary; if (!s || !s.minimum) return null;
  return s.minimum * (1 - (s.tolerance_pct ?? 25) / 100);
}
function belowFloor(j) {
  const f = salaryFloor(); if (f == null || !j.salary || j.status !== "to_review") return false;
  return Math.max(j.salary.max ?? 0, j.salary.min ?? 0) < f;
}

function jobsQuery() {
  const f = state.filters;
  const qs = new URLSearchParams({ view: state.route, sort: f.sort });
  if (f.match.length) qs.set("match", f.match.join(","));
  if (f.work_type.length) qs.set("work_type", f.work_type.join(","));
  if (f.company) qs.set("company", f.company);
  if (f.q) qs.set("q", f.q);
  if (f.region) qs.set("region", f.region);
  return qs;
}

async function loadJobs(animate = false) {
  state.loading = !state.jobs.length || animate;
  if (state.loading) renderGrid(false);
  try {
    const data = await api(`/api/jobs?${jobsQuery()}`);
    state.jobs = data.jobs; state.counts = data.counts; state.error = null;
  } catch (e) { state.error = e.message; }
  state.loading = false;
  renderNav(); renderHead(); renderGrid(animate);
}

function regionSelect() {
  const f = state.filters, opts = regionOptions();
  if (f.region && !opts.some(([v]) => v === f.region)) { f.region = ""; saveRegion(""); }   // region was removed
  return `<option value="">All regions</option>` +
    opts.map(([v, l]) => `<option value="${esc(v)}" ${v === f.region ? "selected" : ""}>${esc(l)}</option>`).join("");
}

function renderJobsShell() {
  const v = VIEWS[state.route];
  const f = state.filters;
  const byName = [...state.companies].sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: "base", numeric: true }));
  const companyOpts = byName.map((c) => `<option value="${c.id}" ${String(c.id) === String(f.company) ? "selected" : ""}>${esc(c.name)}</option>`).join("");
  const seg = ["High", "Medium", "Low"].map((m) => `<button data-match="${m}" aria-pressed="${f.match.includes(m)}">${m}</button>`).join("");
  const wt = Object.entries(WORK).filter(([k]) => k !== "unknown").map(([k, w]) =>
    `<button class="chip" data-wt="${k}" aria-pressed="${f.work_type.includes(k)}"><i class="ph ph-${w.icon}"></i>${w.label}</button>`).join("");
  $("#view").innerHTML = `
    <header class="page-head"><div><h1>${v.title}</h1><p id="subhead">&nbsp;</p></div>
      <label class="region-pick"><i class="ph ph-map-pin"></i><span class="sr-only">Region</span>
        <select class="field" id="region">${regionSelect()}</select></label></header>
    <div class="toolbar" id="toolbar">
      <label class="search"><i class="ph ph-magnifying-glass"></i><span class="sr-only">Search roles</span>
        <input id="q" type="search" placeholder="Search title, firm or location" value="${esc(f.q)}"></label>
      <div class="scroll-x">
        <div class="segmented" role="group" aria-label="Match quality"><button data-match="" aria-pressed="${!f.match.length}">All</button>${seg}</div>
        <div class="chips" role="group" aria-label="Work type">${wt}</div>
        <select class="field" id="company" aria-label="Company"><option value="">All firms</option>${companyOpts}</select>
        <select class="field" id="sort" aria-label="Sort">
          <option value="score" ${f.sort === "score" ? "selected" : ""}>Best match</option>
          <option value="newest" ${f.sort === "newest" ? "selected" : ""}>Newest</option>
          <option value="company" ${f.sort === "company" ? "selected" : ""}>Firm</option>
        </select>
      </div>
    </div>
    <div class="bulk" id="bulk" hidden><div class="bulk-bar" role="group" aria-label="Bulk actions">
      <button class="link-btn" id="sel-all">Select all</button><button class="link-btn" id="sel-none" hidden>Deselect all</button>
      <span class="num" id="sel-count" role="status"></span>
      <button class="btn" id="bulk-action" aria-haspopup="menu" disabled>Action<i class="ph ph-caret-down"></i></button></div></div>
    <div id="banner"></div>
    <section class="grid" id="grid" aria-live="polite"></section>`;
  let t;
  $("#q").addEventListener("input", (e) => { clearTimeout(t); t = setTimeout(() => { f.q = e.target.value.trim(); loadJobs(); }, 220); });
  $("#toolbar").addEventListener("click", (e) => {
    const m = e.target.closest("[data-match]");
    if (m) {
      const val = m.dataset.match;
      f.match = !val ? [] : f.match.includes(val) ? f.match.filter((x) => x !== val) : [...f.match, val];
      $("#toolbar").querySelectorAll("[data-match]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.match ? f.match.includes(b.dataset.match) : !f.match.length));
      return loadJobs();
    }
    const w = e.target.closest("[data-wt]");
    if (w) {
      const k = w.dataset.wt;
      f.work_type = f.work_type.includes(k) ? f.work_type.filter((x) => x !== k) : [...f.work_type, k];
      w.setAttribute("aria-pressed", f.work_type.includes(k));
      loadJobs();
    }
  });
  $("#company").onchange = (e) => { f.company = e.target.value; loadJobs(); };
  $("#sort").onchange = (e) => { f.sort = e.target.value; loadJobs(); };
  $("#region").onchange = (e) => { f.region = e.target.value; saveRegion(f.region); loadJobs(true); };
  $("#sel-all").onclick = () => { state.jobs.forEach((j) => state.selected.add(j.id)); syncSelection(); };
  $("#sel-none").onclick = () => { state.selected.clear(); syncSelection(); };
  $("#bulk-action").onclick = (e) => openBulkMenu(e.currentTarget);
  new ResizeObserver(([en]) => $("#bulk")?.style.setProperty("--toolbar-h", `${Math.floor(en.target.offsetHeight)}px`)).observe($("#toolbar"));
  const io = new IntersectionObserver(([en]) => $("#toolbar")?.classList.toggle("stuck", !en.isIntersecting), { threshold: 1 });
  io.observe($(".page-head"));
}

function renderHead() {
  const el = $("#subhead"); if (!el) return;
  const n = state.jobs.length, c = state.counts;
  const parts = [`${n} ${n === 1 ? "role" : "roles"}`];
  if (state.route === "inbox" && c.high_inbox) parts.push(`${c.high_inbox} high match${c.high_inbox === 1 ? "" : "es"}`);
  if (c.new_today) parts.push(`${c.new_today} new today`);
  const r = regionOptions().find(([v]) => v === state.filters.region);
  el.textContent = parts.join(", ") + (r ? ` in ${r[1]}` : "");
}

function cardHTML(j, i) {
  const w = WORK[j.workType] || WORK.unknown;
  const s = STATUS[j.status];
  const hidden = j.suppressedBy && j.status === "to_review";
  const picked = state.selected.has(j.id);
  return `<article class="card ${isNew(j) ? "is-new" : ""} ${picked ? "picked" : ""}" data-id="${j.id}" style="--i:${i};view-transition-name:job-${j.id}" tabindex="0" aria-label="${esc(j.title)} at ${esc(j.company.name)}">
    <div class="card-top"><label class="pick"><input type="checkbox" ${picked ? "checked" : ""} aria-label="Select ${esc(j.title)} at ${esc(j.company.name)}"></label>
      <span class="company">${esc(j.company.name)}</span>${matchBadge(j.match)}</div>
    <h3>${esc(j.title)}</h3>
    <div class="meta">
      ${j.location ? `<span class="loc"><i class="ph ph-map-pin"></i>${esc(j.location)}</span>` : ""}
      ${j.workType !== "unknown" ? `<span><i class="ph ph-${w.icon}"></i>${w.label}</span>` : ""}
      ${j.salary ? `<span class="num" title="${esc(j.salary.text || "")}"><i class="ph ph-currency-dollar"></i>${payLabel(j.salary)}</span>` : ""}
      <span><i class="ph ph-clock"></i>Found ${ago(j.firstSeenAt)}</span>
    </div>
    ${j.reasons?.length ? `<div class="reasons">${esc(j.reasons.join(", "))}</div>` : ""}
    <div class="card-foot">
      <button class="status-btn" data-status="${j.status}" data-action="status" aria-haspopup="menu">
        <i class="ph ph-${hidden ? "eye-slash" : s.icon}"></i>${hidden ? "Hidden by rule" : s.label}<i class="ph ph-caret-down"></i></button>
      ${j.active ? "" : `<span class="tag">No longer listed</span>`}
      ${belowFloor(j) ? `<span class="tag">Below pay minimum</span>` : ""}
      <span class="spacer"></span>
      <a class="icon-btn" href="${esc(j.url)}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer" data-action="open" aria-label="Open posting"><i class="ph ph-arrow-square-out"></i></a>
    </div>
  </article>`;
}

function renderGrid(animate) { drawGrid(animate); syncSelection(); }
function drawGrid(animate) {
  const grid = $("#grid"); if (!grid) return;
  if (!state.loading) {                                     // forget roles that are no longer in the list
    const shown = new Set(state.jobs.map((j) => j.id));
    state.selected.forEach((id) => shown.has(id) || state.selected.delete(id));
  }
  $("#banner").innerHTML = state.error ? `<div class="banner"><i class="ph-fill ph-warning-circle"></i><span>${esc(state.error)}. Is the local server running and Postgres reachable?</span><button class="btn" id="retry">Retry</button></div>` : "";
  if (state.error) { $("#retry").onclick = () => loadJobs(true); }
  if (state.loading) {
    grid.className = "grid";
    grid.innerHTML = Array.from({ length: 6 }, () => `<div class="skeleton"></div>`).join("");
    return;
  }
  if (!state.jobs.length) {
    const [h, p] = VIEWS[state.route].empty;
    const filtered = state.filters.match.length || state.filters.work_type.length || state.filters.company || state.filters.q || state.filters.region;
    grid.className = "";
    grid.innerHTML = `<div class="empty"><i class="ph ph-${filtered ? "funnel" : VIEWS[state.route].icon}"></i>
      <h2>${filtered ? "No roles match these filters" : h}</h2><p>${filtered ? "Clear a filter to see more roles." : p}</p>
      ${filtered ? `<button class="btn" id="clear">Clear filters</button>` : state.route === "all" ? `<a class="btn primary" href="#/scans">Go to Scans</a>` : ""}</div>`;
    $("#clear")?.addEventListener("click", () => { Object.assign(state.filters, { match: [], work_type: [], company: "", q: "", region: "" }); saveRegion(""); render(); });
    return;
  }
  grid.className = animate ? "grid enter" : "grid";
  grid.innerHTML = state.jobs.map(cardHTML).join("");
}

// ------------------------------------------------------------------ bulk actions
let bulkBusy = false;
function syncSelection() {                                  // the bar, and the cards already on the page
  const n = state.selected.size, bar = $("#bulk"); if (!bar) return;
  bar.hidden = state.loading || !!state.error || !state.jobs.length;
  bar.classList.toggle("on", n > 0);
  $("#sel-all").hidden = n === state.jobs.length;
  $("#sel-none").hidden = !n;
  $("#sel-count").textContent = n ? `${n} selected` : "";
  const b = $("#bulk-action");
  b.disabled = !n || bulkBusy; b.classList.toggle("primary", n > 0);
  b.innerHTML = bulkBusy ? '<i class="ph ph-circle-notch spin"></i>Saving' : 'Action<i class="ph ph-caret-down"></i>';
  document.querySelectorAll(".card").forEach((c) => {
    const on = state.selected.has(+c.dataset.id);
    c.classList.toggle("picked", on); $(".pick input", c).checked = on;
  });
}
document.addEventListener("change", (e) => {
  if (!e.target.matches(".pick input")) return;
  const id = +e.target.closest(".card").dataset.id;
  e.target.checked ? state.selected.add(id) : state.selected.delete(id);
  syncSelection();
});

const BULK = {
  reviewed: "", applied: "", ignore_similar: "Hide these roles and future roles with near-identical titles",
  ignore_location: "Hide these roles and others listed in the same locations", ignore_company: "Hide these firms' roles and stop scanning them",
};
function openBulkMenu(btn) {
  openMenu(btn, Object.entries(BULK).map(([k, help]) => `${k === "ignore_similar" ? "<hr>" : ""}<button role="menuitem" data-set="${k}"><i class="ph ph-${STATUS[k].icon}"></i><span>${STATUS[k].label}${help ? `<small>${help}</small>` : ""}</span></button>`).join(""), bulkSet);
  menuEl.querySelector("button").focus();
}

const nRoles = (n) => `${n} ${n === 1 ? "role" : "roles"}`;
async function bulkSet(status) {
  const ids = [...state.selected]; if (!ids.length || bulkBusy) return;
  bulkBusy = true; syncSelection();
  let r;
  try { r = await api("/api/jobs/bulk", { method: "POST", body: { changes: ids.map((id) => ({ id, status })) } }); }
  catch (e) { toast(e.message); }
  bulkBusy = false;
  if (!r) return syncSelection();
  state.selected.clear();
  await loadJobs();
  if (!r.changed) return toast(`Already marked ${STATUS[status].label}`);
  const extra = [r.hidden && `${r.hidden} more hidden`, r.paused.length && `${r.paused.length} ${r.paused.length === 1 ? "firm" : "firms"} paused`].filter(Boolean);
  toast(`${nRoles(r.changed)} marked ${STATUS[status].label}${extra.length ? `, ${extra.join(", ")}` : ""}`, { label: "Undo", run: async () => {
    try { await api("/api/jobs/bulk", { method: "POST", body: { changes: r.undo } }); toast("Restored"); } catch (e) { toast(e.message); }
    if (VIEWS[state.route]) loadJobs();
  } });
}

// ------------------------------------------------------------------ status changes
document.addEventListener("click", (e) => {
  const card = e.target.closest(".card");
  if (!card) return;
  const job = state.jobs.find((j) => String(j.id) === card.dataset.id);
  if (e.target.closest('[data-action="open"], .pick')) return;
  if (e.target.closest('[data-action="status"]')) { e.stopPropagation(); return openStatusMenu(e.target.closest("button"), job); }
  openSheet(job);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") { closeMenu(); closeSheet(); }
  if (e.key === "Enter" && e.target.classList?.contains("card")) e.target.click();
});

let menuEl = null;
function closeMenu() { menuEl?.remove(); menuEl = null; document.removeEventListener("click", closeMenu); }
function openStatusMenu(btn, job) {
  const opt = (k) => `<button role="menuitemradio" aria-checked="${job.status === k}" data-set="${k}"><i class="ph ph-${STATUS[k].icon}"></i><span>${STATUS[k].label}${STATUS[k].help ? `<small>${STATUS[k].help}</small>` : ""}</span></button>`;
  openMenu(btn, opt("to_review") + opt("reviewed") + opt("applied") + "<hr>" + opt("ignore_similar") + opt("ignore_location") + opt("ignore_company"), (k) => setStatus(job, k));
  menuEl.querySelector('[aria-checked="true"]')?.focus();
}
function openMenu(btn, html, pick) {
  closeMenu();
  menuEl = document.createElement("div");
  menuEl.className = "menu"; menuEl.setAttribute("role", "menu");
  menuEl.innerHTML = html;
  document.body.append(menuEl);
  const r = btn.getBoundingClientRect(), mh = menuEl.offsetHeight, mw = menuEl.offsetWidth;
  const up = r.bottom + mh + 8 > innerHeight;
  menuEl.style.left = `${Math.min(r.left, innerWidth - mw - 8)}px`;
  menuEl.style.top = `${up ? r.top - mh - 6 : r.bottom + 6}px`;
  menuEl.style.setProperty("--origin", up ? "bottom left" : "top left");
  menuEl.addEventListener("click", (e) => {
    const b = e.target.closest("[data-set]"); if (!b) return;
    closeMenu(); pick(b.dataset.set);
  });
  setTimeout(() => menuEl && document.addEventListener("click", closeMenu));
}

const VIEW_HAS = {
  inbox: (s) => s === "to_review", reviewed: (s) => s === "reviewed", applied: (s) => s === "applied",
  ignored: (s) => s.startsWith("ignore"), all: () => true,
};

async function setStatus(job, status, { silent = false } = {}) {
  if (!job || job.status === status) return;
  const prev = job.status;
  const card = document.querySelector(`.card[data-id="${job.id}"]`);
  const leaves = !VIEW_HAS[state.route](status);
  if (card && leaves && !reduceMotion()) { card.classList.add("leaving"); await new Promise((r) => setTimeout(r, 220)); }
  let res;
  try { res = await api(`/api/jobs/${job.id}`, { method: "PATCH", body: { status } }); }
  catch (e) { card?.classList.remove("leaving"); return toast(e.message); }
  state.counts = res.counts;
  const rule = res.rule;
  const needsReload = rule || leaves;
  if (needsReload) {
    const fresh = await api(`/api/jobs?${jobsQuery()}`);
    withTransition(() => { state.jobs = fresh.jobs; state.counts = fresh.counts; renderGrid(false); renderHead(); renderNav(); });
  } else {
    Object.assign(job, res.job);
    const el = document.querySelector(`.card[data-id="${job.id}"]`);
    if (el) el.outerHTML = cardHTML(job, 0);
    renderNav();
  }
  if (sheetJob && sheetJob.id === job.id) { Object.assign(sheetJob, res.job); renderSheet(); }
  if (silent) return;
  let msg = `Marked ${STATUS[status].label}`;
  if (rule) {
    const hidden = (await api("/api/rules")).find((r) => r.id === rule.id)?.hidden ?? 0;
    msg = rule.kind === "company" ? `Ignoring ${rule.label}: scanning paused, ${hidden} more ${hidden === 1 ? "role" : "roles"} hidden`
      : rule.kind === "location" ? `Ignoring ${rule.label}: ${hidden} more ${hidden === 1 ? "role" : "roles"} hidden`
      : `Ignoring similar titles: ${hidden} more ${hidden === 1 ? "role" : "roles"} hidden`;
  }
  toast(msg, { label: "Undo", run: () => setStatus({ ...job, status }, prev, { silent: true }).then(() => toast("Restored")) });
}

// ------------------------------------------------------------------ detail sheet
let sheetJob = null;
function openSheet(job) {
  if (!job) return;
  sheetJob = job;
  closeSheet(true);
  const scrim = document.createElement("div"); scrim.className = "scrim"; scrim.onclick = () => closeSheet();
  const sheet = document.createElement("aside"); sheet.className = "sheet"; sheet.setAttribute("role", "dialog"); sheet.setAttribute("aria-modal", "true");
  document.body.append(scrim, sheet);
  renderSheet();
  sheet.querySelector(".icon-btn")?.focus();
}
function closeSheet(keepJob) {
  document.querySelectorAll(".sheet, .scrim").forEach((n) => n.remove());
  if (!keepJob) sheetJob = null;
}
function renderSheet() {
  const sheet = $(".sheet"); if (!sheet || !sheetJob) return;
  const j = sheetJob, w = WORK[j.workType] || WORK.unknown;
  const opt = (k) => `<button class="status-opt" role="radio" aria-checked="${j.status === k}" data-set="${k}"><i class="ph ph-${STATUS[k].icon}"></i>${STATUS[k].label}</button>`;
  sheet.setAttribute("aria-label", j.title);
  sheet.innerHTML = `
    <header>
      <div style="flex:1;min-width:0"><div class="card-top"><span class="company">${esc(j.company.name)}</span>${matchBadge(j.match)}</div><h2>${esc(j.title)}</h2></div>
      <button class="icon-btn" aria-label="Close"><i class="ph ph-x"></i></button>
    </header>
    <div class="body">
      <div style="display:flex;gap:8px;flex-wrap:wrap"><a class="btn primary" href="${esc(j.url)}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer"><i class="ph ph-arrow-square-out"></i>Open posting</a></div>
      <div><span class="label">Status</span><div class="status-list" role="radiogroup" aria-label="Status">
        ${Object.keys(STATUS).map(opt).join("")}</div>
        <p class="help">Ignore options also hide matching roles now and in future scans. Undo them anytime in Settings, Ignore rules.</p></div>
      <dl class="kv">
        <dt>Location</dt><dd>${esc(j.location || "Not listed")}</dd>
        <dt>Work type</dt><dd>${w.label}</dd>
        <dt>Pay</dt><dd>${j.salary ? `<span class="num">${payLabel(j.salary)}</span>${j.salary.text ? ` <span class="help" style="margin:0">(posted: ${esc(j.salary.text)})</span>` : ""}${belowFloor(j) ? ", below your minimum" : ""}` : "Not stated"}</dd>
        <dt>Match</dt><dd>${esc(MATCH_LABEL[j.match])}, score <span class="num">${j.score}</span>${j.reasons?.length ? ` (${esc(j.reasons.join(", "))})` : ""}</dd>
        <dt>First found</dt><dd>${when(j.firstSeenAt)}</dd>
        <dt>Last seen</dt><dd>${when(j.lastSeenAt)}${j.active ? "" : " (no longer listed)"}</dd>
        ${j.postedText ? `<dt>Posted</dt><dd>${esc(j.postedText)}</dd>` : ""}
      </dl>
      <div><label class="label" for="notes">Notes</label><textarea class="field" id="notes" placeholder="Contacts, referral, next steps">${esc(j.notes || "")}</textarea>
        <p class="help" id="notes-state">Saved automatically.</p></div>
    </div>`;
  sheet.querySelector("header .icon-btn").onclick = () => closeSheet();
  sheet.querySelector(".status-list").onclick = (e) => { const b = e.target.closest("[data-set]"); if (b) setStatus(j, b.dataset.set); };
  const notes = $("#notes", sheet);
  notes.onchange = async () => {
    try { await api(`/api/jobs/${j.id}`, { method: "PATCH", body: { notes: notes.value } }); j.notes = notes.value; $("#notes-state").textContent = "Saved."; }
    catch (e) { $("#notes-state").textContent = `Not saved: ${e.message}`; }
  };
}

// ------------------------------------------------------------------ settings
const TABS = { companies: "Companies", locations: "Locations", work: "Work type", scoring: "Scoring", salary: "Salary", schedule: "Schedule", rules: "Ignore rules", system: "System" };
async function renderSettings() {
  const tab = TABS[state.sub] ? state.sub : "companies";
  renderNav();
  $("#view").innerHTML = `<header class="page-head"><div><h1>Settings</h1><p>Choose which firms to scan and what counts as a match.</p></div>
      <div style="display:flex;gap:8px;flex-wrap:wrap"><a class="btn primary" href="#/settings/system" ${tab === "system" ? 'aria-current="page"' : ""}><i class="ph ph-desktop"></i>System</a>
        <button class="btn" id="rerun"><i class="ph ph-magic-wand"></i>Run setup again</button></div></header>
    <div class="tabs" role="tablist">${Object.entries(TABS).filter(([k]) => k !== "system").map(([k, l]) => `<a class="chip" role="tab" href="#/settings/${k}" aria-pressed="${k === tab}" style="text-decoration:none">${l}</a>`).join("")}</div>
    <div id="tab"><div class="skeleton"></div></div>`;
  $("#rerun").onclick = async () => {
    await api("/api/settings/onboarding", { method: "PUT", body: { completed: false } });
    location.hash = "#/welcome";
  };
  try {
    const [comp, settings, rules] = await Promise.all([api("/api/companies"), api("/api/settings"), api("/api/rules")]);
    state.companies = comp.companies; state.atsTypes = comp.ats_types; state.settings = settings; state.rules = rules;
  } catch (e) { $("#tab").innerHTML = `<div class="banner"><i class="ph-fill ph-warning-circle"></i>${esc(e.message)}</div>`; return; }
  ({ companies: tabCompanies, locations: tabLocations, work: tabWork, scoring: tabScoring, salary: tabSalary, schedule: tabSchedule, rules: tabRules, system: () => tabSystem(state.settings, saveSetting) })[tab]();
}

function tabCompanies() {
  const card = (c) => `<div class="company-card ${c.enabled ? "" : "off"}">
      <div class="top"><strong>${esc(c.name)}</strong><span class="tag">${esc(c.category)}</span>
        <label class="switch" title="${c.enabled ? "Scanning" : "Paused"}"><input type="checkbox" data-toggle="${c.id}" ${c.enabled ? "checked" : ""} aria-label="Scan ${esc(c.name)}"><span></span></label></div>
      <div class="sub"><span>${esc(c.ats_type === "manual" ? "Check manually" : c.ats_type)}</span><span class="num">${c.to_review} to review</span></div>
      <div style="display:flex;gap:6px">${c.board_url ? `<a class="btn" href="${esc(c.board_url)}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer"><i class="ph ph-arrow-square-out"></i>Board</a>` : ""}
        <button class="btn" data-edit="${c.id}"><i class="ph ph-note-pencil"></i>Edit</button></div></div>`;
  $("#tab").innerHTML = `<section class="panel"><div class="panel-head" style="display:flex;justify-content:space-between;gap:12px;align-items:flex-start;flex-wrap:wrap">
      <div><h2>Companies</h2><p style="margin:0 0 16px;color:var(--text-2);font-size:14px">Paused firms are skipped by the scanner. Ignore Company pauses a firm for you.</p></div>
      <button class="btn primary" data-edit="new"><i class="ph ph-plus"></i>Add company</button></div>
    <div class="company-grid">${state.companies.map(card).join("")}</div></section><div id="editor"></div>`;
  $("#tab").onchange = async (e) => {
    const id = e.target.dataset.toggle; if (!id) return;
    try { await api(`/api/companies/${id}`, { method: "PATCH", body: { enabled: e.target.checked } }); e.target.closest(".company-card").classList.toggle("off", !e.target.checked); }
    catch (err) { toast(err.message); e.target.checked = !e.target.checked; }
  };
  $("#tab").onclick = (e) => { const b = e.target.closest("[data-edit]"); if (b) companyEditor(b.dataset.edit === "new" ? null : state.companies.find((c) => String(c.id) === b.dataset.edit)); };
}

function companyEditor(c) {
  const when = (iso) => { const d = new Date(iso); const midnight = !d.getHours() && !d.getMinutes();
  return d.toLocaleString(undefined, { month: "short", day: "numeric", year: "numeric", ...(midnight ? {} : { hour: "numeric", minute: "2-digit" }) }); };
const isNew = !c; c = c || { name: "", category: "boutique", ats_type: "greenhouse", config: { slug: "" }, board_url: "", enabled: true };
  const opts = state.atsTypes.map((t) => `<option ${t === c.ats_type ? "selected" : ""}>${t}</option>`).join("");
  $("#editor").innerHTML = `<section class="panel" style="margin-top:18px"><h2>${isNew ? "Add company" : `Edit ${esc(c.name)}`}</h2>
    <p>The config fields depend on the system the firm uses. Greenhouse, Lever and Ashby need a <code>slug</code>; Workday needs <code>host</code>, <code>tenant</code> and <code>site</code>.</p>
    <form class="inline" id="detect" style="margin-bottom:16px"><input class="field" id="detect-q" placeholder="Company name or careers page URL" aria-label="Company name or careers page URL">
      <button class="btn"><i class="ph ph-magnifying-glass"></i>Detect job board</button></form>
    <form class="form-grid" id="cform">
      <div><label class="label" for="c-name">Name</label><input class="field" id="c-name" name="name" required value="${esc(c.name)}" style="width:100%"></div>
      <div><label class="label" for="c-cat">Group</label><select class="field" id="c-cat" name="category" style="width:100%">${["big", "boutique", "other"].map((x) => `<option ${x === c.category ? "selected" : ""}>${x}</option>`).join("")}</select></div>
      <div><label class="label" for="c-ats">Applicant tracking system</label><select class="field" id="c-ats" name="ats_type" style="width:100%">${opts}</select></div>
      <div><label class="label" for="c-url">Career board URL</label><input class="field" id="c-url" name="board_url" value="${esc(c.board_url || "")}" style="width:100%"></div>
      <div class="full"><label class="label" for="c-config">Config (JSON)</label><textarea class="field mono" id="c-config" name="config">${esc(JSON.stringify(c.config || {}, null, 2))}</textarea>
        <p class="help">Optional <code>extra_keywords</code> adds search terms for this firm only.</p></div>
      <div class="full actions">${isNew ? "" : `<button type="button" class="btn danger" id="c-del"><i class="ph ph-trash"></i>Delete</button><span style="flex:1"></span>`}
        <button type="button" class="btn" id="c-cancel">Cancel</button><button class="btn primary">${isNew ? "Add company" : "Save changes"}</button></div>
    </form></section>`;
  $("#editor").scrollIntoView({ behavior: reduceMotion() ? "auto" : "smooth", block: "start" });
  $("#c-cancel").onclick = () => ($("#editor").innerHTML = "");
  $("#detect").onsubmit = async (e) => {
    e.preventDefault();
    const q = $("#detect-q").value.trim(); if (!q) return;
    const btn = e.target.querySelector("button"); btn.disabled = true; btn.innerHTML = '<i class="ph ph-circle-notch spin"></i>Searching';
    try {
      const looksUrl = /^(https?:\/\/)?[\w-]+(\.[\w-]+)+(\/.*)?$/.test(q);
      const r = await api("/api/discover", { method: "POST", body: looksUrl ? { url: q } : { name: q } });
      const c = r.candidates[0];
      if (!c) toast("No job board found. Fill the fields by hand.");
      else {
        $("#c-ats").value = c.ats_type; $("#c-config").value = JSON.stringify(c.config, null, 2); $("#c-url").value = c.board_url;
        if (!$("#c-name").value) $("#c-name").value = looksUrl ? q.replace(/^https?:\/\//, "").replace(/^www\./, "").split(/[./]/)[0] : q;
        toast(c.postings != null ? `Found ${c.ats_type} board with ${c.postings} open roles` : `Found a ${c.ats_type} board`);
      }
    } catch (err) { toast(err.message); }
    btn.disabled = false; btn.innerHTML = '<i class="ph ph-magnifying-glass"></i>Detect job board';
  };
  $("#c-del")?.addEventListener("click", async () => {
    if (!confirmInline($("#c-del"), "Delete company and its roles?")) return;
    await api(`/api/companies/${c.id}`, { method: "DELETE" }); toast(`Deleted ${c.name}`); renderSettings();
  });
  $("#cform").onsubmit = async (e) => {
    e.preventDefault();
    const fd = Object.fromEntries(new FormData(e.target));
    try { fd.config = JSON.parse(fd.config || "{}"); } catch { return toast("Config is not valid JSON"); }
    try {
      await api(isNew ? "/api/companies" : `/api/companies/${c.id}`, { method: isNew ? "POST" : "PATCH", body: fd });
      toast(isNew ? `Added ${fd.name}` : "Saved"); renderSettings();
    } catch (err) { toast(err.message); }
  };
}
function confirmInline(btn, text) {
  if (btn.dataset.armed) return true;
  btn.dataset.armed = "1"; const old = btn.innerHTML; btn.innerHTML = `<i class="ph ph-warning-circle"></i>${text}`;
  setTimeout(() => { delete btn.dataset.armed; btn.innerHTML = old; }, 3500);
  return false;
}

async function saveSetting(key, value, btn) {
  btn && (btn.disabled = true);
  try { state.settings = await api(`/api/settings/${key}`, { method: "PUT", body: value }); toast(key === "salary" ? "Saved. Your lists are updated." : key === "locations" ? "Saved. Regions are updated now; scores update on the next scan." : "Saved. Changes apply on the next scan."); }
  catch (e) { toast(e.message); }
  btn && (btn.disabled = false);
}

function tabLocations() {
  const loc = structuredClone(state.settings.locations);
  const row = (l, i) => `<div class="row loc-row" data-i="${i}">
      <input class="field" aria-label="Label" data-k="label" value="${esc(l.label)}" placeholder="Label">
      <input class="field mono pattern" aria-label="Pattern" data-k="pattern" value="${esc(l.pattern)}" placeholder="McLean|Tysons|Reston">
      <input class="field" aria-label="Region" data-k="region" value="${esc(l.region || "")}" placeholder="Region (optional)">
      <input class="field num" aria-label="Bonus points" data-k="bonus" type="number" min="0" max="10" value="${l.bonus}">
      <button class="icon-btn" data-del="${i}" aria-label="Remove"><i class="ph ph-trash"></i></button></div>`;
  const draw = () => {
    $("#tab").innerHTML = `<section class="panel"><h2>Locations of interest</h2>
      <p>A role whose location matches a pattern gets the bonus points. Patterns are case-insensitive; separate alternatives with <code>|</code>.
        Give several locations the same <strong>region</strong> (for example "DC area") to filter by them together and group them in the email; a location with no region is a region of its own.</p>
      <div class="rows" id="locs">${loc.items.map(row).join("")}</div>
      <div style="display:flex;gap:10px;align-items:center;margin-top:14px;flex-wrap:wrap">
        <button class="btn" id="add-loc"><i class="ph ph-plus"></i>Add location</button>
        <label style="display:flex;gap:10px;align-items:center;margin-left:auto;font-size:14px">Only keep roles in these locations (remote roles always kept)
          <span class="switch"><input type="checkbox" id="req" ${loc.require_match ? "checked" : ""}><span></span></span></label></div>
      <div class="actions"><button class="btn primary" id="save">Save locations</button></div></section>`;
    $("#locs").oninput = (e) => { const i = e.target.closest("[data-i]").dataset.i, k = e.target.dataset.k; loc.items[i][k] = k === "bonus" ? Number(e.target.value) : e.target.value; };
    $("#locs").onclick = (e) => { const d = e.target.closest("[data-del]"); if (d) { loc.items.splice(+d.dataset.del, 1); draw(); } };
    $("#add-loc").onclick = () => { loc.items.push({ label: "", pattern: "", bonus: 2 }); draw(); $("#locs .loc-row:last-child input").focus(); };
    $("#req").onchange = (e) => (loc.require_match = e.target.checked);
    $("#save").onclick = async (e) => {
      const items = loc.items.filter((l) => l.pattern.trim()).map((l) => { const x = { ...l, region: (l.region || "").trim() }; if (!x.region) delete x.region; return x; });
      await saveSetting("locations", { ...loc, items }, e.currentTarget);
    };
  };
  draw();
}

function tabWork() {
  const wt = structuredClone(state.settings.work_types);
  $("#tab").innerHTML = `<section class="panel"><h2>Work type</h2>
    <p>Turn off an arrangement to drop those roles from future scans. Work type is read from the posting's location and title, so many roles are "Not stated".</p>
    <div class="wt-grid">${Object.entries(WORK).map(([k, w]) => `<div class="wt">
      <div class="top"><i class="ph ph-${w.icon}"></i>${w.label}<label class="switch"><input type="checkbox" data-k="${k}" ${wt[k]?.enabled !== false ? "checked" : ""} aria-label="Keep ${w.label} roles"><span></span></label></div>
      <label style="display:flex;align-items:center;gap:10px;font-size:14px;color:var(--text-2)">Bonus points <input class="field num" type="number" min="0" max="10" data-b="${k}" value="${wt[k]?.bonus ?? 0}" style="width:76px;margin-left:auto"></label></div>`).join("")}</div>
    <div class="actions"><button class="btn primary" id="save">Save work types</button></div></section>`;
  $("#tab").oninput = (e) => {
    const k = e.target.dataset.k || e.target.dataset.b; if (!k) return;
    wt[k] = wt[k] || { enabled: true, bonus: 0 };
    if (e.target.dataset.k) wt[k].enabled = e.target.checked; else wt[k].bonus = Number(e.target.value);
  };
  $("#save").onclick = (e) => saveSetting("work_types", wt, e.currentTarget);
}

function tabScoring() {
  const s = structuredClone(state.settings.scoring);
  const lines = (a) => esc(a.join("\n"));
  $("#tab").innerHTML = `<section class="panel"><h2>Scoring</h2>
    <p>A title must match a seniority term and a domain term, and no exclude term. Bonus rules and location add points; roles below the minimum are dropped.</p>
    <div class="form-grid">
      <div><label class="label" for="min">Minimum score</label><input class="field num" id="min" type="number" value="${s.min_score}" style="width:100%"></div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px">
        <div><label class="label" for="th-h">High match from</label><input class="field num" id="th-h" type="number" value="${s.thresholds.high}" style="width:100%"></div>
        <div><label class="label" for="th-m">Medium match from</label><input class="field num" id="th-m" type="number" value="${s.thresholds.medium}" style="width:100%"></div></div>
      <div><label class="label" for="kw">Search keywords (one per line)</label><textarea class="field" id="kw">${lines(s.keywords)}</textarea></div>
      <div><label class="label" for="ex">Exclude title terms (regex, one per line)</label><textarea class="field mono" id="ex">${lines(s.exclude)}</textarea></div>
      <div><label class="label" for="sen">Seniority terms (regex)</label><textarea class="field mono" id="sen">${lines(s.seniority)}</textarea></div>
      <div><label class="label" for="dom">Domain terms (regex)</label><textarea class="field mono" id="dom">${lines(s.domain)}</textarea></div>
      <div class="full"><label class="label" for="bonus">Bonus rules (JSON)</label><textarea class="field mono" id="bonus" style="min-height:180px">${esc(JSON.stringify(s.bonus, null, 2))}</textarea></div>
    </div>
    <div class="actions"><button class="btn primary" id="save">Save scoring</button></div></section>`;
  const split = (id) => $(id).value.split("\n").map((x) => x.trim()).filter(Boolean);
  $("#save").onclick = (e) => {
    let bonus; try { bonus = JSON.parse($("#bonus").value); } catch { return toast("Bonus rules are not valid JSON"); }
    saveSetting("scoring", { ...s, min_score: +$("#min").value, thresholds: { high: +$("#th-h").value, medium: +$("#th-m").value },
      keywords: split("#kw"), exclude: split("#ex"), seniority: split("#sen"), domain: split("#dom"), bonus }, e.currentTarget);
  };
}

function tabSalary() {
  const s = structuredClone(state.settings.salary || { minimum: 0, tolerance_pct: 25 });
  const hint = () => {
    const min = +$("#sal-min").value || 0, tol = +$("#sal-tol").value || 0;
    $("#sal-hint").innerHTML = min > 0
      ? `Roles whose posted pay tops out below <strong class="num">${kUSD(min * (1 - tol / 100))}</strong> are hidden. Roles that don't state pay are always kept.`
      : "Off. Set a minimum to start hiding low-paying roles.";
  };
  $("#tab").innerHTML = `<section class="panel"><h2>Minimum salary</h2>
    <p>Hide roles that pay well under what you're after. Many postings don't list pay; those always stay.</p>
    <div class="form-grid">
      <div><label class="label" for="sal-min">Minimum base salary (USD per year, 0 = off)</label>
        <input class="field num" id="sal-min" type="number" min="0" step="5000" value="${s.minimum || 0}" style="width:100%"></div>
      <div><label class="label" for="sal-tol">Allow below the minimum by (%)</label>
        <input class="field num" id="sal-tol" type="number" min="0" max="90" step="5" value="${s.tolerance_pct ?? 25}" style="width:100%"></div>
    </div>
    <p class="help" id="sal-hint"></p>
    <p class="help">The top of the posted range is compared, so a $150K–$220K role passes a $250K minimum at 25%. Hourly rates count as 2,080 hours a year. Only US-dollar pay is read. Hidden roles move to Ignored and come back if you lower the minimum. Reviewed and Applied roles are never hidden.</p>
    <div class="actions"><button class="btn primary" id="save">Save minimum</button></div></section>`;
  hint();
  $("#sal-min").oninput = hint; $("#sal-tol").oninput = hint;
  $("#save").onclick = async (e) => {
    await saveSetting("salary", { minimum: Math.max(0, Math.round(+$("#sal-min").value || 0)), tolerance_pct: Math.min(90, Math.max(0, +$("#sal-tol").value || 0)) }, e.currentTarget);
    loadJobs();
  };
}

async function tabSchedule() {
  let info;
  try { info = await api("/api/schedule"); } catch (e) { $("#tab").innerHTML = `<div class="banner">${esc(e.message)}</div>`; return; }
  const s = structuredClone(info.settings);
  const sys = { launchd: "launchd agent (macOS)", systemd: "systemd user timer (Linux)", cron: "cron" }[info.backend];
  $("#tab").innerHTML = `<section class="panel"><h2>Daily scan</h2>
    <p>Pick a time. Then either let the website run the scan while it's open, or turn on the background crawler, which runs even when it isn't.</p>
    <div class="form-grid">
      <div><label class="label" for="s-time">Time</label><input class="field num" id="s-time" type="time" value="${esc(s.time)}" style="width:100%"></div>
      <div><label class="label" for="s-gap">Skip if a scan succeeded within (hours)</label><input class="field num" id="s-gap" type="number" min="1" max="72" value="${s.min_hours_between}" style="width:100%"></div>
    </div>
    <label class="toggle-row" style="margin-top:16px"><span>Run from the website<small>Scans at this time while <code>jobscanner serve</code> is running, and catches up when it starts.</small></span>
      <span class="switch"><input type="checkbox" id="s-builtin" ${s.builtin ? "checked" : ""}><span></span></span></label>
    <div class="actions"><button class="btn primary" id="save">Save schedule</button></div></section>
  <section class="panel"><h2>Background crawler</h2>
    <p>${info.installed ? `On, every day at <strong class="num">${esc(info.installed_time || s.time)}</strong>, through your computer's ${esc(sys)}.` : "Off. Turn it on to scan every day even when this website isn't running."}</p>
    <div class="actions"><a class="btn" href="#/settings/system"><i class="ph ph-desktop"></i>Change in System</a></div>
  </section>`;
  $("#save").onclick = async (e) => {
    const time = $("#s-time").value;
    await saveSetting("schedule", { ...s, time, min_hours_between: +$("#s-gap").value, builtin: $("#s-builtin").checked }, e.currentTarget);
    if (info.installed && time !== (info.installed_time || s.time)) {          // keep the background crawler on the same time
      try { await api("/api/crawler", { method: "POST", body: { enabled: true, time } }); }
      catch (err) { toast(`The background crawler still runs at ${info.installed_time || s.time}. ${err.message}`); }
    }
    if (state.route === "settings") tabSchedule();
  };
}

function tabRules() {
  const kind = { company: ["prohibit", "Company"], location: ["map-pin-line", "Location"], similar: ["copy", "Similar titles"] };
  $("#tab").innerHTML = `<section class="panel"><h2>Ignore rules</h2>
    <p>Created when you mark a role Ignore Similar, Ignore Location or Ignore Company. Removing a rule brings its hidden roles back to To Review.</p>
    ${state.rules.length ? `<div class="rows">${state.rules.map((r) => `<div class="row" style="grid-template-columns:auto 1fr auto;padding:10px 0;border-top:1px solid var(--line)">
        <span class="tag"><i class="ph ph-${kind[r.kind][0]}"></i> ${kind[r.kind][1]}</span>
        <div style="min-width:0"><div style="font-weight:600">${esc(r.label)}</div><div class="help" style="margin:2px 0 0">${r.hidden} hidden, added ${ago(r.created_at)}</div></div>
        <button class="btn" data-undo="${r.id}"><i class="ph ph-arrow-counter-clockwise"></i>Remove</button></div>`).join("")}</div>`
      : `<div class="empty" style="padding:32px 0"><i class="ph ph-eye-slash"></i><h2>No ignore rules</h2><p>Use the status menu on a role to start teaching the scanner what to skip.</p></div>`}</section>`;
  $("#tab").onclick = async (e) => {
    const b = e.target.closest("[data-undo]"); if (!b) return;
    try { const r = await api(`/api/rules/${b.dataset.undo}`, { method: "DELETE" }); state.counts = r.counts; toast("Rule removed. Its roles are back in To Review."); renderSettings(); }
    catch (err) { toast(err.message); }
  };
}

// ------------------------------------------------------------------ scans
let pollTimer;
async function renderScans() {
  renderNav();
  try { const r = await api("/api/runs"); state.runs = r.runs; state.scanning = r.scanning; state.canScan = r.can_scan; }
  catch (e) { $("#view").innerHTML = `<div class="banner"><i class="ph-fill ph-warning-circle"></i>${esc(e.message)}</div>`; return; }
  renderNav();
  const fmt = (iso) => iso ? new Date(iso).toLocaleString(undefined, { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "";
  const run = (r) => `<div class="run">
      <div><div class="when">${fmt(r.started_at)}</div><div class="stats num">${r.totals.new ?? 0} new, ${r.totals.matches ?? 0} matches from ${r.totals.postings ?? 0} postings${r.trigger === "manual" ? ", run by hand" : ""}</div></div>
      <span class="state ${r.state}">${{ ok: "Complete", partial: "Some sources failed", failed: "Failed", running: "Running" }[r.state] || r.state}</span>
      ${r.per_source?.length ? `<details><summary>Sources</summary><div class="src-table num">${r.per_source.map((s) => `<span>${esc(s.company)}</span><span>${s.postings} postings</span><span>${s.matches} matches</span>${s.error ? `<span class="err">${esc(s.error)}</span>` : ""}`).join("")}</div></details>` : ""}
    </div>`;
  $("#view").innerHTML = `<header class="page-head"><div><h1>Scans</h1><p>Your scheduled job scans every enabled firm each morning.</p></div>
      ${state.canScan ? `<button class="btn primary" id="scan" ${state.scanning ? "disabled" : ""}><i class="ph ph-arrows-clockwise"></i>${state.scanning ? "Scanning" : "Scan now"}</button>` : ""}</header>
    <section class="panel">${state.runs.length ? state.runs.map(run).join("") : `<div class="empty" style="padding:32px 0"><i class="ph ph-arrows-clockwise"></i><h2>No scans yet</h2><p>Run the first scan to fill your inbox.</p></div>`}</section>`;
  $("#scan")?.addEventListener("click", async () => {
    try { await api("/api/scan", { method: "POST" }); renderScans(); watchScan(); }
    catch (e) { toast(e.message); }
  });
  clearTimeout(pollTimer);
  if (state.scanning) pollTimer = setTimeout(() => state.route === "scans" && renderScans(), 5000);
}

// ------------------------------------------------------------------ theme
function setThemeIcons() {
  const dark = document.documentElement.dataset.theme === "dark";
  document.querySelectorAll("#theme-toggle i, #theme-toggle-m i").forEach((i) => (i.className = `ph ph-${dark ? "sun" : "moon"}`));
  document.querySelector('meta[name="theme-color"]').content = dark ? "#0e0e10" : "#f5f5f7";
}
function toggleTheme(e) {
  const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  const apply = () => { document.documentElement.dataset.theme = next; setThemeIcons(); };
  try { localStorage.setItem("js-theme", next); } catch {}
  if (!document.startViewTransition || reduceMotion()) return apply();
  const x = e.clientX || innerWidth - 40, y = e.clientY || 40;
  const r = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
  document.startViewTransition(apply).ready.then(() => {
    document.documentElement.animate({ clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${r}px at ${x}px ${y}px)`] },
      { duration: 520, easing: "cubic-bezier(0.32, 0.72, 0, 1)", pseudoElement: "::view-transition-new(root)" });
  });
}
$("#theme-toggle").onclick = toggleTheme;
$("#theme-toggle-m").onclick = toggleTheme;

// ------------------------------------------------------------------ boot
(async function boot() {
  setThemeIcons();
  parseRoute();
  try {
    const st = await api("/api/settings");
    state.settings = st;
    if (!st.onboarding?.completed) location.hash = "#/welcome", state.route = "welcome";
  } catch {}
  renderNav();
  api("/api/companies").then((c) => { state.companies = c.companies; state.atsTypes = c.ats_types; if (VIEWS[state.route]) renderJobsShell(), renderHead(), renderGrid(false); }).catch(() => {});
  api("/api/runs").then((r) => { state.runs = r.runs; renderNav(); }).catch(() => {});
  loadSystem();
  watchScan(async () => {              // when a scan started from the site finishes
    if (state.route === "scans") return renderScans();
    try { state.runs = (await api("/api/runs")).runs; renderNav(); } catch { /* the lists still refresh below */ }
    if (VIEWS[state.route]) loadJobs();
  });
  render(true);
})();
