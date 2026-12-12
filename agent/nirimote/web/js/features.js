// v0.2 features: notifications, per-app volume, process control, screen preview,
// touchpad and keyboard, file/link sending, shortcut editing, alerts and screen dimming.
import { icon, hydrateIcons, SHORTCUT_ICONS } from "./icons.js";
import { api, getToken } from "./net.js";
import { $, $$, el, setText, setRange, toast, buzz, throttle, fmtBytes } from "./util.js";

const KEY_BUTTONS = [
  ["esc", "Esc"], ["tab", "Tab"], ["enter", "Enter"], ["backspace", "@backspace"], ["delete", "Del"],
  ["left", "@arrow-left"], ["up", "@arrow-up"], ["down", "@arrow-down"], ["right", "@arrow-right"], ["space", "Space"],
  ["home", "Home"], ["end", "End"], ["pageup", "PgUp"], ["pagedown", "PgDn"], ["f5", "F5"],
];
const PERM_LABELS = {
  input: "Touchpad & keyboard", clipboard_read: "Read clipboard", clipboard_write: "Write clipboard",
  notifications: "Notifications", screen_preview: "Screen preview", upload: "File upload",
  open_links: "Open links", kill_process: "End processes", edit_shortcuts: "Edit shortcuts",
};
const store = {
  get: (k, d) => localStorage.getItem(`nm.${k}`) ?? d,
  set: (k, v) => localStorage.setItem(`nm.${k}`, v),
};

export function createFeatures(link, act, nativeApp) {
  let hello = null;
  let page = "home";
  const dragging = new Set();
  const recent = new Map();

  document.addEventListener("nm:page", (e) => { page = e.detail; screenTick(); });

  // ================================================================ hello
  function onHello(msg) {
    hello = msg;
    const perms = msg.permissions || {};
    $("#notesCard").hidden = !perms.notifications;
    $("#screenCard").hidden = !msg.screen;
    $("#sendCard").hidden = !msg.upload && !perms.open_links;
    $("#pickFile").hidden = !msg.upload;
    $(".link-row").hidden = !perms.open_links;
    $("#shortcutsEdit").hidden = !perms.edit_shortcuts;
    buildShortcuts(msg.shortcuts || []);
    buildPad(msg);
    renderSecurity(msg);
  }

  // ======================================================== notifications
  let notesSig = "";
  let notesItems = [];
  function renderNotes(n) {
    if (!hello || !hello.permissions.notifications) return;
    const items = (n && n.items) || [];
    notesItems = items;
    const sig = items.map((i) => i.id).join(",") + (n && n.available);
    if (sig === notesSig) return;
    notesSig = sig;
    const list = $("#notesList");
    list.replaceChildren(...items.slice(0, 6).map((i) => el("li", {},
      el("div", { class: "n-app" }, el("span", { text: i.app || "App" }), el("span", { text: timeAgo(i.ts) })),
      el("div", { class: "n-sum", text: i.summary || "(no title)" }),
      i.body ? el("div", { class: "n-body", text: i.body }) : null)));
    $("#notesEmpty").hidden = items.length > 0;
    setText($("#notesEmpty"), n && n.available === false
      ? "Notification mirroring needs busctl (part of systemd) on the PC."
      : "No notifications yet. New ones from your PC appear here.");
    $("#notesClear").hidden = items.length === 0;
  }
  const timeAgo = (ts) => {
    const s = Math.max(0, Math.round(Date.now() / 1000 - ts));
    return s < 60 ? "now" : s < 3600 ? `${Math.floor(s / 60)} min` : `${Math.floor(s / 3600)} h`;
  };
  function onNotify(msg) {
    const i = msg.item;
    toast(`${i.app}: ${i.summary}`.slice(0, 90));
    buzz(25);
    notesSig = "";
    renderNotes({ available: true, items: [i, ...notesItems.filter((x) => x.id !== i.id)].slice(0, 20) });
  }
  $("#notesClear").addEventListener("click", async () => {
    await act("notify.clear", { desktop: true }, { quiet: true });
    notesSig = ""; renderNotes({ available: true, items: [] });
  });

  // ============================================================ app volume
  let appSig = "";
  function renderApps(audio) {
    const apps = (audio && audio.apps) || [];
    $("#appVolumes").hidden = apps.length === 0;
    const sig = apps.map((a) => `${a.id}:${a.name}`).join("|");
    const list = $("#appList");
    if (sig !== appSig) {
      appSig = sig;
      list.replaceChildren(...apps.map((a) => {
        const slider = el("input", { type: "range", min: "0", max: "100", value: "0", "aria-label": `${a.name} volume` });
        const num = el("b", { class: "vol-num", text: "0" });
        const send = throttle((v) => link.fire("audio.app_volume", { id: a.id, value: v / 100 }), 80);
        slider.addEventListener("pointerdown", () => dragging.add(a.id));
        ["pointerup", "pointercancel"].forEach((ev) => slider.addEventListener(ev, () => { dragging.delete(a.id); recent.set(a.id, performance.now()); }));
        slider.addEventListener("input", () => { const v = Number(slider.value); setRange(slider, v); setText(num, String(v)); recent.set(a.id, performance.now()); send(v); });
        const name = el("button", { class: "app-name", "data-ripple": "", text: a.name, title: "Tap to mute", onclick: () => { buzz(); act("audio.app_mute", { id: a.id }, { quiet: true }); } });
        const row = el("div", { class: "app-row", "data-id": String(a.id) }, name, slider, num);
        return row;
      }));
    }
    apps.forEach((a) => {
      const row = list.querySelector(`[data-id="${a.id}"]`);
      if (!row) return;
      row.classList.toggle("muted-app", a.muted);
      if (dragging.has(a.id) || performance.now() - (recent.get(a.id) || 0) < 700) return;
      setRange(row.querySelector("input"), Math.round(a.volume * 100));
      setText(row.querySelector("b"), String(Math.round(a.volume * 100)));
    });
  }

  // ============================================================== processes
  let procSig = "";
  let openPid = null;
  let armedPid = null;
  function renderProcs(procs) {
    const list = $("#procs");
    const sig = procs.map((p) => `${p.pid}:${p.name}`).join("|");
    if (sig !== procSig) {
      procSig = sig;
      list.replaceChildren(...procs.map((p) => {
        const end = el("button", { class: "btn mini danger", "data-ripple": "", text: "End process" });
        end.addEventListener("click", async (e) => {
          e.stopPropagation();
          if (armedPid !== p.pid) {
            armedPid = p.pid; end.textContent = "Tap again to confirm";
            setTimeout(() => { if (armedPid === p.pid) { armedPid = null; end.textContent = "End process"; } }, 3000);
            return;
          }
          armedPid = null; end.textContent = "End process"; buzz(30);
          const res = await act("process.end", { pid: p.pid });
          if (res) toast(`Asked ${p.name} to quit`);
        });
        const li = el("li", { "data-pid": String(p.pid), class: p.pid === openPid ? "open" : "" },
          el("span", { class: "nm", text: p.name }), el("span", { class: "cpu" }), el("span", { class: "mem" }),
          el("div", { class: "end" }, end));
        li.addEventListener("click", () => { openPid = openPid === p.pid ? null : p.pid; $$("#procs li").forEach((x) => x.classList.toggle("open", x.dataset.pid === String(openPid))); });
        return li;
      }));
    }
    procs.forEach((p) => {
      const li = list.querySelector(`[data-pid="${p.pid}"]`);
      if (!li) return;
      setText(li.querySelector(".cpu"), `${p.cpu.toFixed(1)}%`);
      setText(li.querySelector(".mem"), `${p.mem.toFixed(1)}% RAM`);
    });
    $("#procsHint").hidden = !(hello && hello.permissions.kill_process);
  }

  // ========================================================== screen preview
  let screenUrl = null;
  let screenTimer = 0;
  async function refreshScreen(manual) {
    try {
      const res = await api("/api/screen");
      if (!res.ok) {
        const info = await res.json().catch(() => ({}));
        if (manual || res.status !== 503) toast(info.detail || "Screen preview failed", true);
        if (res.status === 503 || res.status === 403) { $("#screenLive").checked = false; screenTick(); }
        return;
      }
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const img = $("#screenImg");
      img.onload = () => { if (screenUrl) URL.revokeObjectURL(screenUrl); screenUrl = url; };
      img.src = url; img.hidden = false;
      $("#screenHint").hidden = true;
    } catch { /* offline */ }
  }
  function screenTick() {
    clearInterval(screenTimer); screenTimer = 0;
    if ($("#screenLive").checked && page === "windows" && !document.hidden) {
      refreshScreen(false);
      screenTimer = setInterval(() => refreshScreen(false), 2000);
    }
  }
  $("#screenRefresh").addEventListener("click", () => refreshScreen(true));
  $("#screenLive").addEventListener("change", screenTick);
  document.addEventListener("visibilitychange", screenTick);

  // ============================================================== touchpad
  function buildPad(msg) {
    const perms = msg.permissions || {};
    const info = msg.input || {};
    const usable = perms.input && info.available;
    $("#padEmpty").hidden = !!usable;
    $("#padWrap").hidden = !usable;
    if (!usable) {
      setText($("#padEmptyText"), perms.input === false
        ? "Touchpad and keyboard are turned off in the agent's configuration."
        : "Install ydotool (and wtype for typing) on your PC and start the ydotool daemon.");
      return;
    }
    setText($("#padNote"), info.pointer ? "" : "Pointer and special keys need ydotool. Typing works with wtype.");
    const keys = $("#keys");
    if (!keys.children.length) {
      keys.replaceChildren(...KEY_BUTTONS.map(([name, label]) => el("button", {
        class: label.startsWith("@") ? "key ico" : "key", "data-ripple": "", "aria-label": name,
        ...(label.startsWith("@") ? { html: icon(label.slice(1)) } : { text: label }),
        onclick: () => { buzz(8); sendKey(name); },
      })));
    }
  }

  const mods = new Set();
  $$("#mods .mod").forEach((b) => b.addEventListener("click", () => {
    buzz(6);
    const m = b.dataset.mod;
    mods.has(m) ? mods.delete(m) : mods.add(m);
    b.classList.toggle("on", mods.has(m));
  }));
  function takeMods() { const out = [...mods]; mods.clear(); $$("#mods .mod").forEach((b) => b.classList.remove("on")); return out; }
  function sendKey(name) { act("input.key", { name, mods: takeMods() }, { quiet: false }); }
  function sendText() {
    const input = $("#typeInput");
    const text = input.value;
    if (!text) return;
    if (mods.size && text.length === 1) { sendKey(text.toLowerCase()); input.value = ""; return; }
    act("input.text", { text });
    input.value = "";
  }
  $("#typeSend").addEventListener("click", sendText);
  $("#typeInput").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); sendText(); } });

  (function wireTouchpad() {
    const pad = $("#touchpad");
    const dot = $("#tpDot");
    const pts = new Map(); // pointerId -> {x, y, sx, sy, t}
    let moved = 0, startT = 0, maxPointers = 0, holdTimer = 0, dragging_ = false;
    let pendX = 0, pendY = 0, scrollAcc = 0, lastSend = 0;

    const flush = () => {
      const dx = Math.trunc(pendX), dy = Math.trunc(pendY);
      if (!dx && !dy) return;
      pendX -= dx; pendY -= dy;
      link.fire("input.move", { dx, dy });
    };
    const flushSoon = throttle(flush, 16);

    pad.addEventListener("pointerdown", (e) => {
      pad.setPointerCapture(e.pointerId);
      pts.set(e.pointerId, { x: e.clientX, y: e.clientY, sx: e.clientX, sy: e.clientY });
      if (pts.size === 1) { moved = 0; startT = performance.now(); maxPointers = 1; scrollAcc = 0; }
      maxPointers = Math.max(maxPointers, pts.size);
      pad.classList.add("active");
      placeDot(e);
      clearTimeout(holdTimer);
      if (pts.size === 1) {
        holdTimer = setTimeout(() => {
          if (moved < 8 && pts.size === 1) { dragging_ = true; buzz(25); link.fire("input.button", { button: "left", down: true }); }
        }, 450);
      }
    });

    pad.addEventListener("pointermove", (e) => {
      const p = pts.get(e.pointerId);
      if (!p) return;
      const dx = e.clientX - p.x, dy = e.clientY - p.y;
      p.x = e.clientX; p.y = e.clientY;
      placeDot(e);
      if (pts.size === 1) {
        moved += Math.abs(dx) + Math.abs(dy);
        const speed = Math.hypot(dx, dy);
        const gain = 1.1 + Math.min(speed / 14, 1.8); // gentle acceleration
        pendX += dx * gain; pendY += dy * gain;
        flushSoon();
      } else if (pts.size >= 2) {
        moved += Math.abs(dx) + Math.abs(dy);
        scrollAcc += dy / 14;
        const step = Math.trunc(scrollAcc);
        if (step) { scrollAcc -= step; if (performance.now() - lastSend > 30) { lastSend = performance.now(); link.fire("input.scroll", { amount: step }); } }
      }
    });

    const end = (e) => {
      if (!pts.has(e.pointerId)) return;
      pts.delete(e.pointerId);
      clearTimeout(holdTimer);
      if (pts.size === 0) {
        flush();
        pad.classList.remove("active");
        if (dragging_) { dragging_ = false; link.fire("input.button", { button: "left", down: false }); return; }
        const dt = performance.now() - startT;
        if (e.type === "pointerup" && moved < 10 && dt < 280) {
          buzz(8);
          link.fire("input.click", { button: maxPointers >= 2 ? "right" : "left", count: 1 });
        }
      }
    };
    pad.addEventListener("pointerup", end);
    pad.addEventListener("pointercancel", end);
    pad.addEventListener("contextmenu", (e) => e.preventDefault());

    function placeDot(e) {
      const r = pad.getBoundingClientRect();
      dot.style.left = `${e.clientX - r.left}px`; dot.style.top = `${e.clientY - r.top}px`;
    }

    [["btnLeft", "left"], ["btnMiddle", "middle"], ["btnRight", "right"]].forEach(([id, button]) => {
      const b = $(`#${id}`);
      b.addEventListener("pointerdown", (e) => { b.setPointerCapture(e.pointerId); buzz(8); link.fire("input.button", { button, down: true }); });
      const up = () => link.fire("input.button", { button, down: false });
      b.addEventListener("pointerup", up);
      b.addEventListener("pointercancel", up);
    });
  })();

  // ============================================================== sending
  $("#pickFile").addEventListener("click", () => $("#fileInput").click());
  $("#fileInput").addEventListener("change", (e) => {
    for (const file of e.target.files) uploadFile(file);
    e.target.value = "";
  });
  function uploadFile(file) {
    const bar = el("i");
    const label = el("span", { text: `${file.name} · ${fmtBytes(file.size)}` });
    const row = el("div", { class: "up-row" }, label, el("div", { class: "bar" }, bar));
    $("#uploadList").prepend(row);
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", "/api/upload");
    xhr.setRequestHeader("Authorization", `Bearer ${getToken()}`);
    xhr.setRequestHeader("X-Filename", encodeURIComponent(file.name));
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.upload.onprogress = (ev) => { if (ev.lengthComputable) bar.style.transform = `scaleX(${Math.max(0.02, ev.loaded / ev.total)})`; };
    xhr.onload = () => {
      if (xhr.status === 200) { bar.style.transform = "scaleX(1)"; label.textContent = `Sent ${JSON.parse(xhr.responseText).name}`; toast("File sent to your PC"); }
      else { let msg = "Upload failed"; try { msg = JSON.parse(xhr.responseText).detail || msg; } catch { /* keep */ } label.textContent = `${file.name}: ${msg}`; bar.classList.add("warn"); toast(msg, true); }
      setTimeout(() => row.remove(), 6000);
    };
    xhr.onerror = () => { label.textContent = `${file.name}: connection lost`; bar.classList.add("warn"); setTimeout(() => row.remove(), 6000); };
    xhr.send(file);
  }
  $("#linkOpen").addEventListener("click", async () => {
    let url = $("#linkInput").value.trim();
    if (!url) return toast("Paste a link first", true);
    if (!/^[a-z][a-z0-9+.-]*:/i.test(url)) url = `https://${url}`;
    if (await act("link.open", { url })) { toast("Opened on your PC"); $("#linkInput").value = ""; }
  });

  // =========================================================== shortcuts
  let editing = false;
  let shortcutList = [];
  function buildShortcuts(list) {
    shortcutList = list;
    const box = $("#shortcuts");
    box.classList.toggle("editing", editing);
    const canEdit = hello && hello.permissions.edit_shortcuts;
    const tiles = list.map((s) => {
      const tile = el("button", {
        class: "tile", "data-ripple": "",
        onclick: async (e) => {
          if (editing) return;
          buzz(); const t = e.currentTarget; t.classList.remove("flash"); void t.offsetWidth; t.classList.add("flash");
          if (await act("shortcut.run", { id: s.id })) toast(`${s.label} launched`);
        },
      }, el("span", { "data-icon": s.icon }), el("span", { text: s.label }));
      if (canEdit) {
        tile.append(el("span", { class: "del", role: "button", "aria-label": `Delete ${s.label}`, html: icon("x"),
          onclick: async (e) => { e.stopPropagation(); if (editing && (await act("shortcut.delete", { id: s.id }))) toast("Shortcut removed"); } }));
      }
      return tile;
    });
    if (canEdit && editing) {
      tiles.push(el("button", { class: "tile add", "data-ripple": "", onclick: openSheet }, el("span", { "data-icon": "plus" }), el("span", { text: "Add" })));
    }
    if (!tiles.length) tiles.push(el("p", { class: "muted small", text: "No shortcuts configured." }));
    box.replaceChildren(...tiles);
    hydrateIcons(box);
    $("#shortcutsHint").hidden = !!canEdit;
  }
  link.on("shortcuts", (msg) => buildShortcuts(msg.shortcuts || []));
  $("#shortcutsEdit").addEventListener("click", () => {
    editing = !editing;
    $("#shortcutsEdit").textContent = editing ? "Done" : "Edit";
    buildShortcuts(shortcutList);
  });
  const sheet = $("#sheet");
  $("#scIcon").replaceChildren(...["bolt", "terminal", "globe", "folder", "camera", "music", "code", "mail", "game", "star", "bell", "lock", "monitor", "layers", "sun", "moon"]
    .filter((n) => SHORTCUT_ICONS.includes(n)).map((n) => el("option", { value: n, text: n })));
  function openSheet() { $("#scLabel").value = ""; $("#scCommand").value = ""; setText($("#scError"), ""); sheet.hidden = false; $("#scLabel").focus(); }
  $("#scCancel").addEventListener("click", () => { sheet.hidden = true; });
  $("#scSave").addEventListener("click", async () => {
    const label = $("#scLabel").value.trim(), command = $("#scCommand").value.trim();
    if (!label || !command) return setText($("#scError"), "Label and command are required");
    const id = label.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "").slice(0, 24) || "shortcut";
    try {
      await link.action("shortcut.save", { id: `${id}-${Math.random().toString(36).slice(2, 6)}`, label, command, icon: $("#scIcon").value });
      sheet.hidden = true; toast("Shortcut saved");
    } catch (err) { setText($("#scError"), err.message); }
  });

  // ============================================================= security
  function renderSecurity(msg) {
    const line = $("#secLine");
    if (msg.tls) {
      setText(line, nativeApp ? "Encrypted (TLS). This app only trusts the certificate you approved." : "Encrypted (TLS) with a self-signed certificate.");
      line.classList.remove("warn");
    } else {
      setText(line, "Not encrypted (plain HTTP). Use only on a network you trust.");
      line.classList.add("warn");
    }
    $("#permList").replaceChildren(...Object.entries(PERM_LABELS).map(([k, label]) =>
      el("li", { class: msg.permissions[k] ? "on" : "" }, el("i"), el("span", { text: label }))));
  }

  // =============================================================== alerts
  const alerts = JSON.parse(store.get("alerts", "{}"));
  const cool = { cpu: 0, mem: 0, temp: 0 };
  const over = { cpu: 0, mem: 0, temp: 0 };
  [["alertCpu", "cpu"], ["alertMem", "mem"], ["alertTemp", "temp"]].forEach(([id, key]) => {
    const input = $(`#${id}`);
    setRange(input, alerts[key] || 0);
    setText($(`#${id}Val`), alerts[key] ? `${alerts[key]}${key === "temp" ? "°C" : "%"}` : "off");
    input.addEventListener("input", () => {
      const v = Number(input.value); setRange(input, v); alerts[key] = v;
      setText($(`#${id}Val`), v ? `${v}${key === "temp" ? "°C" : "%"}` : "off");
      store.set("alerts", JSON.stringify(alerts));
    });
  });
  function checkAlerts(sys) {
    if (!sys || !sys.cpu) return;
    const values = { cpu: sys.cpu.percent, mem: sys.memory.percent, temp: sys.cpu.temp ?? 0 };
    const names = { cpu: "CPU", mem: "Memory", temp: "Temperature" };
    for (const key of Object.keys(values)) {
      const limit = alerts[key];
      if (!limit) { over[key] = 0; continue; }
      over[key] = values[key] > limit ? over[key] + 1 : 0;
      if (over[key] >= 4 && Date.now() - cool[key] > 90000) {
        cool[key] = Date.now();
        toast(`${names[key]} is at ${Math.round(values[key])}${key === "temp" ? "°C" : "%"}`, true);
        try { navigator.vibrate && navigator.userActivation?.hasBeenActive && navigator.vibrate([120, 80, 120]); } catch { /* ignore */ }
      }
    }
  }

  // ================================================================= dim
  let dimMinutes = Number(store.get("dim", "0"));
  let lastTouch = Date.now();
  const dim = $("#dim");
  const wake = () => { lastTouch = Date.now(); };
  ["pointerdown", "keydown", "touchstart"].forEach((ev) => document.addEventListener(ev, wake, { passive: true, capture: true }));
  dim.addEventListener("pointerdown", (e) => { e.stopPropagation(); dim.hidden = true; wake(); });
  setInterval(() => {
    if (dimMinutes && dim.hidden && Date.now() - lastTouch > dimMinutes * 60000) dim.hidden = false;
  }, 5000);
  $$("#dimSeg button").forEach((b) => {
    b.classList.toggle("on", Number(b.dataset.dim) === dimMinutes);
    b.addEventListener("click", () => {
      dimMinutes = Number(b.dataset.dim); store.set("dim", String(dimMinutes));
      $$("#dimSeg button").forEach((x) => x.classList.toggle("on", x === b));
    });
  });

  // ============================================================== state
  function onState(s) {
    renderNotes(s.notifications);
    renderApps(s.audio);
    if (s.system && s.system.processes) renderProcs(s.system.processes);
    checkAlerts(s.system);
  }

  hydrateIcons(document);
  return { onHello, onState, onNotify };
}
