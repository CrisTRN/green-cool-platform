"""Contract partener, mapare și export cu listă explicită de permisiuni."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile
import unittest

from docx import Document
from fastapi.testclient import TestClient
from app.access import Role
from app.identity import IdentityStore
from app.main import create_app
from app.models import BUCHAREST
from app.store import PostgresStore

PASSWORD = "Fictitious-partners-password-2026"
HEADER = {"X-GC-Dev": "1"}


class PartnerIntegration(unittest.TestCase):
    def test_partner_template_export(self):
        db = PostgresStore()
        db.initialize()
        identity = IdentityStore(db.connect)
        suffix = uuid4().hex[:8]
        name = "partneradmin" + suffix
        identity.create_user(name, "Administrator test", PASSWORD, {Role.ADMIN}, "test")
        with TestClient(create_app(db, identity, bootstrap=False), base_url="https://testserver") as client:
            def write(method, path, body, expected=200):
                r = client.request(method, "/api/v1/" + path, json=body, headers=HEADER)
                self.assertEqual(r.status_code, expected, r.text)
                return r.json()

            write("POST", "auth/login", {"username": name, "password": PASSWORD})
            partner = write("POST", "partners", {"name": "Partener test"}, 201)["id"]
            team = write("POST", "teams", {"name": "Partener " + suffix}, 201)["id"]
            start = datetime.now(timezone.utc) + timedelta(days=1)
            booking_result = write("POST", "public/bookings", {"name": "Beneficiar test", "phone": "0700000000",
                "city": "Oradea", "address": "Adresă fictivă", "service_code": "AC_9_12",
                "preferred_date": start.astimezone(BUCHAREST).date().isoformat(),
                "privacy_acknowledged": True}, 201)
            booking = booking_result["id"]
            from PIL import Image
            image = BytesIO()
            Image.new("RGB", (10, 10), "white").save(image, format="PNG")
            photo_headers = {**HEADER, "Content-Type": "image/png", "X-Booking-Upload": booking_result["upload_token"]}
            photo = client.post("/api/v1/public/bookings/" + booking + "/photos", content=image.getvalue(), headers=photo_headers)
            self.assertEqual(photo.status_code, 201, photo.text)
            replay = client.post("/api/v1/public/bookings/" + booking + "/photos", content=image.getvalue(), headers=photo_headers)
            self.assertTrue(replay.json()["replayed"])
            write("POST", "bookings/" + booking + "/confirm", {"team_id": team, "starts_at": start.isoformat()}, 201)
            job = next(j["id"] for j in client.get("/api/v1/jobs").json() if j["team_id"] == team)
            write("PUT", "jobs/" + job + "/partner", {"partner_id": partner, "order_reference": "TEST-REF"})
            write("PUT", "partners/" + partner + "/requirements/AC_9_12",
                  [{"code": "raport_partener", "kind": "document"}])
            doc = Document()
            doc.add_paragraph("{{customer}} / {{partner}} / {{order_reference}}")
            data = BytesIO()
            doc.save(data)
            r = client.post("/api/v1/partners/" + partner + "/template-files?format=docx",
                            content=data.getvalue(), headers={**HEADER, "Content-Type": "application/octet-stream"})
            self.assertEqual(r.status_code, 201, r.text)
            template = write("POST", "partners/" + partner + "/templates", {
                "file_id": r.json()["id"], "name": "Șablon test", "code": "raport_partener", "mode": "tokens",
                "mapping": [{"source": x, "target": x} for x in ("customer", "partner", "order_reference")]}, 201)
            output = write("POST", "jobs/" + job + "/partner-documents", {"template_id": template["id"]}, 201)
            file = client.get("/api/v1/partner-documents/" + output["id"])
            self.assertEqual(Document(BytesIO(file.content)).paragraphs[0].text,
                             "Beneficiar test / Partener test / TEST-REF")
            r = client.post("/api/v1/jobs/" + job + "/partner-export",
                            json={"templates": [output["id"]]}, headers=HEADER)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(len(ZipFile(BytesIO(r.content)).namelist()), 1)
            quote = write("POST", "quotes", {"job_id": job, "kind": "internal", "lines": [
                {"description": "Test", "quantity": 1, "unit_price": 10, "vat": 19, "unit_cost": 5}]}, 201)
            write("POST", "jobs/" + job + "/partner-export", {"documents": [quote["document_id"]]}, 409)


if __name__ == "__main__":
    unittest.main()
