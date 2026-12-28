"""Flotă, foi de parcurs, scule și rapoarte de pontaj."""
from datetime import datetime
from hashlib import sha256
from uuid import uuid4, uuid5, NAMESPACE_URL

from .access import permits
from .documents import Documents, render_pdf
from .operations import audit
from .photos import Photos
from .store import Conflict, NotFound
from .models import BUCHAREST


def code_id(kind, code):
    return uuid5(NAMESPACE_URL, "greencool:" + kind + ":" + code)


class Resources:
    def __init__(self, store):
        self.store = store

    def vehicles(self):
        with self.store.connect() as conn:
            return conn.execute("SELECT * FROM vehicles ORDER BY code").fetchall()

    def save_vehicle(self, p, actor):
        from psycopg.errors import UniqueViolation, ForeignKeyViolation
        try:
            with self.store.connect() as conn:
                conn.execute("""INSERT INTO vehicles(code,stock_location,plate,vin,make,model,active,cost_per_km)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(code) DO UPDATE SET
                    stock_location=excluded.stock_location,plate=excluded.plate,vin=excluded.vin,
                    make=excluded.make,model=excluded.model,active=excluded.active,cost_per_km=excluded.cost_per_km""",
                    (p.code,p.stock_location,p.plate,p.vin,p.make,p.model,p.active,p.cost_per_km))
                audit(conn, "vehicle.saved", code_id("vehicle",p.code), actor)
        except (UniqueViolation, ForeignKeyViolation) as exc:
            raise Conflict("Codul locației, numărul sau VIN-ul nu sunt valide ori sunt deja folosite.") from exc

    def vehicle_record(self, code, p, actor):
        with self.store.connect() as conn:
            if not conn.execute("SELECT 1 FROM vehicles WHERE code=%s", (code,)).fetchone():
                raise NotFound("Autoutilitara nu există.")
            uid = uuid4()
            conn.execute("""INSERT INTO vehicle_records(id,vehicle_code,kind,occurred_on,expires_on,odometer,quantity,cost,notes,author_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (uid,code,p.kind,p.occurred_on,p.expires_on,
                p.odometer,p.quantity,p.cost,p.notes,actor))
            audit(conn, "vehicle.record_added", uid, actor)
            return {"id": uid}

    def vehicle_records(self, code, costs):
        with self.store.connect() as conn:
            fields = "id,vehicle_code,kind,occurred_on,expires_on,odometer,quantity,notes" + (",cost" if costs else "")
            return conn.execute("SELECT " + fields + " FROM vehicle_records WHERE vehicle_code=%s ORDER BY occurred_on DESC",
                                (code,)).fetchall()

    def assign_vehicle(self, job, code, actor):
        from psycopg.errors import ExclusionViolation
        try:
            with self.store.connect() as conn:
                conn.execute("SELECT pg_advisory_xact_lock(20930403)")
                row = conn.execute("""SELECT j.status,j.appointment_id FROM jobs j WHERE j.id=%s FOR UPDATE""",
                                   (job,)).fetchone()
                if not row:
                    raise NotFound("Lucrarea nu există.")
                if row["status"] not in ("confirmed","assigned"):
                    raise Conflict("Autoutilitara se alocă înainte de execuție.")
                if code and not conn.execute("SELECT 1 FROM vehicles WHERE code=%s AND active FOR SHARE", (code,)).fetchone():
                    raise NotFound("Autoutilitara nu există sau este inactivă.")
                conn.execute("UPDATE appointments SET vehicle_code=%s WHERE id=%s", (code,row["appointment_id"]))
                audit(conn, "job.vehicle_assigned", job, actor)
        except ExclusionViolation as exc:
            raise Conflict("Autoutilitara are o programare suprapusă.") from exc

    def journey(self, conn, p, driver, start, end=None):
        if not conn.execute("SELECT 1 FROM vehicles WHERE code=%s AND active FOR SHARE", (p.vehicle_code,)).fetchone():
            raise NotFound("Autoutilitara nu există sau este inactivă.")
        if not conn.execute("SELECT 1 FROM crm_users WHERE id=%s AND active", (driver,)).fetchone():
            raise NotFound("Șoferul nu există sau este inactiv.")
        uid = uuid4()
        number = Documents.number(conn, "journey")
        conn.execute("""INSERT INTO journeys(id,number,vehicle_code,driver_id,starts_at,ends_at,odometer_start,
            odometer_end,departure,arrival,route,purpose,notes) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (uid,number,p.vehicle_code,driver,start,end,p.odometer_start,getattr(p,"odometer_end",None),p.departure,
             getattr(p,"arrival",""),getattr(p,"route",""),p.purpose,getattr(p,"notes","")))
        if end:
            self.link_journey(conn, uid, p.jobs)
        audit(conn, "journey.created", uid, driver)
        return {"id": uid, "number": number}

    @staticmethod
    def link_journey(conn, uid, jobs):
        for job in jobs:
            if not conn.execute("SELECT 1 FROM jobs WHERE id=%s", (job,)).fetchone():
                raise NotFound("Lucrarea nu există.")
            conn.execute("INSERT INTO journey_jobs(journey_id,job_id) VALUES (%s,%s) ON CONFLICT DO NOTHING", (uid,job))

    def start_journey(self, p, driver):
        from psycopg.errors import ExclusionViolation
        try:
            return self._start_journey(p,driver)
        except ExclusionViolation as exc:
            raise Conflict("Foaia se suprapune unui interval existent.") from exc

    def _start_journey(self,p,driver):
        with self.store.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(20930404)")
            if conn.execute("""SELECT 1 FROM journeys WHERE ends_at IS NULL AND (vehicle_code=%s OR driver_id=%s)""",
                            (p.vehicle_code,driver)).fetchone():
                raise Conflict("Șoferul sau autoutilitara are deja o foaie activă.")
            return self.journey(conn,p,driver,datetime.now(BUCHAREST))

    def manual_journey(self, p, actor):
        from psycopg.errors import ExclusionViolation
        try:
            with self.store.connect() as conn:
                conn.execute("SELECT pg_advisory_xact_lock(20930404)")
                result = self.journey(conn,p,p.driver_id,p.starts_at,p.ends_at)
                audit(conn, "journey.manual", result["id"], actor)
                return result
        except ExclusionViolation as exc:
            raise Conflict("Intervalul se suprapune unei foi existente.") from exc

    def stop_journey(self, uid, p, user):
        with self.store.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(20930404)")
            row = conn.execute("SELECT * FROM journeys WHERE id=%s FOR UPDATE", (uid,)).fetchone()
            if not row or (row["driver_id"] != user.user_id and not permits(user,"fleet.manage")):
                raise NotFound("Foaia nu există sau nu este autorizată.")
            if row["ends_at"] or p.odometer_end < row["odometer_start"]:
                raise Conflict("Foaia este închisă sau kilometrajul este invalid.")
            if row["driver_id"] == user.user_id and not permits(user,"fleet.manage"):
                for job in p.jobs:
                    Photos.allowed(conn, job, user)
            gps=conn.execute("UPDATE gps_sessions SET stopped_at=now() WHERE journey_id=%s AND stopped_at IS NULL RETURNING id",(uid,)).fetchone()
            if gps:
                from .mobile import update_distance
                update_distance(conn,gps["id"])
            conn.execute("""UPDATE journeys SET ends_at=now(),odometer_end=%s,arrival=%s,route=%s,notes=%s
                WHERE id=%s""", (p.odometer_end,p.arrival,p.route,p.notes,uid))
            self.link_journey(conn,uid,p.jobs)
            audit(conn, "journey.stopped", uid, user.user_id)

    def journeys(self, user, start=None, end=None):
        full = permits(user,"fleet.read")
        if not full and not permits(user,"journeys.own"):
            from fastapi import HTTPException
            raise HTTPException(403,"Acces interzis.")
        with self.store.connect() as conn:
            rows=conn.execute("""SELECT j.*,u.display_name AS driver_name,
                ARRAY(SELECT job_id FROM journey_jobs WHERE journey_id=j.id) AS jobs
                FROM journeys j JOIN crm_users u ON u.id=j.driver_id
                WHERE (%s OR j.driver_id=%s) AND (%s::timestamptz IS NULL OR coalesce(j.ends_at,now())>=%s)
                AND (%s::timestamptz IS NULL OR j.starts_at<%s) ORDER BY j.starts_at DESC""",
                (full,user.user_id,start,start,end,end)).fetchall()
            if not permits(user,"fleet.cost.read"):
                return [{k:v for k,v in r.items() if k!="cost_per_km_snapshot"} for r in rows]
            return rows

    def approve_journey(self, uid, actor):
        with self.store.connect() as conn:
            row = conn.execute("SELECT * FROM journeys WHERE id=%s FOR UPDATE", (uid,)).fetchone()
            if not row or not row["ends_at"]:
                raise Conflict("Foaia trebuie închisă înainte de aprobare.")
            if row["approved_at"]:
                raise Conflict("Foaia este deja aprobată.")
            snapshot = {"kind":"journey","number":row["number"],"service":"Foaie de parcurs · "+row["vehicle_code"],
                "scheduled":row["starts_at"].astimezone(BUCHAREST).isoformat(),
                "notes":f'Sofer {row["driver_id"]} · Bord {row["odometer_start"]} – {row["odometer_end"]} · '
                        f'{row["departure"]} – {row["arrival"]}\n{row["route"]}\n{row["purpose"]}\n{row["notes"]}'}
            from .documents import render_pdf
            pdf = render_pdf(snapshot)
            conn.execute("INSERT INTO journey_documents(id,journey_id,pdf,sha256,author_id) VALUES (%s,%s,%s,%s,%s)",
                         (uuid4(),uid,pdf,sha256(pdf).hexdigest(),actor))
            conn.execute("""UPDATE journeys SET approved_by=%s,approved_at=now(),
                cost_per_km_snapshot=(SELECT cost_per_km FROM vehicles WHERE code=journeys.vehicle_code) WHERE id=%s""", (actor,uid))
            audit(conn, "journey.approved", uid, actor)

    def journey_pdf(self, uid, user):
        with self.store.connect() as conn:
            row = conn.execute("""SELECT d.pdf,d.sha256,j.driver_id,j.number FROM journey_documents d
                JOIN journeys j ON j.id=d.journey_id WHERE j.id=%s""", (uid,)).fetchone()
            if not row or (not permits(user,"fleet.read") and row["driver_id"] != user.user_id):
                raise NotFound("Foaia aprobată nu există.")
            data=bytes(row["pdf"])
            if sha256(data).hexdigest()!=row["sha256"]:
                raise Conflict("Integritatea documentului nu a putut fi verificată.")
            return data

    def tools(self, user):
        full=permits(user,"tools.read")
        if not full and not permits(user,"tools.own"):
            from fastapi import HTTPException
            raise HTTPException(403,"Acces interzis.")
        with self.store.connect() as conn:
            rows=conn.execute("""SELECT t.id,t.inventory_code,t.serial,t.make,t.model,t.purchased_on,
                t.warranty_until,t.location,t.condition,e.user_id,e.vehicle_code,e.location AS last_location
                FROM tools t LEFT JOIN LATERAL (SELECT * FROM tool_events WHERE tool_id=t.id
                  AND kind IN ('assign','return','location') ORDER BY created_at DESC,id DESC LIMIT 1) e ON true
                WHERE %s OR e.user_id=%s ORDER BY t.inventory_code""", (full,user.user_id)).fetchall()
            return rows

    def create_tool(self,p,actor):
        from psycopg.errors import UniqueViolation
        try:
            with self.store.connect() as conn:
                uid=uuid4()
                conn.execute("""INSERT INTO tools(id,inventory_code,serial,make,model,purchased_on,value,warranty_until,location,condition)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (uid,p.inventory_code,p.serial,p.make,p.model,
                    p.purchased_on,p.value,p.warranty_until,p.location,p.condition))
                audit(conn,"tool.created",uid,actor)
                return {"id":uid}
        except UniqueViolation as exc:
            raise Conflict("Codul de inventar există deja.") from exc

    def tool_event(self,uid,p,actor):
        with self.store.connect() as conn:
            if not conn.execute("SELECT 1 FROM tools WHERE id=%s FOR UPDATE",(uid,)).fetchone():
                raise NotFound("Sculei nu i s-a găsit fișa.")
            if p.kind=="assign" and (bool(p.user_id)==bool(p.vehicle_code)):
                raise Conflict("Alegeți un responsabil sau o autoutilitară.")
            if p.kind not in ("assign","location") and (p.user_id or p.vehicle_code):
                raise Conflict("Acest eveniment nu poate modifica alocarea.")
            if p.user_id and not conn.execute("SELECT 1 FROM crm_users WHERE id=%s AND active",(p.user_id,)).fetchone():
                raise NotFound("Responsabilul nu există.")
            if p.vehicle_code and not conn.execute("SELECT 1 FROM vehicles WHERE code=%s AND active",(p.vehicle_code,)).fetchone():
                raise NotFound("Autoutilitara nu există.")
            event=uuid4()
            conn.execute("""INSERT INTO tool_events(id,tool_id,kind,user_id,vehicle_code,location,notes,author_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",(event,uid,p.kind,p.user_id,p.vehicle_code,p.location,p.notes,actor))
            audit(conn,"tool."+p.kind,uid,actor)

    def employee(self, uid, p, actor):
        with self.store.connect() as conn:
            if not conn.execute("SELECT 1 FROM crm_users WHERE id=%s",(uid,)).fetchone():
                raise NotFound("Angajatul nu există.")
            for team in p.teams:
                if not conn.execute("SELECT 1 FROM teams WHERE id=%s",(team,)).fetchone():
                    raise NotFound("Echipa nu există.")
            conn.execute("""INSERT INTO employee_profiles(user_id,hourly_cost,skills) VALUES (%s,%s,%s)
                ON CONFLICT(user_id) DO UPDATE SET hourly_cost=excluded.hourly_cost,skills=excluded.skills""",
                (uid,p.hourly_cost,p.skills))
            conn.execute("DELETE FROM team_members WHERE user_id=%s",(uid,))
            for team in p.teams:
                conn.execute("INSERT INTO team_members(team_id,user_id) VALUES (%s,%s)",(team,uid))
            audit(conn,"employee.updated",uid,actor)

    def absence(self,uid,p,actor):
        from psycopg.errors import ExclusionViolation
        try:
            with self.store.connect() as conn:
                if not conn.execute("SELECT 1 FROM crm_users WHERE id=%s",(uid,)).fetchone():
                    raise NotFound("Angajatul nu există.")
                aid=uuid4()
                conn.execute("""INSERT INTO employee_absences(id,user_id,starts_at,ends_at,reason,author_id)
                    VALUES (%s,%s,%s,%s,%s,%s)""",(aid,uid,p.starts_at,p.ends_at,p.reason,actor))
                audit(conn,"employee.absence",aid,actor)
                return {"id":aid}
        except ExclusionViolation as exc:
            raise Conflict("Absența se suprapune unui interval existent.") from exc

    def correct(self,uid,p,actor):
        with self.store.connect() as conn:
            owner=conn.execute("SELECT user_id FROM work_intervals WHERE id=%s",(uid,)).fetchone()
            if not owner:
                raise NotFound("Intervalul nu există.")
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,4))",(str(owner["user_id"]),))
            row=conn.execute("SELECT * FROM work_intervals WHERE id=%s FOR UPDATE",(uid,)).fetchone()
            if not row["ended_at"] or p.ends_at > datetime.now(BUCHAREST):
                raise Conflict("Corecțiile necesită un interval închis în trecut.")
            overlap=conn.execute("""SELECT 1 FROM work_intervals w
                LEFT JOIN LATERAL (SELECT starts_at,ends_at FROM work_corrections WHERE interval_id=w.id
                ORDER BY created_at DESC,id DESC LIMIT 1) c ON true WHERE w.user_id=%s AND w.id<>%s
                AND coalesce(c.starts_at,w.started_at)<%s AND coalesce(c.ends_at,w.ended_at,'infinity'::timestamptz)>%s""",
                (owner["user_id"],uid,p.ends_at,p.starts_at)).fetchone()
            if overlap:
                raise Conflict("Corecția se suprapune unui interval existent.")
            cid=uuid4()
            conn.execute("INSERT INTO work_corrections(id,interval_id,starts_at,ends_at,reason,author_id) VALUES (%s,%s,%s,%s,%s,%s)",
                         (cid,uid,p.starts_at,p.ends_at,p.reason,actor))
            audit(conn,"time.corrected",uid,actor)
            return {"id":cid}

    def times(self,start,end,costs=False):
        with self.store.connect() as conn:
            costfield=",e.hourly_cost" if costs else ""
            return conn.execute("""SELECT w.id,w.user_id,u.display_name,w.job_id,w.kind,
                coalesce(c.starts_at,w.started_at) AS started_at,coalesce(c.ends_at,w.ended_at) AS ended_at""" + costfield + """
                FROM work_intervals w JOIN crm_users u ON u.id=w.user_id
                LEFT JOIN employee_profiles e ON e.user_id=w.user_id
                LEFT JOIN LATERAL (SELECT starts_at,ends_at FROM work_corrections WHERE interval_id=w.id
                  ORDER BY created_at DESC,id DESC LIMIT 1) c ON true
                WHERE coalesce(c.starts_at,w.started_at)<%s AND coalesce(c.ends_at,w.ended_at,now())>=%s
                ORDER BY started_at""",(end,start)).fetchall()

    def fleet_summary(self, costs=False):
        with self.store.connect() as conn:
            fields = """, (SELECT coalesce(sum(cost),0) FROM vehicle_records r WHERE r.vehicle_code=v.code) AS recorded_cost,
                (SELECT coalesce(sum(odometer_end-odometer_start),0) FROM journeys j
                 WHERE j.vehicle_code=v.code AND j.approved_at IS NOT NULL) AS approved_km""" if costs else ""
            return conn.execute("""SELECT v.code, ARRAY(SELECT kind || ':' || expires_on::text FROM
                (SELECT DISTINCT ON(kind) kind,expires_on FROM vehicle_records r WHERE r.vehicle_code=v.code
                 ORDER BY kind,occurred_on DESC,created_at DESC,id DESC) latest
                WHERE expires_on IS NOT NULL AND expires_on<=current_date+30) AS expiring""" + fields +
                " FROM vehicles v ORDER BY v.code").fetchall()

    def employees(self, costs=False):
        with self.store.connect() as conn:
            field=",p.hourly_cost" if costs else ""
            return conn.execute("""SELECT u.id,u.display_name,p.skills,
                ARRAY(SELECT team_id FROM team_members WHERE user_id=u.id) AS teams""" + field + """
                FROM crm_users u LEFT JOIN employee_profiles p ON p.user_id=u.id
                WHERE u.active ORDER BY u.display_name""").fetchall()
