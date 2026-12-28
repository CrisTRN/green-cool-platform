"""Devize și documente PDF versionate, cu instantanee imuabile."""
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from html import escape
from io import BytesIO
from pathlib import Path
from uuid import uuid4

from psycopg.types.json import Jsonb
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Flowable, Image

from .access import permits
from .models import BUCHAREST
from .operations import audit
from .store import Conflict, NotFound

TITLES = {
    "journey": "Foaie de parcurs", "warranty": "Certificat de garanție",
    "offer": "Ofertă", "estimate": "Deviz estimativ", "final": "Deviz final", "internal": "Deviz intern",
    "work_order": "Ordin de lucru", "installation": "Proces-verbal de montaj",
    "reception": "Proces-verbal de recepție", "commissioning": "Proces-verbal de punere în funcțiune",
    "intervention": "Fișă de intervenție", "service": "Fișă de service", "cleaning": "Fișă de igienizare",
}
QUOTE_KINDS = {"offer", "estimate", "final", "internal"}


def totals(lines):
    cents = Decimal("0.01")
    net, tax, cost = Decimal(0), Decimal(0), Decimal(0)
    for line in lines:
        amount = (Decimal(str(line["quantity"])) * Decimal(str(line["unit_price"])) *
                  (1 - Decimal(str(line["discount"])) / 100)).quantize(cents, rounding=ROUND_HALF_UP)
        vat = (amount * Decimal(str(line["vat"])) / 100).quantize(cents, rounding=ROUND_HALF_UP)
        net += amount
        tax += vat
        if line.get("unit_cost") is not None:
            cost += (Decimal(str(line["quantity"])) * Decimal(str(line["unit_cost"]))).quantize(cents, rounding=ROUND_HALF_UP)
    return {"net": str(net), "vat": str(tax), "total": str(net + tax), "cost": str(cost)}


def register_font():
    if "GreenMontserrat" in pdfmetrics.getRegisteredFontNames():
        return
    local = Path(__file__).parent / "static" / "branding" / "montserrat-regular.ttf"
    pdfmetrics.registerFont(TTFont("GreenMontserrat", str(local)))


class Signature(Flowable):
    def __init__(self, strokes):
        super().__init__()
        self.strokes, self.width, self.height = strokes, 75 * mm, 28 * mm

    def draw(self):
        self.canv.setStrokeColor(colors.HexColor("#072746"))
        for stroke in self.strokes:
            path = self.canv.beginPath()
            path.moveTo(stroke[0][0] * self.width, (1 - stroke[0][1]) * self.height)
            for x, y in stroke[1:]:
                path.lineTo(x * self.width, (1 - y) * self.height)
            self.canv.drawPath(path)


def render_pdf(snapshot):
    register_font()
    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=(210 * mm, 297 * mm), leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=18 * mm, bottomMargin=18 * mm)
    style = ParagraphStyle("body", fontName="GreenMontserrat", fontSize=9, leading=14,
                           textColor=colors.HexColor("#072746"), alignment=TA_LEFT)
    title = ParagraphStyle("title", parent=style, fontSize=17, leading=22, spaceAfter=12)
    def para(value, st=style):
        return Paragraph(escape(str(value)).replace("\n", "<br/>"), st)
    logo = Image(str(Path(__file__).parent / "assets" / "logo.png"), width=60 * mm,
                 height=60 * mm * 280 / 900, mask="auto")
    logo.hAlign = "LEFT"
    story = [logo, Spacer(1, 4 * mm), para("DEV · model nevalidat pentru utilizare comercială"),
             Spacer(1, 8 * mm), para(TITLES[snapshot["kind"]], title),
             para("Număr " + snapshot["number"])]
    if snapshot.get("version"):
        story.append(para("Versiune " + str(snapshot["version"])))
    for label, key in (("Lucrare", "job_id"), ("Client", "customer"), ("Adresă", "address"),
                       ("Serviciu", "service"), ("Echipă", "team"), ("Data programării", "scheduled"),
                       ("Valabil până la", "valid_until")):
        if snapshot.get(key):
            story.append(para(label + " · " + str(snapshot[key])))
    lines = snapshot.get("lines", [])
    if lines:
        story.append(Spacer(1, 6 * mm))
        table_rows = [[para(x) for x in ("Descriere", "Cant.", "Preț", "TVA %", "Disc. %")]]
        for row in lines:
            table_rows.append([para(row[k]) for k in ("description", "quantity", "unit_price", "vat", "discount")])
        table = Table(table_rows, colWidths=[72 * mm, 22 * mm, 28 * mm, 24 * mm, 24 * mm], repeatRows=1)
        table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2f1e7")),
                                   ("GRID", (0, 0), (-1, -1), .3, colors.HexColor("#b7c8ce")),
                                   ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        story.append(table)
        for label, key in (("Total fără TVA", "net"), ("TVA", "vat"), ("Total RON", "total")):
            story.append(para(label + " · " + snapshot["totals"][key]))
        if snapshot["kind"] == "internal":
            story.append(para("Cost intern RON · " + snapshot["totals"]["cost"]))
    if snapshot.get("notes"):
        story.extend([Spacer(1, 4 * mm), para("Observații · " + snapshot["notes"])])
    if snapshot.get("signature"):
        story.extend([Spacer(1, 6 * mm), para("Semnătură desenată pe ecran"), Signature(snapshot["signature"])])
    for kind, strokes in snapshot.get("job_signatures", {}).items():
        story.extend([Spacer(1, 4 * mm), para("Semnătură desenată · " + ("Client" if kind == "client" else "Tehnician")),
                      Signature(strokes)])
    doc.build(story)
    return out.getvalue()


class Documents:
    def __init__(self, store):
        self.store = store

    @staticmethod
    def number(conn, kind):
        year = datetime.now(BUCHAREST).year
        config = conn.execute("SELECT prefix FROM document_settings WHERE kind=%s FOR SHARE", (kind,)).fetchone()
        if not config:
            raise Conflict("Numerotarea nu este configurată.")
        value = conn.execute("""INSERT INTO document_counters(kind,year,value) VALUES (%s,%s,1)
            ON CONFLICT(kind,year) DO UPDATE SET value=document_counters.value+1 RETURNING value""",
            (kind, year)).fetchone()["value"]
        return f'{config["prefix"]}-{year}-{value:06d}'

    @staticmethod
    def job_snapshot(conn, uid):
        row = conn.execute("""SELECT j.id,j.status,j.technical_notes,b.name AS customer,b.city,b.address,
            s.name AS service,t.name AS team,a.starts_at FROM jobs j JOIN appointments a ON a.id=j.appointment_id
            JOIN booking_requests b ON b.id=a.booking_id JOIN services s ON s.code=b.service_code
            JOIN teams t ON t.id=a.team_id WHERE j.id=%s""", (uid,)).fetchone()
        if not row:
            raise NotFound("Lucrarea nu există.")
        return {"job_id": str(row["id"]), "customer": row["customer"], "address": row["city"] + ", " + row["address"],
                "service": row["service"], "team": row["team"], "scheduled": row["starts_at"].astimezone(BUCHAREST).isoformat(),
                "notes": row["technical_notes"], "status": row["status"]}

    @staticmethod
    def persist(conn, snapshot, actor, quote_id=None, internal=False, signed=False):
        pdf = render_pdf(snapshot)
        uid = uuid4()
        conn.execute("""INSERT INTO generated_documents(id,number,kind,job_id,quote_id,internal,snapshot,pdf,sha256,signed,author_id)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (uid, snapshot["number"], snapshot["kind"], snapshot["job_id"], quote_id, internal,
             Jsonb(snapshot), pdf, sha256(pdf).hexdigest(), signed, actor))
        audit(conn, "document.generated", uid, actor)
        return uid

    def create_quote(self, payload, user):
        if payload.kind == "internal" and not permits(user, "quotes.internal"):
            from fastapi import HTTPException
            raise HTTPException(403, "Acces interzis.")
        with self.store.connect() as conn:
            snap = self.job_snapshot(conn, payload.job_id)
            if payload.previous_id:
                prev = conn.execute("SELECT * FROM quotes WHERE id=%s", (payload.previous_id,)).fetchone()
                if not prev or prev["job_id"] != payload.job_id or prev["kind"] != payload.kind:
                    raise NotFound("Versiunea anterioară nu corespunde.")
                conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,2))", (str(prev["group_id"]),))
                latest = conn.execute("SELECT max(version) AS n FROM quotes WHERE group_id=%s", (prev["group_id"],)).fetchone()["n"]
                if prev["version"] != latest:
                    raise Conflict("Creați o versiune pornind de la ultima versiune.")
                group, version, number = prev["group_id"], latest + 1, prev["number"]
            else:
                group, version, number = uuid4(), 1, self.number(conn, payload.kind)
            uid = uuid4()
            lines = [line.model_dump(mode="json") for line in payload.lines]
            snap.update(kind=payload.kind, number=number, version=version, lines=lines,
                        totals=totals(lines), notes=payload.notes,
                        valid_until=payload.valid_until.isoformat() if payload.valid_until else None)
            # Costul lipsește complet din instantaneele destinate clientului.
            if payload.kind != "internal":
                snap["totals"].pop("cost")
                for line in snap["lines"]:
                    line.pop("unit_cost", None)
            conn.execute("""INSERT INTO quotes(id,group_id,version,number,job_id,kind,valid_until,notes,snapshot,author_id)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (uid, group, version, number, payload.job_id, payload.kind, payload.valid_until,
                 payload.notes, Jsonb(snap), user.user_id))
            for pos, line in enumerate(payload.lines):
                conn.execute("""INSERT INTO quote_lines(quote_id,position,description,quantity,unit_price,vat,discount,unit_cost)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""", (uid, pos, line.description, line.quantity,
                    line.unit_price, line.vat, line.discount, line.unit_cost))
            snap = dict(snap, number=f"{number}-V{version}")
            document = self.persist(conn, snap, user.user_id, uid, payload.kind == "internal")
            audit(conn, "quote.created", uid, user.user_id)
            return {"id": uid, "number": number, "version": version, "document_id": document}

    def quotes(self, user, job=None):
        with self.store.connect() as conn:
            return conn.execute("""SELECT q.id,q.number,q.version,q.job_id,q.kind,q.valid_until,q.created_at,
                EXISTS(SELECT 1 FROM quote_acceptances a WHERE a.quote_id=q.id) AS accepted
                FROM quotes q WHERE (%s OR q.kind<>'internal') AND (%s::uuid IS NULL OR q.job_id=%s)
                ORDER BY q.created_at DESC""", (permits(user, "quotes.internal"), job, job)).fetchall()

    def quote(self, uid, user):
        with self.store.connect() as conn:
            row = conn.execute("SELECT * FROM quotes WHERE id=%s", (uid,)).fetchone()
            if not row or (row["kind"] == "internal" and not permits(user, "quotes.internal")):
                raise NotFound("Devizul nu există.")
            return row

    def accept(self, uid, signature, user):
        with self.store.connect() as conn:
            row = conn.execute("SELECT * FROM quotes WHERE id=%s FOR SHARE", (uid,)).fetchone()
            if not row or row["kind"] == "internal":
                raise NotFound("Devizul pentru client nu există.")
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,2))", (str(row["group_id"]),))
            latest = conn.execute("SELECT max(version) AS n FROM quotes WHERE group_id=%s", (row["group_id"],)).fetchone()["n"]
            if row["version"] != latest:
                raise Conflict("Numai ultima versiune poate fi acceptată.")
            if conn.execute("SELECT 1 FROM quote_acceptances WHERE quote_id=%s", (uid,)).fetchone():
                raise Conflict("Devizul este deja acceptat.")
            if row["valid_until"] and row["valid_until"] < datetime.now(BUCHAREST).date():
                raise Conflict("Valabilitatea devizului a expirat.")
            conn.execute("INSERT INTO quote_acceptances(quote_id,actor_id,signature) VALUES (%s,%s,%s)",
                         (uid, user.user_id, Jsonb(signature) if signature else None))
            snap = dict(row["snapshot"], number=f'{row["number"]}-V{row["version"]}-A', signature=signature)
            doc = self.persist(conn, snap, user.user_id, uid, signed=bool(signature))
            audit(conn, "quote.acceptance_recorded", uid, user.user_id)
            return {"document_id": doc}

    @staticmethod
    def job_access(conn, uid, user):
        if permits(user, "documents.generate") or permits(user, "documents.read"):
            return
        if not permits(user, "documents.assigned") or not conn.execute("""SELECT 1 FROM jobs j
            JOIN appointment_assignees a ON a.appointment_id=j.appointment_id
            WHERE j.id=%s AND a.user_id=%s""", (uid, user.user_id)).fetchone():
            raise NotFound("Lucrarea nu există sau nu este alocată.")

    def generate(self, payload, user):
        if not (permits(user, "documents.generate") or permits(user, "documents.assigned")):
            from fastapi import HTTPException
            raise HTTPException(403, "Acces interzis.")
        with self.store.connect() as conn:
            self.job_access(conn, payload.job_id, user)
            snap = self.job_snapshot(conn, payload.job_id)
            if payload.kind != "work_order" and (
                snap["status"] not in ("in_progress", "technical_complete", "admin_verified", "billed", "closed") or not snap["notes"]
            ):
                raise Conflict("Documentul necesită finalizare tehnică și observații validate.")
            signatures = conn.execute("SELECT kind,strokes FROM job_signatures WHERE job_id=%s", (payload.job_id,)).fetchall()
            snap.update(kind=payload.kind, number=self.number(conn, payload.kind),
                        job_signatures={r["kind"]: r["strokes"] for r in signatures})
            uid = self.persist(conn, snap, user.user_id)
            conn.execute("""INSERT INTO job_evidence(job_id,code,kind,author_id) VALUES (%s,%s,'document',%s)
                ON CONFLICT DO NOTHING""", (payload.job_id, payload.kind, user.user_id))
            return {"id": uid, "number": snap["number"]}

    def list_documents(self, user, job=None):
        full = permits(user, "documents.read")
        if not full and not permits(user, "documents.assigned"):
            from fastapi import HTTPException
            raise HTTPException(403, "Acces interzis.")
        with self.store.connect() as conn:
            return conn.execute("""SELECT d.id,d.number,d.kind,d.job_id,d.internal,d.signed,d.created_at,d.sha256
                FROM generated_documents d JOIN jobs j ON j.id=d.job_id
                WHERE (%s::uuid IS NULL OR d.job_id=%s) AND (%s OR NOT d.internal)
                AND (%s OR (d.quote_id IS NULL AND EXISTS(SELECT 1 FROM appointment_assignees a
                    WHERE a.appointment_id=j.appointment_id AND a.user_id=%s)))
                ORDER BY d.created_at DESC""",
                (job, job, permits(user, "quotes.internal"), full, user.user_id)).fetchall()

    def download(self, uid, user):
        with self.store.connect() as conn:
            row = conn.execute("SELECT * FROM generated_documents WHERE id=%s", (uid,)).fetchone()
            if not row or (row["internal"] and not permits(user, "quotes.internal")):
                raise NotFound("Documentul nu există.")
            if not permits(user, "documents.read"):
                if row["quote_id"]:
                    raise NotFound("Documentul nu există.")
                self.job_access(conn, row["job_id"], user)
            if sha256(bytes(row["pdf"])).hexdigest() != row["sha256"]:
                raise Conflict("Integritatea documentului nu a putut fi verificată.")
            return row["number"], bytes(row["pdf"])

    def settings(self):
        with self.store.connect() as conn:
            return conn.execute("SELECT * FROM document_settings ORDER BY kind").fetchall()

    def set_prefix(self, kind, prefix, actor):
        from uuid import uuid5, NAMESPACE_URL
        from psycopg.errors import UniqueViolation
        try:
            with self.store.connect() as conn:
                row = conn.execute("SELECT kind FROM document_settings WHERE kind=%s FOR UPDATE", (kind,)).fetchone()
                if not row:
                    raise NotFound("Tipul documentului nu există.")
                if conn.execute("SELECT 1 FROM document_counters WHERE kind=%s", (kind,)).fetchone():
                    raise Conflict("Prefixul nu se modifică după prima numerotare.")
                conn.execute("UPDATE document_settings SET prefix=%s WHERE kind=%s", (prefix, kind))
                audit(conn, "document.prefix_updated", uuid5(NAMESPACE_URL, "greencool:document:" + kind), actor)
        except UniqueViolation as exc:
            raise Conflict("Prefixul este deja folosit.") from exc

    def final_materials(self, job):
        with self.store.connect() as conn:
            self.job_snapshot(conn, job)
            return conn.execute("""SELECT p.id,p.name,p.unit,p.sale_price,p.vat,
                -sum(e.physical) AS quantity FROM stock_events v JOIN stock_entries e ON e.event_id=v.id
                JOIN products p ON p.id=v.product_id WHERE v.job_id=%s AND v.kind IN ('consume','return')
                GROUP BY p.id HAVING sum(e.physical)<0 ORDER BY p.name""", (job,)).fetchall()

    def templates(self, user):
        with self.store.connect() as conn:
            return conn.execute("""SELECT id,name,kind,lines FROM quote_templates
                WHERE (%s OR kind<>'internal') ORDER BY name""", (permits(user, "quotes.internal"),)).fetchall()

    def save_template(self, payload, user):
        if payload.kind == "internal" and not permits(user, "quotes.internal"):
            from fastapi import HTTPException
            raise HTTPException(403, "Acces interzis.")
        with self.store.connect() as conn:
            uid = uuid4()
            lines = [line.model_dump(mode="json") for line in payload.lines]
            conn.execute("INSERT INTO quote_templates(id,name,kind,lines) VALUES (%s,%s,%s,%s)",
                         (uid, payload.name, payload.kind, Jsonb(lines)))
            audit(conn, "quote.template_created", uid, user.user_id)
            return {"id": uid}
