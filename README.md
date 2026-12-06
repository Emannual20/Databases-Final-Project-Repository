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
- `.gitignore` — keeps built databases, downloaded data, caches and secrets out of Git. The scripts rebuild them.

Work on other branches (for example the extended interface in `UI/`) comes into `main` only after the team agrees on it.

## Collaborators

- [@Emannual20](https://github.com/Emannual20)
- [@isa-babayev-ibabayev](https://github.com/isa-babayev-ibabayev)
- [@jmanuel08](https://github.com/jmanuel08)
