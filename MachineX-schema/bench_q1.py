"""bench_q1.py | Owner: Person 6
Median of 5 runs of Q1 at the demo moment, plus its query plan.
Usage: uv run python bench_q1.py <database file>"""
import re, sqlite3, statistics, sys, time

db = sys.argv[1]
sql = open("queries.sql", encoding="utf-8").read()
block = [b for b in re.split(r"(?m)^-- name:\s*", sql) if b.lower().startswith("q1")][0]
q1 = block[block.index("\n"):]
params = {"as_of": "2015-03-31 06:00:00", "plant": ""}

conn = sqlite3.connect(db)
conn.execute(q1, params).fetchall()  # warm-up run, not measured
times = []
for _ in range(5):
    start = time.perf_counter()
    rows = conn.execute(q1, params).fetchall()
    times.append((time.perf_counter() - start) * 1000)

print("first row:", rows[0][0], rows[0][1])
print("runs (ms):", [round(t, 1) for t in times])
print("median of 5:", round(statistics.median(times), 1), "ms")
print("query plan:")
for step in conn.execute("EXPLAIN QUERY PLAN " + q1, params):
    print(" ", step[3])
