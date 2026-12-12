import { hydrateIcons } from "./icons.js";
import { Link, getToken, setToken, clearToken, pair, api } from "./net.js";
import { createRenderer } from "./render.js";
import { createFeatures } from "./features.js";
import { $, $$, el, installRipples, toast, buzz, setText } from "./util.js";

const PAGES = ["home", "system", "windows", "control", "pad", "settings"];
const ACCENTS = {
  Violet: ["#7c5cff", "#22d3ee", "#ff5fa2"],
  Ocean: ["#3b82f6", "#06b6d4", "#a78bfa"],
  Sunset: ["#fb7185", "#fbbf24", "#f472b6"],
  Forest: ["#10b981", "#84cc16", "#22d3ee"],
  Orchid: ["#ec4899", "#8b5cf6", "#fb923c"],
  Slate: ["#94a3b8", "#e2e8f0", "#64748b"],
};

const nativeApp = window.NiriMoteApp || null; // injected by the Android shell
const store = {
  get: (k, d) => localStorage.getItem(`nm.${k}`) ?? d,
  set: (k, v) => localStorage.setItem(`nm.${k}`, v),
};

installRipples();
hydrateIcons();

const link = new Link();
const view = createRenderer(link);
const features = createFeatures(link, (name, args, opts) => view.act(name, args, opts), nativeApp);

// ---------------------------------------------------------------- accent
const hexToRgb = (hex) => { const n = parseInt(hex.slice(1), 16); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
const mix = (a, b, t) => "#" + hexToRgb(a).map((v, i) => Math.round(v * t + hexToRgb(b)[i] * (1 - t)).toString(16).padStart(2, "0")).join("");

function applyAccent(name) {
  const [a1, a2, a3] = ACCENTS[name] || ACCENTS.Violet;
  const root = document.documentElement.style;
  root.setProperty("--a1", a1); root.setProperty("--a2", a2); root.setProperty("--a3", a3);
  root.setProperty("--a1-rgb", hexToRgb(a1).join(" "));
  root.setProperty("--a2-rgb", hexToRgb(a2).join(" "));
  root.setProperty("--a3-rgb", hexToRgb(a3).join(" "));
  root.setProperty("--amid", mix(a1, a2, 0.4));
  const stops = $$("#gradCpu stop");
  stops[0].setAttribute("stop-color", a1); stops[1].setAttribute("stop-color", a2);
  document.querySelector('meta[name="theme-color"]').setAttribute("content", "#07080f");
  view.refreshColors();
  $$(".swatch").forEach((s) => s.classList.toggle("on", s.dataset.name === name));
  store.set("accent", name);
}

function buildSwatches() {
  $("#swatches").replaceChildren(...Object.entries(ACCENTS).map(([name, [a1, a2]]) => el("button", {
    class: "swatch", "data-name": name, "aria-label": `${name} accent`, style: `background:linear-gradient(135deg,${a1},${a2})`,
    onclick: () => { buzz(); applyAccent(name); },
  })));
}

// ----------------------------------------------------------- performance
let perfMode = store.get("perf", "auto");
let autoLite = false;
function applyPerf() {
  const weak = (navigator.hardwareConcurrency || 8) <= 4 || (navigator.deviceMemory || 8) <= 2;
  const lite = perfMode === "lite" || (perfMode === "auto" && (weak || autoLite));
  document.body.classList.toggle("lite", lite);
  view.setQuality(lite);
  $$("#perfSeg button").forEach((b) => b.classList.toggle("on", b.dataset.perf === perfMode));
  setText($("#perfHint"), lite ? "Lite is on: blur is off and animations are lighter." : "Full effects are on. Lite saves battery on older phones.");
  return lite;
}

// Frame governor: if the first seconds run below ~25 FPS, switch to Lite automatically.
function governFrames() {
  const deltas = [];
  let prev = performance.now();
  const sample = (now) => {
    if (!document.hidden) deltas.push(now - prev);
    prev = now;
    if (deltas.length < 150) return requestAnimationFrame(sample);
    deltas.sort((a, b) => a - b);
    const median = deltas[Math.floor(deltas.length / 2)];
    if (perfMode === "auto" && median > 40 && !autoLite) {
      autoLite = true; applyPerf(); toast("Lite mode enabled for smoother animation");
    }
  };
  requestAnimationFrame(sample);
}

// ------------------------------------------------------------ navigation
let page = "home";
function go(name, dir) {
  if (!PAGES.includes(name) || name === page && dir !== "init") return;
  const to = PAGES.indexOf(name);
  $$(".page").forEach((p) => {
    const active = p.dataset.page === name;
    p.classList.toggle("left", PAGES.indexOf(p.dataset.page) < to);
    p.classList.toggle("on", active);
    if (active) p.scrollTop = 0;
  });
  page = name;
  document.dispatchEvent(new CustomEvent("nm:page", { detail: name }));
  $$("#tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
  $("#tabInd").style.setProperty("--idx", String(to));
  if (name === "settings") loadDevices();
  buzz(8);
}

function wireNav() {
  $$("#tabs button").forEach((b) => b.addEventListener("click", () => go(b.dataset.tab)));
  let sx = 0, sy = 0, st = 0, ignore = false;
  const pages = $("#pages");
  pages.addEventListener("touchstart", (e) => {
    const t = e.touches[0]; sx = t.clientX; sy = t.clientY; st = performance.now();
    ignore = !!e.target.closest("input, textarea, .ws-strip, .tile.hold, .touchpad, .mods, .keys");
  }, { passive: true });
  pages.addEventListener("touchend", (e) => {
    if (ignore) return;
    const t = e.changedTouches[0], dx = t.clientX - sx, dy = t.clientY - sy;
    if (Math.abs(dx) > 70 && Math.abs(dx) > Math.abs(dy) * 1.7 && performance.now() - st < 700) {
      const i = PAGES.indexOf(page) + (dx < 0 ? 1 : -1);
      if (i >= 0 && i < PAGES.length) go(PAGES[i]);
    }
  }, { passive: true });
  document.addEventListener("keydown", (e) => {
    if (e.target.closest("input, textarea")) return;
    const i = PAGES.indexOf(page);
    if (e.key === "ArrowRight" && i < PAGES.length - 1) go(PAGES[i + 1]);
    if (e.key === "ArrowLeft" && i > 0) go(PAGES[i - 1]);
  });
}

// ---------------------------------------------------------------- clock
function tickClock() {
  const now = new Date();
  setText($("#clock"), now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false }));
  setText($("#seconds"), String(now.getSeconds()).padStart(2, "0"));
  setText($("#date"), now.toLocaleDateString([], { weekday: "long", day: "numeric", month: "long" }));
  const h = now.getHours();
  setText($("#greet"), h < 5 ? "Good night" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening");
}

// -------------------------------------------------------------- settings
function seenText(ts) {
  const s = Math.max(0, Math.round(Date.now() / 1000 - (ts || 0)));
  return s < 90 ? "active now" : s < 3600 ? `${Math.floor(s / 60)} min ago` : s < 86400 ? `${Math.floor(s / 3600)} h ago` : `${Math.floor(s / 86400)} d ago`;
}

async function loadDevices() {
  try {
    const res = await api("/api/devices");
    const devices = await res.json();
    const mine = view.hello && view.hello.device_id;
    $("#devices").replaceChildren(...devices.map((d) => el("li", {},
      el("span", { text: d.name }), el("small", { text: seenText(d.last_seen) }), d.id === mine ? el("small", { text: "This device" }) :
        el("button", { class: "btn danger", "data-ripple": "", text: "Revoke", onclick: async () => {
          await api(`/api/devices/${d.id}`, { method: "DELETE" }); toast(`${d.name} revoked`); loadDevices();
        } }))));
  } catch { /* offline: keep the old list */ }
}

let wakeSentinel = null;
async function applyWake() {
  const on = store.get("wake", nativeApp ? "1" : "0") === "1";
  $("#wakeLock").checked = on;
  if (nativeApp && nativeApp.setKeepScreenOn) nativeApp.setKeepScreenOn(on);
  else if ("wakeLock" in navigator && window.isSecureContext) {
    try {
      if (on && !wakeSentinel) wakeSentinel = await navigator.wakeLock.request("screen");
      else if (!on && wakeSentinel) { await wakeSentinel.release(); wakeSentinel = null; }
    } catch { wakeSentinel = null; }
  }
}

function wireSettings() {
  buildSwatches();
  applyAccent(store.get("accent", "Violet"));
  $$("#perfSeg button").forEach((b) => b.addEventListener("click", () => { perfMode = b.dataset.perf; store.set("perf", perfMode); autoLite = false; applyPerf(); }));
  $("#wakeLock").addEventListener("change", (e) => { store.set("wake", e.target.checked ? "1" : "0"); applyWake(); });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) applyWake(); });
  if (!nativeApp && !("wakeLock" in navigator && window.isSecureContext)) $("#wakeLock").closest(".switch-row").hidden = true;
  if (nativeApp && nativeApp.changeHost) {
    $("#btnChangePc").hidden = false;
    $("#btnChangePc").addEventListener("click", () => nativeApp.changeHost());
  }
  $("#btnForget").addEventListener("click", () => {
    link.stop(); clearToken(); showPair();
  });
  applyPerf();
  applyWake();
}

// --------------------------------------------------------------- pairing
function deviceName() {
  if (nativeApp) return "NiriMote app";
  const ua = navigator.userAgent;
  return /Android/i.test(ua) ? "Android browser" : /iPhone|iPad/i.test(ua) ? "iOS browser" : "Desktop browser";
}

function showPair(prefill = "") {
  $("#pair").hidden = false;
  $("#app").hidden = false;
  const boxes = $$("#codeBoxes input");
  boxes.forEach((b) => (b.value = ""));
  if (prefill) [...prefill.slice(0, 6)].forEach((c, i) => (boxes[i].value = c));
  setText($("#pairError"), "");
  boxes[Math.min(prefill.length, 5)].focus();
  hideSplash();
}

function wirePairing() {
  const boxes = $$("#codeBoxes input");
  boxes.forEach((box, i) => {
    box.addEventListener("input", () => {
      box.value = box.value.replace(/\D/g, "").slice(-1);
      if (box.value && i < 5) boxes[i + 1].focus();
      if (boxes.every((b) => b.value)) submitPair();
    });
    box.addEventListener("keydown", (e) => { if (e.key === "Backspace" && !box.value && i > 0) boxes[i - 1].focus(); });
    box.addEventListener("paste", (e) => {
      const digits = (e.clipboardData.getData("text") || "").replace(/\D/g, "").slice(0, 6);
      if (!digits) return;
      e.preventDefault();
      [...digits].forEach((c, k) => (boxes[k].value = c));
      boxes[Math.min(digits.length, 5)].focus();
      if (digits.length === 6) submitPair();
    });
  });
  $("#pairBtn").addEventListener("click", submitPair);
}

let pairing = false;
async function submitPair() {
  if (pairing) return;
  const code = $$("#codeBoxes input").map((b) => b.value).join("");
  if (code.length !== 6) { setText($("#pairError"), "Enter all 6 digits"); return; }
  pairing = true;
  $("#pairBtn").textContent = "Pairing...";
  try {
    const result = await pair(code, deviceName());
    setToken(result.token);
    $("#pair").hidden = true;
    startSession();
  } catch (err) {
    setText($("#pairError"), err.message);
    const box = $("#codeBoxes"); box.classList.remove("shake"); void box.offsetWidth; box.classList.add("shake");
    buzz(60);
  } finally {
    pairing = false;
    $("#pairBtn").textContent = "Pair";
  }
}

// ---------------------------------------------------------------- boot
function hideSplash() {
  const splash = $("#splash");
  if (!splash) return;
  splash.classList.add("gone");
  document.body.classList.remove("boot");
  setTimeout(() => splash.remove(), 800);
}

function startSession() {
  $("#app").hidden = false;
  link.start();
}

link.on("status", (status) => {
  const pill = $("#conn");
  pill.dataset.state = status === "online" ? "online" : status === "connecting" ? "connecting" : "offline";
  setText($("b", pill), status === "online" ? "Connected" : status === "connecting" ? "Connecting" : "Offline");
});
link.on("hello", (msg) => { view.onHello(msg); features.onHello(msg); hideSplash(); });
link.on("state", (msg) => { view.onState(msg); features.onState(msg); });
link.on("notify", (msg) => features.onNotify(msg));
link.on("unauthorized", () => { clearToken(); showPair(); toast("This device was unpaired", true); });

function loop(now) { view.frame(now); requestAnimationFrame(loop); }

async function main() {
  wireNav();
  wirePairing();
  wireSettings();
  tickClock();
  setInterval(tickClock, 1000);
  go("home", "init");
  requestAnimationFrame(loop);
  governFrames();

  const params = new URLSearchParams(location.search);
  const urlCode = (params.get("code") || "").replace(/\D/g, "");
  if (params.has("code")) history.replaceState(null, "", location.pathname);

  const minSplash = new Promise((r) => setTimeout(r, 1300));
  if (!getToken()) {
    await minSplash;
    showPair(urlCode);
    if (urlCode.length === 6) submitPair();
    return;
  }
  startSession();
  // If the agent is unreachable, do not stay on the splash forever.
  setTimeout(() => { if ($("#splash")) hideSplash(); }, 6000);
}

main();
