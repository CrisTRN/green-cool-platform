"""Rulează exclusiv într-o bază DEV dispensabilă: creează înregistrări fictive."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import uuid4
from app.models import Booking, Confirmation, BUCHAREST
from app.store import PostgresStore, Conflict

store=PostgresStore()
store.initialize()
store.initialize()  # migrațiile trebuie să fie idempotente
ref=uuid4().hex[:8]
team=store.create_team('TEST-'+ref,'integration-test')['id']
start=datetime.now(timezone.utc)+timedelta(days=2)

def booking():
    return store.create_booking(Booking(name='Test '+ref,phone='0700000000',city='Oradea',address='Adresă fictivă',service_code='AC_9_12',preferred_date=start.astimezone(BUCHAREST).date()))['id']
ids=[booking(),booking()]
barrier=Barrier(2)

def confirm(i):
    barrier.wait(timeout=10)
    try:
        store.confirm(i,Confirmation(team_id=team,starts_at=start),'integration-test')
        return 'confirmed'
    except Conflict: return 'conflict'
with ThreadPoolExecutor(max_workers=2) as pool:
    results=list(pool.map(confirm,ids))
assert sorted(results)==['confirmed','conflict'],results
with store.connect() as conn:
    rows=conn.execute('SELECT status FROM booking_requests WHERE id IN (%s,%s)',tuple(ids)).fetchall()
    assert sorted(row['status'] for row in rows)==['confirmed','pending']
    assert conn.execute('SELECT count(*) AS n FROM appointments WHERE team_id=%s',(team,)).fetchone()['n']==1
    assert conn.execute('SELECT count(*) AS n FROM customers WHERE name=%s',('Test '+ref,)).fetchone()['n']==1
adjacent=booking()
store.confirm(adjacent,Confirmation(team_id=team,starts_at=start+timedelta(hours=3)),'integration-test')
try:
    store.confirm(adjacent,Confirmation(team_id=team,starts_at=start+timedelta(hours=6)),'integration-test')
except Conflict: pass
else: raise AssertionError('Confirmarea duplicată a fost acceptată.')
print('OK: migrații idempotente, conflict concurent, rollback atomic, interval adiacent și confirmare duplicată respinsă.')
