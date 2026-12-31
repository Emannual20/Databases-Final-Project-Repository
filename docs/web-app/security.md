# Security

At first, anyone with the link could change records on the live demonstration. An audit on 4 December 2026 found ten issues. Visitors can now only read, and every change needs a signed-in account.

## Roles

| | Public reader | Technician | Administrator |
| --- | --- | --- | --- |
| Dashboards and queries | Read | Read | Read |
| Daily check-in | Hidden | Own tasks | All tasks |
| Work-order status | Read | Own work orders, but cannot close them | Every legal change |
| Plans, alerts and scenarios | Read | Read | Change |

The server checks every request. Hiding a button is not treated as protection.

## Problems and solutions

| ID | Problem | Severity | Solution |
| --- | --- | --- | --- |
| S1 | Six operations were open to anyone | High | Administrator session required |
| S2 | Visitors could start slow calculations | Medium | Administrator only, or cached |
| S6 | Weak protection against forged requests | Medium | CSRF token and origin check |
| S3, S4 | Folder paths and technical errors were visible | Low | Removed, with details only in the server log |
| S5 | No browser rules for scripts | Low | Content Security Policy |
| S7 | Other websites could read API responses | Low | Open CORS header removed |
| S8 | Changes were not recorded | Low | Audit log |
| S9 | The visitor address could be forged | Info | Set by the web server |
| S10 | HSTS was not active | Info | Not changed, because the server also hosts another application |

## Implementation

- **Closed by default:** a new route that writes needs an administrator unless it is listed as public.
- **Read-only pages:** SQLite is opened in read-only mode for them.
- **Bound parameters:** user input never becomes part of the SQL.
- **Passwords:** stored as scrypt hashes in a separate database file that is not in Git.
- **Sessions:** end after 60 minutes without use, or after 8 hours.
- **Sign-in limit:** five failures within 15 minutes block further attempts for a time.

## Verification

- Requests without a sign-in to all six operations returned 401 and changed nothing.
- Missing or wrong CSRF tokens returned 403.
- A technician asking for another technician's tasks got 403.
- The audit log contains no passwords or tokens.
- 148 backend, 90 team and 15 browser tests passed at the time, along with 35 checks on the live server.

## Limitations

- Accounts have no second sign-in factor.
- The browser policy allows inline styles, because the chart libraries need them.
- The account database is not part of the daily backup.

## AI consultation and review

The [AI log](../../MachineX-schema/docs/ai-log.md) has no entry for this work. The original report refers to "the prompt", which suggests an AI tool was used, but not which one or how the result was reviewed. Claude Code was used to merge and shorten the reports.

## Contributions

- [Isa Babayev](../CONTRIBUTIONS.md#isa-babayev): audit, sign-in, roles and security tests
- [Jomarie Chris Manuel](../CONTRIBUTIONS.md#jomarie-chris-manuel): SQL injection test and code check ([evaluation](../../MachineX-schema/docs/benchmarks/evaluation.md))

## Learning goals

- [Protect data and users](../LEARNING-GOALS.md#6-protect-data-and-users)
- [Evaluate honestly](../LEARNING-GOALS.md#7-evaluate-honestly)

Original reports: [security report](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/docs/industrial-intelligence/SECURITY-REPORT.md), [security audit](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/docs/industrial-intelligence/SECURITY-AUDIT.md).
