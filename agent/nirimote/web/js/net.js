// WebSocket link to the agent: auth handshake, reconnect with backoff, request/ack.

const TOKEN_KEY = "nm.token";

// Inside the Android app the token lives in the app's private storage (it survives
// changes of the local relay port). In a normal browser it lives in localStorage.
const bridge = window.NiriMoteApp && window.NiriMoteApp.getToken ? window.NiriMoteApp : null;
export const getToken = () => (bridge ? bridge.getToken() : localStorage.getItem(TOKEN_KEY)) || null;
export const setToken = (token) => (bridge ? bridge.setToken(token) : localStorage.setItem(TOKEN_KEY, token));
export const clearToken = () => (bridge ? bridge.clearToken() : localStorage.removeItem(TOKEN_KEY));

export async function pair(code, name) {
  const res = await fetch("/api/pair", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code, name }),
  });
  if (res.status === 401) throw new Error("Wrong code. Check the 6 digits on your PC.");
  if (res.status === 403) throw new Error("Pairing is closed. Run  nirimote code  on your PC first.");
  if (res.status === 429) {
    const wait = Number(res.headers.get("Retry-After") || 0);
    throw new Error(`Too many wrong codes. Wait ${wait >= 60 ? Math.ceil(wait / 60) + " min" : wait + " s"} and run  nirimote code  again.`);
  }
  if (!res.ok) throw new Error("Pairing failed");
  return res.json();
}

export async function api(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: { ...(options.headers || {}), Authorization: `Bearer ${getToken()}` },
  });
  if (res.status === 401) throw Object.assign(new Error("unauthorized"), { code: 401 });
  return res;
}

export class Link {
  constructor() {
    this.handlers = {};
    this.ws = null;
    this.status = "offline";
    this.retry = 0;
    this.timers = { ping: 0, stale: 0, reconnect: 0 };
    this.lastMessage = 0;
    this.pending = new Map();
    this.seq = 0;
    this.stopped = true;
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden && !this.stopped && this.status !== "online") this.connectNow();
    });
  }

  on(event, fn) { (this.handlers[event] ||= []).push(fn); return this; }
  emit(event, data) { (this.handlers[event] || []).forEach((fn) => fn(data)); }

  setStatus(status) {
    if (this.status === status) return;
    this.status = status;
    this.emit("status", status);
  }

  start() { this.stopped = false; this.connectNow(); }

  stop() {
    this.stopped = true;
    clearTimeout(this.timers.reconnect);
    this.teardown();
    this.setStatus("offline");
  }

  teardown() {
    clearInterval(this.timers.ping);
    clearInterval(this.timers.stale);
    if (this.ws) {
      this.ws.onopen = this.ws.onmessage = this.ws.onclose = this.ws.onerror = null;
      try { this.ws.close(); } catch { /* already closed */ }
      this.ws = null;
    }
    for (const { reject, timer } of this.pending.values()) { clearTimeout(timer); reject(new Error("disconnected")); }
    this.pending.clear();
  }

  connectNow() {
    clearTimeout(this.timers.reconnect);
    this.teardown();
    this.setStatus("connecting");
    const proto = location.protocol === "https:" ? "wss" : "ws";
    let ws;
    try { ws = new WebSocket(`${proto}://${location.host}/ws`); } catch { return this.scheduleReconnect(); }
    this.ws = ws;
    ws.onopen = () => ws.send(JSON.stringify({ t: "auth", token: getToken() }));
    ws.onmessage = (event) => this.onMessage(event);
    ws.onclose = (event) => {
      if (event.code === 4001) { this.stop(); this.emit("unauthorized"); return; }
      this.teardown();
      this.setStatus("offline");
      this.scheduleReconnect();
    };
    ws.onerror = () => { /* onclose follows */ };
  }

  scheduleReconnect() {
    if (this.stopped) return;
    const delay = Math.min(500 * 2 ** this.retry, 5000);
    this.retry++;
    this.timers.reconnect = setTimeout(() => this.connectNow(), delay);
  }

  onMessage(event) {
    let msg;
    try { msg = JSON.parse(event.data); } catch { return; }
    this.lastMessage = performance.now();
    switch (msg.t) {
      case "hello":
        this.retry = 0;
        this.setStatus("online");
        this.timers.ping = setInterval(() => this.rawSend({ t: "ping" }), 15000);
        this.timers.stale = setInterval(() => {
          if (performance.now() - this.lastMessage > 7000) this.connectNow();
        }, 3000);
        this.emit("hello", msg);
        break;
      case "state": this.emit("state", msg); break;
      case "notify": this.emit("notify", msg); break;
      case "shortcuts": this.emit("shortcuts", msg); break;
      case "ack": {
        const p = this.pending.get(msg.id);
        if (p) { clearTimeout(p.timer); this.pending.delete(msg.id); msg.ok ? p.resolve(msg) : p.reject(new Error(msg.error || "failed")); }
        break;
      }
      default: break;
    }
  }

  rawSend(obj) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) { this.ws.send(JSON.stringify(obj)); return true; }
    return false;
  }

  // Send an action and wait for the agent's acknowledgement.
  action(name, args = {}) {
    return new Promise((resolve, reject) => {
      const id = ++this.seq;
      if (!this.rawSend({ t: "action", id, name, args })) return reject(new Error("Not connected"));
      const timer = setTimeout(() => { this.pending.delete(id); reject(new Error("Timed out")); }, 5000);
      this.pending.set(id, { resolve, reject, timer });
    });
  }

  // Fire-and-forget for high-rate controls such as sliders.
  fire(name, args = {}) { this.rawSend({ t: "action", id: 0, name, args }); }
}
