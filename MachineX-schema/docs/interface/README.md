# Interface documentation

Use this page to go straight to the part you want to read. Links to code open at the exact line.

These documents cover the official course interface, which runs on Datasette. For the maps, 3D factory and technician accounts, see [web application](#web-application).

**Jump to:** [Start here](#start-here) · [Queries](#queries) · [Input errors](#input-errors) · [Work orders](#work-orders) · [Security](#security) · [Code](#code) · [Tests](#tests) · [Screenshots](#screenshots) · [Web application](#web-application) · [People and AI use](#people-and-ai-use)

## Start here

| I want to... | Go to |
| --- | --- |
| Run the interface | [How to run it](../../interface/README.md#run-it) |
| See the technologies and libraries | [Technologies](../../interface/README.md#technologies-and-libraries) |
| Understand how it works | [From SQL file to web form](INTERFACE-GUIDE.md#from-sql-file-to-web-form) |
| Follow one request from browser to database | [Request lifecycle](INTERFACE-GUIDE.md#request-lifecycle) |
| Check each requirement and its evidence | [Requirements](TEST-REPORT.md#requirements) |

## Queries

Each link opens the SQL of that query.

| Query | Question it answers |
| --- | --- |
| [Q1](../../queries.sql#L23) | Which machines need a technician first? |
| [Q2](../../queries.sql#L82) | What happened on this machine in the last 7 days? |
| [Q3](../../queries.sql#L116) | Which components have gone longest without replacement? |
| [Q4](../../queries.sql#L138) | Which error codes appear in the 24 hours before a failure? |
| [Q5](../../queries.sql#L154) | Which open work orders are older than 48 hours? |
| [Q6](../../queries.sql#L174) | How many open work orders does each technician have? |
| [Q7](../../queries.sql#L193) | Which technicians cover this machine's plant? |
| [Q8](../../queries.sql#L210) | If this plant stops, which plants and products are affected? |
| [Q9](../../queries.sql#L226) | What does MachineX monitor at each plant? |
| [Q10](../../queries.sql#L241) | Which source rows were rejected, and why? |

See also the [results on the real data](TEST-REPORT.md#queries-on-the-real-data) and the [speed of Q1 before and after the index](../benchmarks/evaluation.md#q1-query-timings-before-vs-after-index).

## Input errors

| Topic | Explanation | Code |
| --- | --- | --- |
| Wrong or impossible dates | [Dates](ERROR-HANDLING.md#dates) | [`parse_timestamp`](../../interface/validation.py#L44) |
| Unknown plants | [Plants](ERROR-HANDLING.md#plants) | [`check_plant`](../../interface/validation.py#L74) |
| Unknown machines | [Machines](ERROR-HANDLING.md#machines) | [`check_machine`](../../interface/validation.py#L94) |
| Valid request, but no rows | [Empty results](ERROR-HANDLING.md#empty-results) | [`EMPTY_MESSAGES`](../../interface/validation.py#L116) |
| Mistakes in the work-order form | [Form errors](ERROR-HANDLING.md#work-order-errors) | [`explain`](../../interface/work_orders.py#L93) |
| What the checks do not cover | [Limits](ERROR-HANDLING.md#limits) | |

## Work orders

| Topic | Explanation | Code |
| --- | --- | --- |
| Table and its rules | [Database rules](WORK-ORDER-WORKFLOW.md#rules-in-the-database) | [`schema.sql`](../../schema.sql) |
| Allowed status changes | [Status transitions](WORK-ORDER-WORKFLOW.md#status-changes) | [Database trigger](../../schema.sql#L506) |
| Pages for creating and changing work orders | [Pages](WORK-ORDER-WORKFLOW.md#pages) | [`create`](../../interface/work_orders.py#L162), [`change_status`](../../interface/work_orders.py#L236) |
| Which technician can be assigned | [Technician coverage](WORK-ORDER-WORKFLOW.md#technician-coverage) | [`_check_coverage`](../../interface/work_orders.py#L190) |
| Why a failed change saves nothing | [Transactions](WORK-ORDER-WORKFLOW.md#transactions) | [`_run`](../../interface/work_orders.py#L143) |
| Alerts, work orders and maintenance events compared | [Related records](WORK-ORDER-WORKFLOW.md#related-records) | |

## Security

| Topic | Go to |
| --- | --- |
| Protection against SQL injection | [Bound parameters](WORK-ORDER-WORKFLOW.md#bound-parameters) |
| SQL injection demonstration | [Test code](../../tests/test_injection.py#L57), [explanation](../benchmarks/evaluation.md#fair-question-unsafe-vs-fixed-test--evidence) |
| Who can change data | [`can_write`](../../plugins/machinex_interface.py#L42) |
| Checks on JSON and CSV addresses | [`asgi_wrapper`](../../plugins/machinex_interface.py#L141) |

## Code

| Part | File |
| --- | --- |
| Start script | [`serve.py`](../../serve.py) |
| Input checks | [`validation.py`](../../interface/validation.py) |
| Work-order logic | [`work_orders.py`](../../interface/work_orders.py) |
| Work-order SQL | [`work_orders.sql`](../../work_orders.sql) |
| Datasette plugin | [`machinex_interface.py`](../../plugins/machinex_interface.py) |
| Page templates | [`templates/`](../../templates) |

## Tests

| Topic | Results | Code |
| --- | --- | --- |
| All automated tests | [Requirements](TEST-REPORT.md#requirements) | [`test_interface.py`](../../tests/test_interface.py) |
| Input checks | [Queries](TEST-REPORT.md#queries-on-the-real-data) | [Input tests](../../tests/test_interface.py#L94) |
| Work orders | [Requirements](TEST-REPORT.md#requirements) | [Work-order tests](../../tests/test_interface.py#L160) |
| Web pages | [Requirements](TEST-REPORT.md#requirements) | [Page tests](../../tests/test_interface.py#L348) |
| New installation | [Fresh clone](TEST-REPORT.md#fresh-clone) | |

## Screenshots

| What it shows | Image |
| --- | --- |
| All query forms | [Open](evidence/Datasette-database-page-all-forms.jpg) |
| Q1 with a valid date | [Open](evidence/Q1-valid-all-plants.jpg) |
| Q1 with an impossible date | [Open](evidence/Q1-impossible-date.jpg) |
| Q2 with an unknown machine | [Open](evidence/Q2-unknown-machine.jpg) |
| Creating a work order | [Open](evidence/WO-02-create-form-technician-Q7.jpg) |
| An illegal status change being refused | [Open](evidence/WO-04-illegal-transition-rejected.jpg) |
| A closed work order | [Open](evidence/WO-11-closed.jpg) |

All screenshots are in the [evidence folder](evidence).

## Web application

| Topic | Go to |
| --- | --- |
| What it is and how to run it | [Web application README](../../../UI/README.md) |
| Guided tour | [User guide](../../../docs/USER-GUIDE.md) |
| How it uses these queries and work orders | [Comparison](INTERFACE-GUIDE.md#relation-to-the-web-application) |
| Technical documents | [Index](../../../docs/web-app/README.md) |

## People and AI use

| Topic | Go to |
| --- | --- |
| Who built this interface | [Contributors](../../interface/README.md#contributors) |
| Everyone's work in the project | [Contribution report](../../../docs/CONTRIBUTIONS.md) |
| Problems we faced and solved | [Problems and solutions](TEST-REPORT.md#problems-and-solutions) |
| Learning goals | [Interface](TEST-REPORT.md#learning-goals), [whole project](../../../docs/LEARNING-GOALS.md) |
| Use of AI | [For this interface](TEST-REPORT.md#ai-consultation-and-review), [AI log](../ai-log.md) |
