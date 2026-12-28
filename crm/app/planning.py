"""Planificare euristică pe durate furnizate de dispecer."""
from datetime import timedelta
from uuid import uuid4
from psycopg.types.json import Jsonb
from .operations import audit
from .store import Conflict, NotFound

def plan_routes(payload,durations,eligible=None):
    teams={str(t.team_id):{"cursor":t.starts_at,"end":t.ends_at,"node":"origin:"+str(t.team_id)} for t in payload.teams}
    remaining={str(j.job_id):j for j in payload.jobs}
    plan=[]
    while remaining:
        choices=[]
        for tid,t in teams.items():
            for jid,j in remaining.items():
                if eligible and tid not in eligible.get(jid,set()): continue
                key=t["node"]+"|"+jid
                if key not in payload.minutes: continue
                travel=payload.minutes[key]
                start=max(t["cursor"]+timedelta(minutes=travel),j.earliest)
                end=start+timedelta(minutes=durations[jid])
                if end<=min(t["end"],j.latest):
                    choices.append((start,travel,end,tid,jid))
        if not choices: break
        start,travel,end,tid,jid=min(choices)
        plan.append({"job_id":jid,"team_id":tid,"starts_at":start.isoformat(),"ends_at":end.isoformat(),"travel_minutes":travel})
        teams[tid].update(cursor=end,node=jid)
        del remaining[jid]
    return {"visits":plan,"unplanned":list(remaining)}

class Planning:
    def __init__(self,store): self.store=store

    def snapshot(self,c,p):
        jobs={}
        for j in p.jobs:
            row=c.execute("""SELECT j.id,j.status,a.team_id,a.starts_at,a.ends_at,b.quantity,s.duration_minutes
                FROM jobs j JOIN appointments a ON a.id=j.appointment_id JOIN booking_requests b ON b.id=a.booking_id
                JOIN services s ON s.code=b.service_code WHERE j.id=%s""",(j.job_id,)).fetchone()
            if not row or row["status"] not in ("confirmed","assigned"):
                raise Conflict("Lucrarea nu mai poate fi planificată.")
            jobs[str(j.job_id)]=row
        for t in p.teams:
            if not c.execute("SELECT 1 FROM teams WHERE id=%s AND active",(t.team_id,)).fetchone():
                raise NotFound("Echipa nu există.")
            busy=c.execute("""SELECT 1 FROM appointments a WHERE a.team_id=%s AND a.status<>'cancelled'
                AND a.starts_at<%s AND a.ends_at>%s AND NOT (a.id IN
                 (SELECT appointment_id FROM jobs WHERE id=ANY(%s))) LIMIT 1""",
                (t.team_id,t.ends_at,t.starts_at,[j.job_id for j in p.jobs])).fetchone()
            absent=c.execute("""SELECT 1 FROM team_members m JOIN employee_absences x ON x.user_id=m.user_id
                WHERE m.team_id=%s AND x.starts_at<%s AND x.ends_at>%s LIMIT 1""",(t.team_id,t.ends_at,t.starts_at)).fetchone()
            if busy or absent:
                raise Conflict("Echipa are programări fixe sau absențe în intervalul propus.")
        return jobs

    def propose(self,p,actor):
        with self.store.connect() as c:
            jobs=self.snapshot(c,p)
            durations={k:v["quantity"]*v["duration_minutes"] for k,v in jobs.items()}
            eligible={}
            for j in p.jobs:
                teams=set()
                for t in p.teams:
                    if not j.required_skill:
                        teams.add(str(t.team_id)); continue
                    skills=c.execute("""SELECT p.skills FROM team_members m JOIN employee_profiles p ON p.user_id=m.user_id
                        JOIN crm_users u ON u.id=m.user_id WHERE m.team_id=%s AND u.active""",(t.team_id,)).fetchall()
                    if any(j.required_skill.casefold() in {v.strip().casefold() for v in x["skills"].split(",")} for x in skills):
                        teams.add(str(t.team_id))
                eligible[str(j.job_id)]=teams
            plan=plan_routes(p,durations,eligible)
            state={k:{"status":v["status"],"team_id":str(v["team_id"]),"starts_at":v["starts_at"].isoformat(),
                      "ends_at":v["ends_at"].isoformat()} for k,v in jobs.items()}
            uid=uuid4()
            c.execute("INSERT INTO route_proposals(id,payload,plan,status,author_id) VALUES (%s,%s,%s,'draft',%s)",
                (uid,Jsonb({"request":p.model_dump(mode="json"),"state":state}),Jsonb(plan),actor))
            audit(c,"route.proposed",uid,actor)
            return {"id":uid,**plan}

    def apply(self,uid,actor):
        from .planning_models import RouteRequest
        from datetime import datetime
        from psycopg.errors import ExclusionViolation
        try:
            with self.store.connect() as c:
                c.execute("SELECT pg_advisory_xact_lock(20930403)")
                r=c.execute("SELECT * FROM route_proposals WHERE id=%s FOR UPDATE",(uid,)).fetchone()
                if not r: raise NotFound("Propunerea nu există.")
                if r["status"]!="draft": raise Conflict("Propunerea a fost deja aplicată.")
                p=RouteRequest.model_validate(r["payload"]["request"])
                jobs=self.snapshot(c,p)
                for k,v in jobs.items():
                    state={"status":v["status"],"team_id":str(v["team_id"]),"starts_at":v["starts_at"].isoformat(),
                           "ends_at":v["ends_at"].isoformat()}
                    if state!=r["payload"]["state"][k]: raise Conflict("Planificarea s-a schimbat.")
                if r["plan"]["unplanned"]:
                    raise Conflict("Propunerea conține lucrări neplanificate.")
                visits=r["plan"]["visits"]
                for v in visits:
                    j=next(j for j in p.jobs if str(j.job_id)==v["job_id"])
                    if j.required_skill:
                        skills=c.execute("""SELECT p.skills FROM team_members m JOIN employee_profiles p ON p.user_id=m.user_id
                            JOIN crm_users u ON u.id=m.user_id WHERE m.team_id=%s AND u.active""",(v["team_id"],)).fetchall()
                        if not any(j.required_skill.casefold() in {x.strip().casefold() for x in s["skills"].split(",")} for s in skills):
                            raise Conflict("Competențele echipei s-au schimbat.")
                # Eliberăm intervalele în aceeași tranzacție pentru a permite schimbul de poziții.
                for v in visits:
                    c.execute("UPDATE appointments SET status='cancelled' WHERE id=(SELECT appointment_id FROM jobs WHERE id=%s)",(v["job_id"],))
                for v in visits:
                    jid=v["job_id"]; old=jobs[jid]
                    a=c.execute("""UPDATE appointments SET team_id=%s,starts_at=%s,ends_at=%s,status='confirmed'
                        WHERE id=(SELECT appointment_id FROM jobs WHERE id=%s) RETURNING id""",
                        (v["team_id"],datetime.fromisoformat(v["starts_at"]),datetime.fromisoformat(v["ends_at"]),jid)).fetchone()
                    if str(old["team_id"])!=v["team_id"]:
                        c.execute("DELETE FROM appointment_assignees WHERE appointment_id=%s",(a["id"],))
                        c.execute("UPDATE jobs SET status='confirmed',updated_at=now() WHERE id=%s",(jid,))
                    audit(c,"job.route_applied",jid,actor)
                c.execute("UPDATE route_proposals SET status='applied',applied_by=%s WHERE id=%s",(actor,uid))
                audit(c,"route.applied",uid,actor)
        except ExclusionViolation as exc:
            raise Conflict("Un interval sau o autoutilitară a devenit ocupată.") from exc

    def list(self):
        with self.store.connect() as c:
            return c.execute("SELECT id,plan,status,created_at FROM route_proposals ORDER BY created_at DESC LIMIT 100").fetchall()
