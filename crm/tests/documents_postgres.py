"""Verifică versiuni, PDF și acces pe o bază izolată."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import unittest

from fastapi.testclient import TestClient
from app.access import Role
from app.identity import IdentityStore
from app.main import create_app
from app.models import BUCHAREST
from app.store import PostgresStore

PASSWORD = "Fictitious-document-password-2026"
HEADER = {"X-GC-Dev": "1"}


class DocumentsIntegration(unittest.TestCase):
    def test_versions_and_pdf(self):
        db = PostgresStore()
        db.initialize()
        identity = IdentityStore(db.connect)
        suffix = uuid4().hex[:8]
        admin = "docadmin" + suffix
        identity.create_user(admin, "Administrator test", PASSWORD, {Role.ADMIN}, "test")
        dispatcher = "dispatch" + suffix
        identity.create_user(dispatcher, "Dispecer test", PASSWORD, {Role.DISPATCHER}, "test")
        with TestClient(create_app(db, identity, bootstrap=False), base_url="https://testserver") as client:
            def login(name):
                response = client.post("/api/v1/auth/login", json={"username": name, "password": PASSWORD}, headers=HEADER)
                self.assertEqual(response.status_code, 200, response.text)

            def post(path, body, status=201):
                response = client.post("/api/v1/" + path, json=body, headers=HEADER)
                self.assertEqual(response.status_code, status, response.text)
                return response.json()

            login(admin)
            team = post("teams", {"name": "Document " + suffix})["id"]
            start = datetime.now(timezone.utc) + timedelta(days=1)
            booking = post("public/bookings", {"name": "Client test", "phone": "0700000000",
                "city": "Oradea", "address": "Adresă fictivă", "service_code": "AC_9_12",
                "preferred_date": start.astimezone(BUCHAREST).date().isoformat(),
                "privacy_acknowledged": True})["id"]
            appointment = post("bookings/" + booking + "/confirm", {"team_id": team, "starts_at": start.isoformat()})["id"]
            job = next(j["id"] for j in client.get("/api/v1/jobs").json() if j["team_id"] == team)
            lines = [{"description": "Serviciu test", "quantity": "2", "unit_price": "100", "vat": "19"}]
            quote = post("quotes", {"job_id": job, "kind": "estimate", "lines": lines})
            pdf = client.get("/api/v1/documents/" + quote["document_id"] + "/pdf")
            self.assertTrue(pdf.content.startswith(b"%PDF"))
            second = post("quotes", {"job_id": job, "kind": "estimate", "previous_id": quote["id"], "lines": lines})
            self.assertEqual(second["version"], 2)
            post("quotes/" + quote["id"] + "/accept", {}, 409)
            accepted = post("quotes/" + second["id"] + "/accept",
                            {"signature": [[[0.1, 0.1], [0.5, 0.8], [0.9, 0.3]]]}, 200)
            self.assertTrue(client.get("/api/v1/documents/" + accepted["document_id"] + "/pdf").content.startswith(b"%PDF"))
            internal = post("quotes", {"job_id": job, "kind": "internal",
                "lines": [{**lines[0], "unit_cost": "50"}]})
            client.post("/api/v1/auth/logout", headers=HEADER)
            login(dispatcher)
            self.assertEqual(client.get("/api/v1/quotes/" + internal["id"]).status_code, 404)
            self.assertEqual(client.get("/api/v1/documents/" + internal["document_id"] + "/pdf").status_code, 404)


if __name__ == "__main__":
    unittest.main()
