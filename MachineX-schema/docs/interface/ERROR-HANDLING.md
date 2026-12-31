# Error handling

An invalid request must never look like an answer. Before this was added, a wrong date gave an empty table. SQLite also changed 30 February to 2 March and showed results for the wrong day.

| Situation | What the page shows |
| --- | --- |
| Invalid input | A message and no result table |
| Valid input, but limited data | The result with a warning |
| Valid input, but no matching rows | A sentence explaining what that means |

The valid dates, plants and machines are read from the database, not written in the code.

## Dates

The data covers 1 January 2015 06:00 to 1 January 2016 06:00.

| Input | Message |
| --- | --- |
| `31.03.2015` | Invalid date format, with the correct format |
| `2015-02-30 06:00:00` | Not a real calendar date |
| `2017-01-01 06:00:00` | Outside the period the data covers |
| `2015-01-03 06:00:00` in Q1 | Warning: fewer than 7 days of earlier data |

## Plants

| Input | Message |
| --- | --- |
| Empty in Q1 or Q3 | None. All plants are used |
| Empty in Q8 | Enter a plant, with the list of plants |
| `Unknown-Test-Plant` | The plant could not be found, with the list of plants |
| `gütersloh` | Did you mean 'Gütersloh'? |

## Machines

| Input | Message |
| --- | --- |
| `999999` | No machine exists with this ID. Valid IDs are 1 to 100 |
| `17 OR 1=1` | This is not a machine ID |

## Empty results

| Query | Meaning |
| --- | --- |
| Q5 | No open work order was older than 48 hours |
| Q8 | The plant supplies no other plant |
| Q10 | No source rows were rejected |

## Work-order errors

| Mistake | Refused by |
| --- | --- |
| Missing title, unknown machine or unsuitable technician | Server |
| Illegal status change | Database trigger |
| Marked as done without a note | Database `CHECK` |
| Alert that belongs to another machine | Database foreign key |

The page shows the reason, and the work order stays unchanged.

## Limits

The same checks protect the `.json` and `.csv` addresses, which return HTTP 400. Datasette's *Custom SQL* page is not checked, but it can only read.
