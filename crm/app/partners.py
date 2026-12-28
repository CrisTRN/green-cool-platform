"""Parteneri contractuali, reguli și dosare exportate explicit."""
from hashlib import sha256
from io import BytesIO
import re
from uuid import uuid4
from zipfile import ZipFile, ZIP_DEFLATED

from psycopg.types.json import Jsonb
from .access import permits
from .documents import Documents, QUOTE_KINDS
from .operations import audit
from .store import Conflict, NotFound
from .template_engine import validate_file, fill

DOCUMENT_KINDS = {"work_order", "installation", "reception", "commissioning", "intervention", "service", "cleaning"}


class Partners:
    def __init__(self, store):
        self.store = store

    def list(self):
        with self.store.connect() as conn:
            return conn.execute("SELECT id,name,contact,technical_terms FROM partners ORDER BY name,id").fetchall()

    def save(self, payload, actor, uid=None):
        with self.store.connect() as conn:
            if uid:
                row = conn.execute("""UPDATE partners SET name=%s,contact=%s,payment_terms=%s,technical_terms=%s
                    WHERE id=%s RETURNING id""", (payload.name, payload.contact, payload.payment_terms,
                                                  payload.technical_terms, uid)).fetchone()
                if not row:
                    raise NotFound("Partenerul nu există.")
            else:
                uid = uuid4()
                conn.execute("INSERT INTO partners(id,name,contact,payment_terms,technical_terms) VALUES (%s,%s,%s,%s,%s)",
                             (uid, payload.name, payload.contact, payload.payment_terms, payload.technical_terms))
            audit(conn, "partner.saved", uid, actor)
            return {"id": uid}

    def detail(self, uid, rates):
        with self.store.connect() as conn:
            row = conn.execute("SELECT * FROM partners WHERE id=%s", (uid,)).fetchone()
            if not row:
                raise NotFound("Partenerul nu există.")
            if not rates:
                row.pop("payment_terms")
            row["contracts"] = conn.execute("SELECT * FROM partner_contracts WHERE partner_id=%s", (uid,)).fetchall()
            row["requirements"] = conn.execute("SELECT * FROM partner_requirements WHERE partner_id=%s", (uid,)).fetchall()
            if rates:
                row["rates"] = conn.execute("SELECT * FROM partner_rates WHERE partner_id=%s", (uid,)).fetchall()
            row["export_kinds"] = [r["kind"] for r in conn.execute(
                "SELECT kind FROM partner_export_kinds WHERE partner_id=%s", (uid,))]
            row["templates"] = conn.execute("""SELECT t.id,t.name,t.version,t.mode,f.format FROM partner_templates t
                JOIN partner_template_files f ON f.id=t.file_id WHERE f.partner_id=%s ORDER BY t.name,t.version""",
                (uid,)).fetchall()
            return row

    def contract(self, uid, p, actor):
        with self.store.connect() as conn:
            self.lock(conn, uid)
            cid = uuid4()
            conn.execute("INSERT INTO partner_contracts(id,partner_id,reference,starts_on,ends_on,notes) VALUES (%s,%s,%s,%s,%s,%s)",
                         (cid, uid, p.reference, p.starts_on, p.ends_on, p.notes))
            audit(conn, "partner.contract_added", uid, actor)
            return {"id": cid}

    @staticmethod
    def lock(conn, uid):
        if not conn.execute("SELECT 1 FROM partners WHERE id=%s FOR UPDATE", (uid,)).fetchone():
            raise NotFound("Partenerul nu există.")

    def rate(self, uid, p, actor):
        with self.store.connect() as conn:
            self.lock(conn, uid)
            if not conn.execute("SELECT 1 FROM services WHERE code=%s", (p.service_code,)).fetchone():
                raise NotFound("Serviciul nu există.")
            conn.execute("""INSERT INTO partner_rates(partner_id,service_code,rate) VALUES (%s,%s,%s)
                ON CONFLICT(partner_id,service_code) DO UPDATE SET rate=excluded.rate""", (uid, p.service_code, p.rate))
            audit(conn, "partner.rate_updated", uid, actor)

    def rules(self, uid, service, rules, actor):
        if len({(r.kind, r.code) for r in rules}) != len(rules):
            raise Conflict("Cerințe duplicate.")
        with self.store.connect() as conn:
            self.lock(conn, uid)
            if not conn.execute("SELECT 1 FROM services WHERE code=%s", (service,)).fetchone():
                raise NotFound("Serviciul nu există.")
            conn.execute("DELETE FROM partner_requirements WHERE partner_id=%s AND service_code=%s", (uid, service))
            for r in rules:
                conn.execute("INSERT INTO partner_requirements(partner_id,service_code,kind,code) VALUES (%s,%s,%s,%s)",
                             (uid, service, r.kind, r.code))
            audit(conn, "partner.requirements_updated", uid, actor)

    def export_kinds(self, uid, kinds, actor):
        if any(k not in DOCUMENT_KINDS and not re.fullmatch(r"photo:[a-zA-Z0-9_-]{1,40}", k) for k in kinds):
            raise ValueError("Tip de export nepermis.")
        with self.store.connect() as conn:
            self.lock(conn, uid)
            conn.execute("DELETE FROM partner_export_kinds WHERE partner_id=%s", (uid,))
            for kind in set(kinds):
                conn.execute("INSERT INTO partner_export_kinds(partner_id,kind) VALUES (%s,%s)", (uid, kind))
            audit(conn, "partner.export_rules_updated", uid, actor)

    def link_job(self, job, p, actor):
        with self.store.connect() as conn:
            row = conn.execute("SELECT status FROM jobs WHERE id=%s FOR UPDATE", (job,)).fetchone()
            if not row:
                raise NotFound("Lucrarea nu există.")
            if row["status"] not in ("confirmed", "assigned"):
                raise Conflict("Partenerul se configurează înainte de execuție.")
            self.lock(conn, p.partner_id)
            conn.execute("""INSERT INTO job_commercial(job_id,partner_id,order_reference) VALUES (%s,%s,%s)
                ON CONFLICT(job_id) DO UPDATE SET partner_id=excluded.partner_id,order_reference=excluded.order_reference""",
                (job, p.partner_id, p.order_reference))
            audit(conn, "job.partner_linked", job, actor)

    def upload(self, uid, format, data, actor):
        validate_file(data, format)
        with self.store.connect() as conn:
            self.lock(conn, uid)
            fid = uuid4()
            conn.execute("""INSERT INTO partner_template_files(id,partner_id,format,content,sha256,author_id)
                VALUES (%s,%s,%s,%s,%s,%s)""", (fid, uid, format, data, sha256(data).hexdigest(), actor))
            audit(conn, "partner.template_uploaded", fid, actor)
            return {"id": fid}

    def files(self, uid):
        with self.store.connect() as conn:
            return conn.execute("""SELECT id,format,sha256,created_at FROM partner_template_files
                WHERE partner_id=%s ORDER BY created_at DESC""", (uid,)).fetchall()

    def map_template(self, partner, p, actor):
        with self.store.connect() as conn:
            file = conn.execute("SELECT * FROM partner_template_files WHERE id=%s AND partner_id=%s",
                                (p.file_id, partner)).fetchone()
            if not file:
                raise NotFound("Fișierul nu aparține partenerului.")
            if len({m.target for m in p.mapping}) != len(p.mapping) and p.mode != "position":
                raise ValueError("Ținte duplicate.")
            # Validarea folosește exclusiv valori sintetice, fără a emite documente.
            fill(bytes(file["content"]), file["format"], p.mode, p.mapping, {m.source: "Test" for m in p.mapping})
            if p.previous_id:
                prev = conn.execute("""SELECT t.* FROM partner_templates t JOIN partner_template_files f ON f.id=t.file_id
                    WHERE t.id=%s AND f.partner_id=%s""", (p.previous_id, partner)).fetchone()
                if not prev:
                    raise NotFound("Versiunea anterioară nu există.")
                conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,6))", (str(prev["group_id"]),))
                latest = conn.execute("SELECT max(version) AS n FROM partner_templates WHERE group_id=%s",
                                      (prev["group_id"],)).fetchone()["n"]
                if prev["version"] != latest:
                    raise Conflict("Alegeți ultima versiune a șablonului.")
                group, version = prev["group_id"], latest + 1
            else:
                group, version = uuid4(), 1
            tid = uuid4()
            conn.execute("""INSERT INTO partner_templates(id,file_id,name,code,group_id,version,mode,mapping,author_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (tid, p.file_id, p.name, p.code, group, version, p.mode,
                Jsonb([m.model_dump(mode="json") for m in p.mapping]), actor))
            audit(conn, "partner.template_mapped", tid, actor)
            return {"id": tid, "version": version}

    def generate(self, job, template, user):
        from .document_models import DocumentModel
        from .partner_models import Mapping
        with self.store.connect() as conn:
            from .photos import Photos
            Photos.allowed(conn, job, user)
            row = conn.execute("""SELECT t.*,f.format,f.content,f.partner_id,p.name,c.order_reference
                FROM partner_templates t JOIN partner_template_files f ON f.id=t.file_id
                JOIN partners p ON p.id=f.partner_id JOIN job_commercial c ON c.partner_id=p.id
                WHERE t.id=%s AND c.job_id=%s""", (template, job)).fetchone()
            if not row:
                raise NotFound("Șablonul nu aparține partenerului lucrării.")
            snap = Documents.job_snapshot(conn, job)
            snap.update(partner=row["name"], order_reference=row["order_reference"])
            mapping = [Mapping.model_validate(m) for m in row["mapping"]]
            content = fill(bytes(row["content"]), row["format"], row["mode"], mapping, snap)
            uid = uuid4()
            conn.execute("""INSERT INTO partner_outputs(id,job_id,template_id,format,content,sha256,author_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s)""", (uid, job, template, row["format"], content,
                sha256(content).hexdigest(), user.user_id))
            conn.execute("""INSERT INTO job_evidence(job_id,code,kind,author_id) VALUES (%s,%s,'document',%s)
                ON CONFLICT DO NOTHING""", (job, row["code"], user.user_id))
            audit(conn, "partner.document_generated", uid, user.user_id)
            return {"id": uid, "format": row["format"]}

    def outputs(self, job, user):
        from .photos import Photos
        with self.store.connect() as conn:
            Photos.allowed(conn, job, user)
            return conn.execute("""SELECT id,template_id,format,sha256,created_at FROM partner_outputs
                WHERE job_id=%s ORDER BY created_at DESC""", (job,)).fetchall()

    def download(self, uid, user):
        from .photos import Photos
        with self.store.connect() as conn:
            row = conn.execute("SELECT * FROM partner_outputs WHERE id=%s", (uid,)).fetchone()
            if not row:
                raise NotFound("Documentul nu există.")
            Photos.allowed(conn, row["job_id"], user)
            content = bytes(row["content"])
            if sha256(content).hexdigest() != row["sha256"]:
                raise Conflict("Integritatea documentului nu a putut fi verificată.")
            return row["format"], content

    def export(self, job, selection):
        with self.store.connect() as conn:
            commercial = conn.execute("SELECT partner_id FROM job_commercial WHERE job_id=%s", (job,)).fetchone()
            if not commercial:
                raise NotFound("Lucrarea nu are partener.")
            allowed = {r["kind"] for r in conn.execute("SELECT kind FROM partner_export_kinds WHERE partner_id=%s",
                                                       (commercial["partner_id"],))}
            out = BytesIO()
            size = 0
            with ZipFile(out, "w", ZIP_DEFLATED) as archive:
                def add(name, content):
                    nonlocal size
                    content = bytes(content)
                    size += len(content)
                    if size > 64 * 1024 * 1024:
                        raise Conflict("Dosarul depășește 64 MB.")
                    archive.writestr(name, content)
                for uid in set(selection.documents):
                    row = conn.execute("""SELECT kind,pdf FROM generated_documents WHERE id=%s AND job_id=%s
                        AND NOT internal AND quote_id IS NULL""", (uid, job)).fetchone()
                    if not row or row["kind"] not in allowed:
                        raise Conflict("Document nepermis în dosar.")
                    add(f"document-{uid}.pdf", row["pdf"])
                for uid in set(selection.photos):
                    row = conn.execute("SELECT category,original FROM job_photos WHERE id=%s AND job_id=%s",
                                       (uid, job)).fetchone()
                    if not row or "photo:" + row["category"] not in allowed:
                        raise Conflict("Fotografie nepermisă în dosar.")
                    # Previzualizare fără metadate de localizare pentru exportul extern.
                    preview = conn.execute("SELECT preview FROM job_photos WHERE id=%s", (uid,)).fetchone()["preview"]
                    add(f"foto-{uid}.jpg", preview)
                for uid in set(selection.templates):
                    row = conn.execute("""SELECT o.format,o.content FROM partner_outputs o
                        JOIN partner_templates t ON t.id=o.template_id JOIN partner_template_files f ON f.id=t.file_id
                        WHERE o.id=%s AND o.job_id=%s AND f.partner_id=%s""",
                        (uid, job, commercial["partner_id"])).fetchone()
                    if not row:
                        raise Conflict("Șablon nepermis în dosar.")
                    add(f"partener-{uid}.{row['format']}", row["content"])
            return out.getvalue()

    def job_templates(self, job, user):
        from .photos import Photos
        with self.store.connect() as conn:
            Photos.allowed(conn, job, user)
            return conn.execute("""SELECT t.id,t.name,t.code,t.version,f.format FROM partner_templates t
                JOIN partner_template_files f ON f.id=t.file_id JOIN job_commercial c ON c.partner_id=f.partner_id
                WHERE c.job_id=%s ORDER BY t.name,t.version DESC""", (job,)).fetchall()

    def job_info(self, job, user):
        from .photos import Photos
        with self.store.connect() as conn:
            Photos.allowed(conn, job, user)
            row = conn.execute("""SELECT p.id,p.name,c.order_reference FROM job_commercial c
                JOIN partners p ON p.id=c.partner_id WHERE c.job_id=%s""", (job,)).fetchone()
            if row:
                row["export_kinds"] = [r["kind"] for r in conn.execute(
                    "SELECT kind FROM partner_export_kinds WHERE partner_id=%s", (row["id"],))]
            return row
