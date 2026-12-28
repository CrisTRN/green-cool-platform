"""Verificări de integritate pe un PostgreSQL dispensabil."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
import unittest

from app.access import Principal, Role
from app.identity import IdentityStore
from app.inventory import Inventory
from app.inventory_models import Product, Movement, Supplier, PurchaseOrder
from app.store import PostgresStore, Conflict


class InventoryIntegration(unittest.TestCase):
    def test_ledger(self):
        db = PostgresStore()
        db.initialize()
        identity = IdentityStore(db.connect)
        suffix = uuid4().hex[:8]
        uid = identity.create_user("stock" + suffix, "Test stoc", "Fictitious-stock-password-2026",
                                   {Role.WAREHOUSE}, "test")["id"]
        user = Principal(uid, frozenset({Role.WAREHOUSE}))
        inv = Inventory(db)
        product = inv.create_product(Product(sku="TEST-" + suffix, name="Produs test", unit="buc"), uid)["id"]

        def movement(kind, quantity, **kwargs):
            return Movement(request_key=kwargs.pop("request_key", uuid4()), kind=kind, product_id=product,
                            location="DEP-01", quantity=quantity, **kwargs)

        receipt = movement("receive", 10)
        first = inv.move(receipt, user)
        self.assertEqual(inv.move(receipt, user)["id"], first["id"])
        with self.assertRaises(Conflict):
            inv.move(movement("receive", 11, request_key=receipt.request_key), user)
        gate = Barrier(2)

        def transfer(destination):
            gate.wait(timeout=10)
            try:
                inv.move(movement("transfer", 7, destination=destination), user)
                return "ok"
            except Conflict:
                return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(transfer, ["AUTO-01", "AUTO-02"])), ["conflict", "ok"])
        with db.connect() as conn:
            self.assertEqual(inv.balance(conn, product, "DEP-01")["physical"], 3)
        from datetime import datetime, timedelta, timezone
        from app.models import Booking, Confirmation, BUCHAREST
        from app.operations import Operations
        tech_id = identity.create_user("tech" + suffix, "Tehnician test", "Fictitious-stock-password-2026",
                                       {Role.TECHNICIAN}, uid)["id"]
        tech = Principal(tech_id, frozenset({Role.TECHNICIAN}))
        team = db.create_team("Stoc " + suffix, uid)["id"]
        start = datetime.now(timezone.utc) + timedelta(days=1)
        booking = db.create_booking(Booking(name="Client test", phone="0700000000", city="Oradea",
            address="Adresă fictivă", service_code="AC_9_12",
            preferred_date=start.astimezone(BUCHAREST).date()))["id"]
        appointment = db.confirm(booking, Confirmation(team_id=team, starts_at=start), uid)["id"]
        with db.connect() as conn:
            job = conn.execute("SELECT id FROM jobs WHERE appointment_id=%s", (appointment,)).fetchone()["id"]
        ops = Operations(db)
        ops.assign(job, {tech_id}, uid)
        from app.fieldwork import Fieldwork
        from app.document_models import ClockAction
        Fieldwork(db).clock(job, ClockAction(request_key=uuid4(), action="start"), tech)
        inv.move(movement("reserve", 2, job_id=job), user)
        consume = movement("consume", 2, job_id=job)
        inv.move(consume, tech)
        self.assertTrue(inv.move(consume, tech)["replayed"])
        with self.assertRaises(Conflict):
            inv.move(movement("consume", 2, job_id=job), tech)
        inv.move(movement("return", 1, job_id=job, reason="Neutilizat"), tech)
        with db.connect() as conn:
            balance = inv.balance(conn, product, "DEP-01")
            self.assertEqual((balance["physical"], balance["reserved"]), (2, 0))
        supplier = inv.create_supplier(Supplier(name="Furnizor test"), uid)["id"]
        order = inv.create_order(PurchaseOrder(supplier_id=supplier, reference="TEST-" + suffix,
            lines=[{"product_id": product, "quantity": 5, "unit_cost": "12.50"}]), uid)["id"]
        line = next(o for o in inv.orders() if o["id"] == order)["lines"][0]["id"]
        inv.move(movement("receive", 2, purchase_line_id=line), user)
        self.assertEqual(next(o for o in inv.orders() if o["id"] == order)["status"], "partial")
        with self.assertRaises(Conflict):
            inv.move(movement("receive", 4, purchase_line_id=line), user)
        inv.move(movement("receive", 3, purchase_line_id=line), user)
        self.assertEqual(next(o for o in inv.orders() if o["id"] == order)["status"], "received")
        serial_product = inv.create_product(Product(sku="SER-" + suffix, name="Produs serializat",
                                                     unit="buc", serialized=True), uid)["id"]
        def serial_move(kind):
            return Movement(request_key=uuid4(), kind=kind, product_id=serial_product, location="DEP-01",
                            quantity=1, serial="SERIE-TEST")
        inv.move(serial_move("receive"), user)
        with self.assertRaises(Conflict):
            inv.move(serial_move("receive"), user)
        with db.connect() as conn:
            import psycopg
            with self.assertRaises(psycopg.errors.RaiseException):
                with conn.transaction():
                    conn.execute("DELETE FROM stock_events WHERE id=%s", (first["id"],))


if __name__ == "__main__":
    unittest.main()
