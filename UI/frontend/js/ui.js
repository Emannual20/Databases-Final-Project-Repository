// Small shared helpers for building HTML.

// Escape any value before putting it into HTML.
export const esc = (v) => String(v ?? "—").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

export const fmt = (n, d = 2) => (n == null ? "—" : Number(n).toFixed(d));

export function table(headers, rows) {
  if (!rows.length) return `<p class="hint">None recorded</p>`;
  const head = headers.map((h) => `<th>${esc(h)}</th>`).join("");
  const body = rows.map((r) => `<tr>${r.map((c) =>
    typeof c === "number" ? `<td class="num">${esc(c)}</td>` : `<td>${esc(c)}</td>`).join("")}</tr>`).join("");
  return `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}

// One colour per machine type (source model). Okabe-Ito palette: stays
// distinguishable for colour-blind users. Squares also carry a text label.
export const MACHINE_TYPES = {
  model1: { color: "#0072B2", label: "CNC machining centre" },
  model2: { color: "#E69F00", label: "Test bench" },
  model3: { color: "#009E73", label: "Hydraulic assembly fixture" },
  model4: { color: "#CC79A7", label: "Assembly-line station" },
};

// "Machining Centre 3" -> "MC3", "Line Station 12" -> "LS12"
export function shortLabel(machineName) {
  const parts = machineName.trim().split(/\s+/);
  const num = parts.pop();
  return parts.map((w) => w[0].toUpperCase()).join("") + num;
}

export const loading = `<p class="hint pad">Loading…</p>`;
export const errorBox = (e) => `<p class="error pad">${esc(e.message || e)}</p>`;
