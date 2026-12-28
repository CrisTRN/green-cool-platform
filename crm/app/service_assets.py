"""Registru echipamente, garanții și mentenanță."""
from datetime import datetime, timedelta
from hashlib import sha256
from io import BytesIO
from uuid import uuid4
from .models import BUCHAREST
from .operations import audit
from .store import Conflict, NotFound
from .documents import render_pdf

class ServiceAssets:
    def __init__(self,store):
        self.store=store

    def equipment(self,p,actor):
        with self.store.connect() as c:
            if not c.execute("SELECT 1 FROM customer_addresses WHERE id=%s AND customer_id=%s",(p.address_id,p.customer_id)).fetchone():
                raise NotFound("Adresa nu aparține clientului.")
            for table,uid in (("crm_users",p.technician_id),("suppliers",p.supplier_id)):
                if uid and not c.execute("SELECT 1 FROM "+table+" WHERE id=%s",(uid,)).fetchone():
                    raise NotFound("Referința nu există.")
            uid=uuid4()
            c.execute("""INSERT INTO customer_equipment(id,customer_id,address_id,kind,manufacturer,model,capacity,
                indoor_serial,outdoor_serial,installed_on,technician_id,supplier_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",(uid,p.customer_id,p.address_id,p.kind,
                p.manufacturer,p.model,p.capacity,p.indoor_serial,p.outdoor_serial,p.installed_on,p.technician_id,p.supplier_id))
            audit(c,"equipment.created",uid,actor)
            return {"id":uid}

    def list_equipment(self):
        with self.store.connect() as c:
            return c.execute("""SELECT e.*,u.name AS customer_name,a.city,a.address FROM customer_equipment e
                JOIN customers u ON u.id=e.customer_id JOIN customer_addresses a ON a.id=e.address_id
                ORDER BY e.created_at DESC""").fetchall()

    def detail(self,uid):
        with self.store.connect() as c:
            row=c.execute("SELECT * FROM customer_equipment WHERE id=%s",(uid,)).fetchone()
            if not row:
                raise NotFound("Echipamentul nu există.")
            row["jobs"]=c.execute("""SELECT l.job_id,j.status,a.starts_at,b.service_code FROM equipment_jobs l
                JOIN jobs j ON j.id=l.job_id JOIN appointments a ON a.id=j.appointment_id
                JOIN booking_requests b ON b.id=a.booking_id WHERE l.equipment_id=%s ORDER BY a.starts_at DESC""",(uid,)).fetchall()
            row["warranties"]=c.execute("SELECT * FROM warranties WHERE equipment_id=%s",(uid,)).fetchall()
            row["files"]=c.execute("SELECT id,name FROM service_files WHERE equipment_id=%s",(uid,)).fetchall()
            row["plans"]=c.execute("SELECT * FROM maintenance_plans WHERE equipment_id=%s",(uid,)).fetchall()
            return row

    def link(self,uid,job,actor):
        with self.store.connect() as c:
            valid=c.execute("""SELECT 1 FROM customer_equipment e JOIN appointments a ON a.customer_id=e.customer_id
                JOIN jobs j ON j.appointment_id=a.id WHERE e.id=%s AND j.id=%s""",(uid,job)).fetchone()
            if not valid:
                raise NotFound("Lucrarea și echipamentul trebuie să aparțină aceluiași client.")
            c.execute("INSERT INTO equipment_jobs VALUES (%s,%s) ON CONFLICT DO NOTHING",(uid,job))
            audit(c,"equipment.linked",uid,actor)

    def qr(self,uid):
        self.detail(uid)
        from reportlab.graphics.barcode.qr import QrCodeWidget
        from reportlab.graphics.shapes import Drawing
        from reportlab.graphics import renderSVG
        import os
        from urllib.parse import urlparse
        base=os.environ.get("CRM_PUBLIC_BASE_URL","").rstrip("/")
        if base and (urlparse(base).scheme!="https" or not urlparse(base).netloc):
            raise Conflict("Adresa publică trebuie configurată cu HTTPS.")
        value=base+"/echipamente/"+str(uid) if base else "greencool:equipment:"+str(uid)
        qr=QrCodeWidget(value)
        x1,y1,x2,y2=qr.getBounds()
        drawing=Drawing(160,160,transform=[160/(x2-x1),0,0,160/(y2-y1),-x1*160/(x2-x1),-y1*160/(y2-y1)])
        drawing.add(qr)
        return renderSVG.drawToString(drawing).encode()

    def warranty(self,p,actor):
        with self.store.connect() as c:
            for table,uid in (("customer_equipment",p.equipment_id),("jobs",p.job_id)):
                if uid and not c.execute("SELECT 1 FROM "+table+" WHERE id=%s",(uid,)).fetchone():
                    raise NotFound("Referința nu există.")
            if p.equipment_id and p.job_id and not c.execute("SELECT 1 FROM equipment_jobs WHERE equipment_id=%s AND job_id=%s",(p.equipment_id,p.job_id)).fetchone():
                raise Conflict("Asociați întâi lucrarea echipamentului.")
            uid=uuid4()
            c.execute("INSERT INTO warranties VALUES (%s,%s,%s,%s,%s,%s,%s)",(uid,p.equipment_id,p.job_id,p.kind,p.starts_on,p.ends_on,p.conditions))
            audit(c,"warranty.created",uid,actor)
            return {"id":uid}

    def claim(self,uid,p,actor):
        with self.store.connect() as c:
            w=c.execute("SELECT * FROM warranties WHERE id=%s",(uid,)).fetchone()
            if not w:
                raise NotFound("Garanția nu există.")
            if p.job_id and not c.execute("SELECT 1 FROM jobs WHERE id=%s",(p.job_id,)).fetchone():
                raise NotFound("Lucrarea nu există.")
            if p.job_id and w["equipment_id"] and not c.execute("SELECT 1 FROM equipment_jobs WHERE equipment_id=%s AND job_id=%s",(w["equipment_id"],p.job_id)).fetchone():
                raise Conflict("Asociați întâi intervenția echipamentului.")
            cid=uuid4()
            c.execute("INSERT INTO warranty_claims(id,warranty_id,job_id,notes,author_id) VALUES (%s,%s,%s,%s,%s)",(cid,uid,p.job_id,p.notes,actor))
            audit(c,"warranty.claim",uid,actor)
            return {"id":cid}

    def certificate(self,uid,actor):
        from .documents import Documents
        with self.store.connect() as c:
            w=c.execute("SELECT * FROM warranties WHERE id=%s",(uid,)).fetchone()
            if not w:
                raise NotFound("Garanția nu există.")
            number=Documents.number(c,"warranty")
            pdf=render_pdf({"kind":"warranty","number":number,"service":"Garanție "+w["kind"],
                "notes":f'{w["starts_on"]} – {w["ends_on"]}\\n{w["conditions"]}\\nEchipament {w["equipment_id"] or "—"}'})
            cid=uuid4()
            c.execute("INSERT INTO warranty_certificates(id,warranty_id,pdf,sha256,author_id) VALUES (%s,%s,%s,%s,%s)",
                      (cid,uid,pdf,sha256(pdf).hexdigest(),actor))
            audit(c,"warranty.certificate",uid,actor)
            return {"id":cid}

    def certificate_pdf(self,uid):
        with self.store.connect() as c:
            r=c.execute("SELECT pdf,sha256 FROM warranty_certificates WHERE id=%s",(uid,)).fetchone()
            if not r:
                raise NotFound("Certificatul nu există.")
            data=bytes(r["pdf"])
            if sha256(data).hexdigest()!=r["sha256"]:
                raise Conflict("Integritate invalidă.")
            return data

    def contract(self,p,actor):
        from psycopg.errors import UniqueViolation
        try:
            with self.store.connect() as c:
                if not c.execute("SELECT 1 FROM customers WHERE id=%s",(p.customer_id,)).fetchone():
                    raise NotFound("Clientul nu există.")
                uid=uuid4()
                c.execute("INSERT INTO service_contracts VALUES (%s,%s,%s,%s,%s,%s)",(uid,p.customer_id,p.reference,p.starts_on,p.ends_on,p.terms))
                audit(c,"contract.created",uid,actor)
                return {"id":uid}
        except UniqueViolation as exc:
            raise Conflict("Referința contractului există deja.") from exc

    def plan(self,uid,p,actor):
        from psycopg.errors import UniqueViolation
        try:
            with self.store.connect() as c:
                row=c.execute("""SELECT s.starts_on,s.ends_on FROM service_contracts s JOIN customer_equipment e
                    ON e.customer_id=s.customer_id WHERE s.id=%s AND e.id=%s""",(uid,p.equipment_id)).fetchone()
                if not row or not row["starts_on"]<=p.next_due<=row["ends_on"]:
                    raise Conflict("Echipament sau termen incompatibil cu contractul.")
                if not c.execute("SELECT 1 FROM services WHERE code=%s",(p.service_code,)).fetchone():
                    raise NotFound("Serviciul nu există.")
                pid=uuid4()
                c.execute("""INSERT INTO maintenance_plans(id,contract_id,equipment_id,service_code,interval_days,next_due,rate)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)""",(pid,uid,p.equipment_id,p.service_code,p.interval_days,p.next_due,p.rate))
                audit(c,"maintenance.plan",pid,actor)
                return {"id":pid}
        except UniqueViolation as exc:
            raise Conflict("Planul există deja.") from exc

    def generate_due(self,actor):
        # O singură solicitare deschisă per plan; dispecerul confirmă separat.
        today=datetime.now(BUCHAREST).date()
        with self.store.connect() as c:
            rows=c.execute("""SELECT p.*,s.ends_on,u.name,u.phone,a.city,a.address FROM maintenance_plans p
                JOIN service_contracts s ON s.id=p.contract_id JOIN customer_equipment e ON e.id=p.equipment_id
                JOIN customers u ON u.id=e.customer_id JOIN customer_addresses a ON a.id=e.address_id
                WHERE p.active AND p.next_due<=%s AND p.next_due<=s.ends_on
                ORDER BY p.id FOR UPDATE OF p SKIP LOCKED""",(today,)).fetchall()
            result=[]
            for r in rows:
                pending=c.execute("""SELECT 1 FROM maintenance_requests m JOIN booking_requests b ON b.id=m.booking_id
                    WHERE m.plan_id=%s AND b.status='pending'""",(r["id"],)).fetchone()
                if pending:
                    continue
                bid=uuid4()
                c.execute("""INSERT INTO booking_requests(id,name,phone,city,address,service_code,quantity,preferred_date,notes)
                    VALUES (%s,%s,%s,%s,%s,%s,1,%s,%s)""",(bid,r["name"],r["phone"],r["city"],r["address"],r["service_code"],
                    max(today,r["next_due"]),"Mentenanță contractată · "+str(r["contract_id"])))
                c.execute("INSERT INTO maintenance_requests VALUES (%s,%s,%s)",(r["id"],r["next_due"],bid))
                c.execute("UPDATE maintenance_plans SET next_due=next_due+interval_days WHERE id=%s",(r["id"],))
                audit(c,"maintenance.requested",bid,actor)
                result.append(bid)
            return result

    def overview(self):
        with self.store.connect() as c:
            return {
                "warranties":c.execute("""SELECT w.*, (SELECT count(*) FROM warranty_claims x WHERE x.warranty_id=w.id) AS claims
                    FROM warranties w ORDER BY ends_on""").fetchall(),
                "contracts":c.execute("""SELECT s.*,u.name AS customer FROM service_contracts s JOIN customers u ON u.id=s.customer_id
                    ORDER BY s.ends_on""").fetchall(),
                "plans":c.execute("""SELECT p.*, (SELECT count(*) FROM maintenance_requests r WHERE r.plan_id=p.id) AS requests
                    FROM maintenance_plans p ORDER BY next_due""").fetchall(),
                "alerts":c.execute("""SELECT 'warranty' AS kind,id,ends_on AS expires FROM warranties
                    WHERE ends_on<=current_date+30 UNION ALL SELECT 'contract',id,ends_on FROM service_contracts
                    WHERE ends_on<=current_date+30 ORDER BY expires""").fetchall()
            }

    def file(self,kind,uid,name,data,actor,media):
        from .template_engine import validate_file
        from fastapi import HTTPException
        if kind not in ("equipment","warranty","contract"):
            raise NotFound("Tip invalid.")
        if len(data)>8*1024*1024:
            raise HTTPException(400,"Fișier prea mare.")
        try:
            if media in ("image/jpeg","image/png") and kind=="equipment":
                from .photos import validate_image
                validate_image(data,media)
            elif media=="application/pdf" and data.startswith(b"%PDF"):
                validate_file(data,"pdf")
            else:
                raise ValueError("Format invalid.")
        except Exception as exc:
            raise HTTPException(400,"PDF invalid sau cu elemente active.") from exc
        table,col={"equipment":("customer_equipment","equipment_id"),"warranty":("warranties","warranty_id"),
                   "contract":("service_contracts","contract_id")}[kind]
        with self.store.connect() as c:
            if not c.execute("SELECT 1 FROM "+table+" WHERE id=%s",(uid,)).fetchone():
                raise NotFound("Fișa nu există.")
            fid=uuid4()
            c.execute("INSERT INTO service_files(id,"+col+",name,media,content,sha256,author_id) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                      (fid,uid,name,media,data,sha256(data).hexdigest(),actor))
            audit(c,"service.file_added",uid,actor)
            return {"id":fid}

    def download(self,uid):
        with self.store.connect() as c:
            r=c.execute("SELECT content,sha256,media FROM service_files WHERE id=%s",(uid,)).fetchone()
            if not r:
                raise NotFound("Fișierul nu există.")
            data=bytes(r["content"])
            if sha256(data).hexdigest()!=r["sha256"]:
                raise Conflict("Integritate invalidă.")
            return data,r["media"]
