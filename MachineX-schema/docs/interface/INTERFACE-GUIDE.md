# How the course interface works

The interface lets someone without SQL knowledge run the ten queries and manage work orders in a browser. It runs on Datasette. To start it, see [Run it](../../interface/README.md#run-it).

## From SQL file to web form

1. `serve.py` reads [`queries.sql`](../../queries.sql). Each query has a name, a title and a list of parameters.
2. It passes the queries to Datasette, which creates one form for each query.
3. The user fills in the form, for example a date and a plant.
4. The MachineX plugin checks the input against the database.
5. Datasette runs the query with bound parameters, so the input is never treated as SQL.
6. The page shows the result, or a message explaining the problem.

## Request lifecycle

```mermaid
sequenceDiagram
    participant B as Browser
    participant D as Datasette and plugin
    participant S as SQLite
    B->>D: Open Q1 with a date and plant
    D->>S: Check the input and run the query (read-only)
    S-->>D: Rows
    D-->>B: Table, or a message if the input is invalid
    B->>D: Change a work-order status
    D->>D: Check sign-in and form token
    D->>S: Update in one transaction
    S-->>D: Saved, or refused by the trigger
    D-->>B: New status, or the reason for the refusal
```

## Who can change data

| Browser | Access |
| --- | --- |
| Opened with the sign-in link (`--open`) | Can create and change work orders |
| Any other browser | Can read everything. Changes are refused with HTTP 403 |

The query forms use a read-only connection, so they cannot change data.

## Relation to the web application

The [web application](../../../UI/README.md) uses the same `queries.sql`, `work_orders.sql`, input checks and status trigger. For the same input, Q1 returns the same rows in both.

## Rehearsing a demonstration

Q1 hides machines with an open work order. Use a copy of the database, so that practice work orders do not change the real result:

```
mkdir demo
cp machinex.db demo/machinex.db
uv run python serve.py --db demo/machinex.db --open
```
