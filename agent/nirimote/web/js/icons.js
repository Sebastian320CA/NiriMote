// Hand-drawn 24x24 line icons (original artwork for NiriMote).
const P = {
  home: "M3 11l9-8 9 8v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
  activity: "M3 12h4l3-8 4 16 3-8h4",
  windows: "M3 5h8v14H3zM13 5h8v6h-8zM13 13h8v6h-8z",
  sliders: "M4 7h9M17 7h3M4 17h3M11 17h9M15 5v4M9 15v4",
  settings: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM12 4.8a7.2 7.2 0 1 0 0 14.4 7.2 7.2 0 0 0 0-14.4zM12 2v2.8M12 19.2V22M2 12h2.8M19.2 12H22M4.9 4.9l2 2M17.1 17.1l2 2M4.9 19.1l2-2M17.1 6.9l2-2",
  play: "M7 4.8v14.4a.6.6 0 0 0 .9.5l11.6-7.2a.6.6 0 0 0 0-1L7.9 4.3a.6.6 0 0 0-.9.5z",
  pause: "M7 5h3.5v14H7zM13.5 5H17v14h-3.5z",
  next: "M6 5.5l9 6.5-9 6.5zM18 5v14",
  prev: "M18 5.5L9 12l9 6.5zM6 5v14",
  volume: "M4 9.5v5h3.5l5 4v-13l-5 4zM16 9a4.2 4.2 0 0 1 0 6M18.6 6.4a8 8 0 0 1 0 11.2",
  "volume-off": "M4 9.5v5h3.5l5 4v-13l-5 4zM16.5 9.5l5 5M21.5 9.5l-5 5",
  mic: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM6 11a6 6 0 0 0 12 0M12 17v4M9 21h6",
  "mic-off": "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM6 11a6 6 0 0 0 12 0M12 17v4M9 21h6M4 4l16 16",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8",
  camera: "M4 8h3l2-3h6l2 3h3v11H4zM12 9.5a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7z",
  grid: "M4 4h6.5v6.5H4zM13.5 4H20v6.5h-6.5zM4 13.5h6.5V20H4zM13.5 13.5H20V20h-6.5z",
  globe: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c3.2 3 3.2 15 0 18M12 3c-3.2 3-3.2 15 0 18",
  folder: "M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z",
  bolt: "M13 2L4.5 13.5H11L10 22l9-12h-6.5z",
  lock: "M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3",
  moon: "M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z",
  refresh: "M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7",
  power: "M12 3v9M6.3 6.8a8 8 0 1 0 11.4 0",
  logout: "M9 4H5v16h4M16 8l4 4-4 4M20 12H9",
  copy: "M8 8h11v12H8zM5 16V4h11",
  clipboard: "M9 4h6v3H9zM7 5.5H5V21h14V5.5h-2",
  send: "M3 11l18-8-8 18-2.5-7.5z",
  x: "M6 6l12 12M18 6L6 18",
  cpu: "M7 7h10v10H7zM10 10h4v4h-4zM9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3",
  memory: "M3 7h18v9H3zM7 7v9M11 7v9M15 7v9M19 7v9M6 16v3M10 16v3M14 16v3M18 16v3",
  disk: "M4 7c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 7v10c0 1.7 3.6 3 8 3s8-1.3 8-3V7M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3",
  wifi: "M2.5 9a14 14 0 0 1 19 0M5.5 12.5a9.5 9.5 0 0 1 13 0M8.8 16a5 5 0 0 1 6.4 0M12 19.5h.01",
  gpu: "M3 7h16v10H3zM21 10v4M8 12a2.5 2.5 0 1 0 5 0 2.5 2.5 0 0 0-5 0z",
  list: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",
  palette: "M12 3a9 9 0 1 0 0 18c1.6 0 2.2-1.1 1.6-2.1s-.2-2.3 1.4-2.3H17a4 4 0 0 0 4-4C21 7 17 3 12 3zM7.5 11h.01M10 7.5h.01M14.5 7.5h.01",
  phone: "M7 3h10v18H7zM11 18h2",
  info: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 11v5.5M12 7.8h.01",
  terminal: "M4 5h16v14H4zM7.5 10l3 2-3 2M12.5 15h4",
  music: "M9 18V5l11-2v13M9 18a3 3 0 1 1-3-3 3 3 0 0 1 3 3zM20 16a3 3 0 1 1-3-3 3 3 0 0 1 3 3z",
  code: "M8 7l-5 5 5 5M16 7l5 5-5 5M14 4l-4 16",
  mail: "M3 6h18v12H3zM3 7l9 7 9-7",
  game: "M6 9h12a3 3 0 0 1 3 3v3a3 3 0 0 1-5 2l-1-1H9l-1 1a3 3 0 0 1-5-2v-3a3 3 0 0 1 3-3zM8 11v4M6 13h4M16 12h.01M18 14h.01",
  star: "M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z",
  bell: "M6 17v-6a6 6 0 1 1 12 0v6l2 2H4zM10 21h4",
  expand: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5",
  maximize: "M5 4v16M19 4v16M9.5 12h5M9.5 12l2-2M9.5 12l2 2M14.5 12l-2-2M14.5 12l-2 2",
  layers: "M4 4h11v11H4zM9 9h11v11H9z",
  monitor: "M3 5h18v11H3zM8 20h8M12 16v4",
  "monitor-off": "M3 5h18v11H3zM8 20h8M12 16v4M3 3l18 18",
  down: "M6 9l6 6 6-6",
  pointer: "M5 3l6.5 17 2.3-7.2L21 10.5z",
  upload: "M12 16V4M7 9l5-5 5 5M4 20h16",
  shield: "M12 3l8 3v6c0 4.5-3.2 7.8-8 9-4.8-1.2-8-4.5-8-9V6zM9 12l2 2 4-4",
  trash: "M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13",
  plus: "M12 5v14M5 12h14",
  "arrow-right": "M5 12h14M13 6l6 6-6 6",
  check: "M5 12.5l4.5 4.5L19 7.5",
  "arrow-up": "M12 19V5M6 11l6-6 6 6",
  "arrow-down": "M12 5v14M6 13l6 6 6-6",
  "arrow-left": "M19 12H5M11 6l-6 6 6 6",
  backspace: "M9 5h11v14H9l-6-7zM12.5 9.5l5 5M17.5 9.5l-5 5",
};

const FILLED = new Set(["play", "pause", "next", "prev"]);

export function icon(name) {
  const d = P[name] || P.bolt;
  const fill = FILLED.has(name) ? "currentColor" : "none";
  return `<svg viewBox="0 0 24 24" fill="${fill}" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`;
}

export function hydrateIcons(root = document) {
  root.querySelectorAll("[data-icon]").forEach((el) => {
    const name = el.dataset.icon;
    if (el.dataset.iconDone === name) return;
    el.innerHTML = icon(name) + (el.dataset.keep ? el.dataset.keep : "");
    el.dataset.iconDone = name;
  });
}

export const SHORTCUT_ICONS = Object.keys(P);
