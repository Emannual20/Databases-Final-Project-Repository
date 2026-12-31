# Web application performance

Response times of the web application, measured on 3 December 2026 on one Windows 11 computer with Python 3.12 and SQLite 3.49. Each value is the median of 5 requests. The database measurements for the course are in the [evaluation](../../MachineX-schema/docs/benchmarks/evaluation.md).

## API

| Request | Median |
| --- | ---: |
| Daily report | 14 ms |
| Machine details | 28 ms |
| Machine list, 100 machines | 64 ms |
| Management overview, 7 days | 75 ms |
| Risk ranking | 82 ms |
| Risk evaluation, February to May | 827 ms |
| OEE for all machines, 7 days | 529 ms |
| OEE for all machines, 30 days | 1,260 ms |

OEE is the slowest because it adds up tens of thousands of simulated machine states. The results of slow public pages were later cached.

## Pages

The median loading time of every page was under one second. The 3D factory ran at 120 frames per second, the limit of the screen used.

## Queries

| Query | Median | How SQLite finds the rows |
| --- | ---: | --- |
| One machine over 30 days | 2.04 ms | Index on machine and time |
| Failures in a time range | 0.30 ms | Index on time |
| Drift for all machines, from daily averages | 3.23 ms | Primary key |
| The same drift from raw readings | 12.32 ms | Index on machine and time |

Storing daily averages makes the drift calculation about four times faster.

## Measure again

Start the application on port 8002, then run:

```
python tools/perf/measure.py --base http://127.0.0.1:8002 --runs 5 --out docs/web-app/data/performance-measured.json
python tools/perf/measure_pages.py --base http://127.0.0.1:8002 --out docs/web-app/data/performance-pages.json
```

All measurements are in [`data/`](data). [Original report](https://github.com/Emannual20/Databases-Final-Project-Repository/blob/9a046e2/docs/industrial-intelligence/performance.md).
