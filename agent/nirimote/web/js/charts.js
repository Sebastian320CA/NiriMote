// Lightweight smooth area/line chart on <canvas>. Scrolls smoothly between 1 Hz samples.

export class Chart {
  /**
   * @param {HTMLCanvasElement} canvas
   * @param {{series: {color: () => string}[], max?: number, minAuto?: number}} opts
   *   max: fixed upper bound (e.g. 100 for percentages). Omit to auto-scale.
   */
  constructor(canvas, opts) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.series = opts.series;
    this.fixedMax = opts.max ?? null;
    this.minAuto = opts.minAuto ?? 1;
    this.length = opts.length ?? 60;
    this.data = this.series.map(() => []);
    this.shift = 0;
    this.curMax = this.fixedMax ?? this.minAuto;
    this.dpr = 1;
    this.w = 0;
    this.h = 0;
    this.dirty = true;
    new ResizeObserver(() => this.resize()).observe(canvas);
  }

  setQuality(dprCap) { this.dprCap = dprCap; this.resize(); }

  resize() {
    const rect = this.canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    this.dpr = Math.min(window.devicePixelRatio || 1, this.dprCap || 2);
    this.w = Math.round(rect.width * this.dpr);
    this.h = Math.round(rect.height * this.dpr);
    if (this.canvas.width !== this.w) this.canvas.width = this.w;
    if (this.canvas.height !== this.h) this.canvas.height = this.h;
    this.dirty = true;
  }

  load(columns) {
    columns.forEach((col, i) => { this.data[i] = col.slice(-this.length); });
    this.dirty = true;
  }

  push(values) {
    values.forEach((v, i) => {
      const col = this.data[i];
      col.push(v);
      if (col.length > this.length) col.shift();
    });
    this.shift = 1;
    this.dirty = true;
  }

  get visible() { return this.canvas.offsetParent !== null; }

  draw(dtMs) {
    if (!this.w || !this.visible) return;
    if (this.shift <= 0 && !this.dirty) return;
    this.shift = Math.max(0, this.shift - dtMs / 1000);
    this.dirty = this.shift > 0;

    const { ctx, w, h } = this;
    ctx.clearRect(0, 0, w, h);

    let target = this.fixedMax;
    if (target === null) {
      let peak = 0;
      for (const col of this.data) for (const v of col) if (v > peak) peak = v;
      target = Math.max(this.minAuto, peak * 1.25);
      this.curMax += (target - this.curMax) * 0.12;
    } else {
      this.curMax = target;
    }

    // Grid
    ctx.lineWidth = this.dpr;
    ctx.strokeStyle = "rgba(255,255,255,0.06)";
    ctx.beginPath();
    for (let i = 1; i < 4; i++) { const y = Math.round((h * i) / 4) + 0.5; ctx.moveTo(0, y); ctx.lineTo(w, y); }
    ctx.stroke();

    const pad = 6 * this.dpr;
    const step = w / (this.length - 1);
    this.series.forEach((s, si) => {
      const col = this.data[si];
      if (col.length < 2) return;
      const offset = this.length - col.length;
      const pts = col.map((v, i) => [
        (i + offset + this.shift) * step,
        h - pad - (Math.min(v, this.curMax) / this.curMax) * (h - pad * 2),
      ]);
      const color = s.color();
      const path = new Path2D();
      path.moveTo(pts[0][0], pts[0][1]);
      for (let i = 1; i < pts.length - 1; i++) {
        const mx = (pts[i][0] + pts[i + 1][0]) / 2, my = (pts[i][1] + pts[i + 1][1]) / 2;
        path.quadraticCurveTo(pts[i][0], pts[i][1], mx, my);
      }
      const last = pts[pts.length - 1];
      path.lineTo(last[0], last[1]);

      const fill = new Path2D(path);
      fill.lineTo(last[0], h);
      fill.lineTo(pts[0][0], h);
      fill.closePath();
      const grad = ctx.createLinearGradient(0, 0, 0, h);
      grad.addColorStop(0, hexAlpha(color, 0.38));
      grad.addColorStop(1, hexAlpha(color, 0));
      ctx.fillStyle = grad;
      ctx.fill(fill);

      ctx.lineWidth = 2 * this.dpr;
      ctx.lineJoin = ctx.lineCap = "round";
      ctx.strokeStyle = color;
      ctx.stroke(path);

      // Live dot
      ctx.fillStyle = "#fff";
      ctx.beginPath();
      ctx.arc(Math.min(last[0], w - 4 * this.dpr), last[1], 3.2 * this.dpr, 0, Math.PI * 2);
      ctx.fill();
    });
  }
}

function hexAlpha(color, alpha) {
  const c = color.trim();
  if (c.startsWith("#") && (c.length === 7 || c.length === 4)) {
    const full = c.length === 4 ? "#" + [...c.slice(1)].map((x) => x + x).join("") : c;
    const n = parseInt(full.slice(1), 16);
    return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${alpha})`;
  }
  return c;
}
