// Talks to the Python backend (UI/backend/app.py).

// Same origin as the page, under the page's own base path: "" when the app is
// served at "/" (local development), "/machinex" when a reverse proxy serves
// it at "/machinex/" (Azure deployment). Every request goes through API, and
// all static assets and module imports are relative, so nothing else depends
// on the mount point.
import { API } from "./api-base.js";
import { csrfToken, sessionLost } from "./auth.js";
export { API };

async function parse(res) {
  let data = {};
  try { data = await res.json(); } catch { /* non-JSON error page */ }
  if (res.status === 401 && data.code === "auth_required") sessionLost();
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}

// Every view gets one AbortController per render (see viewSignal in main.js):
// leaving the view or changing the shared selection cancels its requests,
// so a slow old response can never overwrite a newer one.
export async function getJSON(path, { signal } = {}) {
  return parse(await fetch(API + path, { signal }));
}

export async function postJSON(path, body = {}, { signal } = {}) {
  return parse(await fetch(API + path, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(csrfToken() ? { "X-CSRF-Token": csrfToken() } : {}) },
    body: JSON.stringify(body),
    signal,
  }));
}

// "/api/x" + {a: 1, b: null} -> "/api/x?a=1" (null/undefined/"" dropped)
export function url(path, params = {}) {
  const q = Object.entries(params).filter(([, v]) => v !== null && v !== undefined && v !== "")
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v)}`).join("&");
  return q ? `${path}?${q}` : path;
}

export const isAbort = (e) => e && (e.name === "AbortError" || /aborted/i.test(e.message || ""));
