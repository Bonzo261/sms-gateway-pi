"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const ICON = {
  in: '<svg viewBox="0 0 24 24"><path d="M20 5.41 18.59 4 7 15.59V9H5v10h10v-2H8.41z"/></svg>',
  out: '<svg viewBox="0 0 24 24"><path d="M9 5v2h6.59L4 18.59 5.41 20 17 8.41V15h2V5z"/></svg>',
  ALL: '<svg viewBox="0 0 24 24"><path d="M20 4H4a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2zm0 4-8 5-8-5V6l8 5 8-5v2z"/></svg>',
  SENDER: '<svg viewBox="0 0 24 24"><path d="M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zm0 2c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z"/></svg>',
  KEYWORD: '<svg viewBox="0 0 24 24"><path d="M15.5 14h-.79l-.28-.27A6.47 6.47 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z"/></svg>',
  edit: '<svg viewBox="0 0 24 24"><path d="M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04a1 1 0 0 0 0-1.41l-2.34-2.34a1 1 0 0 0-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z"/></svg>',
  play: '<svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg>',
  inbox: '<svg viewBox="0 0 24 24"><path d="M19 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V5a2 2 0 0 0-2-2zm0 12h-4a3 3 0 0 1-6 0H5V5h14v10z"/></svg>',
};

// ---------------------------------------------------------------- API
async function api(path, opts = {}) {
  const o = { method: opts.method || "GET", headers: { "X-Requested-With": "sgw" }, credentials: "same-origin" };
  if (opts.body !== undefined) { o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(opts.body); }
  let res, data;
  try { res = await fetch(path, o); data = await res.json(); }
  catch (e) { throw new Error("Geen verbinding met de gateway"); }
  if (res.status === 401 && !path.startsWith("/api/login")) { showLogin(); throw new Error("Niet ingelogd"); }
  if (!res.ok && data.ok !== true) throw new Error(data.error || `Fout ${res.status}`);
  return data;
}
function toast(msg, err = false) {
  const t = document.createElement("div");
  t.className = "toast" + (err ? " err" : "");
  t.textContent = msg;
  $("#toasts").append(t);
  setTimeout(() => t.remove(), err ? 6000 : 3500);
}
const fail = e => toast(e.message, true);

// ---------------------------------------------------------------- opmaak
function fmtTime(ms) {
  const d = new Date(ms), now = new Date();
  const t = d.toLocaleTimeString("nl-NL", { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === now.toDateString()) return t;
  const y = new Date(now); y.setDate(now.getDate() - 1);
  if (d.toDateString() === y.toDateString()) return "gisteren " + t;
  return d.toLocaleDateString("nl-NL", { day: "numeric", month: "short", year: d.getFullYear() !== now.getFullYear() ? "numeric" : undefined }) + " " + t;
}
function fmtFull(ms) { return new Date(ms).toLocaleString("nl-NL", { dateStyle: "medium", timeStyle: "medium" }); }
function fmtDur(s) {
  if (s == null) return "–";
  const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return d ? `${d} d ${h} u` : h ? `${h} u ${m} min` : `${m} min`;
}
const STATE_NL = {
  registered: "Verbonden", connected: "Verbonden (data)", connecting: "Verbinden…", enabled: "Ingeschakeld",
  enabling: "Inschakelen…", disabled: "Uitgeschakeld", disabling: "Uitschakelen…", searching: "Netwerk zoeken…",
  locked: "SIM vergrendeld (pincode)", initializing: "Opstarten…", failed: "Fout", unknown: "Onbekend",
};
const REG_NL = { home: "thuisnetwerk", roaming: "roaming", searching: "zoeken", denied: "geweigerd", idle: "niet verbonden" };
const MSG_STATUS = {
  received: null, queued: ["In wachtrij", "info"], sending: ["Versturen…", "info"], sent: ["Verstuurd", "ok"], failed: ["Mislukt", "err"],
};
function smsParts(text) {
  const gsm = /^[@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !"#¤%&'()*+,\-./0-9:;<=>?¡A-ZÄÖÑÜ§¿a-zäöñüà^{}\\[~\]|€]*$/.test(text);
  const single = gsm ? 160 : 70, multi = gsm ? 153 : 67;
  const len = gsm ? [...text].reduce((n, c) => n + ("^{}\\[~]|€".includes(c) ? 2 : 1), 0) : [...text].length;
  return { len, parts: len <= single ? 1 : Math.ceil(len / multi), gsm };
}

// ---------------------------------------------------------------- login
function showLogin() {
  $("#app").classList.add("hidden");
  $("#login").classList.remove("hidden");
  setTimeout(() => $("#loginPw").focus(), 50);
}
$("#loginForm").addEventListener("submit", async e => {
  e.preventDefault();
  $("#loginErr").textContent = "";
  try {
    await api("/api/login", { method: "POST", body: { password: $("#loginPw").value } });
    $("#loginPw").value = "";
    // ---------------------------------------------------------------- 4G-back-up
function renderLte() {
  const n = status?.network || {}, l = n.lte || {};
  let html;
  if (!l.enabled) html = "Uit: de SIM-kaart wordt alleen voor sms gebruikt";
  else if (!l.found) html = l.error ? `⚠ ${esc(l.error)}` : "Wachten op de 4G-module…";
  else {
    const used = fmtBytes(n.lte_bytes);
    html = `<span>${n.lte_connected ? "✓ Klaar als back-up" : "Niet verbonden"}${n.via === "4G" ? " · <strong>nu in gebruik</strong>" : ""}` +
      `<br><small>${esc(l.device || "")}${used ? " · verbruik sinds opstarten: " + used : ""}${l.error ? " · ⚠ " + esc(l.error) : ""}</small></span>`;
  }
  $("#lteNow").innerHTML = html;
}
async function saveLte(msg) {
  if (await saveSettings({ lte_backup: $("#lteOn").checked, lte_apn: $("#lteApn").value }, msg)) setTimeout(async () => { await pollStatus(); renderLte(); }, 4000);
}
$("#lteOn").onchange = () => saveLte($("#lteOn").checked ? "4G-back-up staat aan" : "4G-back-up staat uit");
$("#lteForm").onsubmit = e => { e.preventDefault(); saveLte("4G-instellingen opgeslagen"); };

// ---------------------------------------------------------------- software-update
const short = sha => sha ? sha.slice(0, 7) : "onbekend";
const fmtDate = iso => new Date(iso).toLocaleDateString("nl-NL", { day: "numeric", month: "short", year: "numeric" });
let updTimer = null, updWasDown = false;
function updText(u) {
  const ver = `Geïnstalleerd: versie ${esc(status?.version || "")} <code>${short(u.current)}</code>`;
  if (u.state === "queued" || u.state === "running") return `<span>⏳ ${esc(u.message || "Bezig…")}<br><small>${ver}</small></span>`;
  if (u.state === "failed") return `<span>⚠ ${esc(u.message)}<br><small>${ver}</small></span>`;
  if (u.state === "done" && Date.now() - u.at < 3600e3) return `<span>✓ ${esc(u.message)}<br><small>${ver}</small></span>`;
  return `<span>${ver}</span>`;
}
async function loadUpdate() {
  try { const u = await api("/api/update"); $("#updNow").innerHTML = updText(u); if (u.state === "queued" || u.state === "running") followUpdate(); }
  catch (e) { $("#updNow").textContent = e.message; }
}
$("#updCheck").onclick = async () => {
  const b = $("#updCheck"); b.disabled = true; b.textContent = "Controleren…";
  try {
    const r = await api("/api/update/check", { method: "POST" });
    $("#updGo").classList.toggle("hidden", !r.update_available);
    $("#updChanges").innerHTML = !r.update_available
      ? `<p class="small" style="margin:12px 0 0">✓ Je hebt de nieuwste versie (<code>${short(r.latest.sha)}</code>, ${fmtDate(r.latest.date)}).</p>`
      : `<p class="small" style="margin:12px 0 0"><strong>Nieuwe versie beschikbaar</strong> (<code>${short(r.latest.sha)}</code>, ${fmtDate(r.latest.date)})${r.ahead_by ? ` · ${r.ahead_by} wijziging(en)` : ""}:</p>
         <ul class="upd-list">${r.changes.map(c => `<li><code>${short(c.sha)}</code><span>${esc(c.message)}</span><small>${fmtDate(c.date)}</small></li>`).join("")}</ul>`;
  } catch (e) { fail(e); } finally { b.disabled = false; b.textContent = "Controleren op updates"; }
};
$("#updGo").onclick = async () => {
  if (!confirm("Nu bijwerken? De gateway is ongeveer een minuut niet bereikbaar. Sms'jes die in die tijd binnenkomen worden daarna alsnog doorgestuurd.")) return;
  try { await api("/api/update/start", { method: "POST" }); $("#updGo").classList.add("hidden"); $("#updChanges").innerHTML = ""; followUpdate(); }
  catch (e) { fail(e); }
};
function followUpdate() {
  clearTimeout(updTimer);
  updTimer = setTimeout(async () => {
    let u;
    try { u = await api("/api/update"); }
    catch (e) { updWasDown = true; $("#updNow").innerHTML = "<span>⏳ Gateway herstart…</span>"; return followUpdate(); }
    $("#updNow").innerHTML = updText(u);
    if (u.state === "queued" || u.state === "running") return followUpdate();
    if (u.state === "done") { toast(u.message); if (updWasDown || u.current !== status?.commit) setTimeout(() => location.reload(), 1500); }
    if (u.state === "failed") fail(new Error(u.message));
    updWasDown = false;
  }, 3000);
}
$("#updLogBtn").onclick = async () => {
  const pre = $("#updLog");
  if (!pre.classList.contains("hidden")) return pre.classList.add("hidden");
  try { const r = await api("/api/update/log"); pre.textContent = r.log || "Nog geen update uitgevoerd."; pre.classList.remove("hidden"); } catch (e) { fail(e); }
};

// ---------------------------------------------------------------- wifi
const wbars = sig => `<span class="wbars" title="${sig}%">${[1, 2, 3, 4].map(i => `<i class="${sig >= i * 22 ? "on" : ""}"></i>`).join("")}</span>`;
const LOCK = '<svg viewBox="0 0 24 24" style="width:16px;height:16px;opacity:.6"><path d="M18 8h-1V6A5 5 0 0 0 7 6v2H6a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V10a2 2 0 0 0-2-2zM9 6a3 3 0 0 1 6 0v2H9V6z"/></svg>';
let wifiNet = null;
async function loadWifi() {
  let w;
  try { w = await api("/api/wifi"); } catch (e) { $("#wifiNow").textContent = e.message; return; }
  const card = $("#wifiCard");
  if (!w.available) {
    $("#wifiNow").textContent = w.error || "Wifi niet beschikbaar";
    $$("#wifiCard button, #wifiRadio").forEach(b => b.disabled = true);
    return;
  }
  $$("#wifiCard button, #wifiRadio").forEach(b => b.disabled = false);
  $("#wifiRadio").checked = w.radio;
  $("#wifiNow").innerHTML = !w.radio ? "Wifi staat uit"
    : w.ssid ? `${wbars(w.signal)}<span>Verbonden met <strong>${esc(w.ssid)}</strong>${w.ip ? " · " + esc(w.ip) : ""}</span>`
    : "Niet verbonden met wifi";
  $("#wifiSaved").innerHTML = (w.saved || []).length ? `<div class="wifi-saved">${w.saved.map(n =>
    `<span class="chip">${esc(n.name)} <button type="button" data-forget="${esc(n.name)}" title="Vergeten">×</button></span>`).join("")}</div>` : "";
  card.dataset.connected = w.ssid || "";
}
$("#wifiRadio").onchange = async e => {
  try { await api("/api/wifi/radio", { method: "POST", body: { on: e.target.checked } }); toast(e.target.checked ? "Wifi staat aan" : "Wifi staat uit"); setTimeout(loadWifi, 1500); }
  catch (err) { e.target.checked = !e.target.checked; fail(err); }
};
$("#wifiScan").onclick = async () => {
  const b = $("#wifiScan"); b.disabled = true; b.textContent = "Zoeken…";
  try {
    const r = await api("/api/wifi/scan", { method: "POST" });
    $("#wifiList").innerHTML = r.networks.length ? r.networks.map((n, i) => `<div class="wifi-net" data-i="${i}">
      ${wbars(n.signal)}<span class="grow">${esc(n.ssid)}</span>${n.in_use ? '<span class="chip ok">verbonden</span>' : ""}${n.secure ? LOCK : ""}</div>`).join("")
      : '<p class="muted small">Geen netwerken gevonden.</p>';
    $("#wifiList").nets = r.networks;
  } catch (e) { fail(e); } finally { b.disabled = false; b.textContent = "Netwerken zoeken"; }
};
function openWifi(net) {
  wifiNet = net;
  $("#wifiDlgTitle").textContent = net ? `Verbinden met ${net.ssid}` : "Verborgen netwerk";
  $("#wifiSsidWrap").classList.toggle("hidden", !!net);
  $("#wifiPwWrap").classList.toggle("hidden", !!net && !net.secure);
  $("#wifiShowWrap").classList.toggle("hidden", !!net && !net.secure);
  $("#wifiSsid").value = ""; $("#wifiPw").value = ""; $("#wifiShowPw").checked = false; $("#wifiPw").type = "password";
  $("#wifiDlg").showModal();
}
$("#wifiList").onclick = e => { const row = e.target.closest(".wifi-net"); if (!row) return; const n = $("#wifiList").nets[+row.dataset.i]; if (!n.in_use) openWifi(n); };
$("#wifiHidden").onclick = () => openWifi(null);
$("#wifiShowPw").onchange = e => $("#wifiPw").type = e.target.checked ? "text" : "password";
$("#wifiForm").addEventListener("submit", async e => {
  if (e.submitter?.value !== "ok") return;
  e.preventDefault();
  const ssid = wifiNet ? wifiNet.ssid : $("#wifiSsid").value.trim();
  const b = $("#wifiGo"); b.disabled = true; b.textContent = "Verbinden…";
  try {
    const r = await api("/api/wifi/connect", { method: "POST", body: { ssid, password: $("#wifiPw").value, hidden: !wifiNet } });
    $("#wifiDlg").close(); toast(`Verbonden met ${ssid}${r.ip ? " (" + r.ip + ")" : ""}`); $("#wifiList").innerHTML = ""; loadWifi(); pollStatus();
  } catch (err) { fail(err); } finally { b.disabled = false; b.textContent = "Verbinden"; }
});
$("#wifiSaved").onclick = async e => {
  const name = e.target.dataset?.forget; if (!name) return;
  const cur = $("#wifiCard").dataset.connected === name;
  if (!confirm(`Wifi-netwerk ‘${name}’ vergeten?${cur ? " De gateway verbreekt dan de wifi-verbinding." : ""}`)) return;
  try { await api("/api/wifi/forget", { method: "POST", body: { name } }); toast("Netwerk vergeten"); loadWifi(); } catch (err) { fail(err); }
};

boot();
  } catch (err) { $("#loginErr").textContent = err.message; }
});
$("#logoutBtn").onclick = async () => { await api("/api/logout", { method: "POST" }).catch(() => {}); showLogin(); };

// ---------------------------------------------------------------- router
const pages = { dashboard: loadDashboard, berichten: () => loadMessages(true), versturen: loadSend, regels: loadRules, instellingen: loadSettings };
function route() {
  const name = (location.hash.replace(/^#\/?/, "") || "dashboard").split("/")[0];
  const page = pages[name] ? name : "dashboard";
  $$(".page").forEach(p => p.classList.toggle("on", p.dataset.page === page));
  $$("#nav a").forEach(a => a.classList.toggle("on", a.dataset.page === page));
  pages[page]();
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", route);

let me = {};
async function boot() {
  try { me = await api("/api/me"); } catch (e) { return fail(e); }
  if (!me.authenticated) return showLogin();
  $("#login").classList.add("hidden");
  $("#app").classList.remove("hidden");
  $("#pwBanner").classList.toggle("hidden", !me.default_password);
  $("#brandDevice").textContent = $("#brandDeviceM").textContent = me.device_name || "Raspberry Pi";
  document.title = `SMS Gateway · ${me.device_name || ""}`;
  route();
  pollStatus();
}

// ---------------------------------------------------------------- status (elke 5 s)
let status = null, pollTimer = null;
async function pollStatus() {
  clearTimeout(pollTimer);
  try {
    status = await api("/api/status");
    $("#liveDot").className = "live " + (status.modem.present ? "ok" : "bad");
    $("#liveDotM").className = $("#liveDot").className;
    $("#liveText").textContent = status.modem.present ? (status.modem.operator || "Modem actief") : "Geen modem";
    if ($('.page[data-page="dashboard"]').classList.contains("on")) renderDashboard();
    $("#simCard").classList.toggle("hidden", status.modem.backend !== "simulator");
  } catch (e) {
    $("#liveDot").className = $("#liveDotM").className = "live bad"; $("#liveText").textContent = "Geen verbinding";
  }
  pollTimer = setTimeout(pollStatus, 5000);
}

// ---------------------------------------------------------------- overzicht
async function loadDashboard() {
  if (status) renderDashboard();
  try {
    const r = await api("/api/messages?limit=6");
    $("#recent").innerHTML = r.items.length ? r.items.map(msgRow).join("") : emptyHtml("Nog geen berichten");
  } catch (e) { fail(e); }
}
function renderDashboard() {
  const s = status, m = s.modem;
  $("#fwdToggle").checked = s.forwarding_enabled;
  $("#dashSub").textContent = `${s.device_name} · versie ${s.version}`;
  const bars = Math.ceil((m.signal || 0) / 20);
  $$("#signalBars i").forEach((b, i) => b.classList.toggle("on", m.present && i < bars));
  const hero = $("#hero");
  const good = m.present && ["registered", "connected", "connecting", "enabled"].includes(m.state);
  hero.className = "hero" + (good ? "" : m.present ? " wait" : " bad");
  $("#heroTitle").textContent = !m.present ? "Geen modem gevonden" : (m.operator || STATE_NL[m.state] || m.state || "Modem");
  $("#heroSub").textContent = !m.present ? (m.error || "Controleer de 4G-module en de SIM-kaart")
    : [STATE_NL[m.state] || m.state, m.access_tech && m.access_tech.toUpperCase(), m.signal != null && `signaal ${m.signal}%`].filter(Boolean).join(" · ");
  $("#heroChip").textContent = m.registration ? (REG_NL[m.registration] || m.registration) : (m.backend === "simulator" ? "simulator" : "–");

  const st = s.stats;
  $("#sIn").textContent = st.in_24h; $("#sInTotal").textContent = `${st.in_total} in totaal`;
  $("#sOut").textContent = st.out_24h; $("#sOutQ").textContent = st.out_queued ? `${st.out_queued} wachten op verzending` : "sms'jes via gateway";
  $("#sPending").textContent = st.pending; $("#sFailed").textContent = st.failed_24h;
  $("#sFailed").closest(".stat").classList.toggle("alert", st.failed_24h > 0);

  const kv = (rows) => rows.filter(r => r[1] != null && r[1] !== "").map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("");
  $("#modemKv").innerHTML = m.present ? kv([
    ["Status", STATE_NL[m.state] || m.state], ["Provider", m.operator], ["Signaal", m.signal != null ? `${m.signal}%` : null],
    ["Netwerk", (m.access_tech || "").toUpperCase()], ["Eigen nummer", (m.own_numbers || []).join(", ")],
    ["Model", [m.manufacturer, m.model].filter(Boolean).join(" ")], ["Firmware", m.revision], ["IMEI", m.imei],
  ]) : `<dt>Status</dt><dd>${esc(m.error || "Geen modem")}</dd>`;
  const sy = s.system, hb = s.heartbeat, n = s.network || {};
  $("#sysKv").innerHTML = kv([
    ["Internet via", netLabel(n)],
    ["Hostnaam", s.hostname], ["IP-adres", (sy.ips || []).map(i => `${i.ip} (${i.iface})`).join(", ")],
    ["CPU-temperatuur", sy.cpu_temp != null ? `${sy.cpu_temp} °C` : null], ["Aan sinds", fmtDur(sy.uptime_s)],
    ["Geheugen vrij", sy.memory ? `${sy.memory.available_mb} / ${sy.memory.total_mb} MB` : null],
    ["Opslag vrij", sy.disk ? `${sy.disk.free_gb} / ${sy.disk.total_gb} GB` : null],
    ["Actieve regels", s.active_rules],
    ["Heartbeat", !hb.enabled ? "uit" : hb.at ? `${hb.ok ? "✓" : "✗"} ${fmtTime(hb.at)} (${hb.info})` : `aan, elke ${hb.interval} min`],
  ]);
}
const CONN_NL = { full: "", limited: " (beperkt)", portal: " (inlogpagina)", none: " (geen internet)", unknown: "" };
function netLabel(n) {
  if (!n || !n.via) return n && n.error ? n.error : "–";
  let t = n.via + (CONN_NL[n.connectivity] ?? "");
  if (n.via === "4G") t += " ⚠ back-up actief";
  return t;
}
function fmtBytes(b) {
  if (b == null) return null;
  return b > 1e9 ? (b / 1e9).toFixed(2) + " GB" : b > 1e6 ? (b / 1e6).toFixed(1) + " MB" : Math.round(b / 1e3) + " kB";
}
$("#fwdToggle").onchange = async e => {
  try { await api("/api/settings", { method: "PUT", body: { forwarding_enabled: e.target.checked } });
        toast(e.target.checked ? "Doorsturen staat aan" : "Doorsturen staat uit"); pollStatus(); }
  catch (err) { e.target.checked = !e.target.checked; fail(err); }
};
$("#modemRestart").onclick = async () => {
  if (!confirm("ModemManager herstarten? De modem is ongeveer een halve minuut niet bereikbaar.")) return;
  try { await api("/api/modem/restart", { method: "POST" }); toast("Modem wordt herstart…"); } catch (e) { fail(e); }
};

// ---------------------------------------------------------------- berichten
function emptyHtml(t) { return `<div class="empty">${ICON.inbox}${esc(t)}</div>`; }
function msgRow(m) {
  const chips = [];
  const st = MSG_STATUS[m.status];
  if (st) chips.push(`<span class="chip ${st[1]}">${st[0]}</span>`);
  if (m.direction === "in") {
    if (m.d_failed) chips.push(`<span class="chip err">${m.d_failed} mislukt</span>`);
    if (m.d_pending) chips.push(`<span class="chip warn">${m.d_pending} wacht</span>`);
    if (m.d_ok) chips.push(`<span class="chip ok">✓ ${m.d_ok}</span>`);
    if (!m.d_ok && !m.d_pending && !m.d_failed) chips.push(`<span class="chip">geen regel</span>`);
  }
  if (m.test) chips.push(`<span class="chip info">test</span>`);
  return `<div class="msg" data-id="${m.id}">
    <div class="avatar ${m.direction}">${ICON[m.direction]}</div>
    <div class="msg-main"><div class="msg-top"><span class="msg-num">${esc(m.number)}</span><span class="msg-time">${fmtTime(m.ts)}</span></div>
    <div class="msg-text">${esc(m.text)}</div></div>
    <div class="msg-side">${chips.join("")}</div></div>`;
}
let msgDir = "", msgOffset = 0, msgSearchTimer;
async function loadMessages(reset) {
  if (reset) msgOffset = 0;
  try {
    const q = new URLSearchParams({ direction: msgDir, q: $("#msgSearch").value.trim(), limit: 50, offset: msgOffset });
    const r = await api("/api/messages?" + q);
    const html = r.items.map(msgRow).join("");
    if (reset) $("#msgList").innerHTML = html || emptyHtml("Geen berichten gevonden");
    else $("#msgList").insertAdjacentHTML("beforeend", html);
    msgOffset += r.items.length;
    $("#moreBtn").classList.toggle("hidden", msgOffset >= r.total);
  } catch (e) { fail(e); }
}
$("#dirSeg").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  $$("#dirSeg button").forEach(x => x.classList.toggle("on", x === b));
  msgDir = b.dataset.dir; loadMessages(true);
};
$("#msgSearch").oninput = () => { clearTimeout(msgSearchTimer); msgSearchTimer = setTimeout(() => loadMessages(true), 250); };
$("#moreBtn").onclick = () => loadMessages(false);
document.addEventListener("click", e => { const row = e.target.closest(".msg[data-id]"); if (row) openMessage(+row.dataset.id); });

let openMsg = null;
async function openMessage(id) {
  try { openMsg = (await api(`/api/messages/${id}`)).item; } catch (e) { return fail(e); }
  const m = openMsg, inc = m.direction === "in";
  const dl = (m.deliveries || []).map(d => {
    const c = d.status === "ok" ? ["Afgeleverd", "ok"] : d.status === "pending" ? ["Wacht / opnieuw", "warn"] : ["Mislukt", "err"];
    return `<div class="ditem"><strong>${esc(d.rule_name || "regel")}</strong><span class="chip ${c[1]}">${c[0]}${d.last_code ? " · " + d.last_code : ""}</span>
      <small>${esc(d.url)} · ${d.attempts} poging(en)${d.last_error ? " · " + esc(d.last_error) : ""}</small></div>`;
  }).join("");
  $("#msgDlgBody").innerHTML = `<h2>${inc ? "Van" : "Aan"} ${esc(m.number)}</h2>
    <div class="muted small">${fmtFull(m.ts)}${m.source ? " · via " + esc(m.source) : ""}</div>
    <div class="bubble ${inc ? "" : "out"}">${esc(m.text)}</div>
    ${inc ? `<h2 style="font-size:15px;margin-bottom:8px">Doorgestuurd naar</h2><div class="dlist">${dl || '<span class="muted">Geen regel was van toepassing.</span>'}</div>`
          : `<div>Status: <span class="chip ${(MSG_STATUS[m.status] || [, ""])[1]}">${(MSG_STATUS[m.status] || [m.status])[0]}</span> ${m.error ? `<small class="error-text">${esc(m.error)}</small>` : ""}</div>`}`;
  $("#mRetry").textContent = inc ? "Opnieuw doorsturen" : "Opnieuw versturen";
  $("#mRetry").classList.toggle("hidden", inc ? !(m.deliveries || []).some(d => d.status === "failed") && (m.deliveries || []).length > 0 : m.status !== "failed");
  $("#msgDlg").showModal();
}
$("#mClose").onclick = () => $("#msgDlg").close();
$("#mRetry").onclick = async () => {
  try { const r = await api(`/api/messages/${openMsg.id}/retry`, { method: "POST" }); toast(r.info); $("#msgDlg").close(); refreshCurrent(); } catch (e) { fail(e); }
};
$("#mDelete").onclick = async () => {
  if (!confirm("Dit bericht verwijderen?")) return;
  try { await api(`/api/messages/${openMsg.id}`, { method: "DELETE" }); $("#msgDlg").close(); toast("Verwijderd"); refreshCurrent(); } catch (e) { fail(e); }
};
function refreshCurrent() { route(); }

// ---------------------------------------------------------------- versturen
function loadSend() {
  const host = location.host;
  $("#apiExample").textContent =
`curl -X POST http://${host}/api/v1/send \\
  -H "Authorization: Bearer <API-sleutel>" \\
  -H "Content-Type: application/json" \\
  -d '{"to": "+31612345678", "message": "Hallo!"}'

→ {"ok": true, "id": 42, "status": "queued"}

Status opvragen:
GET /api/v1/messages/42  (zelfde header)`;
}
$("#sendText").oninput = () => {
  const p = smsParts($("#sendText").value);
  $("#sendCount").textContent = `${p.len} tekens · ${p.parts} sms${p.gsm ? "" : " · speciale tekens (70 per sms)"}`;
};
$("#sendForm").onsubmit = async e => {
  e.preventDefault();
  try {
    await api("/api/send", { method: "POST", body: { to: $("#sendTo").value, message: $("#sendText").value } });
    toast("Sms staat in de wachtrij"); $("#sendText").value = ""; $("#sendText").oninput();
  } catch (err) { fail(err); }
};
$("#simForm").onsubmit = async e => {
  e.preventDefault();
  try { await api("/api/simulate", { method: "POST", body: { from: $("#simFrom").value, message: $("#simText").value } }); toast("Gesimuleerde sms ontvangen"); }
  catch (err) { fail(err); }
};

// ---------------------------------------------------------------- regels
let rules = [], placeholders = [], editRule = null;
async function loadRules() {
  try { const r = await api("/api/rules"); rules = r.items; placeholders = r.placeholders; } catch (e) { return fail(e); }
  $("#ruleList").innerHTML = rules.length ? rules.map(r => `
    <div class="rule ${r.enabled ? "" : "off"}" data-id="${r.id}">
      <div class="rule-ico ${r.type}">${ICON[r.type]}</div>
      <div style="min-width:0">
        <div class="rule-name">${esc(r.name)}</div>
        <div class="rule-url">${esc(r.url)}</div>
        <div class="rule-meta">
          <span class="chip ${r.type === "ALL" ? "info" : r.type === "SENDER" ? "teal" : ""}">${r.type === "ALL" ? "Alle sms" : (r.type === "SENDER" ? "Van: " : "Bevat: ") + esc(r.value)}</span>
          ${r.header_name ? `<span class="chip">${esc(r.header_name)}</span>` : ""}
          ${r.template ? `<span class="chip">eigen sjabloon</span>` : ""}
        </div>
      </div>
      <div class="rule-actions">
        <button class="icon-btn" data-act="test" title="Testbericht sturen">${ICON.play}</button>
        <button class="icon-btn" data-act="edit" title="Bewerken">${ICON.edit}</button>
        <label class="switch" title="Aan/uit"><input type="checkbox" data-act="toggle" ${r.enabled ? "checked" : ""}><i></i></label>
      </div>
    </div>`).join("")
    : `<div class="card">${emptyHtml("Nog geen regels. Maak er een aan om sms'jes door te sturen.")}</div>`;
}
$("#ruleList").addEventListener("click", async e => {
  const btn = e.target.closest("[data-act]"); if (!btn || btn.dataset.act === "toggle") return;
  const r = rules.find(x => x.id === btn.closest(".rule").dataset.id);
  if (btn.dataset.act === "edit") openRule(r);
  if (btn.dataset.act === "test") {
    btn.disabled = true;
    try { const res = await api(`/api/rules/${r.id}/test`, { method: "POST" }); toast(`${r.name}: ${res.ok ? "✓ " : "✗ "}${res.info}`, !res.ok); }
    catch (err) { fail(err); } finally { btn.disabled = false; }
  }
});
$("#ruleList").addEventListener("change", async e => {
  if (e.target.dataset.act !== "toggle") return;
  const id = e.target.closest(".rule").dataset.id;
  try { await api(`/api/rules/${id}`, { method: "PUT", body: { enabled: e.target.checked } }); loadRules(); } catch (err) { fail(err); loadRules(); }
});
$("#addRule").onclick = () => openRule(null);

function syncRuleType() {
  const t = $("#rType").value;
  $("#rValueWrap").classList.toggle("hidden", t === "ALL");
  $("#rValueLabel").textContent = t === "SENDER" ? "Nummers of afzendernamen" : "Woorden";
  $("#rValue").placeholder = t === "SENDER" ? "0612345678, ING" : "alarm, storing";
  $("#rValueHelp").textContent = t === "SENDER" ? "Komma-gescheiden. Nummers worden in elke notatie herkend (06…, +316…, 00316…)." : "Komma-gescheiden. Hoofdletters maken niet uit.";
}
$("#rType").onchange = syncRuleType;
function openRule(r) {
  editRule = r;
  $("#ruleDlgTitle").textContent = r ? "Regel bewerken" : "Nieuwe regel";
  $("#rName").value = r?.name || ""; $("#rType").value = r?.type || "ALL"; $("#rValue").value = r?.value || "";
  $("#rUrl").value = r?.url || ""; $("#rHn").value = r?.header_name || ""; $("#rHv").value = r?.header_value || "";
  $("#rTpl").value = r?.template || ""; $("#rOn").checked = r ? r.enabled : true; $("#tplErr").textContent = "";
  $("#rDelete").classList.toggle("hidden", !r);
  $("#phList").innerHTML = "Placeholders: " + placeholders.map(p => `<code>{{${p}}}</code>`).join(" ");
  syncRuleType();
  $("#ruleDlg").showModal();
}
$("#tplSbl").onclick = e => { e.preventDefault(); $("#rTpl").value = '{"tekst": "{{message}}"}'; validateTpl(); };
$("#tplFull").onclick = e => { e.preventDefault(); $("#rTpl").value = '{\n  "afzender": "{{from}}",\n  "tekst": "{{message}}",\n  "ontvangen": "{{received_at}}",\n  "gateway": "{{device}}"\n}'; validateTpl(); };
let tplTimer;
async function validateTpl() {
  try { const r = await api("/api/rules/validate", { method: "POST", body: { template: $("#rTpl").value } }); $("#tplErr").textContent = r.error || ""; } catch (e) {}
}
$("#rTpl").oninput = () => { clearTimeout(tplTimer); tplTimer = setTimeout(validateTpl, 300); };
$("#ruleForm").addEventListener("submit", async e => {
  if (e.submitter?.value !== "save") return;
  e.preventDefault();
  const body = { name: $("#rName").value, type: $("#rType").value, value: $("#rValue").value, url: $("#rUrl").value,
    header_name: $("#rHn").value, header_value: $("#rHv").value, template: $("#rTpl").value, enabled: $("#rOn").checked };
  try {
    await api(editRule ? `/api/rules/${editRule.id}` : "/api/rules", { method: editRule ? "PUT" : "POST", body });
    $("#ruleDlg").close(); toast("Regel opgeslagen"); loadRules();
  } catch (err) { fail(err); }
});
$("#rDelete").onclick = async () => {
  if (!confirm(`Regel ‘${editRule.name}’ verwijderen?`)) return;
  try { await api(`/api/rules/${editRule.id}`, { method: "DELETE" }); $("#ruleDlg").close(); toast("Regel verwijderd"); loadRules(); } catch (e) { fail(e); }
};

// ---------------------------------------------------------------- instellingen
async function loadSettings() {
  let s;
  try { s = (await api("/api/settings")).settings; } catch (e) { return fail(e); }
  $("#setDevice").value = s.device_name; $("#setPin").value = s.sim_pin; $("#setKeep").value = s.keep_days;
  $("#hbOn").checked = s.heartbeat_enabled; $("#hbUrl").value = s.heartbeat_url; $("#hbInt").value = s.heartbeat_interval;
  $("#hbHn").value = s.heartbeat_header_name; $("#hbHv").value = s.heartbeat_header_value;
  $("#apiOn").checked = s.send_api_enabled; $("#apiKey").value = s.api_key; $("#apiKey").type = "password"; $("#apiShow").textContent = "Toon";
  $("#portalOn").checked = s.portal_enabled; $("#portalUrl").value = s.portal_url; $("#portalKey").value = s.portal_key;
  const pt = status?.portal;
  $("#portalLast").textContent = pt?.at ? `Laatste controle: ${fmtTime(pt.at)} – ${pt.ok ? "gelukt" : "mislukt (" + pt.info + ")"}` : "";
  loadWifi(); loadUpdate();
  $("#lteOn").checked = s.lte_backup; $("#lteApn").value = s.lte_apn || "";
  renderLte();
  const hb = status?.heartbeat;
  $("#hbLast").textContent = hb?.at ? `Laatste: ${fmtTime(hb.at)} – ${hb.ok ? "gelukt" : "mislukt"} (${hb.info})` : "";
}
async function saveSettings(body, msg = "Opgeslagen") {
  try { await api("/api/settings", { method: "PUT", body }); toast(msg); return true; } catch (e) { fail(e); return false; }
}
$("#genForm").onsubmit = async e => {
  e.preventDefault();
  if (await saveSettings({ device_name: $("#setDevice").value, sim_pin: $("#setPin").value, keep_days: +$("#setKeep").value })) {
    me.device_name = $("#setDevice").value; $("#brandDevice").textContent = me.device_name; pollStatus();
  }
};
const hbBody = () => ({ heartbeat_enabled: $("#hbOn").checked, heartbeat_url: $("#hbUrl").value, heartbeat_interval: +$("#hbInt").value,
  heartbeat_header_name: $("#hbHn").value, heartbeat_header_value: $("#hbHv").value });
$("#hbForm").onsubmit = e => { e.preventDefault(); saveSettings(hbBody(), "Heartbeat opgeslagen"); };
$("#hbOn").onchange = () => saveSettings(hbBody(), $("#hbOn").checked ? "Heartbeat staat aan" : "Heartbeat staat uit");
$("#hbTest").onclick = async () => {
  if (!(await saveSettings(hbBody(), "Opgeslagen, heartbeat wordt getest…"))) return;
  try { const r = await api("/api/heartbeat/test", { method: "POST" }); toast(`Heartbeat: ${r.ok ? "✓" : "✗"} ${r.info}`, !r.ok); loadSettings(); } catch (e) { fail(e); }
};
const portalBody = () => ({ portal_enabled: $("#portalOn").checked, portal_url: $("#portalUrl").value, portal_key: $("#portalKey").value });
$("#portalForm").onsubmit = e => { e.preventDefault(); saveSettings(portalBody(), "Portaal opgeslagen"); };
$("#portalOn").onchange = () => saveSettings(portalBody(), $("#portalOn").checked ? "Sms via portaal staat aan" : "Sms via portaal staat uit");
$("#apiOn").onchange = () => saveSettings({ send_api_enabled: $("#apiOn").checked }, $("#apiOn").checked ? "Verstuur-API staat aan" : "Verstuur-API staat uit");
$("#apiShow").onclick = () => { const i = $("#apiKey"); i.type = i.type === "password" ? "text" : "password"; $("#apiShow").textContent = i.type === "password" ? "Toon" : "Verberg"; };
$("#apiCopy").onclick = async () => {
  try { await navigator.clipboard.writeText($("#apiKey").value); toast("Sleutel gekopieerd"); }
  catch { $("#apiKey").type = "text"; $("#apiKey").select(); document.execCommand("copy"); toast("Sleutel gekopieerd"); }
};
$("#apiRegen").onclick = async () => {
  if (!confirm("Nieuwe API-sleutel maken? De oude sleutel werkt daarna niet meer.")) return;
  try { const r = await api("/api/settings/apikey", { method: "POST" }); $("#apiKey").value = r.api_key; $("#apiKey").type = "text"; toast("Nieuwe sleutel gemaakt"); } catch (e) { fail(e); }
};
$("#pwForm").onsubmit = async e => {
  e.preventDefault();
  try {
    await api("/api/settings/password", { method: "POST", body: { current: $("#pwCur").value, new: $("#pwNew").value } });
    $("#pwCur").value = $("#pwNew").value = ""; $("#pwBanner").classList.add("hidden"); toast("Wachtwoord gewijzigd");
  } catch (err) { fail(err); }
};

// ---------------------------------------------------------------- 4G-back-up
function renderLte() {
  const n = status?.network || {}, l = n.lte || {};
  let html;
  if (!l.enabled) html = "Uit: de SIM-kaart wordt alleen voor sms gebruikt";
  else if (!l.found) html = l.error ? `⚠ ${esc(l.error)}` : "Wachten op de 4G-module…";
  else {
    const used = fmtBytes(n.lte_bytes);
    html = `<span>${n.lte_connected ? "✓ Klaar als back-up" : "Niet verbonden"}${n.via === "4G" ? " · <strong>nu in gebruik</strong>" : ""}` +
      `<br><small>${esc(l.device || "")}${used ? " · verbruik sinds opstarten: " + used : ""}${l.error ? " · ⚠ " + esc(l.error) : ""}</small></span>`;
  }
  $("#lteNow").innerHTML = html;
}
async function saveLte(msg) {
  if (await saveSettings({ lte_backup: $("#lteOn").checked, lte_apn: $("#lteApn").value }, msg)) setTimeout(async () => { await pollStatus(); renderLte(); }, 4000);
}
$("#lteOn").onchange = () => saveLte($("#lteOn").checked ? "4G-back-up staat aan" : "4G-back-up staat uit");
$("#lteForm").onsubmit = e => { e.preventDefault(); saveLte("4G-instellingen opgeslagen"); };

// ---------------------------------------------------------------- software-update
const short = sha => sha ? sha.slice(0, 7) : "onbekend";
const fmtDate = iso => new Date(iso).toLocaleDateString("nl-NL", { day: "numeric", month: "short", year: "numeric" });
let updTimer = null, updWasDown = false;
function updText(u) {
  const ver = `Geïnstalleerd: versie ${esc(status?.version || "")} <code>${short(u.current)}</code>`;
  if (u.state === "queued" || u.state === "running") return `<span>⏳ ${esc(u.message || "Bezig…")}<br><small>${ver}</small></span>`;
  if (u.state === "failed") return `<span>⚠ ${esc(u.message)}<br><small>${ver}</small></span>`;
  if (u.state === "done" && Date.now() - u.at < 3600e3) return `<span>✓ ${esc(u.message)}<br><small>${ver}</small></span>`;
  return `<span>${ver}</span>`;
}
async function loadUpdate() {
  try { const u = await api("/api/update"); $("#updNow").innerHTML = updText(u); if (u.state === "queued" || u.state === "running") followUpdate(); }
  catch (e) { $("#updNow").textContent = e.message; }
}
$("#updCheck").onclick = async () => {
  const b = $("#updCheck"); b.disabled = true; b.textContent = "Controleren…";
  try {
    const r = await api("/api/update/check", { method: "POST" });
    $("#updGo").classList.toggle("hidden", !r.update_available);
    $("#updChanges").innerHTML = !r.update_available
      ? `<p class="small" style="margin:12px 0 0">✓ Je hebt de nieuwste versie (<code>${short(r.latest.sha)}</code>, ${fmtDate(r.latest.date)}).</p>`
      : `<p class="small" style="margin:12px 0 0"><strong>Nieuwe versie beschikbaar</strong> (<code>${short(r.latest.sha)}</code>, ${fmtDate(r.latest.date)})${r.ahead_by ? ` · ${r.ahead_by} wijziging(en)` : ""}:</p>
         <ul class="upd-list">${r.changes.map(c => `<li><code>${short(c.sha)}</code><span>${esc(c.message)}</span><small>${fmtDate(c.date)}</small></li>`).join("")}</ul>`;
  } catch (e) { fail(e); } finally { b.disabled = false; b.textContent = "Controleren op updates"; }
};
$("#updGo").onclick = async () => {
  if (!confirm("Nu bijwerken? De gateway is ongeveer een minuut niet bereikbaar. Sms'jes die in die tijd binnenkomen worden daarna alsnog doorgestuurd.")) return;
  try { await api("/api/update/start", { method: "POST" }); $("#updGo").classList.add("hidden"); $("#updChanges").innerHTML = ""; followUpdate(); }
  catch (e) { fail(e); }
};
function followUpdate() {
  clearTimeout(updTimer);
  updTimer = setTimeout(async () => {
    let u;
    try { u = await api("/api/update"); }
    catch (e) { updWasDown = true; $("#updNow").innerHTML = "<span>⏳ Gateway herstart…</span>"; return followUpdate(); }
    $("#updNow").innerHTML = updText(u);
    if (u.state === "queued" || u.state === "running") return followUpdate();
    if (u.state === "done") { toast(u.message); if (updWasDown || u.current !== status?.commit) setTimeout(() => location.reload(), 1500); }
    if (u.state === "failed") fail(new Error(u.message));
    updWasDown = false;
  }, 3000);
}
$("#updLogBtn").onclick = async () => {
  const pre = $("#updLog");
  if (!pre.classList.contains("hidden")) return pre.classList.add("hidden");
  try { const r = await api("/api/update/log"); pre.textContent = r.log || "Nog geen update uitgevoerd."; pre.classList.remove("hidden"); } catch (e) { fail(e); }
};

// ---------------------------------------------------------------- wifi
const wbars = sig => `<span class="wbars" title="${sig}%">${[1, 2, 3, 4].map(i => `<i class="${sig >= i * 22 ? "on" : ""}"></i>`).join("")}</span>`;
const LOCK = '<svg viewBox="0 0 24 24" style="width:16px;height:16px;opacity:.6"><path d="M18 8h-1V6A5 5 0 0 0 7 6v2H6a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V10a2 2 0 0 0-2-2zM9 6a3 3 0 0 1 6 0v2H9V6z"/></svg>';
let wifiNet = null;
async function loadWifi() {
  let w;
  try { w = await api("/api/wifi"); } catch (e) { $("#wifiNow").textContent = e.message; return; }
  const card = $("#wifiCard");
  if (!w.available) {
    $("#wifiNow").textContent = w.error || "Wifi niet beschikbaar";
    $$("#wifiCard button, #wifiRadio").forEach(b => b.disabled = true);
    return;
  }
  $$("#wifiCard button, #wifiRadio").forEach(b => b.disabled = false);
  $("#wifiRadio").checked = w.radio;
  $("#wifiNow").innerHTML = !w.radio ? "Wifi staat uit"
    : w.ssid ? `${wbars(w.signal)}<span>Verbonden met <strong>${esc(w.ssid)}</strong>${w.ip ? " · " + esc(w.ip) : ""}</span>`
    : "Niet verbonden met wifi";
  $("#wifiSaved").innerHTML = (w.saved || []).length ? `<div class="wifi-saved">${w.saved.map(n =>
    `<span class="chip">${esc(n.name)} <button type="button" data-forget="${esc(n.name)}" title="Vergeten">×</button></span>`).join("")}</div>` : "";
  card.dataset.connected = w.ssid || "";
}
$("#wifiRadio").onchange = async e => {
  try { await api("/api/wifi/radio", { method: "POST", body: { on: e.target.checked } }); toast(e.target.checked ? "Wifi staat aan" : "Wifi staat uit"); setTimeout(loadWifi, 1500); }
  catch (err) { e.target.checked = !e.target.checked; fail(err); }
};
$("#wifiScan").onclick = async () => {
  const b = $("#wifiScan"); b.disabled = true; b.textContent = "Zoeken…";
  try {
    const r = await api("/api/wifi/scan", { method: "POST" });
    $("#wifiList").innerHTML = r.networks.length ? r.networks.map((n, i) => `<div class="wifi-net" data-i="${i}">
      ${wbars(n.signal)}<span class="grow">${esc(n.ssid)}</span>${n.in_use ? '<span class="chip ok">verbonden</span>' : ""}${n.secure ? LOCK : ""}</div>`).join("")
      : '<p class="muted small">Geen netwerken gevonden.</p>';
    $("#wifiList").nets = r.networks;
  } catch (e) { fail(e); } finally { b.disabled = false; b.textContent = "Netwerken zoeken"; }
};
function openWifi(net) {
  wifiNet = net;
  $("#wifiDlgTitle").textContent = net ? `Verbinden met ${net.ssid}` : "Verborgen netwerk";
  $("#wifiSsidWrap").classList.toggle("hidden", !!net);
  $("#wifiPwWrap").classList.toggle("hidden", !!net && !net.secure);
  $("#wifiShowWrap").classList.toggle("hidden", !!net && !net.secure);
  $("#wifiSsid").value = ""; $("#wifiPw").value = ""; $("#wifiShowPw").checked = false; $("#wifiPw").type = "password";
  $("#wifiDlg").showModal();
}
$("#wifiList").onclick = e => { const row = e.target.closest(".wifi-net"); if (!row) return; const n = $("#wifiList").nets[+row.dataset.i]; if (!n.in_use) openWifi(n); };
$("#wifiHidden").onclick = () => openWifi(null);
$("#wifiShowPw").onchange = e => $("#wifiPw").type = e.target.checked ? "text" : "password";
$("#wifiForm").addEventListener("submit", async e => {
  if (e.submitter?.value !== "ok") return;
  e.preventDefault();
  const ssid = wifiNet ? wifiNet.ssid : $("#wifiSsid").value.trim();
  const b = $("#wifiGo"); b.disabled = true; b.textContent = "Verbinden…";
  try {
    const r = await api("/api/wifi/connect", { method: "POST", body: { ssid, password: $("#wifiPw").value, hidden: !wifiNet } });
    $("#wifiDlg").close(); toast(`Verbonden met ${ssid}${r.ip ? " (" + r.ip + ")" : ""}`); $("#wifiList").innerHTML = ""; loadWifi(); pollStatus();
  } catch (err) { fail(err); } finally { b.disabled = false; b.textContent = "Verbinden"; }
});
$("#wifiSaved").onclick = async e => {
  const name = e.target.dataset?.forget; if (!name) return;
  const cur = $("#wifiCard").dataset.connected === name;
  if (!confirm(`Wifi-netwerk ‘${name}’ vergeten?${cur ? " De gateway verbreekt dan de wifi-verbinding." : ""}`)) return;
  try { await api("/api/wifi/forget", { method: "POST", body: { name } }); toast("Netwerk vergeten"); loadWifi(); } catch (err) { fail(err); }
};

boot();
