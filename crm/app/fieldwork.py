"""Pontaj și semnături pentru lucrările alocate."""
from uuid import uuid4
from json import dumps, loads

from psycopg.types.json import Jsonb
from .access import permits
from .operations import audit
from .store import Conflict, NotFound


class Fieldwork:
    def __init__(self, store):
        self.store = store

    @staticmethod
    def assigned(conn, job, user):
        if not permits(user, "jobs.assigned"):
            from fastapi import HTTPException
            raise HTTPException(403, "Acces interzis.")
        row = conn.execute("""SELECT j.* FROM jobs j JOIN appointment_assignees a
            ON a.appointment_id=j.appointment_id WHERE j.id=%s AND a.user_id=%s FOR UPDATE OF j""",
            (job, user.user_id)).fetchone()
        if not row:
            raise NotFound("Lucrarea nu există sau nu este alocată.")
        return row

    def clock(self, job, payload, user, occurred_at=None, expected_key=None, offline=False):
        with self.store.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,5))", (str(payload.request_key),))
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,4))", (str(user.user_id),))
            row = self.assigned(conn, job, user)
            old = conn.execute("SELECT * FROM work_clock_events WHERE request_key=%s", (payload.request_key,)).fetchone()
            if old:
                if (old["user_id"], old["job_id"], old["action"]) != (user.user_id, job, payload.action) or (offline and old["created_at"]!=occurred_at):
                    raise Conflict("Cheia cererii a fost utilizată pentru altă operație.")
                return {"status": "ok", "replayed": True}
            if offline:
                from datetime import datetime, timedelta, timezone
                now=datetime.now(timezone.utc)
                if occurred_at is None or occurred_at.utcoffset() is None or not now-timedelta(days=7)<=occurred_at<=now:
                    raise Conflict("Ora offline este în afara intervalului acceptat.")
                last=conn.execute("""SELECT request_key,created_at FROM work_clock_events WHERE user_id=%s
                    ORDER BY created_at DESC,request_key DESC LIMIT 1""",(user.user_id,)).fetchone()
                if (last["request_key"] if last else None)!=expected_key or (last and occurred_at<last["created_at"]):
                    raise Conflict("Pontajul s-a schimbat. Este necesară verificarea.")
            if row["status"] not in ("assigned", "in_progress"):
                raise Conflict("Lucrarea nu permite pontaj.")
            active = conn.execute("""SELECT * FROM work_intervals WHERE user_id=%s AND ended_at IS NULL""",
                                  (user.user_id,)).fetchone()
            if active and active["job_id"] != job:
                raise Conflict("Există un pontaj activ pe altă lucrare.")
            action = payload.action
            allowed = {
                "travel": (None, "travel"), "arrive": ("travel", None),
                "start": (None, "work"), "pause": ("work", "pause"),
                "resume": ("pause", "work"), "stop": ("any", None),
            }
            before, after = allowed[action]
            current = active["kind"] if active else None
            if (before == "any" and current is None) or (before != "any" and before != current):
                raise Conflict("Acțiunea nu corespunde pontajului activ.")
            if action in ("pause", "resume", "stop") and row["status"] != "in_progress" and current != "travel":
                raise Conflict("Lucrarea nu este în execuție.")
            if active:
                conn.execute("UPDATE work_intervals SET ended_at=coalesce(%s,now()) WHERE id=%s", (occurred_at,active["id"]))
            if after:
                conn.execute("""INSERT INTO work_intervals(id,user_id,job_id,kind,hourly_cost_snapshot,started_at)
                    VALUES (%s,%s,%s,%s,(SELECT hourly_cost FROM employee_profiles WHERE user_id=%s),coalesce(%s,now()))""",
                             (uuid4(), user.user_id, job, after, user.user_id, occurred_at))
            if action == "start" and row["status"] == "assigned":
                conn.execute("UPDATE jobs SET status='in_progress',updated_at=now() WHERE id=%s", (job,))
                audit(conn, "job.in_progress", job, user.user_id)
            conn.execute("INSERT INTO work_clock_events(request_key,user_id,job_id,action,created_at) VALUES (%s,%s,%s,%s,coalesce(%s,now()))",
                         (payload.request_key, user.user_id, job, action,occurred_at))
            audit(conn, "clock." + action, job, user.user_id)
            return {"status": "ok", "replayed": False}

    def intervals(self, user):
        if not permits(user, "jobs.assigned"):
            from fastapi import HTTPException
            raise HTTPException(403, "Acces interzis.")
        with self.store.connect() as conn:
            return conn.execute("""SELECT id,job_id,kind,started_at,ended_at FROM work_intervals
                WHERE user_id=%s ORDER BY started_at DESC LIMIT 200""", (user.user_id,)).fetchall()

    def sign(self, job, payload, user):
        with self.store.connect() as conn:
            row = self.assigned(conn, job, user)
            existing=conn.execute("SELECT id,strokes,author_id FROM job_signatures WHERE job_id=%s AND kind=%s",
                                  (job,payload.kind)).fetchone()
            if existing:
                if existing["author_id"]==user.user_id and existing["strokes"]==loads(dumps(payload.signature)):
                    return {"id":existing["id"],"replayed":True}
                raise Conflict("Semnătura există deja și nu poate fi suprascrisă.")
            if row["status"] != "in_progress":
                raise Conflict("Semnătura necesită o lucrare în execuție.")
            uid = uuid4()
            conn.execute("INSERT INTO job_signatures(id,job_id,kind,strokes,author_id) VALUES (%s,%s,%s,%s,%s)",
                         (uid, job, payload.kind, Jsonb(payload.signature), user.user_id))
            conn.execute("""INSERT INTO job_evidence(job_id,code,kind,author_id) VALUES (%s,%s,'document',%s)
                ON CONFLICT DO NOTHING""", (job, "signature_" + payload.kind, user.user_id))
            audit(conn, "job.signature_" + payload.kind, job, user.user_id)
            return {"id": uid}
