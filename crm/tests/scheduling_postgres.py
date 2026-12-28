"""Programare internă pe o bază PostgreSQL dispensabilă."""
from datetime import datetime, timedelta
from uuid import uuid4
import unittest

from fastapi.testclient import TestClient
from app.access import Role
from app.identity import IdentityStore
from app.main import create_app
from app.models import BUCHAREST, LocalSchedule
from app.store import PostgresStore


class SchedulingIntegration(unittest.TestCase):
    def test_create_confirm_and_conflict(self):
        db = PostgresStore()
        db.initialize()
        identity = IdentityStore(db.connect)
        username = "schedule" + uuid4().hex[:8]
        password = "Fictitious-schedule-password-2026"
        identity.create_user(username, "Test programări", password, {Role.ADMIN}, "test")
        with TestClient(create_app(db, identity, bootstrap=False), base_url="https://testserver") as client:
            headers = {"X-GC-Dev": "1"}
            self.assertEqual(client.post("/api/v1/auth/login", headers=headers,
                json={"username": username, "password": password}).status_code, 200)

            def post(path, body, status=201):
                r = client.post("/api/v1/" + path, headers=headers, json=body)
                self.assertEqual(r.status_code, status, r.text)
                return r.json()

            team = post("teams", {"name": "Echipa " + username})["id"]
            day = (datetime.now(BUCHAREST) + timedelta(days=3)).date().isoformat()
            customer = post("customer-records", {"name": "Client " + username,
                "phone": "0700000000", "kind": "person"})["id"]
            booking = {"customer_id": customer, "name": "Client " + username, "phone": "0700000000",
                "city": "Oradea", "address": "Adresă fictivă 10", "service_code": "SERVICE",
                "quantity": 1, "preferred_date": day}
            schedule = {"team_id": team, "starts_local": day + "T10:00"}
            result = post("bookings/schedule", {"booking": booking, "schedule": schedule})
            self.assertTrue(result["appointment"]["id"])
            slots = client.get("/api/v1/scheduling/availability", params={
                "date": day, "service_code": "SERVICE", "quantity": 1}).json()["slots"]
            self.assertFalse(any(s["team_id"] == team and s["starts_local"] == schedule["starts_local"] for s in slots))
            self.assertTrue(any(s["team_id"] == team and s["starts_local"] == day + "T11:00" for s in slots))
            with db.connect() as conn:
                before = conn.execute("SELECT count(*) AS n FROM booking_requests").fetchone()["n"]
            post("bookings/schedule", {"booking": booking, "schedule": schedule}, 409)
            with db.connect() as conn:
                self.assertEqual(conn.execute("SELECT count(*) AS n FROM booking_requests").fetchone()["n"], before)
                self.assertEqual(conn.execute("SELECT count(*) AS n FROM customer_addresses WHERE customer_id=%s",
                                             (customer,)).fetchone()["n"], 1)
            pending = post("bookings", booking)["id"]
            post("bookings/" + pending + "/schedule", {"team_id": team, "starts_local": day + "T11:00"})
            with db.connect() as conn:
                self.assertEqual(conn.execute("SELECT count(*) AS n FROM customer_addresses WHERE customer_id=%s",
                                             (customer,)).fetchone()["n"], 1)
                self.assertEqual(conn.execute("SELECT count(*) AS n FROM customers WHERE name=%s",
                                             (booking["name"],)).fetchone()["n"], 1)

    def test_dst_rejects_nonexistent_and_ambiguous_local_times(self):
        for value in ("2027-03-28T03:30", "2027-10-31T03:30", "2027-01-01T10:00+02:00"):
            with self.assertRaises(ValueError):
                LocalSchedule(team_id=uuid4(), starts_local=value).confirmation()


if __name__ == "__main__":
    unittest.main()
