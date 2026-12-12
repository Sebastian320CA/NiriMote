// Turns agent state into DOM updates and wires the interactive controls.
import { icon, hydrateIcons } from "./icons.js";
import { Chart } from "./charts.js";
import { api } from "./net.js";
import {
  $, $$, el, setText, fmtBytes, fmtRate, fmtTime, fmtUptime, gradientFor, setRange, toast, buzz, throttle,
} from "./util.js";

const RING_C = 326.7; // circumference of r=52

const NIRI_TILES = [
  ["toggle-overview", "Overview", "grid"],
  ["screenshot", "Screenshot", "camera"],
  ["maximize-column", "Maximize", "maximize"],
  ["fullscreen-window", "Fullscreen", "expand"],
  ["toggle-window-floating", "Float", "layers"],
  ["power-off-monitors", "Screen off", "monitor-off"],
];

const POWER_META = {
  lock: ["Lock", "lock", false],
  suspend: ["Sleep", "moon", true],
  reboot: ["Reboot", "refresh", true],
  poweroff: ["Power off", "power", true],
  logout: ["Log out", "logout", true],
};

export function createRenderer(link) {
  const colors = { a1: "#7c5cff", a2: "#22d3ee", a3: "#ff5fa2" };
  const refreshColors = () => {
    const cs = getComputedStyle(document.documentElement);
    for (const k of Object.keys(colors)) colors[k] = cs.getPropertyValue(`--${k}`).trim() || colors[k];
  };
  const series = (k) => ({ color: () => colors[k] });

  const charts = {
    cpu: new Chart($("#chartCpu"), { series: [series("a1")], max: 100 }),
    mem: new Chart($("#chartMem"), { series: [series("a3")], max: 100 }),
    net: new Chart($("#chartNet"), { series: [series("a2"), series("a3")], minAuto: 100 * 1024 }),
    homeNet: new Chart($("#homeNet"), { series: [series("a2"), series("a3")], minAuto: 100 * 1024 }),
  };

  const dragging = new Set(); // sliders the user is currently touching
  const recent = new Map(); // control -> timestamp of last local change (suppresses jitter)
  let hello = null;
  let last = null;
  let mediaClock = { pos: 0, len: 0, playing: false, at: 0 };
  let artUrl = null;
  let artKey = "";
  let niriSig = "";
  let armedClose = null;

  // ---------- helpers ----------
  async function act(name, args = {}, { quiet = false } = {}) {
    try { return await link.action(name, args); }
    catch (err) { if (!quiet) toast(err.message || "Action failed", true); return null; }
  }

  function setRing(root, pct, sub) {
    const arc = $(".arc", root);
    const value = Math.max(0, Math.min(100, pct));
    arc.style.strokeDashoffset = String(RING_C * (1 - value / 100));
    setText($("b", root), String(Math.round(value)));
    if (sub !== undefined) setText($("[data-sub]", root), sub);
  }

  const gb = (n) => (n / 1024 ** 3).toFixed(1);

  // ---------- hello ----------
  function onHello(msg) {
    hello = msg;
    setText($("#hostname"), msg.host || "");
    $("#demo-badge").hidden = !msg.demo;
    document.body.classList.toggle("demo", !!msg.demo);
    const h = msg.history || [];
    charts.cpu.load([h.map((x) => x.cpu)]);
    charts.mem.load([h.map((x) => x.mem)]);
    charts.net.load([h.map((x) => x.down), h.map((x) => x.up)]);
    charts.homeNet.load([h.map((x) => x.down), h.map((x) => x.up)]);
    buildShortcuts(msg.shortcuts || []);
    buildPower(msg.power || { enabled: false, actions: [] });
    $("#clipCard").hidden = !msg.clipboard;
    setText($("#aboutText"), `NiriMote agent ${msg.version} on ${msg.host}${msg.demo ? " (demo mode, simulated data)" : ""}. Paired as "${msg.device}".`);
    buildNiriTiles();
  }

  // ---------- state ----------
  function onState(s) {
    last = s;
    const sys = s.system;
    if (sys && sys.cpu) renderSystem(sys);
    renderAudio(s.audio);
    renderMedia(s.media);
    renderNiri(s.niri);
    renderBrightness(s.brightness);
    renderMissing(s);
  }

  function renderSystem(sys) {
    const cpu = sys.cpu, mem = sys.memory;
    setRing($('[data-ring="cpu"]'), cpu.percent, cpu.temp != null ? `${cpu.temp}°C` : `${sys.cpu.cores.length} cores`);
    setRing($('[data-ring="mem"]'), mem.percent, `${gb(mem.used)} / ${gb(mem.total)} GB`);

    const gpuRing = $('[data-ring="gpu"]');
    if (sys.gpu) {
      $(".ring-label", gpuRing).textContent = "GPU";
      $(".arc", gpuRing).setAttribute("stroke", "url(#gradGpu)");
      gpuRing.classList.remove("na");
      setRing(gpuRing, sys.gpu.load, sys.gpu.temp != null ? `${Math.round(sys.gpu.temp)}°C` : "");
    } else if (sys.disks && sys.disks.length) {
      const d = sys.disks[0];
      $(".ring-label", gpuRing).textContent = "Disk";
      $(".arc", gpuRing).setAttribute("stroke", "url(#gradDisk)");
      setRing(gpuRing, d.percent, `${gb(d.used)} / ${gb(d.total)} GB`);
    }

    // Network + charts
    setText($("#homeDown"), fmtRate(sys.net.down));
    setText($("#homeUp"), fmtRate(sys.net.up));
    setText($("#sysDown"), fmtRate(sys.net.down));
    setText($("#sysUp"), fmtRate(sys.net.up));
    charts.cpu.push([cpu.percent]);
    charts.mem.push([mem.percent]);
    charts.net.push([sys.net.down, sys.net.up]);
    charts.homeNet.push([sys.net.down, sys.net.up]);

    // System page
    setText($("#sysOs"), sys.host.os);
    setText($("#sysCpu"), `${Math.round(cpu.percent)}%`);
    setText($("#sysTemp"), cpu.temp != null ? `${cpu.temp}°C · load ${cpu.load[0]}` : `load ${cpu.load[0]}`);
    setText($("#sysCpuModel"), sys.host.cpu_model);
    setText($("#sysMem"), `${Math.round(mem.percent)}%`);
    setText($("#sysMemDetail"), `${gb(mem.used)} of ${gb(mem.total)} GB`);

    const coreBox = $("#cores");
    if (coreBox.children.length !== cpu.cores.length) {
      coreBox.style.gridTemplateColumns = `repeat(${Math.min(cpu.cores.length, 16)}, 1fr)`;
      coreBox.replaceChildren(...cpu.cores.map(() => el("div", { class: "core" }, el("i"))));
    }
    cpu.cores.forEach((v, i) => { coreBox.children[i].firstChild.style.transform = `scaleY(${Math.max(0.03, v / 100)})`; });

    const gpuCard = $("#gpuCard");
    gpuCard.hidden = !sys.gpu;
    if (sys.gpu) {
      setText($("#gpuName"), sys.gpu.name || "GPU");
      setText($("#gpuLoad"), `${Math.round(sys.gpu.load)}%`);
      setText($("#gpuTemp"), sys.gpu.temp != null ? `${Math.round(sys.gpu.temp)}°C` : "");
      $("#gpuBar").style.transform = `scaleX(${Math.max(0.01, sys.gpu.load / 100)})`;
      setText($("#gpuMem"), sys.gpu.mem_total ? `VRAM ${gb(sys.gpu.mem_used)} / ${gb(sys.gpu.mem_total)} GB` : "");
    }

    const disks = $("#disks");
    if (disks.children.length !== sys.disks.length) {
      disks.replaceChildren(...sys.disks.map(() => el("div", {},
        el("div", { class: "disk-head" }, el("span"), el("span")), el("div", { class: "bar" }, el("i")))));
    }
    sys.disks.forEach((d, i) => {
      const row = disks.children[i];
      setText(row.children[0].children[0], d.mount);
      setText(row.children[0].children[1], `${gb(d.used)} / ${gb(d.total)} GB · ${Math.round(d.percent)}%`);
      const bar = row.children[1].firstChild;
      bar.style.transform = `scaleX(${Math.max(0.01, d.percent / 100)})`;
      bar.classList.toggle("warn", d.percent > 88);
    });

    const procs = $("#procs");
    procs.replaceChildren(...sys.processes.map((p) => el("li", {},
      el("span", { class: "nm", text: p.name }),
      el("span", { class: "cpu", text: `${p.cpu.toFixed(1)}%` }),
      el("span", { class: "mem", text: `${p.mem.toFixed(1)}% RAM` }))));
    setText($("#hostLine"), `${sys.host.name} · up ${fmtUptime(sys.host.uptime)}${sys.battery ? ` · battery ${sys.battery.percent}%` : ""}`);
  }

  // ---------- audio ----------
  function setVolumeUI(kind, data) {
    const key = `vol-${kind}`;
    if (dragging.has(key) || performance.now() - (recent.get(key) || 0) < 700) return;
    $$(`[data-volume="${kind}"]`).forEach((input) => {
      setRange(input, Math.round(data.volume * 100));
      const num = input.parentElement.querySelector(".vol-num");
      if (num) setText(num, String(Math.round(data.volume * 100)));
    });
    $$(`[data-mute="${kind}"]`).forEach((btn) => {
      const name = kind === "out" ? (data.muted ? "volume-off" : "volume") : (data.muted ? "mic-off" : "mic");
      btn.dataset.icon = name;
      btn.classList.toggle("off", data.muted);
    });
    hydrateIcons(document);
  }

  function renderAudio(audio) {
    const ok = audio && audio.available && audio.output;
    $("#homeVolume").hidden = !ok;
    $("#micRow").hidden = !(audio && audio.input);
    if (!ok) return;
    setVolumeUI("out", audio.output);
    if (audio.input) setVolumeUI("in", audio.input);
  }

  // ---------- media ----------
  async function loadArt(art) {
    if (!art) return null;
    if (!art.startsWith("/api/")) return art;
    if (artKey === art) return artUrl;
    try {
      const res = await api(art);
      if (!res.ok) return null;
      const url = URL.createObjectURL(await res.blob());
      if (artUrl && artUrl.startsWith("blob:")) URL.revokeObjectURL(artUrl);
      artKey = art; artUrl = url;
      return url;
    } catch { return null; }
  }

  let mediaTrack = "";
  function renderMedia(m) {
    const card = $("#media");
    if (!m || !m.available || !m.active) {
      card.classList.remove("playing");
      card.classList.add("idle");
      mediaClock.playing = false;
      setText($("#mediaTitle"), m && m.available === false ? "playerctl not found" : "Nothing playing");
      setText($("#mediaArtist"), m && m.available === false ? "Install playerctl to see your music" : "Start a player on your PC");
      $("#mediaArt").style.backgroundImage = "";
      $("#mediaBg").style.backgroundImage = "";
      setText($("#mediaInitial"), "♪");
      setIcon($("#mediaPlay"), "play");
      return;
    }
    card.classList.remove("idle");
    const playing = m.status === "playing";
    card.classList.toggle("playing", playing);
    setIcon($("#mediaPlay"), playing ? "pause" : "play");
    setText($("#mediaTitle"), m.title || "Unknown title");
    setText($("#mediaArtist"), [m.artist, m.album].filter(Boolean).join(" · ") || m.player);
    mediaClock = { pos: m.position, len: m.length, playing, at: performance.now() };

    const trackId = `${m.title}|${m.artist}|${m.art}`;
    if (trackId !== mediaTrack) {
      mediaTrack = trackId;
      const seed = m.title || m.player;
      $("#mediaArt").style.background = gradientFor(seed);
      setText($("#mediaInitial"), (m.title || "♪").trim().charAt(0).toUpperCase() || "♪");
      $("#mediaBg").style.backgroundImage = "";
      loadArt(m.art).then((url) => {
        if (trackId !== mediaTrack || !url) return;
        $("#mediaArt").style.background = `center / cover url("${url}")`;
        $("#mediaBg").style.backgroundImage = `url("${url}")`;
        setText($("#mediaInitial"), "");
      });
    }
    updateProgress(true);
  }

  function setIcon(node, name) { if (node.dataset.icon !== name) { node.dataset.icon = name; hydrateIcons(document); } }

  function updateProgress(force = false) {
    if (dragging.has("seek")) return;
    const { pos, len, playing, at } = mediaClock;
    const now = playing ? Math.min(pos + (performance.now() - at) / 1000, len || Infinity) : pos;
    setText($("#mediaPos"), fmtTime(now));
    setText($("#mediaLen"), fmtTime(len));
    if (force || playing) setRange($("#mediaSeek"), len ? Math.round((now / len) * 1000) : 0);
  }

  // ---------- niri ----------
  function renderNiri(n) {
    const ok = n && n.available;
    $("#niriEmpty").hidden = !!ok;
    $("#niriWrap").hidden = !ok;
    if (!ok) return;
    const sig = JSON.stringify([n.workspaces.map((w) => [w.id, w.idx, w.focused, w.urgent, w.name]),
      n.windows.map((w) => [w.id, w.title, w.focused, w.workspace_id])]);
    if (sig === niriSig) return;
    niriSig = sig;
    armedClose = null;

    const outputs = new Set(n.workspaces.map((w) => w.output));
    const counts = {};
    n.windows.forEach((w) => { counts[w.workspace_id] = (counts[w.workspace_id] || 0) + 1; });

    $("#wsStrip").replaceChildren(...n.workspaces.map((w, i) => {
      const chip = el("button", {
        class: `ws-chip${w.focused ? " on" : ""}${w.urgent ? " urgent" : ""}`, style: `--i:${i}`, "data-ripple": "",
        "aria-label": `Workspace ${w.name || w.idx}`,
        onclick: () => { buzz(); act("niri.focus_workspace", { idx: w.idx }); },
      }, el("span", { text: w.name ? w.name.slice(0, 5) : String(w.idx) }),
      el("small", { text: outputs.size > 1 ? (w.output || "") : `${counts[w.id] || 0} win` }));
      return chip;
    }));

    const list = $("#winList");
    const byWs = new Map();
    n.windows.forEach((w) => { if (!byWs.has(w.workspace_id)) byWs.set(w.workspace_id, []); byWs.get(w.workspace_id).push(w); });
    const nodes = [];
    let idx = 0;
    for (const ws of n.workspaces) {
      const wins = byWs.get(ws.id) || [];
      if (!wins.length) continue;
      nodes.push(el("div", { class: "win-group", text: `Workspace ${ws.name || ws.idx}${outputs.size > 1 ? ` · ${ws.output}` : ""}` }));
      for (const w of wins) nodes.push(windowCard(w, idx++));
    }
    if (!nodes.length) nodes.push(el("p", { class: "muted small", text: "No windows open." }));
    list.replaceChildren(...nodes);
    hydrateIcons(list);
  }

  function windowCard(w, i) {
    const name = w.app_id || w.title || "?";
    const close = el("button", { class: "x", "aria-label": "Close window", html: icon("x"),
      onclick: (e) => {
        e.stopPropagation();
        if (armedClose === w.id) { armedClose = null; buzz(30); act("niri.close_window", { id: w.id }); return; }
        armedClose = w.id;
        close.classList.add("armed"); close.textContent = "Close?";
        setTimeout(() => { if (armedClose === w.id) { armedClose = null; close.classList.remove("armed"); close.innerHTML = icon("x"); } }, 2500);
      } });
    return el("div", { class: `win${w.focused ? " focused" : ""}`, style: `--i:${i}`, onclick: () => { buzz(); act("niri.focus_window", { id: w.id }); } },
      el("div", { class: "avatar", style: `background:${gradientFor(name)}`, text: name.replace(/^org\.|^com\./, "").charAt(0) }),
      el("div", { class: "info" }, el("div", { class: "t", text: w.title || "(untitled)" }), el("div", { class: "a", text: w.app_id + (w.floating ? " · floating" : "") })),
      close);
  }

  function buildNiriTiles() {
    const box = $("#niriActions");
    if (box.children.length) return;
    box.replaceChildren(...NIRI_TILES.map(([name, label, ic]) => el("button", {
      class: "tile", "data-ripple": "", onclick: (e) => { buzz(); flash(e.currentTarget); act("niri.action", { name }); },
    }, el("span", { "data-icon": ic }), el("span", { text: label }))));
    hydrateIcons(box);
  }

  // ---------- brightness / shortcuts / power / clipboard ----------
  function renderBrightness(b) {
    const ok = b && b.available;
    $("#brightCard").hidden = !ok;
    if (!ok || dragging.has("bright") || performance.now() - (recent.get("bright") || 0) < 700) return;
    setRange($("#brightness"), b.percent);
    setText($("#brightNum"), String(b.percent));
  }

  function flash(node) { node.classList.remove("flash"); void node.offsetWidth; node.classList.add("flash"); }

  function buildShortcuts(list) {
    const box = $("#shortcuts");
    if (!list.length) { box.replaceChildren(el("p", { class: "muted small", text: "No shortcuts configured." })); return; }
    box.replaceChildren(...list.map((s) => el("button", {
      class: "tile", "data-ripple": "",
      onclick: async (e) => {
        const tile = e.currentTarget; buzz(); flash(tile);
        const res = await act("shortcut.run", { id: s.id });
        if (res) toast(`${s.label} launched`);
      },
    }, el("span", { "data-icon": s.icon }), el("span", { text: s.label }))));
    hydrateIcons(box);
  }

  function buildPower(power) {
    $("#powerCard").hidden = !power.enabled || !power.actions.length;
    const box = $("#powerTiles");
    box.replaceChildren(...power.actions.filter((a) => POWER_META[a]).map((name) => {
      const [label, ic, hold] = POWER_META[name];
      const tile = el("button", { class: `tile${hold ? " hold danger" : ""}`, "data-ripple": "" },
        el("span", { "data-icon": ic }), el("span", { text: label }));
      let timer = 0;
      const fire = async () => {
        buzz(40); tile.classList.remove("holding");
        const res = await act("power.run", { name, confirm: true });
        if (res) toast(`${label}…`);
      };
      if (hold) {
        const start = () => { tile.classList.add("holding"); timer = setTimeout(fire, 1100); };
        const stop = () => { clearTimeout(timer); tile.classList.remove("holding"); };
        tile.addEventListener("pointerdown", start);
        ["pointerup", "pointerleave", "pointercancel"].forEach((ev) => tile.addEventListener(ev, stop));
        tile.addEventListener("contextmenu", (e) => e.preventDefault());
      } else {
        tile.addEventListener("click", () => { buzz(); flash(tile); fire(); });
      }
      return tile;
    }));
    hydrateIcons(box);
  }

  function renderMissing(s) {
    const missing = [];
    if (!s.audio || !s.audio.available) missing.push("audio (wpctl)");
    if (!s.media || !s.media.available) missing.push("media (playerctl)");
    if (!s.niri || !s.niri.available) missing.push("niri");
    let note = $("#missing");
    if (!note) { note = el("p", { class: "muted small", id: "missing", style: "grid-column:1/-1;padding:0 6px" }); $('[data-page="control"]').append(note); }
    setText(note, missing.length ? `Not available on this PC: ${missing.join(", ")}.` : "");
  }

  // ---------- controls wiring ----------
  function wireControls() {
    const sendVolume = {
      out: throttle((v) => link.fire("audio.volume", { value: v / 100 }), 70),
      in: throttle((v) => link.fire("audio.volume", { value: v / 100, input: true }), 70),
    };
    $$("[data-volume]").forEach((input) => {
      const kind = input.dataset.volume;
      const key = `vol-${kind}`;
      input.addEventListener("pointerdown", () => dragging.add(key));
      ["pointerup", "pointercancel"].forEach((ev) => input.addEventListener(ev, () => { dragging.delete(key); recent.set(key, performance.now()); }));
      input.addEventListener("input", () => {
        const v = Number(input.value);
        recent.set(key, performance.now());
        $$(`[data-volume="${kind}"]`).forEach((other) => {
          setRange(other, v);
          const num = other.parentElement.querySelector(".vol-num");
          if (num) setText(num, String(v));
        });
        sendVolume[kind](v);
      });
    });
    $$("[data-mute]").forEach((btn) => btn.addEventListener("click", () => {
      buzz();
      act("audio.mute", { input: btn.dataset.mute === "in" }, { quiet: true });
    }));

    $$("[data-media]").forEach((btn) => btn.addEventListener("click", () => { buzz(); act("media.command", { name: btn.dataset.media }, { quiet: true }); }));
    const seek = $("#mediaSeek");
    seek.addEventListener("pointerdown", () => dragging.add("seek"));
    seek.addEventListener("input", () => {
      setRange(seek, Number(seek.value));
      setText($("#mediaPos"), fmtTime((Number(seek.value) / 1000) * mediaClock.len));
    });
    seek.addEventListener("change", () => {
      dragging.delete("seek");
      const seconds = (Number(seek.value) / 1000) * mediaClock.len;
      mediaClock = { ...mediaClock, pos: seconds, at: performance.now() };
      act("media.seek", { seconds }, { quiet: true });
    });
    ["pointerup", "pointercancel"].forEach((ev) => seek.addEventListener(ev, () => setTimeout(() => dragging.delete("seek"), 50)));

    const bright = $("#brightness");
    const sendBright = throttle((v) => link.fire("brightness.set", { percent: v }), 120);
    bright.addEventListener("pointerdown", () => dragging.add("bright"));
    ["pointerup", "pointercancel"].forEach((ev) => bright.addEventListener(ev, () => { dragging.delete("bright"); recent.set("bright", performance.now()); }));
    bright.addEventListener("input", () => { const v = Number(bright.value); setRange(bright, v); setText($("#brightNum"), String(v)); recent.set("bright", performance.now()); sendBright(v); });

    $("#clipSend").addEventListener("click", async () => {
      const text = $("#clipText").value;
      if (!text) return toast("Type something first", true);
      if (await act("clipboard.write", { text })) toast("Sent to PC clipboard");
    });
    $("#clipGet").addEventListener("click", async () => {
      const res = await act("clipboard.read");
      if (res) { $("#clipText").value = res.text || ""; toast(res.text ? "Copied from PC" : "PC clipboard is empty"); }
    });
  }

  // Called every animation frame by the scheduler.
  let acc = 0, lastFrame = performance.now();
  function frame(now) {
    const dt = now - lastFrame;
    lastFrame = now;
    for (const chart of Object.values(charts)) chart.draw(dt);
    acc += dt;
    if (acc > 250) { acc = 0; updateProgress(); }
  }

  function setQuality(lite) {
    for (const chart of Object.values(charts)) chart.setQuality(lite ? 1.25 : 2);
  }

  wireControls();
  hydrateIcons(document);

  return { onHello, onState, frame, refreshColors, setQuality, get last() { return last; }, get hello() { return hello; } };
}
