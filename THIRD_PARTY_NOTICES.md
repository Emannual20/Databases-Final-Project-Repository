# Third-party libraries (vendored in `UI/frontend/vendor/`)

All libraries are served from this repository: the interface makes **no request to any CDN, font service or telemetry endpoint** (verified by `tools/e2e/test_e2e.py`, which fails on any request to a host other than 127.0.0.1). Versions are taken from the npm lockfile used to fetch them; each folder keeps the upstream licence file.

| Library | Version | Licence | Used for | File |
|---|---|---|---|---|
| Apache ECharts | 5.5.1 (zrender 5.6.0) | Apache-2.0 (zrender BSD-3-Clause) | all charts | `echarts/echarts.min.js` + `LICENSE`, `NOTICE` |
| vis-timeline | 7.7.3 (vis-data 7.1.9) | Apache-2.0 OR MIT | no longer used (the lifecycle page was removed) | `vis-timeline/vis-timeline-graph2d.min.js/.css` + licences |
| Cytoscape.js | 3.30.2 | MIT | ER diagram | `cytoscape/cytoscape.min.js` + `LICENSE` |
| FullCalendar | 6.1.15 | MIT | maintenance planning calendar | `fullcalendar/index.global.min.js` + `LICENSE.md` |
| Tabulator | 6.3.0 | MIT | machine explorer table | `tabulator/tabulator.min.js/.css` + `LICENSE` |
| three.js | 0.169.0 (r169) | MIT | 3D factory (`three.module.min.js`, `addons/OrbitControls.js`) | `three/` + `LICENSE` |

The backend uses only the Python standard library (`http.server`, `sqlite3`). Test-only tool: Playwright for Python (Apache-2.0) driving the locally installed Chrome; not needed to run the application.
