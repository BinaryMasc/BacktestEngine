// author: Claude Opus 5.5
// hypothesis: n/a (tooling) - minimal, escape-first Markdown renderer for research notes
// version: 1.0.0
"use strict";

const Markdown = (() => {
  const esc = (s) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

  function inline(text, linkBase) {
    const codes = [];
    let out = esc(text).replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
    out = out
      .replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (_, alt, src) => `<em class="muted">[image: ${alt || src}]</em>`)
      .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, label, href) => `<a href="${resolveLink(href, linkBase)}"${/^https?:/.test(href) ? ' target="_blank" rel="noopener noreferrer"' : ""}>${label}</a>`)
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^\w*])\*([^*\n]+)\*(?!\w)/g, "$1<em>$2</em>")
      .replace(/(^|[^\w])_([^_\n]+)_(?!\w)/g, "$1<em>$2</em>");
    return out.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${codes[+i]}</code>`);
  }

  function resolveLink(href, base) {
    if (/^(https?:|#|mailto:)/.test(href)) return /^javascript:/i.test(href) ? "#" : href;
    // Relative link inside the project: open it in the dashboard viewer.
    const parts = (base ? base.split("/").slice(0, -1) : []).concat(href.split("#")[0].split("/"));
    const stack = [];
    for (const p of parts) { if (p === "..") stack.pop(); else if (p && p !== ".") stack.push(p); }
    return `#/research?path=${encodeURIComponent(stack.join("/"))}`;
  }

  function render(src, linkBase) {
    const lines = src.replace(/\r\n?/g, "\n").split("\n");
    const html = [];
    let i = 0;
    const isTableSep = (l) => /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(l);
    const cells = (l) => l.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
    while (i < lines.length) {
      const line = lines[i];
      if (/^```/.test(line)) {
        const buf = []; i++;
        while (i < lines.length && !/^```/.test(lines[i])) buf.push(lines[i++]);
        i++; html.push(`<pre><code>${esc(buf.join("\n"))}</code></pre>`); continue;
      }
      const h = line.match(/^(#{1,6})\s+(.*)$/);
      if (h) { html.push(`<h${h[1].length}>${inline(h[2], linkBase)}</h${h[1].length}>`); i++; continue; }
      if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) { html.push("<hr>"); i++; continue; }
      if (line.includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1])) {
        const head = cells(line); i += 2;
        const rows = [];
        while (i < lines.length && lines[i].includes("|") && lines[i].trim()) rows.push(cells(lines[i++]));
        html.push(`<table><thead><tr>${head.map((c) => `<th>${inline(c, linkBase)}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${inline(c, linkBase)}</td>`).join("")}</tr>`).join("")}</tbody></table>`);
        continue;
      }
      if (/^>\s?/.test(line)) {
        const buf = [];
        while (i < lines.length && /^>\s?/.test(lines[i])) buf.push(lines[i++].replace(/^>\s?/, ""));
        html.push(`<blockquote>${render(buf.join("\n"), linkBase)}</blockquote>`); continue;
      }
      if (/^\s*([-*+]|\d+[.)])\s+/.test(line)) {
        const ordered = /^\s*\d/.test(line);
        const items = [];
        while (i < lines.length && (/^\s*([-*+]|\d+[.)])\s+/.test(lines[i]) || (/^\s{2,}\S/.test(lines[i]) && items.length))) {
          const m = lines[i].match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/);
          if (m && m[1].length < 2) items.push({ text: m[3], sub: [] });
          else items[items.length - 1].sub.push(lines[i].replace(/^\s{2,4}/, ""));
          i++;
        }
        const tag = ordered ? "ol" : "ul";
        html.push(`<${tag}>${items.map((it) => `<li>${inline(it.text, linkBase)}${it.sub.length ? render(it.sub.join("\n"), linkBase) : ""}</li>`).join("")}</${tag}>`);
        continue;
      }
      if (!line.trim()) { i++; continue; }
      const buf = [];
      while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|```|>|\s*([-*+]|\d+[.)])\s+)/.test(lines[i])
        && !(lines[i].includes("|") && i + 1 < lines.length && isTableSep(lines[i + 1]))) buf.push(lines[i++]);
      html.push(`<p>${buf.map((l) => inline(l, linkBase)).join("<br>")}</p>`);
    }
    return html.join("\n");
  }
  return { render };
})();
