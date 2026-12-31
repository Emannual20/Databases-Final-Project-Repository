# Loading times

How long `uv run python ingest.py --rebuild` takes to load the 876,100 sensor readings.

| Date | Computer | Python / SQLite | Seconds | Rows per second | Second run |
| --- | --- | --- | --- | --- | --- |
| 30 Nov 2026 | Cloud Linux container | 3.13.18 / 3.53.1 | 11.0 | about 79,000 | 0 new rows, about 10 s |
| 1 Dec 2026 | Windows 11 laptop (Myo Min Lin) | 3.15.1 / 3.53.1 | 7.22 | 121,404 | 0 new rows, 6.31 s |
| 1 Dec 2026 | Second Windows 11 laptop | 3.14.8 / 3.53.1 | 14.55 | 60,198 | 0 new rows, 12.89 s |

**Result:** all five files loaded, no rows were rejected and a second run added nothing. The integrity and foreign-key checks found no errors.

**Database size:** 103,833,600 bytes, before the query indexes were added.

**With the alert trigger:** loading takes 34.93 s instead of 4.07 s on the same laptop, so the trigger is off during the first load. See the [evaluation](evaluation.md).

The full program output is in the [original version](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/MachineX-schema/docs/benchmarks/ingest-baseline.md).
