// author: Claude Opus 5.5, Claude Fable 5.2
// hypothesis: n/a (tooling) - single-page dashboard: strategies, hypotheses, results, comparisons, runs and tests
// version: 1.2.0
"use strict";

const { esc } = Charts;
const app = document.getElementById("app");
let OV = null; // overview payload
const TIMEFRAMES = ["", "M1", "M5", "M15", "M30", "H1", "H4", "D1"];

// ------------------------------------------------------------------ helpers
async function api(path, body) {
  const res = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  const data = await res.json().catch(() => ({ error: res.statusText }));
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}
const qs = (o) => Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
const num = (v, d = 2) => (v === null || v === undefined || v === "" || Number.isNaN(+v)) ? "–" : (+v).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });
const pct = (v, d = 2) => (v === null || v === undefined) ? "–" : `${num(v, d)}%`;
const signed = (v, d = 2, suffix = "") => (v === null || v === undefined) ? "–" : `<span class="${v > 0 ? "pos" : v < 0 ? "neg" : ""}">${v > 0 ? "+" : ""}${num(v, d)}${suffix}</span>`;
const date = (t) => t ? new Date(t * 1000).toISOString().slice(0, 10) : "–";
const dur = (s) => { if (s === null || s === undefined) return "–"; if (s < 3600) return `${Math.round(s / 60)}m`; if (s < 86400 * 2) return `${(s / 3600).toFixed(1)}h`; return `${(s / 86400).toFixed(1)}d`; };
const bp = (v) => v === null || v === undefined ? "–" : `${num(v * 10000, 1)} bp`;
const pf = (v) => v === "inf" ? "∞" : num(v, 2);
const card = (label, value, hint = "") => `<div class="card"><div class="label">${label}</div><div class="value">${value}</div>${hint ? `<div class="hint">${hint}</div>` : ""}</div>`;
const symbols = () => [...new Set(OV.results.results.map((r) => r.symbol))].sort();
const el = (id) => document.getElementById(id);

// Print a rendered document through a hidden iframe; the browser's print dialog offers "Save as PDF".
// The iframe title becomes the default PDF file name.
const PRINT_CSS = `@page { size: A4; margin: 18mm 16mm; }
  body { font: 11pt/1.55 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; color: #1b1f24; margin: 0; }
  .doc-meta { color: #66707c; font-size: 9pt; border-bottom: 1px solid #d0d5db; padding-bottom: 6px; margin-bottom: 14px; }
  h1 { font-size: 18pt; margin: 0 0 10px; } h2 { font-size: 14pt; border-bottom: 1px solid #d0d5db; padding-bottom: 3px; margin-top: 18px; }
  h3 { font-size: 12pt; } h1, h2, h3, h4 { break-after: avoid; }
  table { border-collapse: collapse; margin: 8px 0; font-size: 9.5pt; break-inside: avoid; }
  td, th { border: 1px solid #c4cad1; padding: 3px 7px; text-align: left; vertical-align: top; } th { background: #f0f2f5; }
  pre { background: #f5f6f8; padding: 8px 10px; border-radius: 4px; white-space: pre-wrap; word-break: break-word; font-size: 9pt; break-inside: avoid; }
  code { font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 9pt; background: #f0f2f5; padding: 0 3px; border-radius: 3px; } pre code { background: none; padding: 0; }
  blockquote { margin: 0; padding: 2px 12px; border-left: 3px solid #2f6fde; color: #4a525c; }
  .link { color: #2f6fde; } hr { border: 0; border-top: 1px solid #d0d5db; }`;
function printPdf(title, bodyHtml) {
  // In-app hash links mean nothing inside a PDF: keep their text, drop the link.
  const html = bodyHtml.replace(/<a href="#[^"]*"[^>]*>([\s\S]*?)<\/a>/g, '<span class="link">$1</span>');
  const frame = document.createElement("iframe");
  frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0";
  document.body.appendChild(frame);
  const doc = frame.contentDocument;
  doc.open();
  doc.write(`<!doctype html><html><head><meta charset="utf-8"><title>${esc(title)}</title><style>${PRINT_CSS}</style></head><body>${html}</body></html>`);
  doc.close();
  const prevTitle = document.title; document.title = title; // some browsers name the file after the top window
  setTimeout(() => {
    frame.contentWindow.focus(); frame.contentWindow.print();
    setTimeout(() => { document.title = prevTitle; frame.remove(); }, 1000);
  }, 50);
}
const pdfName = (path) => path.split("/").pop().replace(/\.[^.]+$/, "");
const printMeta = (path) => `<div class="doc-meta">${esc(path)} · exported ${new Date().toISOString().slice(0, 10)}</div>`;

function sortableTable(container, columns, rows, opts = {}) {
  let key = opts.sortKey, dir = opts.sortDir || -1;
  const render = () => {
    const sorted = key ? [...rows].sort((a, b) => {
      const col = columns.find((c) => c.key === key);
      const va = col.sort ? col.sort(a) : a[key], vb = col.sort ? col.sort(b) : b[key];
      if (va === vb) return 0; if (va === null || va === undefined) return 1; if (vb === null || vb === undefined) return -1;
      return (va > vb ? 1 : -1) * dir;
    }) : rows;
    container.innerHTML = `<div class="table-wrap"${opts.maxHeight ? ` style="max-height:${opts.maxHeight}"` : ""}><table><thead><tr>${columns.map((c) =>
      `<th class="sortable ${c.num ? "num" : ""}" data-k="${c.key}">${c.label}${key === c.key ? (dir > 0 ? " ▲" : " ▼") : ""}</th>`).join("")}</tr></thead><tbody>${
      sorted.map((r, i) => `<tr class="${opts.onClick ? "clickable" : ""}" data-i="${rows.indexOf(r)}">${columns.map((c) =>
        `<td class="${c.num ? "num" : ""} ${c.cls ? c.cls(r) : ""}">${c.render ? c.render(r) : esc(r[c.key] ?? "–")}</td>`).join("")}</tr>`).join("") ||
      `<tr><td colspan="${columns.length}" class="muted">No rows</td></tr>`}</tbody></table></div>`;
    container.querySelectorAll("th").forEach((th) => th.onclick = () => { const k = th.dataset.k; dir = key === k ? -dir : -1; key = k; render(); });
    if (opts.onClick) container.querySelectorAll("tbody tr[data-i]").forEach((tr) => tr.onclick = (e) => { if (e.target.closest("input,a,button")) return; opts.onClick(rows[+tr.dataset.i]); });
    opts.after && opts.after(container);
  };
  render();
}

// ------------------------------------------------------------------ router
async function loadOverview(force) {
  if (!OV || force) OV = await api("/api/overview");
  el("root-name").textContent = `· ${OV.root}`;
}

function route() {
  const [path, query] = (location.hash.replace(/^#/, "") || "/overview").split("?");
  const params = Object.fromEntries(new URLSearchParams(query || ""));
  const tab = path.split("/")[1] || "overview";
  document.querySelectorAll("#nav a").forEach((a) => a.classList.toggle("active", a.dataset.tab === tab || (tab === "result" && a.dataset.tab === "results")));
  const views = { overview, strategies, results, result: resultView, compare, run, research };
  (views[tab] || overview)(params).catch((err) => { app.innerHTML = `<div class="panel err">${esc(err.message)}</div>`; console.error(err); });
}

// ------------------------------------------------------------------ overview
async function overview() {
  await loadOverview();
  const res = OV.results.results;
  const bySymbol = {};
  for (const r of res) if (!bySymbol[r.symbol] || (r.report.total_return_percent ?? -1e9) > (bySymbol[r.symbol].report.total_return_percent ?? -1e9)) bySymbol[r.symbol] = r;
  const incomplete = OV.strategies.filter((s) => s.header && !s.headerComplete);
  app.innerHTML = `
    <h1>Overview</h1><div class="subtitle">Private dashboard served on loopback only. Data is read live from the project directory.</div>
    <div class="cards">
      ${card("Strategy files", OV.strategies.length, `${OV.strategies.reduce((n, s) => n + s.classes.length, 0)} classes`)}
      ${card("Engine results", res.length, `${OV.results.other.length} research JSON`)}
      ${card("Symbols", symbols().length, symbols().join(", "))}
      ${card("Research notes", OV.research.length)}
      ${card("Data files", OV.data.length)}
      ${card("Default costs", `${bp(OV.config.commission)} / ${bp(OV.config.slippage)}`, "commission / slippage per fill")}
    </div>
    ${incomplete.length ? `<div class="panel warn">⚠ Missing author/hypothesis/version header (AGENTS.md): ${incomplete.map((s) => `<a href="#/strategies?path=${encodeURIComponent(s.path)}">${esc(s.path)}</a>`).join(", ")}</div>` : ""}
    <div class="grid two">
      <div class="panel"><h2>Best run per symbol</h2><div id="ov-best"></div></div>
      <div class="panel"><h2>Most recent runs</h2><div id="ov-recent"></div></div>
    </div>`;
  const cols = [
    { key: "symbol", label: "Symbol" },
    { key: "label", label: "Run", render: (r) => `<a href="#/result?path=${encodeURIComponent(r.path)}">${esc(r.label)}</a>` },
    { key: "ret", label: "Return", num: true, sort: (r) => r.report.total_return_percent, render: (r) => signed(r.report.total_return_percent, 2, "%") },
    { key: "dd", label: "Max DD", num: true, sort: (r) => r.report.max_drawdown_percent, render: (r) => pct(r.report.max_drawdown_percent) },
    { key: "trades", label: "Trades", num: true, sort: (r) => r.report.total_trades, render: (r) => r.report.total_trades ?? "–" },
  ];
  const open = (r) => location.hash = `#/result?path=${encodeURIComponent(r.path)}`;
  sortableTable(el("ov-best"), cols, Object.values(bySymbol), { onClick: open, sortKey: "ret" });
  sortableTable(el("ov-recent"), [...cols, { key: "modified", label: "Modified", render: (r) => new Date(r.modified * 1000).toLocaleString() }],
    [...res].sort((a, b) => b.modified - a.modified).slice(0, 10), { onClick: open });
}

// ------------------------------------------------------------------ strategies
async function strategies(params) {
  await loadOverview();
  const list = OV.strategies;
  const current = list.find((s) => s.path === params.path) || list[0];
  const groups = {};
  for (const s of list) (groups[s.path.split("/").slice(0, -1).join("/")] ||= []).push(s);
  app.innerHTML = `<div class="split">
    <div class="panel list">${Object.entries(groups).map(([g, items]) => `<div class="group">${esc(g)}${g === "strategies/tests" ? " · local" : ""}</div>${items.map((s) =>
      `<a href="#/strategies?path=${encodeURIComponent(s.path)}" class="${s === current ? "active" : ""}">${esc(s.header?.title || s.name)}<small>${esc(s.path)} · ${s.classes.length} class${s.classes.length === 1 ? "" : "es"}${s.header?.version ? ` · v${esc(s.header.version)}` : ""}</small></a>`).join("")}`).join("")}</div>
    <div id="strat-detail">${current ? "" : `<div class="empty">No strategy files found.</div>`}</div></div>`;
  if (current) await strategyDetail(current);
}

async function strategyDetail(s) {
  const box = el("strat-detail");
  if (s.error) { box.innerHTML = `<div class="panel err">${esc(s.path)}: ${esc(s.error)}</div>`; return; }
  const h = s.header || {};
  const runs = OV.results.results.filter((r) => r.strategy && (r.strategy === s.path || r.strategy.endsWith("/" + s.path)));
  box.innerHTML = `
    <div class="panel">
      <div class="row"><h1>${esc(h.title || s.name)}</h1><span class="spacer"></span>
        <a href="#/run?${qs({ strategy: s.path, cls: s.exported || s.classes[s.classes.length - 1].name })}"><button>▶ Run backtest</button></a></div>
      <div class="row" style="margin:6px 0 4px">
        <span class="badge">${esc(s.path)}</span>
        ${h.author ? `<span class="badge">author: ${esc(h.author)}</span>` : ""}
        ${h.version ? `<span class="badge accent">v${esc(h.version)}</span>` : ""}
        ${h.date ? `<span class="badge">${esc(h.date)}</span>` : ""}
        ${s.exported ? `<span class="badge ok">Strategy → ${esc(s.exported)}</span>` : `<span class="badge bad">no Strategy export</span>`}
        ${s.headerComplete ? "" : `<span class="badge bad">header incomplete (author, hypothesis, version)</span>`}
      </div>
    </div>
    <div class="panel"><div class="row"><h2 style="margin:0">Hypothesis</h2><span class="spacer"></span>${h.hypothesis || s.docstring || s.hypothesisDoc ? `<button class="ghost small" id="hyp-pdf" title="Hypothesis, docstring and research note as PDF">⬇ PDF</button>` : ""}</div>
      ${h.hypothesis ? `<p><b>${esc(h.hypothesis)}</b></p>` : ""}
      ${s.docstring ? `<pre class="docstring">${esc(s.docstring)}</pre>` : ""}
      ${s.hypothesisDoc ? `<details open><summary>Research note: ${esc(s.hypothesisDoc)} · <a href="#/research?path=${encodeURIComponent(s.hypothesisDoc)}">open</a></summary><div class="md" id="hyp-doc">Loading…</div></details>` : ""}
      ${!h.hypothesis && !s.docstring && !s.hypothesisDoc ? `<div class="muted">No hypothesis recorded. Add a <code># hypothesis:</code> header line.</div>` : ""}
    </div>
    <div class="panel"><h2>Versions / classes</h2><div id="class-table"></div></div>
    <div class="panel"><h2>Results for this strategy file</h2><div id="strat-runs"></div></div>
    <div class="panel"><details><summary>Source (${s.source.split("\n").length} lines)</summary><pre class="source mono">${esc(s.source)}</pre></details></div>`;
  if (s.hypothesisDoc) api(`/api/file?path=${encodeURIComponent(s.hypothesisDoc)}`).then((f) => el("hyp-doc").innerHTML = Markdown.render(f.text, f.path)).catch((e) => el("hyp-doc").textContent = e.message);
  if (el("hyp-pdf")) el("hyp-pdf").onclick = async () => {
    let note = "";
    if (s.hypothesisDoc) {
      try { const f = await api(`/api/file?path=${encodeURIComponent(s.hypothesisDoc)}`); note = `<h2>Research note: ${esc(f.path)}</h2>${Markdown.render(f.text, f.path)}`; }
      catch (e) { note = `<p><em>Research note ${esc(s.hypothesisDoc)} could not be loaded: ${esc(e.message)}</em></p>`; }
    }
    const meta = [h.author && `author: ${esc(h.author)}`, h.version && `v${esc(h.version)}`, h.date && esc(h.date)].filter(Boolean).join(" · ");
    printPdf(`${pdfName(s.path)} - hypothesis`, `${printMeta(s.path)}<h1>Hypothesis: ${esc(pdfName(s.path))}</h1>${meta ? `<p class="doc-meta">${meta}</p>` : ""}` +
      `${h.hypothesis ? `<p><b>${esc(h.hypothesis)}</b></p>` : ""}${s.docstring ? `<pre>${esc(s.docstring)}</pre>` : ""}${note}`);
  };

  const keys = [...new Set(s.classes.flatMap((c) => Object.keys(c.params)))];
  const tbl = el("class-table");
  tbl.innerHTML = `<div class="table-wrap"><table><thead><tr><th>Class</th><th>Bases</th>${keys.map((k) => `<th>${esc(k)}</th>`).join("")}<th></th></tr></thead><tbody>${s.classes.map((c) =>
    `<tr><td><b>${esc(c.name)}</b>${c.name === s.exported ? ' <span class="badge ok">current</span>' : ""}${c.doc ? `<br><small class="muted" style="white-space:normal">${esc(c.doc.split("\n")[0])}</small>` : ""}</td><td class="muted">${esc(c.bases.join(", "))}</td>${keys.map((k) =>
      `<td class="mono"${k in c.ownParams ? ' style="font-weight:700"' : ' class="muted"'}>${k in c.params ? esc(JSON.stringify(c.params[k])) : "–"}</td>`).join("")}
      <td><a href="#/run?${qs({ strategy: s.path, cls: c.name })}"><button class="small ghost">Run</button></a></td></tr>`).join("")}</tbody></table></div>
    <div class="muted" style="margin-top:6px;font-size:12px">Bold values are set by the class itself; others are inherited.</div>`;
  sortableTable(el("strat-runs"), resultColumns(), runs, { onClick: (r) => location.hash = `#/result?path=${encodeURIComponent(r.path)}`, sortKey: "modified" });
  if (!runs.length) el("strat-runs").innerHTML = `<div class="muted">No engine results reference this file yet (results without metadata cannot be linked).</div>`;
}

// ------------------------------------------------------------------ results list
function resultColumns() {
  return [
    { key: "label", label: "Run", render: (r) => `<a href="#/result?path=${encodeURIComponent(r.path)}">${esc(r.label)}</a><br><small class="muted">${esc(r.path)}</small>` },
    { key: "symbol", label: "Symbol" },
    { key: "timeframe", label: "TF", render: (r) => esc(r.timeframe || "–") },
    { key: "start", label: "Period", render: (r) => `${date(r.start)} → ${date(r.end)}` },
    { key: "ret", label: "Return", num: true, sort: (r) => r.report.total_return_percent, render: (r) => signed(r.report.total_return_percent, 2, "%") },
    { key: "trades", label: "Trades", num: true, sort: (r) => r.report.total_trades, render: (r) => r.report.total_trades ?? "–" },
    { key: "win", label: "Win %", num: true, sort: (r) => r.report.win_rate_percent, render: (r) => pct(r.report.win_rate_percent) },
    { key: "dd", label: "Max DD", num: true, sort: (r) => r.report.max_drawdown_percent, render: (r) => pct(r.report.max_drawdown_percent) },
    { key: "rej", label: "Rej.", num: true, sort: (r) => r.report.rejected_orders, render: (r) => r.report.rejected_orders ?? "–" },
    { key: "costs", label: "Comm / Slip", render: (r) => r.hasMetadata ? `${bp(r.commission)} / ${bp(r.slippage)}` : '<span class="muted">no metadata</span>' },
    { key: "modified", label: "Modified", render: (r) => new Date(r.modified * 1000).toLocaleDateString() },
  ];
}

async function results(params) {
  await loadOverview();
  const sym = params.symbol || "";
  const rows = OV.results.results.filter((r) => !sym || r.symbol === sym);
  app.innerHTML = `<h1>Results</h1><div class="subtitle">Engine result JSON under <code>results/</code>. Click a row for detailed statistics and charts.</div>
    <div class="chips"><a class="chip ${!sym ? "active" : ""}" href="#/results">All (${OV.results.results.length})</a>${symbols().map((s) =>
      `<a class="chip ${s === sym ? "active" : ""}" href="#/results?symbol=${encodeURIComponent(s)}">${esc(s)} (${OV.results.results.filter((r) => r.symbol === s).length})</a>`).join("")}
      ${sym ? `<span class="spacer"></span><a href="#/compare?symbol=${encodeURIComponent(sym)}"><button class="small">Compare ${esc(sym)} →</button></a>` : ""}</div>
    <div class="panel" id="res-table"></div>
    ${OV.results.other.length ? `<div class="panel"><h2>Research JSON (not engine results)</h2><div class="list">${OV.results.other.map((o) =>
      `<a href="#/research?path=${encodeURIComponent(o.path)}">${esc(o.path)}<small>${esc((o.keys || []).join(", "))}</small></a>`).join("")}</div></div>` : ""}`;
  sortableTable(el("res-table"), resultColumns(), rows, { onClick: (r) => location.hash = `#/result?path=${encodeURIComponent(r.path)}`, sortKey: "modified", maxHeight: "70vh" });
}

// ------------------------------------------------------------------ result detail
async function resultView(params) {
  await loadOverview();
  app.innerHTML = `<p class="muted pad">Computing statistics…</p>`;
  const d = await api(`/api/result?path=${encodeURIComponent(params.path)}`);
  const r = d.report, t = d.stats.trades, e = d.stats.equity || {}, m = d.metadata, s = d.summary;
  const cfg = m.config || {};
  app.innerHTML = `
    <div class="row"><h1>${esc(s.label)}</h1><span class="badge accent">${esc(s.symbol)}</span>${s.timeframe ? `<span class="badge">${esc(s.timeframe)}</span>` : ""}
      <span class="spacer"></span><a href="#/compare?${qs({ symbol: s.symbol, paths: s.path })}"><button class="ghost small">Compare…</button></a>
      ${m.strategy ? `<a href="#/run?${qs({ strategy: m.strategy, cls: (m.strategyClass || "").split(" ")[0] || "Strategy", data: m.data, timeframe: m.timeframe })}"><button class="ghost small">Re-run</button></a>` : ""}</div>
    <div class="subtitle">${esc(s.path)} · ${date(s.start)} → ${date(s.end)} (${num(e.days, 1)} days)${s.hasMetadata ? "" : " · <span class='warn'>legacy result without metadata: inputs and costs unknown</span>"}</div>
    <div class="cards">
      <div class="card" style="grid-column:span 2;grid-row:span 2"><div class="label">Net return</div><div class="value">${signed(r.total_return_percent, 2, "%")}</div><div class="hint">$${num(r.initial_balance)} → $${num(r.final_balance)}</div><div class="hint" id="bench">Loading benchmarks…</div></div>
      ${card("CAGR", pct(e.cagrPercent))}
      ${card("Max drawdown", pct(r.max_drawdown_percent), `longest ${num(e.longestDrawdownDays, 1)} d`)}
      ${card("Sharpe / Sortino", `${num(e.sharpe)} / ${num(e.sortino)}`, "daily, √365")}
      ${card("Calmar", num(e.calmar))}
      ${card("Profit factor", pf(t.profitFactor))}
      ${card("Trades", r.total_trades, `${t.longs} long · ${t.shorts} short`)}
      ${card("Win rate", pct(r.win_rate_percent), `${r.winning_trades}W / ${r.losing_trades}L / ${r.flat_trades ?? 0} flat`)}
      ${card("Avg trade", signed(t.avgTrade), `payoff ${num(t.payoffRatio)}`)}
      ${card("Avg win / loss", `<span class="pos">${num(t.avgWin, 0)}</span> / <span class="neg">${num(t.avgLoss, 0)}</span>`)}
      ${card("Fees paid", num(t.totalFees), `gross P&L ${num(t.grossPnl)}`)}
      ${card("Exposure", pct(e.exposurePercent, 1), "time in market")}
      ${card("Avg time / trade", dur(t.avgHoldSeconds), `<span class="pos">win ${dur(t.avgWinHoldSeconds)}</span> · <span class="neg">loss ${dur(t.avgLossHoldSeconds)}</span>`)}
      ${card("Streaks", `${t.maxConsecutiveWins} / ${t.maxConsecutiveLosses}`, "max wins / losses")}
      ${card("Rejected orders", r.rejected_orders, r.liquidations ? `<span class="neg">${r.liquidations} liquidations</span>` : "")}
      ${card("Peak leverage", num(r.peak_entry_leverage, 3))}
      ${card("Costs / fill", `${bp(cfg.commission)} / ${bp(cfg.slippage)}`, cfg.entry_equity_fraction ? `sizing ${cfg.entry_equity_fraction} of equity` : "explicit / 1 unit sizing")}
    </div>
    <div class="panel"><h2>Equity</h2><div class="chart" id="c-equity"></div><h3>Drawdown</h3><div class="chart short" id="c-dd"></div></div>
    <div class="panel"><div class="row"><h2 style="margin:0">Price & trades</h2><span class="spacer"></span><span id="price-controls" class="row"></span></div>
      <div class="muted" style="font-size:12px;margin:4px 0 8px">Drag to zoom · double-click to reset · click a trade row below to jump to it. ▲ long entry, ▼ short entry, ✕ exit.</div>
      <div class="chart tall" id="c-price"></div><div id="price-status" class="muted" style="font-size:12px"></div></div>
    <div class="grid two">
      <div class="panel"><div class="row" style="align-items:baseline;flex-wrap:wrap;gap:6px 14px"><h2 style="margin:0">Monthly returns</h2><span class="spacer"></span><span id="month-stats" class="muted" style="font-size:12px"></span><label class="muted" style="font-size:12px;display:inline-flex;align-items:center;gap:4px;cursor:pointer"><input type="checkbox" id="month-trades-toggle">Show trades by month</label><label class="muted" id="month-bh-label" style="font-size:12px;display:inline-flex;align-items:center;gap:4px;cursor:pointer"><input type="checkbox" id="month-bh-toggle" disabled>Compare with buy &amp; hold</label></div><div id="heatmap" class="hide-month-trades"></div></div>
      <div class="panel"><h2>Trade P&amp;L distribution</h2><div class="chart short" id="c-hist"></div>
        <h3>Daily stats</h3><table class="kv"><tbody>
          <tr><td>Best / worst day</td><td>${signed(e.bestDayPercent, 2, "%")} / ${signed(e.worstDayPercent, 2, "%")}</td></tr>
          <tr><td>Positive days</td><td>${pct(e.positiveDaysPercent, 1)}</td></tr>
          <tr><td>Annualized volatility</td><td>${pct(e.annualVolPercent)}</td></tr>
          <tr><td>Largest win / loss</td><td>${signed(t.largestWin)} / ${signed(t.largestLoss)}</td></tr>
          <tr><td>Long / short P&amp;L</td><td>${signed(t.longPnl)} / ${signed(t.shortPnl)}</td></tr>
          <tr><td>Exit reasons</td><td>${Object.entries(t.exitReasons).map(([k, v]) => `${esc(k)}: ${v}`).join(", ") || "–"}</td></tr>
        </tbody></table></div>
    </div>
    <div class="panel"><h2>Positions (${d.positions.length})</h2><div id="positions"></div></div>
    ${d.rejected.length ? `<div class="panel"><h2>Rejected orders (${d.rejected.length})</h2>${rejectionDiagnosis(d, cfg)}<div id="rejected"></div></div>` : ""}
    <div class="panel"><h2>Metadata</h2>${s.hasMetadata ? `<table class="kv"><tbody>${Object.entries(m).map(([k, v]) =>
      `<tr><td>${esc(k)}</td><td class="mono" style="white-space:pre-wrap;word-break:break-all">${esc(typeof v === "object" ? JSON.stringify(v, null, 2) : String(v))}</td></tr>`).join("")}</tbody></table>` : '<div class="muted">This result predates metadata export.</div>'}</div>`;

  Charts.line(el("c-equity"), { series: [{ name: "Equity", points: d.series.equity, fill: true, fillBase: r.initial_balance }], yFormat: (v) => num(v, 0) });
  Charts.line(el("c-dd"), { series: [{ name: "Drawdown", points: d.series.drawdown, color: getComputedStyle(document.documentElement).getPropertyValue("--neg"), fill: true }], yFormat: (v) => `${num(v, 1)}%`, includeZero: true });

  // monthly heatmap; with the toggle on, each cell also shows the asset's buy & hold return for that month
  const months = {}; d.monthly.forEach((x) => { const [y, mo] = x.month.split("-"); (months[y] ||= {})[+mo] = { r: x.returnPercent, n: x.trades ?? 0, a: x.activeTrades ?? 0, key: x.month }; });
  const maxAbs = Math.max(0.01, ...d.monthly.map((x) => Math.abs(x.returnPercent)));
  const tradesLabel = (a, n) => `<div class="month-trades" style="font-size:10px;opacity:.75;padding:0;white-space:nowrap">${a}a · ${n}c</div>`;
  const bhLabel = (v) => `<div style="font-size:10px;opacity:.8;padding:0;white-space:nowrap;font-style:italic">${v === undefined || v === null ? "–" : (v > 0 ? "+" : "") + num(v, 1)}</div>`;
  const compound = (values) => (values.reduce((a, v) => a * (1 + v / 100), 1) - 1) * 100;
  const activeByYear = d.stats.activeTradesByYear || {};
  const mPos = d.monthly.filter((x) => x.returnPercent > 0).length, mNeg = d.monthly.filter((x) => x.returnPercent < 0).length, mN = d.monthly.length;
  const avgOf = (k) => mN ? d.monthly.reduce((acc, x) => acc + (x[k] ?? 0), 0) / mN : null;
  const totalTrades = d.monthly.reduce((a, x) => a + (x.trades ?? 0), 0);
  let bhMonthly = null, showBh = false;
  const renderHeatmap = () => {
    const bh = showBh && bhMonthly ? bhMonthly : null;
    const cell = (x) => { if (x === undefined) return "<div></div>"; const v = x.r, c = v >= 0 ? "var(--pos)" : "var(--neg)", b = bh ? bh[x.key] : undefined;
      const tip = `${num(v, 2)}% · ${x.a} trades activos · ${x.n} cerrados${bh && b != null ? ` · buy & hold ${num(b, 2)}% · diff ${v - b > 0 ? "+" : ""}${num(v - b, 2)} pp` : ""}`;
      return `<div title="${tip}" style="color:${Math.abs(v) / maxAbs > 0.45 ? "#fff" : "var(--text)"};background:color-mix(in srgb, ${c} ${Math.round(12 + 78 * Math.abs(v) / maxAbs)}%, transparent)">${num(v, 1)}${bh ? bhLabel(b) : ""}${tradesLabel(x.a, x.n)}</div>`; };
    const compared = bh ? d.monthly.filter((x) => bh[x.month] != null) : [];
    const beat = compared.filter((x) => x.returnPercent > bh[x.month]).length;
    el("month-stats").innerHTML = mN ? `<span title="Months with return > 0 over all ${mN} months">Positive months <b>${pct(mPos / mN * 100, 1)}</b></span> · ` +
      `<span title="${mN - mPos - mNeg} flat months (0%) not counted">Months <b class="pos">${mPos}</b> + / <b class="neg">${mNeg}</b> −</span> · ` +
      `<span title="Arithmetic mean over all ${mN} months">Avg month <b class="${avgOf("returnPercent") >= 0 ? "pos" : "neg"}">${signed(avgOf("returnPercent"), 2, "%")}</b> (${signed(avgOf("pnl"))})</span>` +
      (compared.length ? ` · <span title="Months where the strategy returned more than buy & hold, over the ${compared.length} months both cover">Beat B&amp;H <b>${beat}</b>/${compared.length} (${pct(beat / compared.length * 100, 0)})</span>` : "") : "";
    el("heatmap").innerHTML = `<div class="heatmap" style="grid-template-columns:44px repeat(12,minmax(0,1fr)) 56px"><div class="h"></div>${"JFMAMJJASOND".split("").map((c) => `<div class="h">${c}</div>`).join("")}<div class="h">Year</div>${Object.entries(months).map(([y, ms]) => {
      const bhYear = bh ? Object.values(ms).map((x) => bh[x.key]).filter((v) => v != null) : [];
      return `<div class="h">${y}</div>${Array.from({ length: 12 }, (_, i) => cell(ms[i + 1])).join("")}<div class="h"><b>${num(compound(Object.values(ms).map((x) => x.r)), 1)}</b>${bh ? bhLabel(bhYear.length ? compound(bhYear) : undefined) : ""}${tradesLabel(activeByYear[y] ?? 0, Object.values(ms).reduce((a, x) => a + x.n, 0))}</div>`; }).join("")}</div>
      <div class="muted" style="font-size:12px;margin-top:8px">Return % per month, marked to market (includes open positions).${bh ? " Second line in italics = buy &amp; hold of the asset that month (1x, no costs); cell colour stays the strategy's." : ""}<span class="month-trades"> <b>a</b> = trades open at any point in the month (a long trade counts in every month it spans), <b>c</b> = trades closed that month.</span> Total: <b>${totalTrades}</b> trades.</div>`;
  };
  renderHeatmap();
  el("month-bh-toggle").onchange = (ev) => { showBh = ev.target.checked; renderHeatmap(); };

  // benchmarks over the same span: S&P 500 and buy & hold of the traded asset (loaded apart, the data file can be large)
  api(`/api/benchmarks?path=${encodeURIComponent(params.path)}`).then((b) => {
    if (!el("bench")) return; // the user left this view
    const pp = (v, goodWhenNegative) => v === null || v === undefined ? "–" : `<span class="${(goodWhenNegative ? -v : v) > 0 ? "pos" : v ? "neg" : ""}">${v > 0 ? "+" : ""}${num(v, 1)}</span>`;
    const row = (x, label, why) => x
      ? `<tr title="${esc(`${x.name}: ${date(x.start)} → ${date(x.end)} · ${x.note || ""}`)}"><td>${label}</td><td class="num">${signed(x.returnPercent, 1, "%")}</td><td class="num">${pp(x.returnDiff)}</td><td class="num">${pct(x.maxDrawdownPercent, 1)}</td><td class="num">${pp(x.drawdownDiff, true)}</td></tr>`
      : `<tr title="${esc(why || "")}"><td>${label}</td><td class="num" colspan="4">not available</td></tr>`;
    el("bench").innerHTML = `<table class="bench"><thead><tr><th title="Same period as the backtest, unlevered, no costs">Reference</th><th class="num">Return</th><th class="num" title="Strategy return minus reference return, in percentage points">Δ ret</th><th class="num" title="Close-to-close max drawdown of the reference">Max DD</th><th class="num" title="Strategy max drawdown minus reference max drawdown, in percentage points (negative = the strategy drew down less)">Δ DD</th></tr></thead><tbody>
      <tr><td>Strategy</td><td class="num">${signed(r.total_return_percent, 1, "%")}</td><td></td><td class="num">${pct(r.max_drawdown_percent, 1)}</td><td></td></tr>
      ${row(b.sp500, "S&amp;P 500", b.errors.sp500)}${row(b.buyHold, "Buy &amp; hold", b.errors.buyHold)}</tbody></table>`;
    const toggle = el("month-bh-toggle");
    if (b.buyHold) { bhMonthly = b.buyHold.monthly; toggle.disabled = false; }
    else el("month-bh-label").title = `Buy & hold not available: ${b.errors.buyHold || "no data"}`;
  }).catch((error) => { if (el("bench")) el("bench").innerHTML = `<span class="err">Benchmarks: ${esc(error.message)}</span>`; });

  el("month-trades-toggle").onchange = (ev) => el("heatmap").classList.toggle("hide-month-trades", !ev.target.checked);

  // P&L histogram
  const pnls = d.series.tradePnls;
  if (pnls.length) {
    const lo = Math.min(...pnls), hi = Math.max(...pnls), n = Math.min(40, Math.max(8, Math.ceil(Math.sqrt(pnls.length))));
    const w = (hi - lo) / n || 1, bins = Array.from({ length: n }, (_, i) => ({ a: lo + i * w, c: 0 }));
    pnls.forEach((p) => bins[Math.min(n - 1, Math.floor((p - lo) / w))].c++);
    Charts.bars(el("c-hist"), { items: bins.map((b) => ({ label: num(b.a, 0), value: b.c, tip: `${num(b.a, 0)} … ${num(b.a + w, 0)}`, color: getComputedStyle(document.documentElement).getPropertyValue(b.a + w / 2 >= 0 ? "--pos" : "--neg") })), yFormat: (v) => num(v, 0) });
  } else el("c-hist").innerHTML = `<div class="muted">No trades</div>`;

  // price chart
  const trades = d.positions.map((p) => ({ id: p.id, side: p.type, open: p.openTime, close: p.closeTime, entry: p.entryPrice, exit: p.exitPrice, pnl: p.pnl, reason: p.exitReason }));
  const priceState = { data: m.data ? relPath(m.data) : "", timeframe: m.timeframe || "", range: null };
  const controls = el("price-controls");
  controls.innerHTML = `<select id="pc-data"><option value="">— data file —</option>${OV.data.map((f) => `<option ${f.path === priceState.data ? "selected" : ""}>${esc(f.path)}</option>`).join("")}</select>
    <select id="pc-tf">${TIMEFRAMES.map((t) => `<option value="${t}" ${t === priceState.timeframe ? "selected" : ""}>${t || "raw"}</option>`).join("")}</select>`;
  const loadPrice = async () => {
    const status = el("price-status");
    if (!priceState.data) { el("c-price").innerHTML = `<div class="empty">Choose the data file this result was run on.</div>`; return; }
    status.textContent = "Loading candles…";
    try {
      const [a, b] = priceState.range || [s.start - 3600, s.end];
      const c = await api(`/api/candles?${qs({ data: priceState.data, timeframe: priceState.timeframe, start: a, end: b, max: Math.floor(el("c-price").clientWidth / 4) })}`);
      const barSeconds = c.bars.length > 1 ? (c.bars[1][0] - c.bars[0][0]) / c.step : 60;
      Charts.candles(el("c-price"), { bars: c.bars, trades, step: c.step, barSeconds,
        onZoom: (x0, x1) => { priceState.range = [x0, x1]; loadPrice(); }, onReset: () => { priceState.range = null; loadPrice(); } });
      status.textContent = `${c.total.toLocaleString()} candles in view${c.step > 1 ? `, aggregated ${c.step}:1 for display` : ""}.`;
    } catch (err) { status.innerHTML = `<span class="err">${esc(err.message)}</span>`; el("c-price").innerHTML = ""; }
  };
  el("pc-data").onchange = (ev) => { priceState.data = ev.target.value; priceState.range = null; loadPrice(); };
  el("pc-tf").onchange = (ev) => { priceState.timeframe = ev.target.value; loadPrice(); };
  loadPrice();

  sortableTable(el("positions"), [
    { key: "id", label: "ID" },
    { key: "type", label: "Side", render: (p) => `<span class="badge ${p.type === "long" ? "accent" : ""}">${p.type}</span>` },
    { key: "openTime", label: "Open (UTC)", render: (p) => Charts.fullTime(p.openTime).slice(0, 16) },
    { key: "closeTime", label: "Close (UTC)", render: (p) => Charts.fullTime(p.closeTime).slice(0, 16) },
    { key: "hold", label: "Hold", sort: (p) => p.closeTime - p.openTime, render: (p) => dur(p.closeTime - p.openTime) },
    { key: "quantity", label: "Qty", num: true, render: (p) => num(p.quantity, 4) },
    { key: "entryPrice", label: "Entry", num: true, render: (p) => num(p.entryPrice) },
    { key: "exitPrice", label: "Exit", num: true, render: (p) => num(p.exitPrice) },
    { key: "fees", label: "Fees", num: true, sort: (p) => p.entryFee + p.exitFee, render: (p) => num(p.entryFee + p.exitFee) },
    { key: "pnl", label: "Net P&L", num: true, render: (p) => signed(p.pnl) },
    { key: "ret", label: "Return", num: true, sort: (p) => p.pnl / (p.entryPrice * p.quantity), render: (p) => signed(p.pnl / (p.entryPrice * p.quantity) * 100, 3, "%") },
    { key: "exitReason", label: "Exit", render: (p) => esc(p.exitReason || "signal") },
  ], d.positions, { onClick: (p) => { const pad = Math.max(3600, (p.closeTime - p.openTime) * 2); priceState.range = [p.openTime - pad, p.closeTime + pad]; loadPrice(); el("c-price").scrollIntoView({ behavior: "smooth", block: "center" }); } });
  if (d.rejected.length) sortableTable(el("rejected"), [
    { key: "time", label: "Time (UTC)", render: (x) => Charts.fullTime(x.time) }, { key: "type", label: "Side" },
    { key: "quantity", label: "Qty", num: true, render: (x) => num(x.quantity, 4) }, { key: "reason", label: "Reason" }], d.rejected);
}

function rejectionDiagnosis(d, cfg) {
  const counts = {};
  d.rejected.forEach((x) => counts[x.reason] = (counts[x.reason] || 0) + 1);
  const lines = Object.entries(counts).sort((a, b) => b[1] - a[1]).map(([k, v]) => `<li><b>${v}</b> × ${esc(k)}</li>`);
  const hints = [];
  if (counts["insufficient cash for margin and entry commission"]) {
    const qty = d.fills.find((f) => f.quantity)?.quantity;
    hints.push(cfg.entry_equity_fraction == null
      ? `No <code>entry_equity_fraction</code> was set, so orders without a size traded a fixed ${qty ?? 1} unit(s). With leverage ${cfg.leverage ?? "?"} the account could not always fund that notional. Re-run with an equity fraction (e.g. 0.99 at leverage 1) or an explicit size.`
      : `Sized entries did not fit the remaining cash at leverage ${cfg.leverage}. Lower the equity fraction or check for losses that drained the account.`);
  }
  if (counts["no next candle available for execution"]) hints.push("A signal on the final candle cannot fill; one such rejection is normal.");
  return `<ul>${lines.join("")}</ul>${hints.map((h) => `<div class="warn" style="margin-bottom:8px">⚠ ${h}</div>`).join("")}`;
}

function relPath(p) {
  const marker = `/${OV.root}/`;
  const i = p.lastIndexOf(marker);
  return i >= 0 ? p.slice(i + marker.length) : p;
}

// ------------------------------------------------------------------ compare
async function compare(params) {
  await loadOverview();
  const syms = symbols();
  const sym = params.symbol || syms[0];
  const pool = OV.results.results.filter((r) => r.symbol === sym);
  let selected = params.paths ? params.paths.split(",").filter((p) => pool.some((r) => r.path === p)) : [];
  if (!selected.length) selected = [...pool].sort((a, b) => (b.report.total_return_percent ?? -1e9) - (a.report.total_return_percent ?? -1e9)).slice(0, 5).map((r) => r.path);
  app.innerHTML = `<h1>Compare by symbol</h1><div class="subtitle">Pick runs of the same instrument. Check that period, timeframe, sizing and costs match before reading differences as edge.</div>
    <div class="chips">${syms.map((s) => `<a class="chip ${s === sym ? "active" : ""}" href="#/compare?symbol=${encodeURIComponent(s)}">${esc(s)}</a>`).join("") || '<span class="muted">No results yet.</span>'}</div>
    <div class="panel"><div class="row"><h2 style="margin:0">Runs for ${esc(sym || "–")}</h2><span class="spacer"></span><button id="cmp-go">Compare selected</button></div><div id="cmp-pick" style="margin-top:10px"></div></div>
    <div id="cmp-out"></div>`;
  const cols = [{ key: "sel", label: "", render: (r) => `<input type="checkbox" data-p="${esc(r.path)}" ${selected.includes(r.path) ? "checked" : ""}>` }, ...resultColumns()];
  sortableTable(el("cmp-pick"), cols, pool, { sortKey: "ret", maxHeight: "300px", onClick: (r) => { const box = el("cmp-pick").querySelector(`input[data-p="${CSS.escape(r.path)}"]`); box.checked = !box.checked; } });
  el("cmp-go").onclick = () => {
    const paths = [...el("cmp-pick").querySelectorAll("input:checked")].map((x) => x.dataset.p);
    location.hash = `#/compare?${qs({ symbol: sym, paths: paths.join(",") })}`;
  };
  if (selected.length) await renderComparison(selected);
}

async function renderComparison(paths) {
  const out = el("cmp-out");
  out.innerHTML = `<p class="muted">Loading ${paths.length} runs…</p>`;
  const { rows } = await api(`/api/compare?paths=${encodeURIComponent(paths.join(","))}`);
  const color = (i) => Charts.seriesColor(i);
  const name = (row) => row.summary.label + (rows.filter((x) => x.summary.label === row.summary.label).length > 1 ? ` (${row.summary.name})` : "");
  const metrics = [
    ["Net return %", (x) => x.report.total_return_percent, 1, (v) => signed(v, 2, "%")],
    ["CAGR %", (x) => x.stats.equity?.cagrPercent, 1, (v) => pct(v)],
    ["Max drawdown %", (x) => x.report.max_drawdown_percent, -1, (v) => pct(v)],
    ["Longest DD (days)", (x) => x.stats.equity?.longestDrawdownDays, -1, (v) => num(v, 1)],
    ["Sharpe", (x) => x.stats.equity?.sharpe, 1, (v) => num(v)],
    ["Sortino", (x) => x.stats.equity?.sortino, 1, (v) => num(v)],
    ["Calmar", (x) => x.stats.equity?.calmar, 1, (v) => num(v)],
    ["Profit factor", (x) => x.stats.trades.profitFactor === "inf" ? Infinity : x.stats.trades.profitFactor, 1, (v) => v === Infinity ? "∞" : num(v)],
    ["Trades", (x) => x.report.total_trades, 0, (v) => num(v, 0)],
    ["Win rate %", (x) => x.report.win_rate_percent, 1, (v) => pct(v)],
    ["Avg trade", (x) => x.stats.trades.avgTrade, 1, (v) => signed(v)],
    ["Payoff ratio", (x) => x.stats.trades.payoffRatio, 1, (v) => num(v)],
    ["Fees paid", (x) => x.stats.trades.totalFees, -1, (v) => num(v)],
    ["Exposure %", (x) => x.stats.equity?.exposurePercent, 0, (v) => pct(v, 1)],
    ["Rejected orders", (x) => x.report.rejected_orders, -1, (v) => num(v, 0)],
  ];
  const ctx = [
    ["Period", (x) => `${date(x.summary.start)} → ${date(x.summary.end)}`],
    ["Timeframe", (x) => x.summary.timeframe || "?"],
    ["Commission / slippage", (x) => x.summary.hasMetadata ? `${bp(x.summary.commission)} / ${bp(x.summary.slippage)}` : "?"],
    ["Sizing", (x) => x.summary.hasMetadata ? (x.summary.sizing ? `${x.summary.sizing} × equity` : "explicit / 1 unit") : "?"],
    ["Data", (x) => x.summary.data ? relPath(x.summary.data) : "?"],
  ];
  const mismatched = ctx.filter(([, f]) => new Set(rows.map(f)).size > 1).map(([k]) => k);
  out.innerHTML = `
    ${mismatched.length ? `<div class="panel warn">⚠ These runs differ in: <b>${mismatched.join(", ")}</b>. Differences in results may come from inputs rather than strategy logic.</div>` : ""}
    <div class="panel"><h2>Equity (return %, normalized to start)</h2><div class="chart-legend">${rows.map((x, i) => `<span style="--c:${color(i)}">${esc(name(x))}</span>`).join("")}</div><div class="chart" id="cmp-eq"></div>
      <h3>Drawdown %</h3><div class="chart short" id="cmp-dd"></div></div>
    <div class="panel"><h2>Metrics</h2><div class="table-wrap"><table><thead><tr><th>Metric</th>${rows.map((x, i) => `<th class="num"><span class="swatch" style="background:${color(i)}"></span><a href="#/result?path=${encodeURIComponent(x.summary.path)}">${esc(name(x))}</a></th>`).join("")}</tr></thead><tbody>
      ${metrics.map(([label, f, better, fmt]) => {
        const vals = rows.map(f), valid = vals.filter((v) => v !== null && v !== undefined && !Number.isNaN(v));
        const best = better ? (better > 0 ? Math.max(...valid) : Math.min(...valid)) : null, worst = better ? (better > 0 ? Math.min(...valid) : Math.max(...valid)) : null;
        return `<tr><td>${label}</td>${vals.map((v) => `<td class="num ${rows.length > 1 && better && v === best ? "best" : rows.length > 2 && better && v === worst ? "worst" : ""}">${fmt(v)}</td>`).join("")}</tr>`;
      }).join("")}
      ${ctx.map(([label, f]) => `<tr><td class="muted">${label}</td>${rows.map((x) => `<td class="num ${mismatched.includes(label) ? "warn" : "muted"}">${esc(f(x))}</td>`).join("")}</tr>`).join("")}
    </tbody></table></div></div>
    <div class="panel"><h2>Monthly returns %</h2><div id="cmp-monthly"></div></div>`;
  Charts.line(el("cmp-eq"), { series: rows.map((x, i) => {
    const base = x.report.initial_balance || (x.equity[0] && x.equity[0][1]) || 1;
    return { name: name(x), color: color(i), points: x.equity.map(([t, v]) => [t, v === null ? null : (v / base - 1) * 100]) };
  }), yFormat: (v) => `${num(v, 1)}%`, zeroLine: true });
  Charts.line(el("cmp-dd"), { series: rows.map((x, i) => ({ name: name(x), color: color(i), points: x.drawdown })), yFormat: (v) => `${num(v, 1)}%`, includeZero: true });
  const allMonths = [...new Set(rows.flatMap((x) => x.monthly.map((m) => m.month)))].sort();
  const lookup = rows.map((x) => Object.fromEntries(x.monthly.map((m) => [m.month, m.returnPercent])));
  el("cmp-monthly").innerHTML = `<div class="table-wrap" style="max-height:420px"><table><thead><tr><th>Month</th>${rows.map((x, i) => `<th class="num"><span class="swatch" style="background:${color(i)}"></span>${esc(name(x))}</th>`).join("")}</tr></thead><tbody>${allMonths.map((mo) =>
    `<tr><td>${mo}</td>${lookup.map((l) => `<td class="num">${l[mo] === undefined ? '<span class="muted">–</span>' : signed(l[mo], 2)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

// ------------------------------------------------------------------ run: backtests & tests
const activePolls = new Set();

async function run(params) {
  await loadOverview();
  const strategiesList = OV.strategies.filter((s) => !s.error);
  const cfg = OV.config;
  const field = (key, label, value, hint = "") => `<label>${label}<input type="text" name="${key}" value="${value ?? ""}" placeholder="${hint}"></label>`;
  app.innerHTML = `<h1>Run</h1><div class="subtitle">Backtests run in a subprocess via <code>dashboard.runner</code> (which can select any class in a strategy file). Output goes to <code>results/dashboard/&lt;SYMBOL&gt;/</code>.</div>
    <div class="grid two">
      <div class="panel"><h2>Backtest</h2>
        <form id="bt-form" class="form">
          <label>Strategy file<select name="strategy">${strategiesList.map((s) => `<option value="${esc(s.path)}" ${s.path === params.strategy ? "selected" : ""}>${esc(s.path)}</option>`).join("")}</select></label>
          <label>Class / version<select name="className"></select></label>
          <label>Data<select name="data">${OV.data.map((f) => `<option value="${esc(f.path)}" data-symbol="${esc(f.symbol || "")}" ${params.data && relPath(params.data) === f.path ? "selected" : ""}>${esc(f.path)} (${f.sizeMb} MB)</option>`).join("")}</select></label>
          <label>Timeframe<select name="timeframe">${TIMEFRAMES.map((t) => `<option value="${t}" ${t === (params.timeframe || "") ? "selected" : ""}>${t || "raw (as-is)"}</option>`).join("")}</select></label>
          ${field("symbol", "Symbol", "", "auto from data file")}
          ${field("outputName", "Output name", "", "auto")}
          ${field("initial_balance", "Initial balance", cfg.initial_balance)}
          ${field("leverage", "Leverage", cfg.leverage)}
          ${field("commission", "Commission (decimal / fill)", cfg.commission)}
          ${field("slippage", "Slippage (decimal / fill)", cfg.slippage)}
          ${field("entry_equity_fraction", "Entry equity fraction", cfg.entry_equity_fraction, "optional")}
          ${field("maintenance_margin_rate", "Maintenance margin rate", cfg.maintenance_margin_rate, "optional")}
          <div class="wide warn" id="bt-warn" style="grid-column:1/-1;font-size:12.5px"></div>
          <label class="wide"><span class="row"><button type="submit">▶ Run backtest</button><span class="muted" id="bt-hint"></span></span></label>
        </form>
      </div>
      <div class="panel"><h2>Tests</h2>
        <div class="muted" style="margin-bottom:10px">Runs <code>python -m unittest discover -v</code>. Run after any engine or strategy behaviour change.</div>
        <form id="t-form" class="form">
          <label>Directory<select name="directory"><option>tests</option><option>strategies/tests</option></select></label>
          <label>Pattern<input type="text" name="pattern" value="test*.py"></label>
          <label class="wide"><span class="row"><button type="submit">✓ Run tests</button><button type="button" class="ghost" id="t-all">Run full suite</button></span></label>
        </form>
        <h3>Recent jobs</h3><div id="jobs"></div>
      </div>
    </div>
    <div class="panel" id="job-panel" hidden><div class="row"><h2 id="job-title" style="margin:0"></h2><span id="job-status"></span><span class="spacer"></span><span id="job-actions"></span></div>
      <div class="muted mono" id="job-cmd" style="margin:6px 0;font-size:11.5px;word-break:break-all"></div><pre class="log" id="job-log"></pre></div>`;

  const form = el("bt-form");
  const fillClasses = () => {
    const s = strategiesList.find((x) => x.path === form.strategy.value);
    const pick = params.cls && s && s.classes.some((c) => c.name === params.cls) ? params.cls : s?.exported;
    form.className.innerHTML = (s?.classes || []).map((c) => `<option ${c.name === pick ? "selected" : ""}>${esc(c.name)}</option>`).join("");
    el("bt-hint").textContent = s?.header?.hypothesis ? `Hypothesis: ${s.header.hypothesis}` : "";
  };
  const checkSizing = () => {
    const warn = [];
    const lev = parseFloat(form.leverage.value), frac = parseFloat(form.entry_equity_fraction.value);
    if (!(frac > 0)) warn.push("⚠ <b>Entry equity fraction is empty</b>: any buy()/sell() without an explicit size trades <b>1 unit</b> of the base asset (1 BTC ≈ $100k). " +
      `With leverage ${num(lev, 0)} that needs ≈ $${num(100000 / (lev || 1), 0)} of cash per entry, so entries are rejected as "insufficient cash" once equity drops below it. Set e.g. 0.99 with leverage 1.`);
    else if (frac > lev) warn.push(`⚠ Entry equity fraction (${frac}) exceeds leverage (${lev}); every sized entry will be rejected.`);
    if (!form.timeframe.value && /_m1[_.]/i.test(form.data.value)) warn.push("⚠ Timeframe is <b>raw</b> on a 1-minute file: the strategy will see M1 bars. Strategies designed for H1 (e.g. range_fade) need timeframe H1.");
    el("bt-warn").innerHTML = warn.join("<br>");
  };
  ["leverage", "entry_equity_fraction", "timeframe", "data"].forEach((n) => form[n].addEventListener(form[n].tagName === "SELECT" ? "change" : "input", checkSizing));
  form.strategy.onchange = () => { params.cls = null; fillClasses(); };
  fillClasses();
  checkSizing();
  form.onsubmit = async (ev) => {
    ev.preventDefault();
    const fd = Object.fromEntries(new FormData(form));
    const overrides = {};
    for (const k of ["initial_balance", "leverage", "commission", "slippage", "entry_equity_fraction", "maintenance_margin_rate"]) if (fd[k] !== "") overrides[k] = fd[k];
    try {
      const job = await api("/api/run", { strategy: fd.strategy, className: fd.className, data: fd.data, timeframe: fd.timeframe, symbol: fd.symbol, outputName: fd.outputName, overrides });
      watchJob(job.id);
    } catch (err) { alert(err.message); }
  };
  el("t-form").onsubmit = async (ev) => {
    ev.preventDefault();
    const fd = Object.fromEntries(new FormData(ev.target));
    try { watchJob((await api("/api/tests", fd)).id); } catch (err) { alert(err.message); }
  };
  el("t-all").onclick = async () => { try { watchJob((await api("/api/tests", { directory: "tests", pattern: "test*.py" })).id); } catch (err) { alert(err.message); } };
  if (params.job) watchJob(params.job);
  refreshJobs();
}

async function refreshJobs() {
  const box = el("jobs"); if (!box) return;
  const jobs = await api("/api/jobs");
  box.innerHTML = jobs.length ? `<div class="list">${jobs.slice(0, 12).map((j) =>
    `<a href="#" data-job="${j.id}">${statusBadge(j.status)} ${esc(j.title)}<small>${new Date(j.started * 1000).toLocaleTimeString()}${j.finished ? ` · ${(j.finished - j.started).toFixed(1)}s` : ""}</small></a>`).join("")}</div>` : '<div class="muted">No jobs yet this session.</div>';
  box.querySelectorAll("[data-job]").forEach((a) => a.onclick = (e) => { e.preventDefault(); watchJob(a.dataset.job); });
}

const statusBadge = (s) => `<span class="badge ${s === "passed" ? "ok" : s === "running" ? "run" : "bad"}">${s}</span>`;

function colorLog(line) {
  const e = esc(line);
  if (/(\.\.\. ok$|^OK\b|Results exported)/.test(line)) return `<span class="ok">${e}</span>`;
  if (/(FAIL|ERROR|Error|Traceback|rejected)/.test(line)) return `<span class="bad">${e}</span>`;
  if (/^(Loading|Resampling|Starting|-{5,}|={5,})/.test(line)) return `<span class="dim">${e}</span>`;
  return e;
}

function watchJob(id) {
  activePolls.forEach((t) => clearTimeout(t)); activePolls.clear();
  const panel = el("job-panel"); if (!panel) return;
  panel.hidden = false;
  const log = el("job-log");
  log.innerHTML = "";
  let offset = 0;
  const tick = async () => {
    if (!document.body.contains(log)) return;
    let job;
    try { job = await api(`/api/jobs/${id}?offset=${offset}`); } catch (err) { log.innerHTML += colorLog(err.message); return; }
    el("job-title").textContent = job.title;
    el("job-status").innerHTML = statusBadge(job.status) + (job.finished ? ` <span class="muted">${(job.finished - job.started).toFixed(1)}s</span>` : "");
    el("job-cmd").textContent = job.command;
    if (job.log.length) {
      const stick = log.scrollTop + log.clientHeight >= log.scrollHeight - 20;
      log.insertAdjacentHTML("beforeend", job.log.map(colorLog).join("\n") + "\n");
      if (stick) log.scrollTop = log.scrollHeight;
    }
    offset = job.logLength;
    const actions = el("job-actions");
    if (job.status === "running") {
      actions.innerHTML = `<button class="ghost small" id="job-cancel">Cancel</button>`;
      el("job-cancel").onclick = () => api(`/api/jobs/${id}/cancel`, {});
      const t = setTimeout(tick, 600); activePolls.add(t);
    } else {
      actions.innerHTML = job.kind === "backtest" && job.status === "passed" ? `<a href="#/result?path=${encodeURIComponent(job.output)}"><button class="small">Open result →</button></a>` : "";
      if (job.kind === "backtest" && job.status === "passed") loadOverview(true);
      refreshJobs();
    }
  };
  tick();
  panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

// ------------------------------------------------------------------ research notes
let researchQuery = ""; // kept across note navigation so the filtered list survives opening a result
document.addEventListener("keydown", (e) => {
  const box = el("note-search");
  if (e.key === "/" && box && !e.target.closest("input,textarea,select") && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); box.focus(); box.select(); }
});
async function research(params) {
  await loadOverview();
  const notes = OV.research;
  const path = params.path || (notes[0] && notes[0].path);
  app.innerHTML = `<div class="split">
    <div class="panel list">
      <div class="search"><input type="search" id="note-search" placeholder="Search notes…  ( / )" autocomplete="off" spellcheck="false" value="${esc(researchQuery)}"><div class="hint" id="note-search-hint"></div></div>
      <div class="list" id="note-list"></div></div>
    <div class="panel" id="note">${path ? "Loading…" : ""}</div></div>`;
  const terms = () => researchQuery.toLowerCase().split(/\s+/).filter(Boolean);
  const mark = (text) => {
    const t = terms(); if (!t.length) return esc(text);
    const re = new RegExp(`(${t.map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
    return String(text).split(re).map((part, i) => i % 2 ? `<mark>${esc(part)}</mark>` : esc(part)).join("");
  };
  const renderList = (items, searching) => {
    const groups = {};
    for (const n of items) (groups[n.group] ||= []).push(n);
    el("note-list").innerHTML = Object.entries(groups).map(([g, rows]) => `<div class="group">${esc(g)}</div>${rows.map((n) =>
      `<a href="#/research?path=${encodeURIComponent(n.path)}" class="${n.path === path ? "active" : ""}">${mark(n.title)}<small>${mark(n.path.split("/").pop())}${n.count ? ` · ${n.count} match${n.count === 1 ? "" : "es"}` : ""}</small>${n.snippet ? `<small class="snippet">${mark(n.snippet)}</small>` : ""}</a>`).join("")}`).join("")
      || `<div class="muted pad">${searching ? "No notes match." : "No notes in trading-research-findings/."}</div>`;
    el("note-search-hint").textContent = searching ? `${items.length} of ${notes.length} notes` : "";
  };
  let seq = 0, timer = null;
  const search = async () => {
    const mine = ++seq;
    if (!terms().length) return renderList(notes, false);
    try {
      const hits = await api(`/api/research/search?q=${encodeURIComponent(researchQuery)}`);
      if (mine === seq && el("note-list")) renderList(hits, true);
    } catch (err) { if (mine === seq && el("note-search-hint")) el("note-search-hint").textContent = err.message; }
  };
  const box = el("note-search");
  box.oninput = () => { researchQuery = box.value; clearTimeout(timer); timer = setTimeout(search, 150); };
  box.onkeydown = (e) => {
    if (e.key === "Escape" && box.value) { box.value = ""; box.oninput(); }
    else if (e.key === "Enter") { const first = el("note-list").querySelector("a"); if (first) location.hash = first.getAttribute("href"); }
  };
  search();
  if (!path) return;
  try {
    const f = await api(`/api/file?path=${encodeURIComponent(path)}`);
    const related = OV.strategies.filter((s) => s.hypothesisDoc === f.path);
    const isMd = f.path.endsWith(".md");
    const head = `<div class="row" style="margin-bottom:8px"><span class="badge">${esc(f.path)}</span>${related.map((s) => `<a class="badge accent" href="#/strategies?path=${encodeURIComponent(s.path)}">strategy: ${esc(s.path)}</a>`).join("")}<span class="spacer"></span>${isMd ? `<button class="ghost small" id="note-pdf" title="Download this note as PDF">⬇ PDF</button>` : ""}</div>`;
    let body;
    if (f.path.endsWith(".md")) body = `<div class="md">${Markdown.render(f.text, f.path)}</div>`;
    else if (f.path.endsWith(".json")) { let t = f.text; try { t = JSON.stringify(JSON.parse(t), null, 2); } catch (_) { /* raw */ } body = `<pre class="source mono">${esc(t.length > 400000 ? t.slice(0, 400000) + "\n…truncated" : t)}</pre>`; }
    else body = `<pre class="source mono">${esc(f.text)}</pre>`;
    el("note").innerHTML = head + body;
    if (isMd) el("note-pdf").onclick = () => printPdf(pdfName(f.path), printMeta(f.path) + Markdown.render(f.text, f.path));
  } catch (err) { el("note").innerHTML = `<div class="err">${esc(err.message)}</div>`; }
}

// ------------------------------------------------------------------ boot
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem("bt-theme", theme); } catch (_) { /* storage unavailable */ }
}
(function initTheme() {
  let saved = null;
  try { saved = localStorage.getItem("bt-theme"); } catch (_) { /* storage unavailable */ }
  applyTheme(saved || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
})();
el("theme").onclick = () => { applyTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"); route(); };
el("refresh").onclick = async () => { await loadOverview(true); route(); };
window.addEventListener("hashchange", route);
route();
