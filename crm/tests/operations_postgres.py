"""Contract operațional pe PostgreSQL dispensabil."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
from uuid import uuid4
import unittest

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from app.identity import IdentityStore
from app.access import Role
from app.main import create_app
from app.models import BUCHAREST
from app.store import PostgresStore

PASSWORD = "Fictitious-operations-password-2026"
HEADER = {"X-GC-Dev": "1"}


class OperationsIntegration(unittest.TestCase):
    def test_job_lifecycle_and_access(self):
        db = PostgresStore()
        db.initialize()
        identity = IdentityStore(db.connect)
        suffix = uuid4().hex[:8]
        admin_name = "admin" + suffix
        admin = identity.create_user(admin_name, "Administrator test", PASSWORD, {Role.ADMIN}, "test")["id"]
        tech_name = "tech" + suffix
        tech = identity.create_user(tech_name, "Tehnician test", PASSWORD, {Role.TECHNICIAN}, admin)["id"]
        other_name = "other" + suffix
        identity.create_user(other_name, "Alt tehnician", PASSWORD, {Role.TECHNICIAN}, admin)
        with TestClient(create_app(db, identity, bootstrap=False), base_url="https://testserver") as client:
            def login(username):
                r = client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD}, headers=HEADER)
                self.assertEqual(r.status_code, 200, r.text)

            def write(method, path, body, expected=200):
                r = client.request(method, "/api/v1/" + path, json=body, headers=HEADER)
                self.assertEqual(r.status_code, expected, r.text)
                return r.json()

            login(admin_name)
            team = write("POST", "teams", {"name": "Echipa " + suffix}, 201)["id"]
            start = datetime.now(timezone.utc) + timedelta(days=2)
            booking = write("POST", "public/bookings", {
                "name": "Client " + suffix, "phone": "0700000000", "city": "Oradea",
                "address": "Adresă fictivă", "service_code": "AC_9_12",
                "preferred_date": start.astimezone(BUCHAREST).date().isoformat(),
                "privacy_acknowledged": True}, 201)["id"]
            write("POST", "bookings/" + booking + "/confirm", {"team_id": team, "starts_at": start.isoformat()}, 201)
            jobs = client.get("/api/v1/jobs").json()
            job = next(j["id"] for j in jobs if j["team_id"] == team)
            write("PUT", "services/AC_9_12/requirements", [{"code": "testare", "kind": "checklist"}])
            write("PUT", "jobs/" + job + "/assignees", {"users": [str(tech)]})
            client.post("/api/v1/auth/logout", headers=HEADER)
            login(other_name)
            self.assertEqual(client.get("/api/v1/jobs/" + job).status_code, 404)
            self.assertEqual(client.get("/api/v1/customers").status_code, 403)
            write("POST", "jobs/" + job + "/transition", {"status": "in_progress"}, 404)
            client.post("/api/v1/auth/logout", headers=HEADER)
            login(tech_name)
            self.assertEqual(len(client.get("/api/v1/jobs").json()), 1)
            write("POST", "me/jobs/" + job + "/clock", {"request_key": str(uuid4()), "action": "start"})
            write("POST", "jobs/" + job + "/transition", {"status": "technical_complete"}, 409)
            write("PUT", "jobs/" + job + "/notes", {"notes": "Test"})
            write("POST", "jobs/" + job + "/checklist", {"code": "testare"})
            write("POST", "jobs/" + job + "/transition", {"status": "technical_complete"})
            client.post("/api/v1/auth/logout", headers=HEADER)
            login(admin_name)
            write("POST", "jobs/" + job + "/transition", {"status": "admin_verified"})
            r = client.get("/api/v1/reports/customers?format=xlsx")
            self.assertEqual(r.status_code, 200)
            self.assertEqual(load_workbook(BytesIO(r.content)).active.cell(1, 1).value, "Nume")
            self.assertEqual(client.get("/api/v1/reports/customers?format=csv").status_code, 200)
            self.assertEqual(client.get("/api/v1/calendar", params={"start": start.date(), "end": start.date()}).status_code, 200)


if __name__ == "__main__":
    unittest.main()
