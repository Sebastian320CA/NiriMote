export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
export const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi);

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key === "html") node.innerHTML = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (value !== undefined && value !== null) node.setAttribute(key, value);
  }
  for (const child of children.flat()) if (child) node.append(child);
  return node;
}

export function setText(node, text) {
  if (node && node.textContent !== text) node.textContent = text;
}

export function fmtBytes(n, digits = 1) {
  if (!Number.isFinite(n)) return "--";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
  return `${n >= 100 || i === 0 ? Math.round(n) : n.toFixed(digits)} ${units[i]}`;
}

export const fmtRate = (n) => `${fmtBytes(n)}/s`;

export function fmtTime(sec) {
  sec = Math.max(0, Math.floor(sec || 0));
  const m = Math.floor(sec / 60), s = sec % 60;
  return `${m}:${String(s).padStart(2, "0")}`;
}

export function fmtUptime(sec) {
  const d = Math.floor(sec / 86400), h = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60);
  return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m`;
}

export function hueOf(text) {
  let h = 0;
  for (let i = 0; i < text.length; i++) h = (h * 31 + text.charCodeAt(i)) >>> 0;
  return h % 360;
}

export function gradientFor(text) {
  const h = hueOf(text);
  return `linear-gradient(135deg, hsl(${h} 75% 58%), hsl(${(h + 48) % 360} 80% 48%))`;
}

export function setRange(input, value) {
  input.value = String(value);
  const min = Number(input.min || 0), max = Number(input.max || 100);
  input.style.setProperty("--p", `${((value - min) / (max - min)) * 100}%`);
}

let toastTimer = 0;
export function toast(message, bad = false) {
  const node = $("#toast");
  node.textContent = message;
  node.classList.toggle("bad", bad);
  node.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.classList.remove("show"), 2200);
}

export function buzz(ms = 12) {
  try { if (navigator.vibrate && (!navigator.userActivation || navigator.userActivation.hasBeenActive)) navigator.vibrate(ms); } catch { /* not supported */ }
}

// Material-style ripple on any element with [data-ripple].
export function installRipples() {
  document.addEventListener("pointerdown", (event) => {
    const target = event.target.closest("[data-ripple]");
    if (!target) return;
    const rect = target.getBoundingClientRect();
    const size = Math.max(rect.width, rect.height) * 2;
    const dot = document.createElement("i");
    dot.className = "ripple";
    dot.style.cssText = `width:${size}px;height:${size}px;left:${event.clientX - rect.left - size / 2}px;top:${event.clientY - rect.top - size / 2}px`;
    target.append(dot);
    dot.addEventListener("animationend", () => dot.remove());
  }, { passive: true });
}

export function throttle(fn, ms) {
  let last = 0, timer = 0, pending;
  return (...args) => {
    pending = args;
    const wait = ms - (performance.now() - last);
    if (wait <= 0) { last = performance.now(); fn(...pending); }
    else if (!timer) {
      timer = setTimeout(() => { timer = 0; last = performance.now(); fn(...pending); }, wait);
    }
  };
}
