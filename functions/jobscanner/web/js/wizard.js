// First-run setup: where, what, which companies, then the first scan.
import { $, esc, api, toast, reduceMotion } from "./util.js";

const STEPS = [
  { id: "where", title: "Where do you want to work?", sub: "Roles in these places score higher. Remote roles are always considered." },
  { id: "what", title: "What roles are you looking for?", sub: "Pick one or more. Titles must match the level and the field to count as a match." },
  { id: "who", title: "Which companies should we watch?", sub: "Tick firms from the list or find any company by name or careers page." },
  { id: "review", title: "Ready for your first scan", sub: "You can change all of this later in Settings." },
];
const WT = { onsite: ["buildings", "On-site"], hybrid: ["arrows-left-right", "Hybrid"], remote: ["house-line", "Remote"] };
const ATS_LABEL = { greenhouse: "Greenhouse", lever: "Lever", ashby: "Ashby", workday: "Workday", icims: "iCIMS",
  smartrecruiters: "SmartRecruiters", avature: "Avature", oracle: "Oracle Recruiting", manual: "Link only (checked by hand)" };

let W = null;   // wizard state

export async function renderWizard(onDone) {
  if (!W) {
    const p = await api("/api/presets");
    W = {
      step: 0, presets: p, onDone,
      locations: [], require_location: false, work_types: { onsite: true, hybrid: true, remote: true },
      roles: new Set(), keywords: [], exclude: [...p.exclude],
      companies: new Map(),           // slug -> company
      found: null, finding: false,
    };
  }
  draw();
}

function draw(direction = 0) {
  const s = STEPS[W.step];
  const v = $("#view");
  v.innerHTML = `<div class="wizard">
    <ol class="steps" aria-label="Setup steps">${STEPS.map((x, i) => `<li class="${i < W.step ? "done" : i === W.step ? "current" : ""}"><span>${i + 1}</span>${["Location", "Roles", "Companies", "Finish"][i]}</li>`).join("")}</ol>
    <section class="wiz-card" data-dir="${direction}">
      <header><h1>${s.title}</h1><p>${s.sub}</p></header>
      <div class="wiz-body">${({ where, what, who, review })[s.id]()}</div>
      <footer>
        ${W.step ? `<button class="btn" data-nav="-1"><i class="ph ph-arrow-left"></i>Back</button>` : `<span></span>`}
        <span class="wiz-hint" id="wiz-hint">${hint()}</span>
        ${W.step < STEPS.length - 1 ? `<button class="btn primary" data-nav="1" ${canNext() ? "" : "disabled"}>Continue<i class="ph ph-arrow-right"></i></button>`
          : `<button class="btn primary" id="finish"><i class="ph ph-check"></i>Save and scan</button>`}
      </footer>
    </section></div>`;
  wire();
  v.querySelector(".wiz-body input, .wiz-body button")?.focus({ preventScroll: true });
}

function hint() {
  if (W.step === 1) return `${W.roles.size} selected`;
  if (W.step === 2) return `${W.companies.size} ${W.companies.size === 1 ? "company" : "companies"} selected`;
  return "";
}
function canNext() {
  if (W.step === 1) return W.roles.size > 0 || W.keywords.length > 0;
  if (W.step === 2) return W.companies.size > 0;
  return true;
}
function refreshFooter() {
  $("#wiz-hint").textContent = hint();
  const next = document.querySelector('[data-nav="1"]');
  if (next) next.disabled = !canNext();
}

// ------------------------------------------------------------------ step 1: where
function where() {
  const chosen = new Set(W.locations.map((l) => l.label));
  return `
    <div class="field-block"><span class="label">Suggestions</span>
      <div class="chip-wrap">${W.presets.locations.map((l) => `<button class="chip" data-loc="${esc(l.label)}" aria-pressed="${chosen.has(l.label)}">${chosen.has(l.label) ? '<i class="ph ph-check"></i>' : '<i class="ph ph-plus"></i>'}${esc(l.label)}</button>`).join("")}</div></div>
    <form class="field-block add-loc" id="add-loc">
      <label class="label" for="loc-places">Add a place</label>
      <div class="inline"><input class="field" id="loc-places" placeholder="City or region, plus nearby towns: Denver, Boulder, Golden" autocomplete="off">
      <button class="btn">Add</button></div>
      <p class="help">Separate names with commas. A role counts as nearby if its location mentions any of them.</p>
    </form>
    ${W.locations.length ? `<div class="loc-list">${W.locations.map((l, i) => `<div class="loc-item"><i class="ph ph-map-pin"></i><div><strong>${esc(l.label)}</strong><span>${esc(l.places.slice(0, 8).join(", "))}${l.places.length > 8 ? ", and more" : ""}</span></div><button class="icon-btn" data-rmloc="${i}" aria-label="Remove ${esc(l.label)}"><i class="ph ph-x"></i></button></div>`).join("")}</div>` : ""}
    <div class="field-block"><span class="label">Work arrangements to include</span>
      <div class="chip-wrap">${Object.entries(WT).map(([k, [icon, label]]) => `<button class="chip" data-wt="${k}" aria-pressed="${W.work_types[k]}"><i class="ph ph-${icon}"></i>${label}</button>`).join("")}</div></div>
    <label class="toggle-row"><span>Only show roles in these places<small>Remote roles are still shown.</small></span>
      <span class="switch"><input type="checkbox" id="req-loc" ${W.require_location ? "checked" : ""} ${W.locations.length ? "" : "disabled"}><span></span></span></label>`;
}

// ------------------------------------------------------------------ step 2: what
function what() {
  return `
    <div class="role-grid">${W.presets.roles.map((r) => `<button class="role-card" data-role="${r.id}" aria-pressed="${W.roles.has(r.id)}">
      <span class="check"><i class="ph-fill ph-check-circle"></i></span><strong>${esc(r.label)}</strong><span>${esc(r.description)}</span></button>`).join("")}</div>
    <form class="field-block" id="add-kw"><label class="label" for="kw-in">Your own keywords</label>
      <div class="inline"><input class="field" id="kw-in" placeholder="Job titles or phrases, for example: solutions architect" autocomplete="off"><button class="btn">Add</button></div>
      ${W.keywords.length ? `<div class="chip-wrap" style="margin-top:10px">${W.keywords.map((k, i) => `<span class="chip on">${esc(k)}<button data-rmkw="${i}" aria-label="Remove ${esc(k)}"><i class="ph ph-x"></i></button></span>`).join("")}</div>` : ""}
      <p class="help">Each keyword is searched on company sites, and any title containing it counts as a match.</p></form>
    <details class="field-block"><summary>Skip titles containing (${W.exclude.length})</summary>
      <div class="chip-wrap" style="margin-top:10px">${W.exclude.map((k, i) => `<span class="chip on mono-chip">${esc(k.replace(/\\b/g, ""))}<button data-rmex="${i}" aria-label="Remove"><i class="ph ph-x"></i></button></span>`).join("")}</div>
      <form class="inline" id="add-ex" style="margin-top:10px"><input class="field" id="ex-in" placeholder="Add a word to skip" autocomplete="off"><button class="btn">Add</button></form></details>`;
}

// ------------------------------------------------------------------ step 3: who
function who() {
  const groups = W.presets.companies.map((g) => {
    const all = g.companies.every((c) => W.companies.has(c.slug));
    return `<div class="co-group"><div class="co-group-head"><strong>${esc(g.group)}</strong>
      <button class="link-btn" data-group="${esc(g.group)}">${all ? "Clear" : "Select all"}</button></div>
      <div class="co-chips">${g.companies.map((c) => `<button class="chip" data-co="${c.slug}" aria-pressed="${W.companies.has(c.slug)}">${W.companies.has(c.slug) ? '<i class="ph ph-check"></i>' : ""}${esc(c.name)}</button>`).join("")}</div></div>`;
  }).join("");
  const custom = [...W.companies.values()].filter((c) => c.custom);
  return `
    <form class="finder" id="finder">
      <label class="label" for="find-q">Find a company</label>
      <div class="inline"><input class="field" id="find-q" placeholder="Company name or careers page URL, for example stripe.com/jobs" autocomplete="off" ${W.finding ? "disabled" : ""}>
        <button class="btn primary" ${W.finding ? "disabled" : ""}>${W.finding ? '<i class="ph ph-circle-notch spin"></i>Searching' : '<i class="ph ph-magnifying-glass"></i>Find'}</button></div>
      <p class="help">We look for the company's job board, work out which hiring system it uses, and check that we can read it.</p>
    </form>
    <div id="found">${foundHTML()}</div>
    ${custom.length ? `<div class="co-group"><div class="co-group-head"><strong>Added by you</strong></div><div class="co-chips">${custom.map((c) => `<span class="chip on">${esc(c.name)}<button data-rmco="${c.slug}" aria-label="Remove ${esc(c.name)}"><i class="ph ph-x"></i></button></span>`).join("")}</div></div>` : ""}
    ${groups}`;
}

function foundHTML() {
  const f = W.found;
  if (!f) return "";
  if (!f.candidates.length) return `<div class="found empty-found"><i class="ph ph-warning-circle"></i><div><strong>No job board found</strong><span>${esc(f.notes.join(" "))}</span></div></div>`;
  return `<div class="found-list">${f.candidates.slice(0, 4).map((c, i) => `<div class="found">
      <div class="found-main"><strong>${esc(f.label)}</strong>
        <span>${esc(ATS_LABEL[c.ats_type] || c.ats_type)}${c.postings != null ? `, ${c.postings} open ${c.postings === 1 ? "role" : "roles"}` : ""}${c.error ? `, could not read it (${esc(c.error)})` : ""}</span>
        ${c.sample_titles?.length ? `<span class="samples">${esc(c.sample_titles.slice(0, 3).join(" | "))}</span>` : ""}
        <a href="${esc(c.board_url)}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">${esc(c.board_url)}</a></div>
      <button class="btn ${i === 0 ? "primary" : ""}" data-addfound="${i}"><i class="ph ph-plus"></i>Add</button></div>`).join("")}</div>`;
}

// ------------------------------------------------------------------ step 4: review
function review() {
  const roles = W.presets.roles.filter((r) => W.roles.has(r.id)).map((r) => r.label);
  const wt = Object.entries(W.work_types).filter(([, v]) => v).map(([k]) => WT[k][1]);
  const row = (icon, label, value) => `<div class="sum-row"><i class="ph ph-${icon}"></i><div><span>${label}</span><strong>${value}</strong></div></div>`;
  return `<div class="summary">
    ${row("map-pin", "Places", esc(W.locations.map((l) => l.label).join(", ") || "Anywhere"))}
    ${row("briefcase", "Work arrangements", esc(wt.join(", ") || "None"))}
    ${row("user-focus", "Roles", esc([...roles, ...W.keywords].join(", ")))}
    ${row("buildings", "Companies", `${W.companies.size}: ${esc([...W.companies.values()].slice(0, 12).map((c) => c.name).join(", "))}${W.companies.size > 12 ? ", and more" : ""}`)}
  </div>
  <p class="help">The first scan takes a few minutes. Afterwards, turn on the daily scan in Settings, Schedule, or run <code>jobscanner schedule install</code>.</p>`;
}

// ------------------------------------------------------------------ events
function wire() {
  const card = $(".wiz-card");
  card.onclick = async (e) => {
    const t = e.target.closest("button, a");
    if (!t) return;
    const d = t.dataset;
    if (d.nav) return go(+d.nav);
    if (d.loc) {
      const p = W.presets.locations.find((l) => l.label === d.loc);
      const i = W.locations.findIndex((l) => l.label === p.label);
      i >= 0 ? W.locations.splice(i, 1) : W.locations.push({ label: p.label, places: p.places, bonus: 2 });
      return draw();
    }
    if (d.rmloc) { W.locations.splice(+d.rmloc, 1); return draw(); }
    if (d.wt) { W.work_types[d.wt] = !W.work_types[d.wt]; t.setAttribute("aria-pressed", W.work_types[d.wt]); return; }
    if (d.role) { W.roles.has(d.role) ? W.roles.delete(d.role) : W.roles.add(d.role); t.setAttribute("aria-pressed", W.roles.has(d.role)); return refreshFooter(); }
    if (d.rmkw) { W.keywords.splice(+d.rmkw, 1); return draw(); }
    if (d.rmex) { W.exclude.splice(+d.rmex, 1); draw(); $("details.field-block").open = true; return; }
    if (d.co) {
      const c = allCatalog().find((x) => x.slug === d.co);
      W.companies.has(c.slug) ? W.companies.delete(c.slug) : W.companies.set(c.slug, c);
      t.setAttribute("aria-pressed", W.companies.has(c.slug));
      t.innerHTML = (W.companies.has(c.slug) ? '<i class="ph ph-check"></i>' : "") + esc(c.name);
      return refreshFooter();
    }
    if (d.group) {
      const g = W.presets.companies.find((x) => x.group === d.group);
      const all = g.companies.every((c) => W.companies.has(c.slug));
      g.companies.forEach((c) => (all ? W.companies.delete(c.slug) : W.companies.set(c.slug, c)));
      return draw();
    }
    if (d.rmco) { W.companies.delete(d.rmco); return draw(); }
    if (d.addfound) {
      const c = W.found.candidates[+d.addfound];
      const slug = W.found.label.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || `company-${Date.now()}`;
      W.companies.set(slug, { slug, name: W.found.label, category: "other", ats_type: c.ats_type, config: c.config, board_url: c.board_url, custom: true });
      W.found = null; toast(`Added ${W.companies.get(slug).name}`);
      return draw();
    }
    if (t.id === "finish") return finish(t);
  };
  card.onsubmit = (e) => {
    e.preventDefault();
    const f = e.target;
    if (f.id === "add-loc") {
      const places = $("#loc-places").value.split(",").map((x) => x.trim()).filter(Boolean);
      if (!places.length) return;
      W.locations.push({ label: places[0], places, bonus: 2 }); return draw();
    }
    if (f.id === "add-kw") { const v = $("#kw-in").value.trim(); if (v && !W.keywords.includes(v)) W.keywords.push(v); return draw(); }
    if (f.id === "add-ex") { const v = $("#ex-in").value.trim(); if (v) W.exclude.push(v.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")); draw(); $("details.field-block").open = true; return; }
    if (f.id === "finder") return find($("#find-q").value.trim());
  };
  card.onchange = (e) => { if (e.target.id === "req-loc") W.require_location = e.target.checked; };
}

function allCatalog() { return W.presets.companies.flatMap((g) => g.companies); }

async function find(q) {
  if (!q) return;
  W.finding = true; W.found = null; draw();
  try {
    const looksUrl = /^(https?:\/\/)?[\w-]+(\.[\w-]+)+(\/.*)?$/.test(q);
    const r = await api("/api/discover", { method: "POST", body: looksUrl ? { url: q } : { name: q } });
    const label = looksUrl ? q.replace(/^https?:\/\//, "").replace(/^www\./, "").split(/[./]/)[0].replace(/^./, (c) => c.toUpperCase()) : q;
    W.found = { ...r, label };
  } catch (e) { toast(e.message); }
  W.finding = false; draw();
  $("#find-q").value = q;
}

function go(delta) {
  W.step = Math.max(0, Math.min(STEPS.length - 1, W.step + delta));
  const swap = () => draw(delta);
  if (document.startViewTransition && !reduceMotion()) document.startViewTransition(swap); else swap();
  window.scrollTo({ top: 0, behavior: "instant" });
}

async function finish(btn) {
  btn.disabled = true; btn.innerHTML = '<i class="ph ph-circle-notch spin"></i>Saving';
  try {
    await api("/api/onboarding", { method: "POST", body: {
      locations: W.locations, require_location: W.require_location, work_types: W.work_types,
      roles: [...W.roles], keywords: W.keywords, exclude: W.exclude,
      companies: [...W.companies.values()].map(({ custom, ...c }) => c),
    } });
    try { await api("/api/scan", { method: "POST" }); toast("Setup saved. Your first scan is running."); }
    catch { toast("Setup saved. Start a scan from the Scans page."); }
    const done = W.onDone; W = null;
    done();
  } catch (e) { toast(e.message); btn.disabled = false; btn.innerHTML = '<i class="ph ph-check"></i>Save and scan'; }
}
