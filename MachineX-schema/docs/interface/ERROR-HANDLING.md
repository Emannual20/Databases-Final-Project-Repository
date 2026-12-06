# Error handling and input validation (T-27)

Owner: Person 7. Accepted when: *every bad-input case has a screenshot and an understandable message* (backlog T-27); *a bad date, an unknown machine or an unknown plant shows an understandable message, with a screenshot of each case* (requirement 7).

## 1. Principle

An invalid request must never look like an answer. Before this change, every bad input to Q1 or Q2 gave an empty table. `2015-02-30 06:00:00` was worse: SQLite's `datetime()` silently rolled it forward to 2 March, so Q1 showed results **for a different date**.

Now, for every MachineX query form:

- the input is checked against the database before the page is drawn (`interface/validation.py`, called from the plugin hook `extra_template_vars`);
- an **error** shows a message next to the field (highlighted in red) and **no result table**;
- a **warning** shows the result with a caveat;
- a **valid request with no rows** shows a sentence saying what no rows means for that query.

The limits are read from the data (`MIN(ts)` and `MAX(ts)` of `telemetry`, the plant names, the machine ids), never typed in. An invalid value is never replaced by a valid one.

## 2. Dates (`as_of` in Q1, Q2, Q3, Q5; `requested_ts` and `event_ts` in work orders)

The data covers **2015-01-01 06:00:00 to 2016-01-01 06:00:00** (first and last telemetry reading).

| Case | Example | Message |
| --- | --- | --- |
| Missing | *(empty)* | Enter as_of as YYYY-MM-DD HH:MM:SS, for example 2015-03-31 06:00:00. |
| Wrong format | `31.03.2015` | Invalid date format: '31.03.2015'. Please enter as_of in YYYY-MM-DD HH:MM:SS, for example 2015-03-31 06:00:00. |
| Not a real date | `2015-02-30 06:00:00` | '2015-02-30 06:00:00' is not a real calendar date or time. Please check the day, month and time (for example, February has no 30th). |
| Before the data | `2014-12-31 06:00:00` | 2014-12-31 06:00:00 is outside the period the data covers. The sensor data runs from 2015-01-01 06:00:00 to 2016-01-01 06:00:00; please choose a date in that period. |
| After the data | `2017-01-01 06:00:00` | (same, with that date) |
| Too early for Q1's full baseline (warning) | `2015-01-03 06:00:00` | There is insufficient historical sensor data to calculate the full 7-day vibration baseline for 2015-01-03 06:00:00: the data starts at 2015-01-01 06:00:00, so vibration_change_pct compares with fewer than 7 days (and is empty where there is no baseline at all). The full baseline exists from 2015-01-09 06:00:00. |
| Valid | `2015-03-31 06:00:00` | (the result) |

Q1 compares the 24 hours before `as_of` with the 7 days before those (8 days in all). Q2 warns when fewer than 7 days of history exist before `as_of`.

## 3. Plants (`plant` in Q1, Q3 optional; Q8 required)

| Case | Example | Message |
| --- | --- | --- |
| Empty, where the query allows it | Q1 `plant` = *(empty)* | none: all plants, as the query contract says (`:plant = '' OR p.city = :plant`) |
| Empty, where it is required | Q8 | Enter a plant: Düsseldorf, Gütersloh, Bielefeld, Cologne, Frankfurt. |
| Unknown | `Unknown-Test-Plant` | The plant 'Unknown-Test-Plant' could not be found. Please select an existing factory. Existing plants: Düsseldorf, Gütersloh, Bielefeld, Cologne, Frankfurt. |
| Wrong case or spaces | `gütersloh` | … Did you mean 'Gütersloh'? Plant names must match exactly. |

The plant field offers the plant names as suggestions (an HTML `datalist`), still checked on the server.

## 4. Machines (`machine_id` in Q2, Q7, WO3; the work-order form uses a list)

| Case | Example | Message |
| --- | --- | --- |
| Unknown | `999999` (checked: not in `machine`) | No machine exists with ID 999999. Please select a valid machine (the database has 100 machines, ids 1 to 100). |
| Not a number | `17 OR 1=1` | '17 OR 1=1' is not a machine id. A machine id is a whole number, for example 17. |

## 5. Which cases apply to Q1 and Q2

| Case | Q1 (`as_of`, `plant`) | Q2 (`machine_id`, `as_of`) |
| --- | --- | --- |
| as_of outside 2015 | yes | yes |
| Malformed date 31.03.2015 | yes | yes |
| Unknown machine | **not applicable**: Q1 has no machine parameter (it ranks all machines). Shown with Q2 and Q7 | yes |
| Unknown plant | yes | **not applicable**: Q2 has no plant parameter. Shown with Q1 (and Q3 and Q8, same check) |

No parameter was added to a query to make a test possible.

## 6. Valid requests with no rows

| Query | Message |
| --- | --- |
| Q1 | No machines need a technician for the selected date and plant: no machine with sensor readings in the 24 hours before as_of is free of an open work order. |
| Q2 | Nothing was recorded on this machine in the 7 days before as_of (no readings, errors, failures, maintenance or work orders). |
| Q5 | No open work order was older than 48 hours at the selected date. |
| Q7 | No active technician covers this machine's plant. … |
| Q8 | This plant supplies no other plant, so a stop here affects no other plant. |
| Q10 | No source rows were rejected: the quarantine table is empty. |

On the real data, Q1 and Q2 always return rows for a valid date in the data period: every machine has an hourly reading, so Q2 is never empty. The empty-result path is therefore shown with Q5 and Q8 (evidence `Q5-valid-empty-result`, `Q8-valid-empty-result`), and covered by tests. An unknown machine is an **error**, never "zero failures"; an unknown plant is an error, never "nothing to maintain".

## 7. Work-order form errors

| Case | Where it is caught | Message (shortened) |
| --- | --- | --- |
| Missing title | Server, before writing | The work order was not created. Please enter a title (what needs to be done). |
| Unknown machine (edited request) | Server, inside the transaction | No machine exists with ID 999999. Please select a valid machine. |
| Unknown technician | Server, inside the transaction | No technician exists with ID 999. |
| Technician outside the plant | Server, inside the transaction (Q7) | Tom Brown does not cover Düsseldorf, so they cannot be assigned to this machine. … |
| Bad request time | Server | (date messages above) |
| Illegal status change | **Database trigger** | Database rejection: `illegal status change: requested -> closed` |
| Done without note, time before request | **Database CHECK** | Database rejection: `CHECK constraint failed: …` |
| Alert that does not exist or belongs to another machine | **Database foreign key** | Database rejection: `FOREIGN KEY constraint failed` |

Every refusal rolls the transaction back, and the page says the work order is unchanged.

## 8. What is never shown

No Python traceback, no file path, no SQL from the user, no secret. Datasette's own error pages (unknown URL, for example) remain Datasette's.

## 9. Limits

The checks run on the HTML pages. The JSON API (`.json` links) returns Datasette's raw result for the same input, because it is meant for programs, not people. The SQL and its bound parameters are the same either way.
