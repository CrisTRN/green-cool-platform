"""Sincronizare mobilă și localizare limitată la sesiuni autorizate."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from math import asin, cos, radians, sin, sqrt
from uuid import uuid4
from .operations import audit
from .store import Conflict, NotFound

def distance_km(a,b):
    lat1,lat2=radians(float(a["latitude"])),radians(float(b["latitude"]))
    dlat=lat2-lat1
    dlon=radians(float(b["longitude"])-float(a["longitude"]))
    h=sin(dlat/2)**2+cos(lat1)*cos(lat2)*sin(dlon/2)**2
    return 6371*2*asin(min(1,sqrt(h)))

def update_distance(c,session_id):
    points=c.execute("SELECT recorded_at,latitude,longitude FROM gps_points WHERE session_id=%s ORDER BY recorded_at,id",
                     (session_id,)).fetchall()
    total=0.0
    for a,b in zip(points,points[1:]):
        hours=(b["recorded_at"]-a["recorded_at"]).total_seconds()/3600
        distance=distance_km(a,b)
        if hours>0 and distance/hours<=250: total+=distance
    c.execute("UPDATE journeys SET gps_distance=%s WHERE id=(SELECT journey_id FROM gps_sessions WHERE id=%s)",
              (round(total,3),session_id))
    return round(total,3),len(points)

class Mobile:
    def __init__(self,store):
        self.store=store

    def jobs(self,user,operations):
        rows=operations.jobs(user,assigned_only=True)
        if not rows: return rows
        with self.store.connect() as c:
            ids=[r["id"] for r in rows]
            rules=c.execute("""SELECT j.id AS job_id,r.code,r.kind FROM jobs j JOIN appointments a ON a.id=j.appointment_id
                JOIN booking_requests b ON b.id=a.booking_id JOIN service_requirements r ON r.service_code=b.service_code
                WHERE j.id=ANY(%s) UNION SELECT c.job_id,r.code,r.kind FROM job_commercial c
                JOIN jobs j ON j.id=c.job_id JOIN appointments a ON a.id=j.appointment_id
                JOIN booking_requests b ON b.id=a.booking_id JOIN partner_requirements r
                ON r.partner_id=c.partner_id AND r.service_code=b.service_code WHERE c.job_id=ANY(%s)""",(ids,ids)).fetchall()
            by_id={}
            for r in rules: by_id.setdefault(r["job_id"],[]).append({"code":r["code"],"kind":r["kind"]})
            docs=c.execute("""SELECT id,job_id,number,kind FROM generated_documents
                WHERE job_id=ANY(%s) AND NOT internal AND quote_id IS NULL ORDER BY created_at DESC""",(ids,)).fetchall()
            by_doc={}
            for d in docs: by_doc.setdefault(d["job_id"],[]).append({"id":str(d["id"]),"number":d["number"],"kind":d["kind"]})
            for row in rows:
                row["requirements"]=by_id.get(row["id"],[])
                row["documents"]=by_doc.get(row["id"],[])
        return rows

    def checkpoint(self,user):
        with self.store.connect() as c:
            return c.execute("""SELECT request_key,created_at FROM work_clock_events WHERE user_id=%s
                ORDER BY created_at DESC,request_key DESC LIMIT 1""",(user.user_id,)).fetchone() or {"request_key":None,"created_at":None}

    def start(self,journey,consent,user):
        import os
        if os.environ.get("CRM_GPS_ENABLED","false").lower()!="true":
            raise Conflict("Localizarea nu este activată în acest mediu.")
        if not consent:
            raise Conflict("Este necesar acordul explicit pentru localizare.")
        with self.store.connect() as c:
            j=c.execute("SELECT driver_id,ends_at FROM journeys WHERE id=%s FOR UPDATE",(journey,)).fetchone()
            if not j or j["driver_id"]!=user.user_id or j["ends_at"]:
                raise NotFound("Foaia activă nu există.")
            old=c.execute("SELECT id,stopped_at FROM gps_sessions WHERE journey_id=%s",(journey,)).fetchone()
            if old:
                if old["stopped_at"]: raise Conflict("Sesiunea GPS este închisă.")
                return {"id":old["id"]}
            uid=uuid4()
            c.execute("INSERT INTO gps_sessions(id,journey_id,user_id) VALUES (%s,%s,%s)",(uid,journey,user.user_id))
            audit(c,"gps.started",uid,user.user_id)
            return {"id":uid}

    def points(self,uid,points,user):
        with self.store.connect() as c:
            session=c.execute("SELECT * FROM gps_sessions WHERE id=%s FOR UPDATE",(uid,)).fetchone()
            if not session or session["user_id"]!=user.user_id:
                raise NotFound("Sesiunea nu există.")
            now=datetime.now(timezone.utc)
            for p in points:
                fp=sha256(p.model_dump_json().encode()).hexdigest()
                old=c.execute("SELECT session_id,fingerprint FROM gps_points WHERE id=%s",(p.id,)).fetchone()
                if old:
                    if old["session_id"]!=uid or old["fingerprint"]!=fp:
                        raise Conflict("Identificator GPS reutilizat.")
                    continue
                if p.recorded_at.utcoffset() is None or not max(session["started_at"],now-timedelta(hours=24))<=p.recorded_at<=min(now,session["stopped_at"] or now):
                    raise Conflict("Punctul GPS este în afara sesiunii.")
                c.execute("""INSERT INTO gps_points(id,session_id,recorded_at,latitude,longitude,accuracy,fingerprint)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)""",(p.id,uid,p.recorded_at,p.latitude,p.longitude,p.accuracy,fp))
            if session["stopped_at"]: update_distance(c,uid)
            return {"accepted":len(points)}

    def stop(self,uid,user):
        with self.store.connect() as c:
            row=c.execute("SELECT * FROM gps_sessions WHERE id=%s FOR UPDATE",(uid,)).fetchone()
            if not row or row["user_id"]!=user.user_id: raise NotFound("Sesiunea nu există.")
            if not row["stopped_at"]:
                c.execute("UPDATE gps_sessions SET stopped_at=now() WHERE id=%s",(uid,))
                audit(c,"gps.stopped",uid,user.user_id)
            update_distance(c,uid)
            return {"status":"stopped"}

    def distance(self,uid,user):
        from .access import permits
        with self.store.connect() as c:
            session=c.execute("SELECT user_id FROM gps_sessions WHERE id=%s",(uid,)).fetchone()
            if not session or (session["user_id"]!=user.user_id and not permits(user,"fleet.manage")):
                raise NotFound("Sesiunea nu există.")
            pts=c.execute("SELECT recorded_at,latitude,longitude FROM gps_points WHERE session_id=%s ORDER BY recorded_at,id",(uid,)).fetchall()
            total=0
            for a,b in zip(pts,pts[1:]):
                hours=(b["recorded_at"]-a["recorded_at"]).total_seconds()/3600
                d=distance_km(a,b)
                if hours>0 and d/hours<=250: total+=d
            return {"distance_km":round(total,3),"points":len(pts)}
