# Learning Goals

These goals are derived from the seven course must-haves in our [requirements](../MachineX-schema/docs/requirements.md) and from the work in this repository. They are our own wording, not an official list from the course.

After this project, a team member should be able to do the following.

## 1. Design a relational schema

- Turn a business case into tables, keys and relationships.
- Explain why each fact is stored only once.
- Choose between a `CHECK`, a foreign key, a unique index and a trigger.

**In MachineX:** a machine cannot be placed in a plant that does not host its type. See the [schema](../MachineX-schema/docs/schema.md) and [ER diagram](../MachineX-schema/docs/er-diagram.md).

## 2. Load real-world data reliably

- Describe valid data in a data contract.
- Load data repeatedly without creating duplicates.
- Keep rejected rows, with a reason, instead of dropping them.

**In MachineX:** a second run of `ingest.py` inserts 0 rows. See the [data contract](../MachineX-schema/docs/data-contract.md) and [ingestion baseline](../MachineX-schema/docs/benchmarks/ingest-baseline.md).

## 3. Answer business questions with SQL

- Translate a decision into a query.
- Compare time windows, such as the last 24 hours with the previous 7 days.
- Avoid using data from after the chosen moment.

**In MachineX:** Q1 ranks the machines a technician should visit first. See [`queries.sql`](../MachineX-schema/queries.sql).

## 4. Prove that an index helps

- Read the output of `EXPLAIN QUERY PLAN`.
- Measure before and after under the same conditions.
- Weigh the faster query against the extra storage.

**In MachineX:** the index changes Q1 from a scan to a search, from 101.8 ms to 2.1 ms, and costs about 39.9 MB. See the [evaluation](../MachineX-schema/docs/benchmarks/evaluation.md).

## 5. Enforce rules in the database

- Use triggers to automate actions and refuse illegal changes.
- Explain why a rule belongs in the database and not only in Python.
- Recognise the cost of a trigger during a bulk load.

**In MachineX:** triggers open alerts and refuse illegal work-order moves. Loading with the alert trigger on takes 34.93 s instead of 4.07 s. See [database and alerts](DATABASE-AND-ALERTS.md).

## 6. Protect data and users

- Explain SQL injection and prevent it with bound parameters.
- Separate read-only access from write access.
- Check permissions on the server, not only in the interface.

**In MachineX:** a test runs the same input against an unsafe and a safe query. See [`test_injection.py`](../MachineX-schema/tests/test_injection.py) and the [security report](web-app/security.md).

## 7. Evaluate honestly

- Record the hardware and software behind every measurement.
- Say when a comparison is not like for like.
- Separate historical, derived and simulated data.

**In MachineX:** the evaluation explains why its SQLite and DuckDB timings do not show which engine is faster. See the [evaluation](../MachineX-schema/docs/benchmarks/evaluation.md) and [methodology](web-app/methodology.md).

## 8. Build a usable interface on a database

- Let users run queries without writing SQL.
- Explain invalid input and empty results in plain language.
- Migrate a database without changing its existing data.

**In MachineX:** the ten queries are browser forms with input checks. See the [interface guide](../MachineX-schema/docs/interface/INTERFACE-GUIDE.md) and [testing guide](TESTING.md).

## 9. Work as a team

- Divide work into items with an owner and an acceptance line.
- Integrate branches and resolve conflicts between features.
- Record decisions, and review AI-generated work critically.

**In MachineX:** two alert systems built by different members conflicted when merged, and were changed to work side by side. See the [alert report](DATABASE-AND-ALERTS.md#problems-and-solutions), [backlog](../MachineX-schema/docs/backlog.md) and [AI log](../MachineX-schema/docs/ai-log.md).

## Check yourself

Each role has a question to answer at the project fair, taken from [team.md](../MachineX-schema/docs/team.md):

| Topic | Question |
| --- | --- |
| Schema | Which constraint would you add first, and what bad row does it stop? |
| Ingestion | Run the loader twice. What guarantees no duplicates? |
| Data contract | What happens to a malformed row, and where does it go? |
| Performance | Show the plan. What did the index change? |
| Integrity | Show it rejecting bad data. Why in the database and not in Python? |
| Security | Show a string-built query being injected, then the bound version. |
| Interface | What happens when a row is missing or malformed? |
| Product | Why does this matter? What would you change if you started over? |
| Process | Rebuild it from the README, out loud. |
