"""Cereri privind datele personale, supuse verificării administratorului."""
from uuid import uuid4
from .operations import audit
from .store import NotFound, Conflict

class Privacy:
    def __init__(self,store): self.store=store

    def request(self,customer,kind,notes,actor):
        with self.store.connect() as c:
            if not c.execute("SELECT 1 FROM customers WHERE id=%s",(customer,)).fetchone():
                raise NotFound("Clientul nu există.")
            uid=uuid4()
            c.execute("""INSERT INTO privacy_requests(id,customer_id,kind,status,notes,author_id)
                VALUES (%s,%s,%s,'review',%s,%s)""",(uid,customer,kind,notes,actor))
            audit(c,"privacy.requested",uid,actor)
            return {"id":uid}

    def resolve(self,uid,notes,actor):
        with self.store.connect() as c:
            row=c.execute("""UPDATE privacy_requests SET status='completed',resolution=%s,resolved_at=now()
                WHERE id=%s AND status='review' RETURNING id""",(notes,uid)).fetchone()
            if not row: raise Conflict("Cererea lipsește sau a fost deja închisă.")
            audit(c,"privacy.review_completed",uid,actor)

    def list(self):
        with self.store.connect() as c:
            return c.execute("SELECT * FROM privacy_requests ORDER BY created_at DESC LIMIT 200").fetchall()

    def export(self,uid,actor):
        with self.store.connect() as c:
            customer=c.execute("SELECT * FROM customers WHERE id=%s",(uid,)).fetchone()
            if not customer: raise NotFound("Clientul nu există.")
            result={"customer":customer,
                "addresses":c.execute("SELECT * FROM customer_addresses WHERE customer_id=%s",(uid,)).fetchall(),
                "contacts":c.execute("SELECT * FROM customer_contacts WHERE customer_id=%s",(uid,)).fetchall(),
                "jobs":c.execute("""SELECT j.id,j.status,j.technical_notes,a.starts_at,a.ends_at FROM jobs j
                    JOIN appointments a ON a.id=j.appointment_id WHERE a.customer_id=%s""",(uid,)).fetchall(),
                "equipment":c.execute("SELECT * FROM customer_equipment WHERE customer_id=%s",(uid,)).fetchall()}
            audit(c,"privacy.exported",uid,actor)
            return result

    def retention_review(self,days,actor):
        with self.store.connect() as c:
            row=c.execute("""SELECT
                (SELECT count(*) FROM gps_points WHERE recorded_at<now()-(%s * interval '1 day')) AS gps_points,
                (SELECT count(*) FROM job_photos WHERE created_at<now()-(%s * interval '1 day')) AS job_photos,
                (SELECT count(*) FROM crm_sessions WHERE expires_at<now()-(%s * interval '1 day')) AS sessions
                """,(days,days,days)).fetchone()
            audit(c,"privacy.retention_review",actor,actor)
            return row
