"""Registru de stoc tranzacțional. Operațiile pe același produs se serializează."""
from decimal import Decimal
from hashlib import sha256
import json
from uuid import uuid4

from .access import permits
from .operations import audit
from .store import Conflict, NotFound


class Inventory:
    def __init__(self, store):
        self.store = store

    def locations(self):
        with self.store.connect() as conn:
            return conn.execute("SELECT * FROM stock_locations ORDER BY code").fetchall()

    def create_location(self, code, name, actor):
        from psycopg.errors import UniqueViolation
        from uuid import uuid5, NAMESPACE_URL
        try:
            with self.store.connect() as conn:
                conn.execute("INSERT INTO stock_locations(code,name) VALUES (%s,%s)", (code, name))
                audit(conn, "stock.location_created", uuid5(NAMESPACE_URL, "greencool:location:" + code), actor)
        except UniqueViolation as exc:
            raise Conflict("Locația există deja.") from exc

    def products(self, costs=False):
        with self.store.connect() as conn:
            fields = "id,sku,name,category,unit,barcode,serialized,minimum,active"
            if costs:
                fields += ",sale_price,vat"
            return conn.execute("SELECT " + fields + " FROM products ORDER BY sku").fetchall()

    def create_product(self, p, actor):
        from psycopg.errors import UniqueViolation
        uid = uuid4()
        try:
            with self.store.connect() as conn:
                conn.execute("""INSERT INTO products(id,sku,name,category,unit,barcode,serialized,minimum,sale_price,vat)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (uid, p.sku, p.name, p.category, p.unit, p.barcode, p.serialized, p.minimum, p.sale_price, p.vat))
                audit(conn, "stock.product_created", uid, actor)
        except UniqueViolation as exc:
            raise Conflict("SKU sau codul de bare există deja.") from exc
        return {"id": uid}

    def balances(self):
        with self.store.connect() as conn:
            return conn.execute("""SELECT p.id AS product_id,p.sku,p.name,p.unit,p.minimum,e.location,
                sum(e.physical) AS physical,sum(e.reserved) AS reserved,
                sum(e.physical-e.reserved) AS available,
                sum(e.physical-e.reserved)<p.minimum AS critical
                FROM stock_entries e JOIN stock_events v ON v.id=e.event_id JOIN products p ON p.id=v.product_id
                GROUP BY p.id,e.location ORDER BY p.sku,e.location""").fetchall()

    def history(self, product=None):
        with self.store.connect() as conn:
            return conn.execute("""SELECT v.id,v.kind,v.product_id,p.sku,v.job_id,v.reason,v.created_at,
                v.purchase_line_id,s.serial,e.location,e.physical,e.reserved
                FROM stock_entries e JOIN stock_events v ON v.id=e.event_id JOIN products p ON p.id=v.product_id
                LEFT JOIN stock_serials s ON s.id=v.serial_id
                WHERE (%s::uuid IS NULL OR v.product_id=%s) ORDER BY e.id DESC LIMIT 1000""",
                (product, product)).fetchall()

    @staticmethod
    def balance(conn, product, location, serial=None, job=None):
        return conn.execute("""SELECT coalesce(sum(e.physical),0) AS physical,
            coalesce(sum(e.reserved),0) AS reserved FROM stock_entries e JOIN stock_events v ON v.id=e.event_id
            WHERE v.product_id=%s AND e.location=%s
              AND (%s::uuid IS NULL OR v.serial_id=%s)
              AND (%s::uuid IS NULL OR v.job_id=%s)""",
            (product, location, serial, serial, job, job)).fetchone()

    def move(self, p, user):
        managed = permits(user, "stock.manage")
        if not managed and (not permits(user, "stock.consume") or p.kind not in ("consume", "return")):
            from fastapi import HTTPException
            raise HTTPException(403, "Acces interzis.")
        if not managed and p.unit_cost is not None:
            from fastapi import HTTPException
            raise HTTPException(403, "Costurile interne sunt restricționate.")
        fingerprint = sha256(json.dumps({"payload": p.model_dump(mode="json"), "actor": str(user.user_id)},
                                        sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        with self.store.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,1))", (str(p.request_key),))
            old = conn.execute("SELECT id,fingerprint FROM stock_events WHERE request_key=%s", (p.request_key,)).fetchone()
            if old:
                if old["fingerprint"] != fingerprint:
                    raise Conflict("Cheia cererii a fost utilizată pentru alte date.")
                return {"id": old["id"], "replayed": True}
            product = conn.execute("SELECT * FROM products WHERE id=%s AND active FOR UPDATE", (p.product_id,)).fetchone()
            if not product:
                raise NotFound("Produsul nu există sau este inactiv.")
            if p.kind != "transfer" and p.destination:
                raise Conflict("Destinația este permisă numai la transfer.")
            if p.kind not in ("reserve", "release", "consume", "return") and p.job_id:
                raise Conflict("Referința lucrării nu se aplică acestei operații.")
            locations = [p.location]
            if p.kind == "transfer":
                if not p.destination or p.destination == p.location:
                    raise Conflict("Destinația trebuie să fie diferită de sursă.")
                locations.append(p.destination)
            for loc in locations:
                if not conn.execute("SELECT 1 FROM stock_locations WHERE code=%s AND active FOR SHARE", (loc,)).fetchone():
                    raise NotFound("Locația nu există sau este inactivă.")
            if p.kind in ("reserve", "release", "consume", "return") and not p.job_id:
                raise Conflict("Lucrarea este obligatorie.")
            if p.job_id:
                job = conn.execute("""SELECT j.status,j.appointment_id FROM jobs j WHERE j.id=%s FOR SHARE""",
                                   (p.job_id,)).fetchone()
                if not job:
                    raise NotFound("Lucrarea nu există.")
                if not managed and not conn.execute("""SELECT 1 FROM appointment_assignees
                    WHERE appointment_id=%s AND user_id=%s""", (job["appointment_id"], user.user_id)).fetchone():
                    raise NotFound("Lucrarea nu este alocată.")
                if p.kind == "consume" and job["status"] != "in_progress":
                    raise Conflict("Consumul necesită o lucrare în execuție.")
                if p.kind in ("reserve", "release", "return") and job["status"] in ("closed", "cancelled"):
                    raise Conflict("Lucrarea este închisă sau anulată.")
            if p.kind in ("adjust_in", "adjust_out", "count", "return", "supplier_return") and not p.reason.strip():
                raise Conflict("Motivul este obligatoriu.")
            if p.kind not in ("receive", "supplier_return") and (p.purchase_line_id or p.unit_cost is not None):
                raise Conflict("Referința de achiziție și costul se folosesc la recepție.")
            serial_id = None
            if product["serialized"]:
                if not p.serial or p.quantity != 1 or p.kind == "count":
                    raise Conflict("Produsul serializat necesită o serie și cantitatea 1.")
                row = conn.execute("SELECT id FROM stock_serials WHERE product_id=%s AND serial=%s",
                                   (p.product_id, p.serial)).fetchone()
                if p.kind in ("receive", "adjust_in"):
                    if row:
                        raise Conflict("Seria există deja pentru acest produs.")
                    serial_id = uuid4()
                    conn.execute("INSERT INTO stock_serials(id,product_id,serial) VALUES (%s,%s,%s)",
                                 (serial_id, p.product_id, p.serial))
                elif not row:
                    raise NotFound("Seria nu există.")
                else:
                    serial_id = row["id"]
            elif p.serial:
                raise Conflict("Produsul nu este serializat.")
            if p.kind == "supplier_return" and not p.purchase_line_id:
                raise Conflict("Linia de achiziție este obligatorie pentru returul către furnizor.")
            if p.purchase_line_id:
                line = conn.execute("""SELECT l.*,o.id AS order_id FROM purchase_lines l
                    JOIN purchase_orders o ON o.id=l.order_id WHERE l.id=%s FOR UPDATE OF o,l""",
                    (p.purchase_line_id,)).fetchone()
                if not line or line["product_id"] != p.product_id:
                    raise NotFound("Linia de achiziție nu corespunde produsului.")
                received = conn.execute("""SELECT coalesce(sum(e.physical),0) AS n FROM stock_entries e
                    JOIN stock_events v ON v.id=e.event_id WHERE v.purchase_line_id=%s""",
                    (p.purchase_line_id,)).fetchone()["n"]
                if p.unit_cost is not None and line["unit_cost"] is not None and p.unit_cost != line["unit_cost"]:
                    raise Conflict("Costul diferă de linia de achiziție.")
                if p.kind == "supplier_return" and p.quantity > received:
                    raise Conflict("Returul depășește recepția netă.")
                if p.kind == "receive" and received + p.quantity > line["quantity"]:
                    raise Conflict("Recepția depășește cantitatea comandată.")
            bal = self.balance(conn, p.product_id, p.location, serial_id)
            own = self.balance(conn, p.product_id, p.location, serial_id, p.job_id) if p.job_id else None
            q = p.quantity
            physical, reserved = Decimal(0), Decimal(0)
            if p.kind == "receive" or p.kind == "adjust_in" or p.kind == "return":
                if p.kind == "return":
                    net = conn.execute("""SELECT coalesce(sum(e.physical),0) AS n FROM stock_entries e
                        JOIN stock_events v ON v.id=e.event_id WHERE v.product_id=%s AND v.job_id=%s
                        AND e.location=%s AND v.kind IN ('consume','return')
                        AND (%s::uuid IS NULL OR v.serial_id=%s)""",
                        (p.product_id, p.job_id, p.location, serial_id, serial_id)).fetchone()["n"]
                    if q > -net:
                        raise Conflict("Returul depășește consumul lucrării.")
                physical = q
            elif p.kind in ("transfer", "adjust_out", "supplier_return"):
                if q > bal["physical"] - bal["reserved"]:
                    raise Conflict("Stoc disponibil insuficient.")
                physical = -q
            elif p.kind == "reserve":
                if q > bal["physical"] - bal["reserved"]:
                    raise Conflict("Stoc disponibil insuficient.")
                reserved = q
            elif p.kind == "release":
                if q > own["reserved"]:
                    raise Conflict("Rezervare insuficientă pentru lucrare.")
                reserved = -q
            elif p.kind == "consume":
                release = min(q, own["reserved"])
                if q - release > bal["physical"] - bal["reserved"]:
                    raise Conflict("Stoc disponibil insuficient.")
                physical, reserved = -q, -release
            elif p.kind == "count":
                physical = q - bal["physical"]
                if q < bal["reserved"]:
                    raise Conflict("Inventarul este sub cantitatea rezervată.")
            if serial_id and physical > 0 and p.kind != "transfer":
                total = conn.execute("""SELECT coalesce(sum(e.physical),0) AS n FROM stock_entries e
                    JOIN stock_events v ON v.id=e.event_id WHERE v.serial_id=%s""", (serial_id,)).fetchone()["n"]
                if total + physical > 1:
                    raise Conflict("Seria se află deja în stoc.")
            # Costul operațional se fixează la mișcare. Datele istorice fără cost rămân necunoscute.
            movement_cost = (line["unit_cost"] if p.purchase_line_id and line["unit_cost"] is not None else p.unit_cost)
            if p.kind in ("consume", "return", "adjust_out", "count") and physical:
                if p.kind == "return":
                    valuation = conn.execute("""SELECT sum(-e.physical*v.unit_cost) AS value,
                        sum(-e.physical) AS qty, bool_or(v.unit_cost IS NULL) AS unknown
                        FROM stock_events v JOIN stock_entries e ON e.event_id=v.id
                        WHERE v.product_id=%s AND v.job_id=%s AND v.kind IN ('consume','return')
                        AND (%s::uuid IS NULL OR v.serial_id=%s)""",
                        (p.product_id,p.job_id,serial_id,serial_id)).fetchone()
                else:
                    valuation = conn.execute("""SELECT sum(e.physical*v.unit_cost) AS value,
                        sum(e.physical) AS qty, bool_or(v.unit_cost IS NULL) AS unknown
                        FROM stock_events v JOIN stock_entries e ON e.event_id=v.id
                        WHERE v.product_id=%s AND v.kind NOT IN ('transfer','reserve','release')
                        AND e.physical<>0""",(p.product_id,)).fetchone()
                if not valuation["unknown"] and valuation["qty"] and valuation["qty"]>0:
                    movement_cost = max(Decimal(0), valuation["value"] / valuation["qty"]).quantize(Decimal("0.01"))
            uid = uuid4()
            conn.execute("""INSERT INTO stock_events(id,request_key,fingerprint,kind,product_id,job_id,serial_id,
                purchase_line_id,unit_cost,reason,actor_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                (uid, p.request_key, fingerprint, p.kind, p.product_id, p.job_id, serial_id,
                 p.purchase_line_id, movement_cost,
                 p.reason, user.user_id))
            if physical or reserved:
                conn.execute("INSERT INTO stock_entries(event_id,location,physical,reserved) VALUES (%s,%s,%s,%s)",
                             (uid, p.location, physical, reserved))
            if p.kind == "transfer":
                conn.execute("INSERT INTO stock_entries(event_id,location,physical,reserved) VALUES (%s,%s,%s,0)",
                             (uid, p.destination, q))
            if p.purchase_line_id:
                totals = conn.execute("""SELECT sum(l.quantity) AS ordered,
                    sum(coalesce((SELECT sum(e.physical) FROM stock_entries e JOIN stock_events v ON v.id=e.event_id
                        WHERE v.purchase_line_id=l.id),0)) AS received
                    FROM purchase_lines l WHERE l.order_id=%s""", (line["order_id"],)).fetchone()
                status = "received" if totals["received"] >= totals["ordered"] else "partial"
                conn.execute("UPDATE purchase_orders SET status=%s WHERE id=%s", (status, line["order_id"]))
            audit(conn, "stock." + p.kind, uid, user.user_id)
            return {"id": uid, "replayed": False}

    def update_product(self, uid, p, actor):
        from psycopg.errors import UniqueViolation
        try:
            with self.store.connect() as conn:
                row = conn.execute("""UPDATE products SET name=%s,category=%s,unit=%s,barcode=%s,
                    minimum=%s,sale_price=%s,vat=%s,active=%s WHERE id=%s RETURNING id""",
                    (p.name, p.category, p.unit, p.barcode, p.minimum, p.sale_price, p.vat, p.active, uid)).fetchone()
                if not row:
                    raise NotFound("Produsul nu există.")
                audit(conn, "stock.product_updated", uid, actor)
        except UniqueViolation as exc:
            raise Conflict("Codul de bare există deja.") from exc

    def suppliers(self):
        with self.store.connect() as conn:
            return conn.execute("SELECT * FROM suppliers ORDER BY name,id").fetchall()

    def create_supplier(self, p, actor):
        uid = uuid4()
        with self.store.connect() as conn:
            conn.execute("INSERT INTO suppliers(id,name,contact,terms) VALUES (%s,%s,%s,%s)",
                         (uid, p.name, p.contact, p.terms))
            audit(conn, "purchase.supplier_created", uid, actor)
        return {"id": uid}

    def orders(self):
        with self.store.connect() as conn:
            orders = conn.execute("""SELECT o.*,s.name AS supplier_name FROM purchase_orders o
                JOIN suppliers s ON s.id=o.supplier_id ORDER BY o.created_at DESC""").fetchall()
            for order in orders:
                order["lines"] = conn.execute("""SELECT l.*,p.sku,p.name,
                    coalesce((SELECT sum(e.physical) FROM stock_entries e JOIN stock_events v ON v.id=e.event_id
                      WHERE v.purchase_line_id=l.id),0) AS received
                    FROM purchase_lines l JOIN products p ON p.id=l.product_id WHERE l.order_id=%s""",
                    (order["id"],)).fetchall()
            return orders

    def create_order(self, p, actor):
        from psycopg.errors import UniqueViolation
        uid = uuid4()
        try:
            with self.store.connect() as conn:
                if not conn.execute("SELECT 1 FROM suppliers WHERE id=%s", (p.supplier_id,)).fetchone():
                    raise NotFound("Furnizorul nu există.")
                conn.execute("INSERT INTO purchase_orders(id,supplier_id,reference,expected_date) VALUES (%s,%s,%s,%s)",
                             (uid, p.supplier_id, p.reference, p.expected_date))
                for line in p.lines:
                    if not conn.execute("SELECT 1 FROM products WHERE id=%s AND active", (line.product_id,)).fetchone():
                        raise NotFound("Produsul nu există sau este inactiv.")
                    conn.execute("""INSERT INTO purchase_lines(id,order_id,product_id,quantity,unit_cost)
                        VALUES (%s,%s,%s,%s,%s)""", (uuid4(), uid, line.product_id, line.quantity, line.unit_cost))
                audit(conn, "purchase.order_created", uid, actor)
        except UniqueViolation as exc:
            raise Conflict("Referința comenzii există deja.") from exc
        return {"id": uid}

    def import_products(self, products, actor):
        from psycopg.errors import UniqueViolation
        ids = []
        try:
            with self.store.connect() as conn:
                for p in products:
                    uid = uuid4()
                    conn.execute("""INSERT INTO products(id,sku,name,category,unit,barcode,serialized,minimum,sale_price,vat)
                        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (uid, p.sku, p.name, p.category, p.unit, p.barcode, p.serialized, p.minimum, p.sale_price, p.vat))
                    audit(conn, "stock.product_imported", uid, actor)
                    ids.append(uid)
        except UniqueViolation as exc:
            raise Conflict("Importul conține SKU sau coduri de bare duplicate.") from exc
        return {"created": len(ids)}

    def supplier_catalog(self, supplier):
        with self.store.connect() as conn:
            return conn.execute("""SELECT p.id AS product_id,p.sku,p.name,s.supplier_code,
                (SELECT l.unit_cost FROM purchase_lines l JOIN purchase_orders o ON o.id=l.order_id
                  WHERE o.supplier_id=s.supplier_id AND l.product_id=p.id
                  ORDER BY o.created_at DESC LIMIT 1) AS last_unit_cost
                FROM supplier_products s JOIN products p ON p.id=s.product_id
                WHERE s.supplier_id=%s ORDER BY p.sku""", (supplier,)).fetchall()

    def link_supplier_product(self, supplier, payload, actor):
        with self.store.connect() as conn:
            if not conn.execute("SELECT 1 FROM suppliers WHERE id=%s", (supplier,)).fetchone():
                raise NotFound("Furnizorul nu există.")
            if not conn.execute("SELECT 1 FROM products WHERE id=%s", (payload.product_id,)).fetchone():
                raise NotFound("Produsul nu există.")
            conn.execute("""INSERT INTO supplier_products(supplier_id,product_id,supplier_code) VALUES (%s,%s,%s)
                ON CONFLICT(supplier_id,product_id) DO UPDATE SET supplier_code=excluded.supplier_code""",
                (supplier, payload.product_id, payload.supplier_code))
            audit(conn, "purchase.catalog_updated", supplier, actor)

    def job_choices(self):
        with self.store.connect() as conn:
            return conn.execute("""SELECT j.id,j.status,s.name AS service_name FROM jobs j
                JOIN appointments a ON a.id=j.appointment_id JOIN booking_requests b ON b.id=a.booking_id
                JOIN services s ON s.code=b.service_code WHERE j.status NOT IN ('closed','cancelled')
                ORDER BY a.starts_at DESC""").fetchall()
