"""Dosare CRM și ciclul de viață al lucrărilor."""
from uuid import uuid4

from .access import permits
from .store import Conflict, NotFound


def audit(conn, action, entity, actor):
    conn.execute("INSERT INTO audit_events(action,entity_id,actor) VALUES (%s,%s,%s)",
                 (action, entity, str(actor)))


class Operations:
    def __init__(self, store):
        self.store = store

    def customer_list(self, query="", offset=0, limit=100):
        with self.store.connect() as conn:
            return conn.execute("""SELECT id,name,phone,kind,email,created_at FROM customers
                WHERE strpos(lower(name),lower(%s))>0 OR strpos(phone,%s)>0
                ORDER BY name,id LIMIT %s OFFSET %s""", (query, query, limit, offset)).fetchall()

    def customer(self, uid):
        with self.store.connect() as conn:
            row = conn.execute("SELECT * FROM customers WHERE id=%s", (uid,)).fetchone()
            if not row:
                raise NotFound("Clientul nu există.")
            row["addresses"] = conn.execute("SELECT * FROM customer_addresses WHERE customer_id=%s ORDER BY label,id", (uid,)).fetchall()
            row["contacts"] = conn.execute("SELECT * FROM customer_contacts WHERE customer_id=%s ORDER BY name,id", (uid,)).fetchall()
            row["jobs"] = conn.execute("""SELECT j.id,j.status,a.starts_at,s.name AS service_name
                FROM jobs j JOIN appointments a ON a.id=j.appointment_id
                JOIN booking_requests b ON b.id=a.booking_id JOIN services s ON s.code=b.service_code
                WHERE a.customer_id=%s ORDER BY a.starts_at DESC""", (uid,)).fetchall()
            return row

    def save_customer(self, payload, actor, uid=None):
        with self.store.connect() as conn:
            if uid is None:
                uid = uuid4()
                conn.execute("""INSERT INTO customers(id,name,phone,kind,email,internal_notes)
                    VALUES (%s,%s,%s,%s,%s,%s)""",
                    (uid, payload.name, payload.phone, payload.kind, payload.email, payload.internal_notes))
                action = "customer.created"
            else:
                row = conn.execute("""UPDATE customers SET name=%s,phone=%s,kind=%s,email=%s,internal_notes=%s
                    WHERE id=%s RETURNING id""", (payload.name, payload.phone, payload.kind, payload.email,
                    payload.internal_notes, uid)).fetchone()
                if not row:
                    raise NotFound("Clientul nu există.")
                action = "customer.updated"
            audit(conn, action, uid, actor)
            return {"id": uid}

    def add_address(self, uid, payload, actor):
        with self.store.connect() as conn:
            if not conn.execute("SELECT 1 FROM customers WHERE id=%s", (uid,)).fetchone():
                raise NotFound("Clientul nu există.")
            aid = uuid4()
            conn.execute("INSERT INTO customer_addresses(id,customer_id,label,city,address) VALUES (%s,%s,%s,%s,%s)",
                         (aid, uid, payload.label, payload.city, payload.address))
            audit(conn, "customer.address_added", uid, actor)
            return {"id": aid}

    def add_contact(self, uid, payload, actor):
        with self.store.connect() as conn:
            if not conn.execute("SELECT 1 FROM customers WHERE id=%s", (uid,)).fetchone():
                raise NotFound("Clientul nu există.")
            cid = uuid4()
            conn.execute("INSERT INTO customer_contacts(id,customer_id,name,phone,email) VALUES (%s,%s,%s,%s,%s)",
                         (cid, uid, payload.name, payload.phone, payload.email))
            audit(conn, "customer.contact_added", uid, actor)
            return {"id": cid}

    def duplicates(self, phone):
        with self.store.connect() as conn:
            return conn.execute("SELECT id,name,phone FROM customers WHERE phone=%s ORDER BY name", (phone,)).fetchall()

    def export_customers(self):
        with self.store.connect() as conn:
            return conn.execute("SELECT name,phone,kind,email FROM customers ORDER BY name,id").fetchall()

    def jobs(self, user, uid=None, assigned_only=False):
        all_access = permits(user, "jobs.read") and not assigned_only
        if not all_access and not permits(user, "jobs.assigned"):
            from fastapi import HTTPException
            raise HTTPException(403, "Acces interzis.")
        with self.store.connect() as conn:
            rows = conn.execute("""SELECT j.id,j.status,j.technical_notes,a.starts_at,a.ends_at,
                a.team_id,t.name AS team_name,a.customer_id,b.name AS customer_name,b.phone,b.city,b.address,
                s.name AS service_name,b.service_code,
                ARRAY(SELECT u.display_name FROM appointment_assignees aa JOIN crm_users u ON u.id=aa.user_id
                      WHERE aa.appointment_id=a.id ORDER BY u.display_name) AS assignees
                FROM jobs j JOIN appointments a ON a.id=j.appointment_id JOIN teams t ON t.id=a.team_id
                JOIN booking_requests b ON b.id=a.booking_id JOIN services s ON s.code=b.service_code
                WHERE (%s OR EXISTS(SELECT 1 FROM appointment_assignees aa
                   WHERE aa.appointment_id=a.id AND aa.user_id=%s))
                  AND (%s::uuid IS NULL OR j.id=%s)
                ORDER BY a.starts_at DESC LIMIT 500""", (all_access, user.user_id, uid, uid)).fetchall()
            if uid is not None:
                if not rows:
                    raise NotFound("Lucrarea nu există sau nu este alocată.")
                row = rows[0]
                row["evidence"] = conn.execute("SELECT code,kind,author_id,created_at FROM job_evidence WHERE job_id=%s",
                                               (uid,)).fetchall()
                row["requirements"] = conn.execute("""SELECT code,kind FROM service_requirements WHERE service_code=%s
                    UNION SELECT r.code,r.kind FROM partner_requirements r JOIN job_commercial c ON c.partner_id=r.partner_id
                    WHERE c.job_id=%s AND r.service_code=%s ORDER BY kind,code""",
                    (row["service_code"], uid, row["service_code"])).fetchall()
                return row
            return rows

    def assign(self, uid, users, actor):
        with self.store.connect() as conn:
            job = conn.execute("SELECT * FROM jobs WHERE id=%s FOR UPDATE", (uid,)).fetchone()
            if not job:
                raise NotFound("Lucrarea nu există.")
            if job["status"] not in ("confirmed", "assigned"):
                raise Conflict("Lucrarea nu mai poate fi realocată.")
            for user in users:
                if not conn.execute("""SELECT 1 FROM crm_users u JOIN crm_user_roles r ON r.user_id=u.id
                    WHERE u.id=%s AND u.active AND r.role='technician' FOR SHARE OF u""", (user,)).fetchone():
                    raise NotFound("Tehnicianul nu există sau este inactiv.")
            conn.execute("DELETE FROM appointment_assignees WHERE appointment_id=%s", (job["appointment_id"],))
            for user in users:
                conn.execute("INSERT INTO appointment_assignees(appointment_id,user_id) VALUES (%s,%s)",
                             (job["appointment_id"], user))
            conn.execute("UPDATE jobs SET status='assigned',updated_at=now() WHERE id=%s", (uid,))
            audit(conn, "job.assigned", uid, actor)

    def transition(self, uid, target, user):
        transitions = {
            ("in_progress", "technical_complete"): "jobs.execute",
            ("technical_complete", "admin_verified"): "jobs.verify",
            ("billed", "closed"): "jobs.verify",
            ("confirmed", "cancelled"): "jobs.manage",
            ("assigned", "cancelled"): "jobs.manage",
        }
        with self.store.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(20930403)")
            job = conn.execute("""SELECT j.*,b.service_code FROM jobs j JOIN appointments a ON a.id=j.appointment_id
                JOIN booking_requests b ON b.id=a.booking_id WHERE j.id=%s FOR UPDATE OF j""", (uid,)).fetchone()
            if not job:
                raise NotFound("Lucrarea nu există.")
            if not permits(user, "jobs.read") and not (
                permits(user, "jobs.assigned") and conn.execute(
                    "SELECT 1 FROM appointment_assignees WHERE appointment_id=%s AND user_id=%s",
                    (job["appointment_id"], user.user_id)).fetchone()
            ):
                raise NotFound("Lucrarea nu există sau nu este alocată.")
            permission = transitions.get((job["status"], target))
            if not permission or not permits(user, permission):
                raise Conflict("Tranziția nu este permisă.")
            if permission == "jobs.execute" and not permits(user, "jobs.manage"):
                if not conn.execute("SELECT 1 FROM appointment_assignees WHERE appointment_id=%s AND user_id=%s",
                                    (job["appointment_id"], user.user_id)).fetchone():
                    raise NotFound("Lucrarea nu este alocată.")
            if target == "technical_complete":
                active = conn.execute("SELECT user_id FROM work_intervals WHERE job_id=%s AND ended_at IS NULL",
                                      (uid,)).fetchall()
                if any(r["user_id"] != user.user_id for r in active):
                    raise Conflict("Alți tehnicieni au pontaj activ pe lucrare.")
                conn.execute("UPDATE work_intervals SET ended_at=now() WHERE job_id=%s AND ended_at IS NULL", (uid,))
                conn.execute("SELECT 1 FROM services WHERE code=%s FOR SHARE", (job["service_code"],))
                conn.execute("""SELECT p.id FROM partners p JOIN job_commercial c ON c.partner_id=p.id
                    WHERE c.job_id=%s FOR SHARE OF p""", (uid,))
                missing = conn.execute("""WITH required AS (
                    SELECT code,kind FROM service_requirements WHERE service_code=%s
                    UNION SELECT r.code,r.kind FROM partner_requirements r JOIN job_commercial c ON c.partner_id=r.partner_id
                    WHERE c.job_id=%s AND r.service_code=%s)
                    SELECT r.* FROM required r WHERE NOT EXISTS (SELECT 1 FROM job_evidence e
                      WHERE e.job_id=%s AND e.code=r.code AND e.kind=r.kind)""",
                    (job["service_code"], uid, job["service_code"], uid)).fetchall()
                if missing:
                    raise Conflict("Lipsesc verificări sau documente obligatorii.")
            if target == "cancelled":
                conn.execute("UPDATE appointments SET status='cancelled' WHERE id=%s", (job["appointment_id"],))
            conn.execute("UPDATE jobs SET status=%s,updated_at=now() WHERE id=%s", (target, uid))
            audit(conn, "job." + target, uid, user.user_id)

    def checklist(self, uid, code, user):
        with self.store.connect() as conn:
            job = conn.execute("""SELECT j.*,b.service_code FROM jobs j JOIN appointments a ON a.id=j.appointment_id
                JOIN booking_requests b ON b.id=a.booking_id WHERE j.id=%s FOR UPDATE OF j""", (uid,)).fetchone()
            if not job:
                raise NotFound("Lucrarea nu există.")
            if job["status"] != "in_progress":
                raise Conflict("Lucrarea nu este în execuție.")
            if not permits(user, "jobs.execute"):
                from fastapi import HTTPException
                raise HTTPException(403, "Acces interzis.")
            if not permits(user, "jobs.manage") and not conn.execute(
                "SELECT 1 FROM appointment_assignees WHERE appointment_id=%s AND user_id=%s",
                (job["appointment_id"], user.user_id)).fetchone():
                raise NotFound("Lucrarea nu este alocată.")
            if not conn.execute("""SELECT 1 FROM service_requirements WHERE service_code=%s AND code=%s AND kind='checklist'
                UNION SELECT 1 FROM partner_requirements r JOIN job_commercial c ON c.partner_id=r.partner_id
                WHERE c.job_id=%s AND r.service_code=%s AND r.code=%s AND r.kind='checklist'""",
                (job["service_code"], code, uid, job["service_code"], code)).fetchone():
                raise NotFound("Verificarea nu este configurată.")
            conn.execute("""INSERT INTO job_evidence(job_id,code,kind,author_id) VALUES (%s,%s,'checklist',%s)
                ON CONFLICT DO NOTHING""", (uid, code, user.user_id))
            audit(conn, "job.checklist", uid, user.user_id)

    def dashboard(self, start, end):
        with self.store.connect() as conn:
            return conn.execute("""SELECT
                (SELECT count(*) FROM booking_requests WHERE status='pending'
                  AND created_at >= %s AND created_at < %s) AS pending,
                count(*) FILTER(WHERE j.status IN ('confirmed','assigned')) AS confirmed,
                count(*) FILTER(WHERE j.status='in_progress') AS in_progress,
                count(*) FILTER(WHERE j.status='technical_complete') AS technical_complete,
                count(*) FILTER(WHERE j.status='admin_verified') AS unbilled,
                count(*) FILTER(WHERE j.status IN ('confirmed','assigned','in_progress') AND a.ends_at<now()) AS overdue
                FROM jobs j JOIN appointments a ON a.id=j.appointment_id
                WHERE a.starts_at >= %s AND a.starts_at < %s""", (start, end, start, end)).fetchone()

    def technicians(self):
        with self.store.connect() as conn:
            return conn.execute("""SELECT u.id,u.display_name FROM crm_users u
                JOIN crm_user_roles r ON r.user_id=u.id AND r.role='technician'
                WHERE u.active ORDER BY u.display_name""").fetchall()

    def requirements(self, service, rules, actor):
        from uuid import uuid5, NAMESPACE_URL
        with self.store.connect() as conn:
            if not conn.execute("SELECT 1 FROM services WHERE code=%s FOR UPDATE", (service,)).fetchone():
                raise NotFound("Serviciul nu există.")
            conn.execute("DELETE FROM service_requirements WHERE service_code=%s", (service,))
            for rule in rules:
                conn.execute("INSERT INTO service_requirements(service_code,code,kind) VALUES (%s,%s,%s)",
                             (service, rule.code, rule.kind))
            audit(conn, "service.requirements_updated", uuid5(NAMESPACE_URL, "greencool:service:" + service), actor)

    def get_requirements(self, service):
        with self.store.connect() as conn:
            return conn.execute("SELECT code,kind FROM service_requirements WHERE service_code=%s ORDER BY kind,code",
                                (service,)).fetchall()

    def reschedule(self, uid, team, start, actor):
        from psycopg.errors import ExclusionViolation
        from .models import end_at
        try:
            with self.store.connect() as conn:
                conn.execute("SELECT pg_advisory_xact_lock(20930403)")
                job = conn.execute("""SELECT j.status,j.appointment_id,a.booking_id,s.duration_minutes,b.quantity
                    FROM jobs j JOIN appointments a ON a.id=j.appointment_id
                    JOIN booking_requests b ON b.id=a.booking_id JOIN services s ON s.code=b.service_code
                    WHERE j.id=%s FOR UPDATE OF j,a""", (uid,)).fetchone()
                if not job:
                    raise NotFound("Lucrarea nu există.")
                if job["status"] not in ("confirmed", "assigned"):
                    raise Conflict("Lucrarea nu mai poate fi reprogramată.")
                if not conn.execute("SELECT 1 FROM teams WHERE id=%s AND active FOR SHARE", (team,)).fetchone():
                    raise NotFound("Echipa nu există sau este inactivă.")
                conn.execute("UPDATE appointments SET team_id=%s,starts_at=%s,ends_at=%s WHERE id=%s",
                    (team, start, end_at(start, job["duration_minutes"], job["quantity"]), job["appointment_id"]))
                # O schimbare de echipă cere o nouă alocare explicită.
                conn.execute("DELETE FROM appointment_assignees WHERE appointment_id=%s", (job["appointment_id"],))
                conn.execute("UPDATE jobs SET status='confirmed',updated_at=now() WHERE id=%s", (uid,))
                audit(conn, "job.rescheduled", uid, actor)
        except ExclusionViolation as exc:
            raise Conflict("Echipa sau autoutilitara are o programare suprapusă.") from exc

    def calendar(self, user, start, end, team=None, technician=None):
        all_access = permits(user, "jobs.read")
        if not all_access and not permits(user, "jobs.assigned"):
            from fastapi import HTTPException
            raise HTTPException(403, "Acces interzis.")
        with self.store.connect() as conn:
            return conn.execute("""SELECT j.id,j.status,a.starts_at,a.ends_at,a.team_id,t.name AS team_name,
                b.name AS customer_name,b.city,b.address,b.phone,s.name AS service_name
                FROM jobs j JOIN appointments a ON a.id=j.appointment_id JOIN teams t ON t.id=a.team_id
                JOIN booking_requests b ON b.id=a.booking_id JOIN services s ON s.code=b.service_code
                WHERE a.starts_at < %s AND a.ends_at > %s AND a.status<>'cancelled'
                  AND (%s OR EXISTS(SELECT 1 FROM appointment_assignees x
                    WHERE x.appointment_id=a.id AND x.user_id=%s))
                  AND (%s::uuid IS NULL OR a.team_id=%s)
                  AND (%s::uuid IS NULL OR EXISTS(SELECT 1 FROM appointment_assignees x
                    WHERE x.appointment_id=a.id AND x.user_id=%s))
                ORDER BY a.starts_at""",
                (end, start, all_access, user.user_id, team, team, technician, technician)).fetchall()

    def notes(self, uid, notes, user):
        with self.store.connect() as conn:
            job = conn.execute("SELECT * FROM jobs WHERE id=%s FOR UPDATE", (uid,)).fetchone()
            if not job:
                raise NotFound("Lucrarea nu există.")
            if not permits(user, "jobs.execute"):
                from fastapi import HTTPException
                raise HTTPException(403, "Acces interzis.")
            if not permits(user, "jobs.manage") and not conn.execute(
                "SELECT 1 FROM appointment_assignees WHERE appointment_id=%s AND user_id=%s",
                (job["appointment_id"], user.user_id)).fetchone():
                raise NotFound("Lucrarea nu este alocată.")
            if job["status"] != "in_progress":
                raise Conflict("Lucrarea nu este în execuție.")
            conn.execute("UPDATE jobs SET technical_notes=%s,updated_at=now() WHERE id=%s", (notes, uid))
            audit(conn, "job.notes_updated", uid, user.user_id)
