// The installation itself: update banner, Settings > System, and the live window for a manual scan.
import { $, esc, api, toast } from "./util.js";

let sys = null, fetchedAt = 0;
const LATER = "jobscanner.updateLater";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ------------------------------------------------------------------ update banner
export async function loadSystem() {
  try { sys = await api("/api/system"); fetchedAt = Date.now(); } catch { return; }      // not available in the cloud
  renderBanner();
}
addEventListener("focus", () => { if (fetchedAt && Date.now() - fetchedAt > 3600e3) loadSystem(); });
addEventListener("hashchange", () => renderBanner());

function later() { try { return localStorage.getItem(LATER); } catch { return null; } }
function renderBanner() {
  const el = $("#update-banner"); if (!el || !sys) return;
  const onPage = /^#\/?settings\/system/.test(location.hash);
  let text = "", button = "", dismiss = false;
  if (!sys.update) text = "The page is newer than the server behind it. Stop JobScanner and start it again to finish updating.";
  else if (sys.disk_version && sys.disk_version !== sys.update.current) {
    text = `JobScanner ${sys.disk_version} is installed but not running yet. Restart to finish updating.`; button = "Restart";
  } else if (sys.update.available && later() !== sys.update.latest) {
    text = `JobScanner ${sys.update.latest} is available. You have ${sys.update.current}.`; button = "See update"; dismiss = true;
  }
  if (!text || (onPage && sys.update)) { el.innerHTML = ""; return; }
  el.innerHTML = `<div class="banner info" role="status"><i class="ph-fill ph-arrow-circle-up"></i><span>${esc(text)}</span>
    ${button ? `<a class="btn primary" href="#/settings/system">${button}</a>` : ""}${dismiss ? `<button class="btn" id="up-later">Later</button>` : ""}</div>`;
  $("#up-later")?.addEventListener("click", () => { try { localStorage.setItem(LATER, sys.update.latest); } catch { /* ignore */ } el.innerHTML = ""; });
}

// ------------------------------------------------------------------ Settings > System
const KIND = { git: "git checkout", pipx: "pipx", pip: "pip" };
const checkedAt = (iso) => iso ? `Last checked ${new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}.` : "Not checked yet.";

export async function tabSystem(settings, saveSetting) {
  try { sys = await api("/api/system"); fetchedAt = Date.now(); }
  catch (e) { $("#tab").innerHTML = `<div class="banner"><i class="ph-fill ph-warning-circle"></i>${esc(e.message)}</div>`; return; }
  renderBanner();
  if (!sys.update) { $("#tab").innerHTML = `<section class="panel"><h2>Restart needed</h2><p>Stop JobScanner and start it again, then reload this page.</p></section>`; return; }
  const u = sys.update, sv = sys.service, inst = sys.install, cr = sys.crawler, here = sys.same_computer;
  const pending = sys.disk_version && sys.disk_version !== u.current;
  const elsewhere = `<p class="help">Open JobScanner on the computer it runs on to change this.</p>`;
  $("#tab").innerHTML = `
  <section class="panel"><h2>Updates</h2>
    <p>You have JobScanner <strong class="num">${esc(u.current)}</strong>, installed with ${KIND[inst.kind]}. <span id="up-checked">${esc(checkedAt(u.checked_at))}</span></p>
    <div id="up-body">${updateBody(u, pending, inst)}</div>
    <label class="toggle-row" style="margin-top:16px"><span>Check for updates to the JobScanner server during the daily scan<small>Asks GitHub for the latest version. Nothing is installed until you choose to.</small></span>
      <span class="switch"><input type="checkbox" id="up-auto" ${settings.updates?.auto_check !== false ? "checked" : ""}><span></span></span></label>
    <div class="actions"><button class="btn" id="up-check"><i class="ph ph-arrows-clockwise"></i>Check for updates</button></div></section>
  <section class="panel"><h2>Run in the background</h2>
    <p>Two separate services. Each keeps working with no terminal window open.</p>
    <div class="svc"><div class="svc-text"><strong>Daily crawler</strong>
        <small>${cr.installed ? `Scans your companies every day at ${esc(clockTime(cr.time))}${cr.backend === "cron" ? "." : ", or when the computer next wakes up."}` : "Off. Turn it on to scan your companies every day."}</small></div>
      <label class="svc-field">Time <input class="field num" id="cr-time" type="time" value="${esc(cr.time)}" ${here ? "" : "disabled"}></label>
      <button class="btn primary" id="cr-save" hidden>Save</button>
      <label class="switch"><input type="checkbox" id="cr-on" aria-label="Run the crawler every day" ${cr.installed ? "checked" : ""} ${here ? "" : "disabled"}><span></span></label></div>
    <div class="svc"><div class="svc-text"><strong>JobScanner server</strong>
        <small>${!sv.supported ? "Not available on this system. It needs launchd (macOS) or systemd (Linux)."
          : sv.installed ? `Starts when you log in and restarts if it stops. <a href="${esc(serverUrl(sv.port))}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">${esc(serverUrl(sv.port))}</a>`
          : "Off. Turn it on to start this website when you log in and keep it running."}</small></div>
      <label class="svc-field">Port <input class="field num" id="svc-port" type="number" min="1024" max="65535" value="${sv.port}" ${here && sv.supported ? "" : "disabled"}></label>
      <button class="btn primary" id="svc-save" hidden>Save</button>
      <label class="switch"><input type="checkbox" id="svc-on" aria-label="Run the JobScanner server in the background" ${sv.installed ? "checked" : ""} ${here && sv.supported ? "" : "disabled"}><span></span></label></div>
    ${here ? "" : elsewhere}</section>
  <section class="panel"><h2>Uninstall</h2>
    <p>Removes the daily scan and the background server, then stops JobScanner. You then delete the program with one command.</p>
    ${here ? `<label class="toggle-row"><span>Also delete my data<small>Roles, notes, statuses, settings and logs in <code>${esc(inst.data)}</code>. This can't be undone.${
        inst.postgres ? " Your PostgreSQL database is kept." : ""}</small></span>
      <span class="switch"><input type="checkbox" id="un-data"><span></span></span></label>
    <form class="inline" id="un-form" style="margin-top:16px"><input class="field" id="un-confirm" autocomplete="off" autocapitalize="off" placeholder="Type uninstall to confirm" aria-label="Type uninstall to confirm">
      <button class="btn danger" id="un-go" disabled><i class="ph ph-trash"></i>Uninstall</button></form>` : elsewhere}</section>`;

  $("#up-auto").onchange = (e) => saveSetting("updates", { auto_check: e.target.checked });
  $("#up-check").onclick = async (e) => {
    const b = e.currentTarget; b.disabled = true; b.innerHTML = '<i class="ph ph-circle-notch spin"></i>Checking';
    try {
      const r = await api("/api/update/check", { method: "POST" });
      sys.update = r; $("#up-body").innerHTML = updateBody(r, pending, inst, true); $("#up-checked").textContent = checkedAt(r.checked_at); wireUpdate();
    } catch (err) { toast(err.message); }
    b.disabled = false; b.innerHTML = '<i class="ph ph-arrows-clockwise"></i>Check for updates';
  };
  wireUpdate();
  if (["running", "restarting"].includes(sys.job.state)) followUpdate(u.current);
  wireServices(cr, sv);
  const confirm = $("#un-confirm");
  if (confirm) {
    confirm.oninput = () => ($("#un-go").disabled = confirm.value.trim().toLowerCase() !== "uninstall");
    $("#un-form").onsubmit = uninstall;
  }
}

function updateBody(u, pending, inst, asked = false) {
  if (pending) return `<div class="banner info"><i class="ph-fill ph-arrow-circle-up"></i><span>Version ${esc(sys.disk_version)} is installed. Restart to start using it.</span><button class="btn primary" id="up-restart">Restart</button></div>`;
  const errs = [sys.job.state === "failed" ? `The update wasn't installed. ${sys.job.error}` : "", u.error].filter(Boolean);
  const fail = errs.map((t) => `<div class="banner"><i class="ph-fill ph-warning-circle"></i><span>${esc(t)}</span></div>`).join("");
  if (!u.available) return fail || (asked || u.checked_at ? `<p class="help">You're up to date.</p>` : "");
  return `${fail}<div class="banner info"><i class="ph-fill ph-arrow-circle-up"></i><span>Version <strong>${esc(u.latest)}</strong> is available.</span>
      <button class="btn primary" id="up-go"><i class="ph ph-download-simple"></i>Update and restart</button></div>
    ${u.notes ? `<details class="notes"><summary>What's new</summary><pre>${esc(u.notes)}</pre></details>` : ""}
    <p class="help">Or by hand: <code>${esc(inst.update_command)}</code>${/^https:\/\/github\.com\//.test(u.url) ? `, <a href="${esc(u.url)}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">release page</a>` : ""}</p>`;
}

function wireUpdate() {
  $("#up-go")?.addEventListener("click", async () => {
    try { sys.job = await api("/api/update", { method: "POST" }); followUpdate(sys.update.current); } catch (e) { toast(e.message); }
  });
  $("#up-restart")?.addEventListener("click", async () => {
    try { await api("/api/restart", { method: "POST" }); working("Restarting"); await waitFor((h) => h.version !== sys.update.current); } catch (e) { toast(e.message); }
  });
}
function working(text) { const el = $("#up-body"); if (el) el.innerHTML = `<div class="banner info"><i class="ph ph-circle-notch spin"></i><span>${esc(text)}. Keep this page open.</span></div>`; }

async function followUpdate(from) {
  working(sys.job.step || "Starting");
  for (;;) {
    await sleep(1000);
    let s; try { s = await api("/api/system"); } catch { break; }          // connection dropped: it's restarting
    if (s.update?.current !== from) break;
    sys = s;
    if (s.job.state === "failed") { if ($("#up-body")) { $("#up-body").innerHTML = updateBody(s.update, false, s.install); wireUpdate(); } return; }
    if (s.job.state === "restarting") break;
    working(s.job.step);
  }
  working("Restarting");
  await waitFor((h) => h.version !== from);
}

// Poll until the replacement server answers, then load its pages.
async function waitFor(ready, seconds = 90) {
  for (let i = 0; i < seconds; i++) {
    await sleep(1000);
    try { if (ready(await api("/api/health"))) { location.reload(); return true; } } catch { /* still restarting */ }
  }
  toast("JobScanner hasn't come back yet. Start it again from a terminal: jobscanner serve");
  return false;
}

const serverUrl = (port) => `${location.protocol}//${location.hostname}:${port}/`;
const clockTime = (hhmm) => { const [h, m] = hhmm.split(":"); return new Date(2000, 0, 1, +h, +m).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }); };

function wireServices(cr, sv) {
  const time = $("#cr-time"), port = $("#svc-port");
  time.oninput = () => ($("#cr-save").hidden = !cr.installed || !time.value || time.value === cr.time);
  port.oninput = () => ($("#svc-save").hidden = !sv.installed || !port.value || +port.value === sv.port);
  const crawler = async (enabled) => {
    try {
      await api("/api/crawler", { method: "POST", body: { enabled, time: time.value || cr.time } });
      toast(enabled ? `The crawler will run every day at ${clockTime(time.value || cr.time)}.` : "The daily crawler is off.");
    } catch (e) { toast(e.message); }
    tabReload();
  };
  $("#cr-on").onchange = (e) => crawler(e.target.checked);
  $("#cr-save").onclick = () => crawler(true);
  $("#svc-on").onchange = (e) => setServer(e.target.checked, +port.value);
  $("#svc-save").onclick = () => setServer(true, +port.value);
}

async function setServer(enabled, port) {
  const el = $(".svc:last-of-type .svc-text small") || {};
  try {
    const r = await api("/api/service", { method: "POST", body: { enabled, port } });
    if (enabled) {
      el.innerHTML = `<i class="ph ph-circle-notch spin"></i> Starting on port ${r.port}. Keep this page open.`;
      if (String(r.port) === (location.port || "80")) await waitFor((h) => h.service);
      else await moveTo(r.port);
    } else if (r.stops) goodbye("JobScanner has stopped", "It no longer runs in the background. Start it from a terminal when you need it:", "jobscanner serve");
    else { toast("The background server is off."); tabReload(); }
  } catch (e) { toast(e.message); tabReload(); }
}

// The server is moving to another port. We can't read its replies from this page, only see that it answers.
async function moveTo(port) {
  for (let i = 0; i < 60; i++) {
    await sleep(1000);
    try { await fetch(`${serverUrl(port)}api/health`, { mode: "no-cors", cache: "no-store" }); location.href = `${serverUrl(port)}#/settings/system`; return; } catch { /* not up yet */ }
  }
  toast(`JobScanner hasn't answered on port ${port} yet. Check logs/server.log in the data folder.`);
}
const tabReload = () => dispatchEvent(new HashChangeEvent("hashchange"));

async function uninstall(e) {
  e.preventDefault();
  const btn = $("#un-go"); btn.disabled = true;
  try {
    const r = await api("/api/uninstall", { method: "POST", body: { confirm: "uninstall", delete_data: $("#un-data").checked } });
    goodbye("JobScanner is uninstalled", "One step is left. To delete the program itself, run this in a terminal:", r.remove_command, r.report, r.warning);
  } catch (err) { toast(err.message); btn.disabled = false; }
}
function goodbye(title, text, command, report, warning) {
  clearTimeout(scanTimer);
  document.body.innerHTML = `<main class="goodbye"><section class="panel"><h1>${esc(title)}</h1><p>${esc(text)}</p>
    <pre class="field mono">${esc(command)}</pre>
    ${warning ? `<div class="banner"><i class="ph-fill ph-warning-circle"></i><span>${esc(warning)}</span></div>` : ""}${report ? `<details class="notes"><summary>What was removed and kept</summary><pre>${esc(report)}</pre></details>` : ""}</section></main>`;
}

// ------------------------------------------------------------------ live scan window
let scanTimer, scanDone = () => {}, minimized = false, hiddenScan = "";
export function watchScan(onDone) { if (onDone) scanDone = onDone; clearTimeout(scanTimer); return pollScan(true); }

const clock = (s) => { s = Math.max(0, Math.round(s)); return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, "0")}s`; };
async function pollScan(first = false) {
  let s; try { s = await api("/api/scan"); } catch { scanTimer = setTimeout(pollScan, 4000); return; }
  const p = s.progress;
  document.body.classList.toggle("scanning", s.running);                  // spins the scan arrows
  if (!p || (!s.running && first)) return;                                  // nothing started from the site
  if (first) hiddenScan = "";
  if (hiddenScan !== p.started_at) drawScan(s, p);
  if (s.running) scanTimer = setTimeout(pollScan, 1000); else scanDone();
}

function drawScan(s, p) {
  let el = $("#scan-window");
  if (!el) {
    document.body.insertAdjacentHTML("beforeend", `<aside class="scan-window" id="scan-window" aria-label="Scan progress">
      <header><i id="sw-icon"></i><strong id="sw-title" aria-live="polite"></strong><span class="num" id="sw-time"></span>
        <button class="icon-btn" id="sw-min" aria-label="Minimize"><i class="ph ph-caret-down"></i></button><button class="icon-btn" id="sw-close" aria-label="Close"><i class="ph ph-x"></i></button></header>
      <div class="sw-body"><div class="sw-bar"><span></span></div><ol id="sw-list"></ol><footer id="sw-foot" class="num"></footer></div></aside>`);
    el = $("#scan-window"); el.classList.toggle("min", minimized);
    $("#sw-min").onclick = () => { minimized = !minimized; el.classList.toggle("min", minimized); $("#sw-min").setAttribute("aria-label", minimized ? "Expand" : "Minimize"); };
    $("#sw-close").onclick = () => { hiddenScan = el.dataset.scan; el.remove(); };
  }
  el.dataset.scan = p.started_at;
  const done = p.results.length, failed = p.results.filter((r) => r.error).length, matches = p.results.reduce((n, r) => n + r.matches, 0);
  $("#sw-icon").className = s.running ? "ph ph-circle-notch spin" : p.error ? "ph-fill ph-warning-circle" : "ph-fill ph-check-circle";
  const title = s.running ? (p.current ? `Scanning ${p.current}` : done && done >= p.total ? "Finishing up" : "Starting scan")
    : p.error ? "Scan stopped" : `Scan complete, ${p.new} new ${p.new === 1 ? "role" : "roles"}`;
  if ($("#sw-title").textContent !== title) $("#sw-title").textContent = title;
  $("#sw-time").textContent = clock((new Date(p.finished_at || s.now) - new Date(p.started_at)) / 1000);
  $(".sw-bar span", el).style.width = `${p.total ? Math.round((done / p.total) * 100) : 0}%`;
  const row = (r) => `<li class="${r.error ? "err" : ""}"><i class="ph ph-${r.error ? "warning-circle" : "check"}"></i><span title="${esc(r.error || "")}">${esc(r.company)}</span><span class="num">${r.error ? "Failed" : `${r.matches} of ${r.postings}`}</span></li>`;
  $("#sw-list").innerHTML = p.results.map(row).join("") + (p.current ? `<li class="now"><i class="ph ph-circle-notch spin"></i><span>${esc(p.current)}</span><span>Scanning</span></li>` : "");
  $("#sw-list").scrollTop = 1e6;
  $("#sw-foot").textContent = p.error || `${done} of ${p.total} sources, ${matches} matches${failed ? `, ${failed} failed` : ""}`;
}
