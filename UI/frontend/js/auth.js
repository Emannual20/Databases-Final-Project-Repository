// Public demo mode and administrator sign-in.
//
// Public visitors (the default) can explore everything; controls that would
// change shared records carry data-admin="<explanation>" and are disabled
// here, with the explanation as their tooltip. The server enforces the same
// rule on every write (401/403), so this is only the visible half.
//
// The session lives in an HttpOnly cookie the page cannot read. The CSRF
// token is kept in memory only (never localStorage) and sent as X-CSRF-Token.
import { API } from "./api-base.js";

const state = { mode: "public", username: null, csrf: null, loaded: false };
const listeners = new Set();

export const isAdmin = () => state.mode === "admin";
export const csrfToken = () => state.csrf;
export const onAuth = (fn) => listeners.add(fn);

function set(s, { quiet = false } = {}) {
  const before = state.mode;
  state.mode = s.authenticated ? "admin" : "public";
  state.username = s.authenticated ? s.username : null;
  state.csrf = s.authenticated ? s.csrf_token : null;
  state.loaded = true;
  document.body.classList.toggle("mx-public", state.mode === "public");
  document.body.classList.toggle("mx-admin", state.mode === "admin");
  gate(document);
  renderSlots();
  if (!quiet && before !== state.mode) listeners.forEach((fn) => fn(state));
}

async function call(path, body) {
  const res = await fetch(API + path, body === undefined ? { cache: "no-store" } : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), cache: "no-store" });
  let data = {};
  try { data = await res.json(); } catch { /* empty body */ }
  return { ok: res.ok, status: res.status, data };
}

export async function loadSession() {
  try { set((await call("/api/auth/session")).data, { quiet: true }); }
  catch { set({ authenticated: false }, { quiet: true }); }
}

// Called by api.js when the server says the session is gone (expired, revoked).
export function sessionLost() {
  if (state.mode === "admin") {
    set({ authenticated: false });
    showToast("Your administrator session has ended. You are back in the public read-only demo.", true);
  }
}

async function logout() {
  await call("/api/auth/logout", {}).catch(() => {});
  set({ authenticated: false });
  showToast("Signed out. Public demo — read only.");
}

// ---- gating ---------------------------------------------------------------
function gate(root) {
  const admin = isAdmin();
  root.querySelectorAll?.("[data-admin]").forEach((el) => {
    if (!admin) {
      if (!el.disabled) { el.disabled = true; el.dataset.adminLocked = "1"; }
      el.title = el.dataset.admin;
      el.setAttribute("aria-disabled", "true");
      el.closest("label")?.setAttribute("title", el.dataset.admin);
    } else {
      if (el.dataset.adminLocked) { el.disabled = false; delete el.dataset.adminLocked; }
      if (el.title === el.dataset.admin) el.removeAttribute("title");
      el.removeAttribute("aria-disabled");
      const lab = el.closest("label");
      if (lab?.title === el.dataset.admin) lab.removeAttribute("title");
    }
  });
}

// Views render with innerHTML at any time; gate whatever appears, and undo any
// code path that re-enables a protected control while in public mode.
new MutationObserver((records) => {
  if (!state.loaded) return;
  for (const r of records) {
    if (r.type === "attributes") { if (!isAdmin() && r.target.matches?.("[data-admin]") && !r.target.disabled) gate(r.target.parentNode || document); }
    else r.addedNodes.forEach((n) => { if (n.nodeType === 1) { if (n.matches("[data-admin]")) gate(n.parentNode); else gate(n); } });
  }
}).observe(document.documentElement, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled"] });

// ---- header indicator ------------------------------------------------------
export function authSlotHTML() {
  return `<span class="auth-slot" id="auth-slot">${slotInner()}</span>`;
}

function slotInner() {
  return isAdmin()
    ? `<span class="auth-chip admin" title="Signed in as ${escapeHTML(state.username)}">● Administrator Mode</span>
       <button class="btn small" type="button" data-auth="logout">Logout</button>`
    : `<span class="auth-chip public" title="Anyone with the link can explore MachineX. Changing shared records needs an administrator.">Public Demo — Read Only</span>
       <button class="btn small" type="button" data-auth="login">Admin Login</button>`;
}

function renderSlots() {
  document.querySelectorAll("#auth-slot").forEach((el) => { el.innerHTML = slotInner(); });
}

document.addEventListener("click", (e) => {
  const b = e.target.closest?.("[data-auth]");
  if (!b) return;
  if (b.dataset.auth === "login") openLogin();
  else logout();
});

// ---- sign-in dialog ----------------------------------------------------------
function openLogin() {
  let dlg = document.getElementById("login-dialog");
  if (!dlg) {
    dlg = document.createElement("dialog");
    dlg.id = "login-dialog";
    dlg.className = "login-dialog";
    dlg.innerHTML = `
      <form id="login-form" novalidate>
        <h2>Administrator sign-in</h2>
        <p class="hint">Only needed to change shared records (tasks, inspections, plans, scenarios). Everything else is open to everyone.</p>
        <label class="ctx-field"><span>Username</span><input name="username" autocomplete="username" required maxlength="64" spellcheck="false"></label>
        <label class="ctx-field"><span>Password</span><input name="password" type="password" autocomplete="current-password" required maxlength="1024"></label>
        <div class="login-msg" role="alert" aria-live="assertive"></div>
        <div class="chips-row"><button class="btn primary" type="submit">Sign in</button><button class="btn" type="button" data-close>Cancel</button></div>
      </form>`;
    document.body.appendChild(dlg);
    dlg.querySelector("[data-close]").onclick = () => dlg.close();
    dlg.addEventListener("close", () => { dlg.querySelector("form").reset(); dlg.querySelector(".login-msg").textContent = ""; });
    dlg.querySelector("form").onsubmit = async (ev) => {
      ev.preventDefault();
      const f = ev.target, msg = f.querySelector(".login-msg"), go = f.querySelector("[type=submit]");
      const username = f.elements.username.value.trim(), password = f.elements.password.value;
      if (!username || !password) { msg.textContent = "Enter the username and the password."; return; }
      go.disabled = true;
      msg.textContent = "Signing in…";
      try {
        const r = await call("/api/auth/login", { username, password });
        f.elements.password.value = "";
        if (!r.ok) { msg.textContent = r.data.error || "Sign-in failed."; return; }
        dlg.close();
        set(r.data);
        showToast("Administrator Mode: changes you make are saved for everyone.");
      } catch {
        msg.textContent = "The server could not be reached.";
      } finally { go.disabled = false; }
    };
  }
  dlg.showModal();
  dlg.querySelector("[name=username]").focus();
}

function showToast(msg, isErr = false) {
  const t = document.getElementById("toast");
  if (!t) return;
  t.textContent = msg;
  t.className = `toast show ${isErr ? "err" : ""}`;
  setTimeout(() => { t.className = "toast"; }, 4200);
}

function escapeHTML(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
