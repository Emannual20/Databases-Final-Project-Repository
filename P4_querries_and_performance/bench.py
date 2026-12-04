import sqlite3, statistics, time, os, sys, shutil, random
Q = open('queries.sql').read().split('-- Q1')[1].split('\n',1)[1]
P = {'as_of':'2015-03-31 06:00:00'}
IDX = ["CREATE INDEX ix_telemetry_ts_machine_vib ON telemetry (ts, machine_id, vibration)",
       "CREATE INDEX ix_error_event_ts_machine ON error_event (ts, machine_id)"]
def plan(con): return [r[3] for r in con.execute('EXPLAIN QUERY PLAN '+Q,P)]
def median5(con):
    t=[]
    for _ in range(5):
        s=time.perf_counter(); con.execute(Q,P).fetchall(); t.append((time.perf_counter()-s)*1000)
    return statistics.median(t), t
def run(db,label):
    con=sqlite3.connect(db); size0=os.path.getsize(db)
    con.execute('select count(*) from telemetry').fetchone(); median5(con)  # warm cache
    p0=plan(con); m0,t0=median5(con); top0=con.execute(Q,P).fetchone()[:2]
    for s in IDX: con.execute(s)
    con.commit(); con.execute('ANALYZE'); size1=os.path.getsize(db)
    p1=plan(con); m1,t1=median5(con); top1=con.execute(Q,P).fetchone()[:2]
    print(f'\n##### {label}: telemetry rows = {con.execute("select count(*) from telemetry").fetchone()[0]}')
    print('--- BEFORE index plan'); [print('  ',x) for x in p0]
    print(f'    5 runs ms {[round(x,2) for x in t0]}  MEDIAN {m0:.2f} ms  top={top0}')
    print('--- AFTER index plan'); [print('  ',x) for x in p1]
    print(f'    5 runs ms {[round(x,2) for x in t1]}  MEDIAN {m1:.2f} ms  top={top1}')
    print(f'--- file size {size0} -> {size1} bytes  (+{size1-size0} bytes, +{(size1-size0)/size0*100:.1f}%)')
shutil.copy('t.db','real.db'); run('real.db','REAL clean fixture (4 machines)')
# scaled synthetic copy: 100 machines x 365 days hourly, for realistic-size proof only
shutil.copy('t.db','big.db'); con=sqlite3.connect('big.db'); random.seed(1)
con.execute("PRAGMA foreign_keys=OFF")
for mid in range(100,200): con.execute("INSERT OR IGNORE INTO machine VALUES (?,?,?,?,?)",(mid,'model2',5,1,f'Test Bench {mid}'))
from datetime import datetime, timedelta
t0=datetime(2015,1,1)
rows=[(mid,(t0+timedelta(hours=h)).strftime('%Y-%m-%d %H:%M:%S'),170+random.gauss(0,15),446+random.gauss(0,50),100+random.gauss(0,10),40+random.gauss(0,5)) for mid in range(100,200) for h in range(8760)]
con.executemany('INSERT OR IGNORE INTO telemetry(machine_id,ts,volt,rotate,pressure,vibration) VALUES (?,?,?,?,?,?)',rows)
con.executemany('INSERT OR IGNORE INTO error_event(machine_id,ts,error_code) VALUES (?,?,?)',[(random.randint(100,199),(t0+timedelta(hours=random.randint(0,8759))).strftime('%Y-%m-%d %H:%M:%S'),'error1') for _ in range(3000)])
con.commit(); con.close(); run('big.db','SCALED synthetic (100+4 machines, full year)')