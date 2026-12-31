# Architectural and technical decisions

| Decision | Reason | Trade-off |
| --- | --- | --- |
| One local SQLite file, no database server | The data stays in the company, works offline and has one writer | Not designed for many simultaneous writers |
| All 100 machines instead of one | One machine had too little data for a useful index test | More data to load |
| Important rules in the database | They apply to every program that uses the data | Triggers slow down large imports |
| Alert trigger switched off during the first load | Loading takes 4.07 s instead of 34.93 s | No alerts are created for the 2015 history |
| An index for Q1 | Q1 takes 2.1 ms instead of 101.8 ms | About 39.9 MB more storage |
| Compare each machine with its own normal | The dataset gives no units or technical limits | Limits show unusual behaviour, not safety limits |
| SQL rules instead of machine learning | Results can be explained | Patterns outside the rules are not found |
| Bound parameters for all input | Prevents SQL injection | None noted |
| Datasette with a plugin for work orders | Its standard forms could not filter technicians by plant or explain a refusal clearly | More code to maintain |
| Web application on its own database copy | The team database stays unchanged | The copy must be migrated |
| Two separate alert systems | One finds sudden faults, the other gradual wear | One fault can open two alerts |
| Vibration limit of +30 % | Team decision of 6 December 2026 | Sensitive for single readings |
| Visitors can only read | The live demonstration is public | Changes need an account |

## Where the decisions are explained

- [Charter](../MachineX-schema/docs/charter.md): scope and what we left out
- [Schema](../MachineX-schema/docs/schema.md#7-design-decisions-and-trade-offs): table design
- [Backlog revisions](../MachineX-schema/docs/backlog.md#revisions): changes to the plan, with dates
- [Evaluation](../MachineX-schema/docs/benchmarks/evaluation.md): measurements
- [Database and alerts](DATABASE-AND-ALERTS.md): alert systems
- [Security](web-app/security.md): access
