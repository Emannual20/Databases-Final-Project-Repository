// Application chrome: the context (filter) bar at the top and the navigation
// menu on the left can each be PINNED (always visible, in the page layout) or
// UNPINNED (default: hidden until needed, then shown over the page).
//
// Unpinned, a bar appears when the mouse reaches its edge of the window, when
// its handle button is pressed (mouse, touch, keyboard, screen reader), or when
// keyboard focus moves into it. It hides again once the pointer has left it
// (after a short delay, so small movements never make it flicker) unless a
// field inside it is being used (an open dropdown, the date picker, keyboard
// focus). Escape hides it and returns focus to its handle.
//
// Both choices are independent and kept in this browser (localStorage).
// Showing or hiding an unpinned bar never changes the page layout (it floats
// over the page); pinning or unpinning does, so charts are told to resize.

const KEY = { top: "machinex.pin.top", nav: "machinex.pin.nav" };
const EDGE = 6;               // px from the window edge that reveals a bar
const HIDE_DELAY = 650;       // ms after the pointer left a bar
const MARGIN = 18;            // px around a bar that still counts as inside (hysteresis)
const NARROW = "(max-width: 820px)";

const body = document.body;
const state = {
  top: { pinned: localStorage.getItem(KEY.top) === "1", shown: false, timer: null },
  nav: { pinned: localStorage.getItem(KEY.nav) === "1", shown: false, timer: null },
};
let keyboard = false;          // was the last interaction a key press? (keeps keyboard focus inside a bar)

const el = (id) => document.getElementById(id);
const bar = (which) => (which === "top" ? el("ctxbar") : el("sidenav"));
const handle = (which) => el(which === "top" ? "top-handle" : "nav-handle");
const narrow = () => matchMedia(NARROW).matches;

export const isPinned = (which) => state[which].pinned;

function apply() {
  for (const w of ["top", "nav"]) {
    const s = state[w];
    body.classList.toggle(`${w}-pinned`, s.pinned);
    body.classList.toggle(`${w}-auto`, !s.pinned);
    body.classList.toggle(`${w}-shown`, !s.pinned && s.shown);
    const h = handle(w);
    if (h) h.setAttribute("aria-expanded", String(s.pinned || s.shown));
    document.querySelectorAll(`[data-pin="${w}"]`).forEach((b) => {
      b.setAttribute("aria-pressed", String(s.pinned));
      const label = s.pinned ? `Unpin the ${w === "top" ? "filter bar" : "menu"} (hide it automatically)`
                             : `Pin the ${w === "top" ? "filter bar" : "menu"} (keep it visible)`;
      b.title = label;
      b.setAttribute("aria-label", label);
      b.classList.toggle("on", s.pinned);
    });
    // A hidden, unpinned bar is out of the tab order only for its contents that are not reachable anyway;
    // focus entering it reveals it (see focusin below), so it stays keyboard accessible.
    bar(w)?.setAttribute("data-hidden", String(!s.pinned && !s.shown));
  }
}

export function show(which, { focus = false } = {}) {
  const s = state[which];
  clearTimeout(s.timer);
  if (s.pinned) return;
  if (!s.shown) { s.shown = true; apply(); }
  if (focus) bar(which)?.querySelector("select, input, button, a[href]")?.focus();
}

export function hide(which, { returnFocus = false } = {}) {
  const s = state[which];
  clearTimeout(s.timer);
  if (s.pinned || !s.shown) return;
  s.shown = false;
  apply();
  if (returnFocus) handle(which)?.focus();
}

function scheduleHide(which) {
  const s = state[which];
  if (s.pinned || !s.shown || s.timer) return;
  s.timer = setTimeout(() => { s.timer = null; if (!locked(which)) hide(which); }, HIDE_DELAY);
}

function cancelHide(which) {
  clearTimeout(state[which].timer);
  state[which].timer = null;
}

// A bar stays while one of its fields is in use (dropdown, date picker, text) or, after keyboard
// navigation, while focus is inside it. A mouse click on a menu link does not hold the menu open.
function locked(which) {
  const b = bar(which);
  const a = document.activeElement;
  if (!b || !a || !b.contains(a)) return false;
  if (a.matches("select, input, textarea")) return true;
  return keyboard;
}

function inside(which, x, y) {
  const b = bar(which);
  if (!b) return false;
  const r = b.getBoundingClientRect();
  return x >= r.left - MARGIN && x <= r.right + MARGIN && y >= r.top - MARGIN && y <= r.bottom + MARGIN;
}

export function setPinned(which, pinned) {
  const s = state[which];
  s.pinned = pinned;
  s.shown = false;
  cancelHide(which);
  localStorage.setItem(KEY[which], pinned ? "1" : "0");
  apply();
  // The page layout changed: let every chart take its new size once the transition is over.
  setTimeout(() => window.dispatchEvent(new Event("resize")), 260);
}

// The pin buttons live inside re-rendered markup (the context bar is redrawn on every change), so one
// delegated listener handles them all.
document.addEventListener("click", (e) => {
  const pin = e.target.closest?.("[data-pin]");
  if (pin) { setPinned(pin.dataset.pin, !state[pin.dataset.pin].pinned); return; }
  const h = e.target.closest?.("#top-handle, #nav-handle");
  if (h) {
    const w = h.id === "top-handle" ? "top" : "nav";
    if (state[w].shown) hide(w); else show(w, { focus: true });
    return;
  }
  // Touch and click outside an open, unpinned bar close it (dialogs are separate: they do not count).
  for (const w of ["top", "nav"]) {
    const s = state[w];
    if (s.pinned || !s.shown) continue;
    if (bar(w)?.contains(e.target) || e.target.closest?.("dialog")) continue;
    hide(w);
  }
});

document.addEventListener("pointermove", (e) => {
  if (e.pointerType !== "mouse") return;       // touch and pen use the handle buttons
  keyboard = false;
  const { clientX: x, clientY: y } = e;
  for (const w of ["top", "nav"]) {
    const s = state[w];
    if (s.pinned) continue;
    const atEdge = w === "top" ? y <= EDGE && !(state.nav.shown && x < (bar("nav")?.getBoundingClientRect().right ?? 0))
                               : x <= EDGE;
    if (atEdge) { show(w); continue; }
    if (!s.shown) continue;
    if (inside(w, x, y)) cancelHide(w); else scheduleHide(w);
  }
}, { passive: true });

// The pointer left the window: hide whatever is not in use.
document.documentElement.addEventListener("mouseleave", () => {
  for (const w of ["top", "nav"]) scheduleHide(w);
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Tab" || e.key.startsWith("Arrow")) keyboard = true;
  if (e.key !== "Escape") return;
  for (const w of ["top", "nav"]) {
    if (!state[w].pinned && state[w].shown && bar(w)?.contains(document.activeElement)) {
      hide(w, { returnFocus: true });
      e.preventDefault();
    }
  }
});
document.addEventListener("pointerdown", () => { keyboard = false; }, { capture: true });

// Keyboard (and screen-reader) focus moving into a hidden bar reveals it; leaving it hides it.
document.addEventListener("focusin", (e) => {
  for (const w of ["top", "nav"]) {
    if (!state[w].pinned && bar(w)?.contains(e.target)) { cancelHide(w); show(w); }
  }
});
document.addEventListener("focusout", (e) => {
  for (const w of ["top", "nav"]) {
    const b = bar(w);
    if (state[w].pinned || !state[w].shown || !b?.contains(e.target)) continue;
    if (e.relatedTarget && b.contains(e.relatedTarget)) continue;
    if (keyboard) scheduleHide(w);
  }
});

// Following a menu link: on a phone or tablet the open menu closes; with a mouse it hides once the
// pointer leaves it.
window.addEventListener("hashchange", () => {
  if (narrow()) hide("nav");
});

export function initChrome() {
  apply();
}
