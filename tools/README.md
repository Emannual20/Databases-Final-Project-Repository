# Tools

Helper scripts for demonstrations, tests and measurements. Run them from the repository folder. Each file explains its options at the top.

| Script | Purpose |
| --- | --- |
| [`demo/coexistence_demo_db.py`](demo/coexistence_demo_db.py) | Creates the demonstration database used in the [quick start](../MachineX-schema/README.md#quick-start) |
| [`demo/alert_demo_db.py`](demo/alert_demo_db.py) | Creates a small demonstration of the immediate alerts |
| [`e2e/test_e2e.py`](e2e/test_e2e.py) | Browser tests ([testing guide](../docs/TESTING.md)) |
| [`perf/measure.py`](perf/measure.py) | Measures API response times |
| [`perf/measure_pages.py`](perf/measure_pages.py) | Measures page loading times |
| [`docs/generate_docs.py`](docs/generate_docs.py) | Generates the [API](../docs/web-app/api.md) and [database diagram](../docs/web-app/schema-er.md) pages |

The demonstration scripts work on a new copy and never change the source database.
