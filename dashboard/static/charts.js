// author: Claude Opus 5.5
// hypothesis: n/a (tooling) - dependency-free canvas charts for equity, drawdown, bars and candles
// version: 1.0.0
"use strict";

const Charts = (() => {
  const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const SERIES = ["--s1", "--s2", "--s3", "--s4", "--s5", "--s6", "--s7", "--s8"];
  const seriesColor = (i) => css(SERIES[i % SERIES.length]);
  const tooltip = () => document.getElementById("tooltip");

  function fmtTime(t, span) {
    const d = new Date(t * 1000);
    const iso = d.toISOString();
    if (span === undefined || span > 86400 * 60) return iso.slice(0, 10);
    if (span > 86400 * 2) return iso.slice(5, 10) + " " + iso.slice(11, 16);
    return iso.slice(11, 16);
  }
  const fullTime = (t) => new Date(t * 1000).toISOString().replace("T", " ").slice(0, 16) + " UTC";

  function niceTicks(min, max, count) {
    if (!(max > min)) { max = min + 1; }
    const span = max - min;
    const step0 = span / Math.max(count, 1);
    const mag = Math.pow(10, Math.floor(Math.log10(step0)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0) || step0;
    const ticks = [];
    for (let v = Math.ceil(min / step) * step; v <= max + 1e-9 * span; v += step) ticks.push(+v.toPrecision(12));
    return ticks;
  }

  function setup(container) {
    container.innerHTML = "";
    const canvas = document.createElement("canvas");
    container.appendChild(canvas);
    const dpr = window.devicePixelRatio || 1;
    const w = container.clientWidth, h = container.clientHeight;
    canvas.width = w * dpr; canvas.height = h * dpr;
    const ctx = canvas.getContext("2d");
    ctx.scale(dpr, dpr);
    ctx.font = "11px system-ui, sans-serif";
    return { canvas, ctx, w, h };
  }

  function showTip(evt, html) {
    const tip = tooltip();
    tip.innerHTML = html;
    tip.hidden = false;
    const x = Math.min(evt.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
    const y = Math.min(evt.clientY + 14, window.innerHeight - tip.offsetHeight - 8);
    tip.style.left = x + "px"; tip.style.top = y + "px";
  }
  const hideTip = () => { tooltip().hidden = true; };

  function observe(container, draw) {
    draw();
    if (container._ro) container._ro.disconnect();
    let last = container.clientWidth;
    container._ro = new ResizeObserver(() => {
      if (Math.abs(container.clientWidth - last) > 2) { last = container.clientWidth; draw(); }
    });
    container._ro.observe(container);
  }

  // ------------------------------------------------------------------ line chart
  function line(container, opts) {
    const state = { hover: null };
    const draw = () => {
      const { canvas, ctx, w, h } = setup(container);
      const series = opts.series.filter((s) => s.points && s.points.length);
      if (!series.length) { ctx.fillStyle = css("--muted"); ctx.fillText("No data", 12, 20); return; }
      const pad = { l: 64, r: 14, t: 10, b: 24 };
      let xmin = Infinity, xmax = -Infinity, ymin = Infinity, ymax = -Infinity;
      for (const s of series) for (const [x, y] of s.points) {
        if (y === null) continue;
        xmin = Math.min(xmin, x); xmax = Math.max(xmax, x); ymin = Math.min(ymin, y); ymax = Math.max(ymax, y);
      }
      if (opts.includeZero) { ymin = Math.min(ymin, 0); ymax = Math.max(ymax, 0); }
      if (ymax === ymin) { ymax += 1; ymin -= 1; }
      const yr = ymax - ymin; ymin -= yr * 0.04; ymax += opts.includeZero && ymax === 0 ? 0 : yr * 0.04;
      const X = (x) => pad.l + (x - xmin) / (xmax - xmin || 1) * (w - pad.l - pad.r);
      const Y = (y) => pad.t + (ymax - y) / (ymax - ymin) * (h - pad.t - pad.b);
      const yfmt = opts.yFormat || ((v) => v.toLocaleString());

      ctx.strokeStyle = css("--grid"); ctx.fillStyle = css("--muted"); ctx.lineWidth = 1;
      ctx.textAlign = "right"; ctx.textBaseline = "middle";
      for (const t of niceTicks(ymin, ymax, Math.max(2, Math.floor(h / 55)))) {
        const y = Math.round(Y(t)) + 0.5;
        ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke();
        ctx.fillText(yfmt(t), pad.l - 6, y);
      }
      ctx.textAlign = "center"; ctx.textBaseline = "top";
      const span = xmax - xmin;
      const xt = niceTicks(xmin, xmax, Math.max(2, Math.floor(w / 120)));
      for (const t of xt) ctx.fillText(opts.xFormat ? opts.xFormat(t) : fmtTime(t, span), X(t), h - pad.b + 6);
      if (opts.zeroLine && ymin < 0 && ymax > 0) {
        ctx.strokeStyle = css("--muted"); ctx.setLineDash([3, 3]);
        ctx.beginPath(); ctx.moveTo(pad.l, Y(0)); ctx.lineTo(w - pad.r, Y(0)); ctx.stroke(); ctx.setLineDash([]);
      }
      series.forEach((s, i) => {
        const color = s.color || seriesColor(i);
        ctx.strokeStyle = color; ctx.lineWidth = s.width || 1.6; ctx.lineJoin = "round";
        ctx.beginPath();
        let started = false;
        for (const [x, y] of s.points) {
          if (y === null) { started = false; continue; }
          if (!started) { ctx.moveTo(X(x), Y(y)); started = true; } else ctx.lineTo(X(x), Y(y));
        }
        ctx.stroke();
        if (s.fill) {
          const base = Y(Math.max(ymin, Math.min(ymax, s.fillBase ?? 0)));
          ctx.lineTo(X(s.points[s.points.length - 1][0]), base); ctx.lineTo(X(s.points[0][0]), base); ctx.closePath();
          ctx.globalAlpha = 0.14; ctx.fillStyle = color; ctx.fill(); ctx.globalAlpha = 1;
        }
      });
      if (state.hover !== null) {
        ctx.strokeStyle = css("--muted"); ctx.setLineDash([2, 3]);
        ctx.beginPath(); ctx.moveTo(state.hover + 0.5, pad.t); ctx.lineTo(state.hover + 0.5, h - pad.b); ctx.stroke();
        ctx.setLineDash([]);
      }
      canvas.onmousemove = (evt) => {
        const rect = canvas.getBoundingClientRect();
        const px = evt.clientX - rect.left;
        if (px < pad.l || px > w - pad.r) { hideTip(); return; }
        const xv = xmin + (px - pad.l) / (w - pad.l - pad.r) * (xmax - xmin);
        const rows = series.map((s, i) => {
          let lo = 0, hi = s.points.length - 1;
          while (lo < hi) { const mid = (lo + hi) >> 1; if (s.points[mid][0] < xv) lo = mid + 1; else hi = mid; }
          const p = s.points[lo];
          return p ? `<div><span class="swatch" style="background:${s.color || seriesColor(i)}"></span>${esc(s.name || "")} <b>${p[1] === null ? "–" : yfmt(p[1])}</b></div>` : "";
        }).join("");
        showTip(evt, `<div class="t">${opts.xFormat ? opts.xFormat(xv) : fullTime(xv)}</div>${rows}`);
        state.hover = px; requestAnimationFrame(draw);
      };
      canvas.onmouseleave = () => { hideTip(); state.hover = null; requestAnimationFrame(draw); };
    };
    observe(container, draw);
  }

  // ------------------------------------------------------------------ bar chart
  function bars(container, opts) {
    const draw = () => {
      const { canvas, ctx, w, h } = setup(container);
      const items = opts.items;
      if (!items.length) { ctx.fillStyle = css("--muted"); ctx.fillText("No data", 12, 20); return; }
      const pad = { l: 56, r: 10, t: 10, b: 26 };
      let ymin = Math.min(0, ...items.map((d) => d.value)), ymax = Math.max(0, ...items.map((d) => d.value));
      if (ymin === ymax) ymax = 1;
      const Y = (y) => pad.t + (ymax - y) / (ymax - ymin) * (h - pad.t - pad.b);
      const bw = (w - pad.l - pad.r) / items.length;
      const yfmt = opts.yFormat || ((v) => v.toLocaleString());
      ctx.strokeStyle = css("--grid"); ctx.fillStyle = css("--muted");
      ctx.textAlign = "right"; ctx.textBaseline = "middle";
      for (const t of niceTicks(ymin, ymax, 4)) {
        const y = Math.round(Y(t)) + 0.5;
        ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke(); ctx.fillText(yfmt(t), pad.l - 6, y);
      }
      const pos = css("--pos"), neg = css("--neg");
      items.forEach((d, i) => {
        ctx.fillStyle = d.color || (d.value >= 0 ? pos : neg);
        const y0 = Y(0), y1 = Y(d.value);
        ctx.fillRect(pad.l + i * bw + Math.min(1, bw * 0.1), Math.min(y0, y1), Math.max(1, bw - Math.min(2, bw * 0.2)), Math.max(1, Math.abs(y1 - y0)));
      });
      ctx.fillStyle = css("--muted"); ctx.textAlign = "center"; ctx.textBaseline = "top";
      const every = Math.ceil(items.length / Math.max(1, Math.floor((w - pad.l) / 70)));
      items.forEach((d, i) => { if (i % every === 0) ctx.fillText(d.label, pad.l + (i + 0.5) * bw, h - pad.b + 6); });
      canvas.onmousemove = (evt) => {
        const rect = canvas.getBoundingClientRect();
        const i = Math.floor((evt.clientX - rect.left - pad.l) / bw);
        if (i < 0 || i >= items.length) { hideTip(); return; }
        showTip(evt, `<div class="t">${esc(items[i].tip || items[i].label)}</div><b>${yfmt(items[i].value)}</b>`);
      };
      canvas.onmouseleave = hideTip;
    };
    observe(container, draw);
  }

  // ------------------------------------------------------------------ candles
  // opts: { bars: [[t,o,h,l,c,v]], trades: [{open, close, entry, exit, side, pnl, id}], onZoom(t0, t1), onReset() }
  function candles(container, opts) {
    const state = { drag: null, hover: null };
    const draw = () => {
      const { canvas, ctx, w, h } = setup(container);
      const data = opts.bars;
      if (!data.length) { ctx.fillStyle = css("--muted"); ctx.fillText("No candles in range", 12, 20); return; }
      const pad = { l: 10, r: 70, t: 10, b: 24 };
      const volH = 40;
      const t0 = data[0][0], t1 = data[data.length - 1][0];
      const visible = (opts.trades || []).filter((t) => t.close >= t0 && t.open <= t1 + (opts.barSeconds || 0));
      let lo = Infinity, hi = -Infinity;
      for (const b of data) { lo = Math.min(lo, b[3]); hi = Math.max(hi, b[2]); }
      for (const t of visible) { lo = Math.min(lo, t.entry, t.exit); hi = Math.max(hi, t.entry, t.exit); }
      const r = hi - lo || 1; lo -= r * 0.03; hi += r * 0.03;
      const plotW = w - pad.l - pad.r, plotH = h - pad.t - pad.b - volH;
      const bw = plotW / data.length;
      const X = (i) => pad.l + (i + 0.5) * bw;
      const Y = (p) => pad.t + (hi - p) / (hi - lo) * plotH;
      const indexOf = (t) => {
        let a = 0, b = data.length - 1;
        while (a < b) { const m = (a + b + 1) >> 1; if (data[m][0] <= t) a = m; else b = m - 1; }
        return a;
      };
      ctx.strokeStyle = css("--grid"); ctx.fillStyle = css("--muted"); ctx.textAlign = "left"; ctx.textBaseline = "middle";
      const pfmt = (v) => v >= 1000 ? v.toLocaleString(undefined, { maximumFractionDigits: 0 }) : v.toPrecision(5);
      for (const t of niceTicks(lo, hi, Math.floor(plotH / 50))) {
        const y = Math.round(Y(t)) + 0.5;
        ctx.beginPath(); ctx.moveTo(pad.l, y); ctx.lineTo(w - pad.r, y); ctx.stroke(); ctx.fillText(pfmt(t), w - pad.r + 6, y);
      }
      ctx.textAlign = "center"; ctx.textBaseline = "top";
      const every = Math.ceil(data.length / Math.max(1, Math.floor(plotW / 110)));
      for (let i = 0; i < data.length; i += every) ctx.fillText(fmtTime(data[i][0], t1 - t0), X(i), h - pad.b + 6);
      const up = css("--pos"), down = css("--neg");
      const vmax = Math.max(...data.map((b) => b[5])) || 1;
      data.forEach((b, i) => {
        const color = b[4] >= b[1] ? up : down;
        ctx.strokeStyle = color; ctx.fillStyle = color;
        const x = X(i);
        ctx.beginPath(); ctx.moveTo(x, Y(b[2])); ctx.lineTo(x, Y(b[3])); ctx.lineWidth = 1; ctx.stroke();
        const bodyW = Math.max(1, bw * 0.7);
        const y1 = Y(Math.max(b[1], b[4])), y2 = Y(Math.min(b[1], b[4]));
        ctx.fillRect(x - bodyW / 2, y1, bodyW, Math.max(1, y2 - y1));
        ctx.globalAlpha = 0.25;
        const vh = b[5] / vmax * (volH - 4);
        ctx.fillRect(x - bodyW / 2, h - pad.b - vh, bodyW, vh);
        ctx.globalAlpha = 1;
      });
      // trades
      for (const t of visible) {
        const i0 = indexOf(t.open), i1 = indexOf(t.close);
        const x0 = X(i0), x1 = X(i1), y0 = Y(t.entry), y1 = Y(t.exit);
        const win = t.pnl >= 0;
        ctx.strokeStyle = win ? up : down; ctx.lineWidth = 1.5; ctx.setLineDash([4, 3]);
        ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke(); ctx.setLineDash([]);
        ctx.fillStyle = t.side === "long" ? css("--s1") : css("--s2");
        ctx.beginPath();
        if (t.side === "long") { ctx.moveTo(x0, y0 + 2); ctx.lineTo(x0 - 6, y0 + 11); ctx.lineTo(x0 + 6, y0 + 11); }
        else { ctx.moveTo(x0, y0 - 2); ctx.lineTo(x0 - 6, y0 - 11); ctx.lineTo(x0 + 6, y0 - 11); }
        ctx.closePath(); ctx.fill();
        ctx.strokeStyle = css("--text"); ctx.lineWidth = 1.6;
        ctx.beginPath(); ctx.moveTo(x1 - 4, y1 - 4); ctx.lineTo(x1 + 4, y1 + 4); ctx.moveTo(x1 + 4, y1 - 4); ctx.lineTo(x1 - 4, y1 + 4); ctx.stroke();
      }
      if (state.drag && state.drag.x1 !== undefined) {
        ctx.fillStyle = css("--accent"); ctx.globalAlpha = 0.15;
        ctx.fillRect(Math.min(state.drag.x0, state.drag.x1), pad.t, Math.abs(state.drag.x1 - state.drag.x0), h - pad.t - pad.b);
        ctx.globalAlpha = 1;
      }
      const idxAt = (px) => Math.max(0, Math.min(data.length - 1, Math.floor((px - pad.l) / bw)));
      canvas.onmousedown = (evt) => { const rect = canvas.getBoundingClientRect(); state.drag = { x0: evt.clientX - rect.left }; };
      canvas.onmousemove = (evt) => {
        const rect = canvas.getBoundingClientRect();
        const px = evt.clientX - rect.left, py = evt.clientY - rect.top;
        if (state.drag) { state.drag.x1 = px; requestAnimationFrame(draw); hideTip(); return; }
        const i = idxAt(px), b = data[i];
        const near = visible.find((t) => {
          const ex = X(indexOf(t.open)), xx = X(indexOf(t.close));
          return (Math.abs(px - ex) < 7 && Math.abs(py - Y(t.entry)) < 14) || (Math.abs(px - xx) < 7 && Math.abs(py - Y(t.exit)) < 9);
        });
        let html = `<div class="t">${fullTime(b[0])}${opts.step > 1 ? ` (+${opts.step} bars)` : ""}</div>O ${pfmt(b[1])} H ${pfmt(b[2])} L ${pfmt(b[3])} C ${pfmt(b[4])}<br>Vol ${b[5].toLocaleString(undefined, { maximumFractionDigits: 2 })}`;
        if (near) html += `<hr style="border:0;border-top:1px solid var(--border)"><b>${esc(near.id)} ${near.side}</b><br>Entry ${pfmt(near.entry)} @ ${fullTime(near.open)}<br>Exit ${pfmt(near.exit)} @ ${fullTime(near.close)}<br>P&amp;L <b class="${near.pnl >= 0 ? "pos" : "neg"}">${near.pnl.toFixed(2)}</b>${near.reason ? ` · ${esc(near.reason)}` : ""}`;
        showTip(evt, html);
      };
      canvas.onmouseup = () => {
        const d = state.drag; state.drag = null;
        if (d && d.x1 !== undefined && Math.abs(d.x1 - d.x0) > 8) {
          const a = idxAt(Math.min(d.x0, d.x1)), b = idxAt(Math.max(d.x0, d.x1));
          opts.onZoom && opts.onZoom(data[a][0], data[b][0] + (opts.step || 1) * (opts.barSeconds || 60));
        } else requestAnimationFrame(draw);
      };
      canvas.onmouseleave = () => { hideTip(); if (state.drag) { state.drag = null; requestAnimationFrame(draw); } };
      canvas.ondblclick = () => opts.onReset && opts.onReset();
    };
    observe(container, draw);
  }

  function esc(s) { return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]); }

  return { line, bars, candles, seriesColor, fullTime, fmtTime, esc };
})();
