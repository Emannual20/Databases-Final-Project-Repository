# Databases Final Project

HSBI Databases final project (WS 2026/27): MachineX, maintenance intelligence for RICE & SHINE. The whole project lives in [`MachineX-schema/`](MachineX-schema/): schema, ingestion, queries, interface, tests and docs. Start with its [README](MachineX-schema/README.md).

## Rebuild in three commands

You need [uv](https://docs.astral.sh/uv/). From the `MachineX-schema/` folder:

```
uv sync
uv run python ingest.py
uv run python serve.py --open
```

## Project structure

- `MachineX-schema/` — the project, in the course layout (Module 7, Appendix C): `schema.sql`, `ingest.py`, `queries.sql`, `serve.py`, `tests/` and `docs/`.
- `UI/` — the extended MachineX web application (Isa, built on Rayan's predictive maintenance app): a local Python backend on `127.0.0.1` and a browser frontend. It works on its own copy of the team database; see [`docs/industrial-intelligence/README.md`](docs/industrial-intelligence/README.md) for how to run it.
- `docs/` — documentation for the extended application (`industrial-intelligence/`, `interface/`).
- `tools/` — browser tests, documentation generator and performance measurements for the extended application.
- `THIRD_PARTY.md` — licences of the JavaScript libraries bundled in `UI/frontend/vendor/`.
- `.gitignore` — keeps built databases, downloaded data, caches and secrets out of Git. The scripts rebuild them.

## Collaborators

- [@Emannual20](https://github.com/Emannual20)
- [@isa-babayev-ibabayev](https://github.com/isa-babayev-ibabayev)
- [@jmanuel08](https://github.com/jmanuel08)
