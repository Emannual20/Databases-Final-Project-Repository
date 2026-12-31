# Testing

Complete steps 1 and 3 of the [quick start](../MachineX-schema/README.md#quick-start) first. Run all commands from the repository folder.

## Run the tests

| Suite | Tests | What it checks |
| --- | --- | --- |
| Database | 154 | Schema, loading, triggers, queries and course interface |
| Application | 291, 1 skipped | API, migrations, sign-in, roles, work orders and alerts |
| Browser | 22 | Every page in Chrome, for each role |

```powershell
cd MachineX-schema; uv run python -m unittest discover -s tests; cd ..
$env:MACHINEX_DEV_DB = "$PWD\machinex-app.db"
uv run --project MachineX-schema python -m unittest discover -s UI/backend/tests
uv run --no-project --with playwright python tools/e2e/test_e2e.py
```

On macOS or Linux, use `export MACHINEX_DEV_DB="$PWD/machinex-app.db"`. The browser tests need Google Chrome and take about five minutes.

The tests never change your database. Tests that write data use a temporary copy.

**Skipped test:** `test_source_history_identical_to_pre_alignment_backup` compares the data with a backup that only exists on databases upgraded from version 4. It is skipped on a new installation.

## Query results

The expected results for Q1 to Q10 are in the [course interface test report](../MachineX-schema/docs/interface/TEST-REPORT.md#queries-on-the-real-data).

## Manual checks

We checked these on a new clone with local test accounts, before the final version was merged.

| Role | Checked |
| --- | --- |
| Visitor | The map is the home page, the check-in is hidden and changes are refused (401) |
| Administrator | Can create a work order. Only suitable technicians are offered, and an illegal status change is refused |
| Administrator | Resolving immediate alert #81 leaves check-in alert #120 open |
| Technician with a task | Sees only their own work and can move it forward, but cannot close it |
| Technician without a task | Sees "No assigned tasks" |
| Technician asking for another technician's tasks | Refused (403) |
| After signing out | The check-in disappears and changes are refused (401) |
