"""Marjă operațională cu surse explicite și costuri necunoscute."""
from decimal import Decimal
from uuid import uuid4
from .operations import audit
from .store import NotFound

ZERO=Decimal(0)
CENT=Decimal("0.01")

class Profitability:
    def __init__(self,store):
        self.store=store

    def cost(self,job,p,actor):
        with self.store.connect() as c:
            if not c.execute("SELECT 1 FROM jobs WHERE id=%s",(job,)).fetchone():
                raise NotFound("Lucrarea nu există.")
            uid=uuid4()
            c.execute("INSERT INTO job_direct_costs(id,job_id,kind,amount,reason,author_id) VALUES (%s,%s,%s,%s,%s,%s)",
                      (uid,job,p.kind,p.amount,p.reason,actor))
            audit(c,"job.cost_added",job,actor)
            return {"id":uid}

    def report(self,start,end,group):
        with self.store.connect() as c:
            jobs=c.execute("""SELECT j.id,a.customer_id,u.name AS customer,a.team_id,t.name AS team,
                b.service_code,s.name AS service,a.starts_at,co.partner_id,p.name AS partner,
                (SELECT (q.snapshot->'totals'->>'net')::numeric FROM quotes q WHERE q.job_id=j.id AND
                  (q.kind='final' OR (q.kind='offer' AND EXISTS(SELECT 1 FROM quote_acceptances x WHERE x.quote_id=q.id)))
                  ORDER BY (q.kind='final') DESC,q.created_at DESC LIMIT 1) AS revenue,
                (SELECT (q.snapshot->'totals'->>'cost')::numeric FROM quotes q WHERE q.job_id=j.id AND q.kind='internal'
                  ORDER BY q.created_at DESC LIMIT 1) AS estimated
                FROM jobs j JOIN appointments a ON a.id=j.appointment_id JOIN customers u ON u.id=a.customer_id
                JOIN teams t ON t.id=a.team_id JOIN booking_requests b ON b.id=a.booking_id
                JOIN services s ON s.code=b.service_code LEFT JOIN job_commercial co ON co.job_id=j.id
                LEFT JOIN partners p ON p.id=co.partner_id WHERE a.starts_at>=%s AND a.starts_at<%s
                AND j.status<>'cancelled' ORDER BY a.starts_at""",(start,end)).fetchall()
            rows=[]
            for j in jobs:
                materials=c.execute("""SELECT coalesce(sum(-e.physical*v.unit_cost),0) AS amount,
                    count(*) FILTER(WHERE v.unit_cost IS NULL) AS missing FROM stock_events v
                    JOIN stock_entries e ON e.event_id=v.id WHERE v.job_id=%s AND v.kind IN ('consume','return')""",(j["id"],)).fetchone()
                labor=c.execute("""SELECT coalesce(sum(extract(epoch FROM
                    (coalesce(x.ends_at,w.ended_at)-coalesce(x.starts_at,w.started_at)))/3600*w.hourly_cost_snapshot),0) AS amount,
                    count(*) FILTER(WHERE w.hourly_cost_snapshot IS NULL OR w.ended_at IS NULL) AS missing
                    FROM work_intervals w LEFT JOIN LATERAL (SELECT starts_at,ends_at FROM work_corrections
                     WHERE interval_id=w.id ORDER BY created_at DESC,id DESC LIMIT 1) x ON true
                    WHERE w.job_id=%s AND w.kind='work'""",(j["id"],)).fetchone()
                transport=c.execute("""SELECT coalesce(sum((j.odometer_end-j.odometer_start)*j.cost_per_km_snapshot /
                    (SELECT count(*) FROM journey_jobs z WHERE z.journey_id=j.id)),0) AS amount,
                    count(*) FILTER(WHERE j.cost_per_km_snapshot IS NULL OR j.approved_at IS NULL) AS missing
                    FROM journeys j JOIN journey_jobs l ON l.journey_id=j.id WHERE l.job_id=%s AND j.ends_at IS NOT NULL""",
                    (j["id"],)).fetchone()
                direct=c.execute("""SELECT kind,sum(amount) AS amount FROM job_direct_costs WHERE job_id=%s GROUP BY kind""",(j["id"],)).fetchall()
                d={x["kind"]:x["amount"] for x in direct}
                transport_amount=d.get("transport",transport["amount"])
                missing=bool(materials["missing"] or labor["missing"] or
                    (transport["missing"] and "transport" not in d) or (j["partner_id"] and "subcontract" not in d)
                    or j["revenue"] is None)
                actual=(materials["amount"]+labor["amount"]+transport_amount+d.get("subcontract",ZERO)+d.get("other",ZERO)).quantize(CENT)
                margin=(j["revenue"]-actual).quantize(CENT) if not missing else None
                percent=(margin/j["revenue"]*100).quantize(CENT) if margin is not None and j["revenue"] else None
                rows.append(dict(j,materials=materials["amount"].quantize(CENT),labor=labor["amount"].quantize(CENT),
                    transport=transport_amount.quantize(CENT),subcontract=d.get("subcontract",ZERO),other=d.get("other",ZERO),
                    actual=actual,margin=margin,margin_percent=percent,incomplete=missing,
                    deviation=(actual-j["estimated"]).quantize(CENT) if j["estimated"] is not None and not missing else None))
            if group=="job":
                return rows
            groups={}
            for r in rows:
                key={"customer":str(r["customer_id"]),"service":r["service_code"],"partner":str(r["partner_id"] or ""),
                     "team":str(r["team_id"]),"period":r["starts_at"].strftime("%Y-%m")}[group]
                g=groups.setdefault(key,{"key":key,"jobs":0,"revenue":ZERO,"actual":ZERO,"incomplete":False})
                g["jobs"]+=1
                g["revenue"]+=r["revenue"] or ZERO
                g["actual"]+=r["actual"]
                g["incomplete"] |= r["incomplete"]
            for g in groups.values():
                g["margin"]=None if g["incomplete"] else g["revenue"]-g["actual"]
                g["margin_percent"]=None if g["margin"] is None or not g["revenue"] else (g["margin"]/g["revenue"]*100).quantize(CENT)
            return list(groups.values())
