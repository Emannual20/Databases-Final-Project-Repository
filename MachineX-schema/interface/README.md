# MachineX course interface

This is the official course interface of MachineX. It runs in the browser on Datasette. You can run the ten maintenance queries (Q1 to Q10) and manage work orders without writing SQL.

This folder contains the input checks and the work-order code. The interface starts from [`serve.py`](../serve.py) in the folder above.

Looking for the maps, the 3D factory and the technician accounts? They are in the separate [web application](../../UI/README.md).

## Run it

You need [uv](https://docs.astral.sh/uv/) and Git. Clone the repository, then run these commands in the `MachineX-schema` folder:

```powershell
uv sync
uv run python ingest.py
uv run python serve.py --open
```

The first two commands are only needed once. They install the libraries, download the data and build `machinex.db`.

The browser opens at http://127.0.0.1:8001/. To try it:

1. Open **Q1**.
2. Enter `2015-03-31 06:00:00` for `as_of` and leave `plant` empty.
3. Click **Run query**. Machining Centre 3 in Gütersloh comes first.

Work orders are under **Menu → Work orders**. Press **Ctrl+C** in the terminal to stop.

| Option | Effect |
| --- | --- |
| `--open` | Opens the browser signed in, so you can create and change work orders |
| `--read-only` | Nobody can change anything |
| `--db demo/machinex.db` | Uses another copy of the database. The file must be called `machinex.db` |
| `--port 8002` | Uses another port |

## Technologies and libraries

| Technology | Used for |
| --- | --- |
| Python 3.12 or newer | The start script, input checks and work-order code |
| SQLite and SQL | The database, the queries and the rules for work orders |
| [Datasette](https://datasette.io/) 0.65.6 | Turns the queries into web forms and runs the web server |
| Jinja2 3.1.6 | Page templates. Installed with Datasette |
| HTML and CSS | Layout and style of the pages |
| uv | Installs Python and the libraries |
| unittest | Automated tests |

Datasette is the only library this interface needs directly. The code in this folder uses only Python's standard library (`sqlite3`, `re`, `datetime` and `pathlib`).

## Files

| File | Purpose |
| --- | --- |
| [`validation.py`](validation.py) | Checks dates, plants and machine numbers, and writes the error messages |
| [`work_orders.py`](work_orders.py) | Creates work orders and changes their status |
| [`../serve.py`](../serve.py) | Reads the queries and starts Datasette |
| [`../plugins/machinex_interface.py`](../plugins/machinex_interface.py) | Connects this code to Datasette and controls who can make changes |
| [`../templates/`](../templates) | Page templates |
| [`../queries.sql`](../queries.sql), [`../work_orders.sql`](../work_orders.sql) | All SQL used by the interface |

The web application also uses `validation.py`, `serve.py` and `work_orders.sql`. Run its tests too if you change them.

## Test it

```powershell
uv run python -m unittest tests.test_interface
```

## Contributors

| Member | Contribution |
| --- | --- |
| [Isa Babayev](../../docs/CONTRIBUTIONS.md#isa-babayev) | Input checks, work-order pages, Datasette plugin, templates, tests and documentation ([`31c645e`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/31c645e), [`ff49f6c`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/ff49f6c)) |
| [Sanjay Pachan Maheshwari](../../docs/CONTRIBUTIONS.md#sanjay-pachan-maheshwari) | First version of `serve.py` and `queries.sql`, with an AI assistant ([`f2a3373`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/f2a3373), [`0b5c5e7`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/0b5c5e7)) |
| [Slassi Rayan](../../docs/CONTRIBUTIONS.md#slassi-rayan) | Final plant and technician names ([`66c09a8`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/66c09a8)). Shares the interface role with Isa |
| [Jonathan Behring](../../docs/CONTRIBUTIONS.md#jonathan-behring) | Indexes that make Q1 faster ([`06ded6d`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/06ded6d)). Responsible for the queries |
| [Aron Grudaj](../../docs/CONTRIBUTIONS.md#aron-grudaj) | Database trigger that refuses illegal work-order changes ([`ea60662`](https://github.com/Emannual20/Databases-Final-Project-Repository/commit/ea60662)) |

Sebastian built the original interface of the [web application](../../UI/README.md), which is separate from this one.

## More information

- [Documentation index](../docs/interface/README.md): links to every topic, screenshot and test
- [Interface guide](../docs/interface/INTERFACE-GUIDE.md): how it works in detail
- [Work-order workflow](../docs/interface/WORK-ORDER-WORKFLOW.md)
- [Error handling](../docs/interface/ERROR-HANDLING.md)
- [Test report](../docs/interface/TEST-REPORT.md)
