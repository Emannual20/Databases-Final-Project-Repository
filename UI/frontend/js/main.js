// Entry point: checks the backend connection and switches between screens.
//   #/                          start: daily check-in + map of the sites
//   #/site/<id>                 factory floor of one site
//   #/site/<id>/machine/<id>    the same, with that machine's panel open
//   #/view                      the list view (Sites | Machines | Details)
import { getJSON } from "./api.js";
import { renderMap } from "./views/map.js";
import { renderFloor } from "./views/floor.js";
import { renderList } from "./views/list.js";

const view = document.getElementById("view");

function route() {
  const hash = location.hash || "#/";
  const site = hash.match(/^#\/site\/(\d+)(?:\/machine\/(\d+))?$/);
  const isList = hash === "#/view";

  document.querySelectorAll("[data-nav]").forEach((a) =>
    a.classList.toggle("active", a.dataset.nav === (isList ? "view" : "map")));
  window.scrollTo(0, 0);

  if (site) return renderFloor(view, Number(site[1]), site[2] ? Number(site[2]) : null);
  if (isList) return renderList(view);
  return renderMap(view);
}

async function checkBackend() {
  const status = document.getElementById("status");
  try {
    const h = await getJSON("/api/health");
    status.textContent = `● connected · ${h.row_counts.machine} machines`;
    status.className = "status ok";
  } catch (e) {
    status.textContent = `● backend not reachable`;
    status.title = e.message;
    status.className = "status err";
  }
}

window.addEventListener("hashchange", route);
checkBackend();
route();
