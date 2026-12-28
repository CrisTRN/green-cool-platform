"""Contract portal teren, fotografii și pontaj pe PostgreSQL izolat."""
from datetime import datetime, timedelta, timezone
from io import BytesIO
from uuid import uuid4
import unittest

from PIL import Image
from fastapi.testclient import TestClient
from app.access import Role
from app.identity import IdentityStore
from app.main import create_app
from app.models import BUCHAREST
from app.store import PostgresStore

PASSWORD = "Fictitious-fieldwork-password-2026"
HEADER = {"X-GC-Dev": "1"}


class FieldworkIntegration(unittest.TestCase):
    def test_field_portal(self):
        db = PostgresStore()
        db.initialize()
        identity = IdentityStore(db.connect)
        suffix = uuid4().hex[:8]
        names = ["admin" + suffix, "tech" + suffix, "other" + suffix]
        ids = [identity.create_user(n, n, PASSWORD, {r}, "test")["id"]
               for n, r in zip(names, [Role.ADMIN, Role.TECHNICIAN, Role.TECHNICIAN])]
        with TestClient(create_app(db, identity, bootstrap=False), base_url="https://testserver") as client:
            def login(name):
                response = client.post("/api/v1/auth/login", json={"username": name, "password": PASSWORD}, headers=HEADER)
                self.assertEqual(response.status_code, 200, response.text)

            def write(method, path, body, expected=200):
                r = client.request(method, "/api/v1/" + path, json=body, headers=HEADER)
                self.assertEqual(r.status_code, expected, r.text)
                return r.json()

            login(names[0])
            team = write("POST", "teams", {"name": "Teren " + suffix}, 201)["id"]
            start = datetime.now(timezone.utc) + timedelta(days=1)
            booking = write("POST", "public/bookings", {"name": "Client teren", "phone": "0700000000",
                "city": "Oradea", "address": "Adresă fictivă", "service_code": "AC_9_12",
                "preferred_date": start.astimezone(BUCHAREST).date().isoformat(),
                "privacy_acknowledged": True}, 201)["id"]
            write("POST", "bookings/" + booking + "/confirm", {"team_id": team, "starts_at": start.isoformat()}, 201)
            job = next(j["id"] for j in client.get("/api/v1/jobs").json() if j["team_id"] == team)
            write("PUT", "jobs/" + job + "/assignees", {"users": [str(ids[1])]})
            write("PUT", "services/AC_9_12/requirements",
                  [{"code": "after", "kind": "photo"}, {"code": "signature_client", "kind": "document"}])
            client.post("/api/v1/auth/logout", headers=HEADER)
            login(names[2])
            self.assertEqual(client.get("/api/v1/me/jobs/" + job).status_code, 404)
            client.post("/api/v1/auth/logout", headers=HEADER)
            login(names[1])
            key = str(uuid4())
            write("POST", "me/jobs/" + job + "/clock", {"request_key": key, "action": "travel"})
            replay = write("POST", "me/jobs/" + job + "/clock", {"request_key": key, "action": "travel"})
            self.assertTrue(replay["replayed"])
            for action in ("arrive", "start", "pause", "resume"):
                write("POST", "me/jobs/" + job + "/clock", {"request_key": str(uuid4()), "action": action})
            write("POST", "jobs/" + job + "/transition", {"status": "technical_complete"}, 409)
            write("PUT", "jobs/" + job + "/notes", {"notes": "Testare efectuată."})
            invalid = client.post("/api/v1/me/jobs/" + job + "/photos?category=after",
                                 content=b"not an image", headers={**HEADER, "Content-Type": "image/png"})
            self.assertEqual(invalid.status_code, 400)
            image = BytesIO()
            Image.new("RGB", (20, 20), "white").save(image, format="PNG")
            photo = client.post("/api/v1/me/jobs/" + job + "/photos?category=after",
                                content=image.getvalue(), headers={**HEADER, "Content-Type": "image/png"})
            self.assertEqual(photo.status_code, 201, photo.text)
            replay_photo=client.post("/api/v1/me/jobs/"+job+"/photos?category=after",
                content=image.getvalue(),headers={**HEADER,"Content-Type":"image/png"})
            self.assertEqual(replay_photo.status_code,201,replay_photo.text)
            self.assertTrue(replay_photo.json()["replayed"])
            write("POST", "me/jobs/" + job + "/signature",
                  {"kind": "client", "signature": [[[0.1, 0.1], [0.8, 0.8]]]}, 201)
            replay=write("POST","me/jobs/"+job+"/signature",
                  {"kind":"client","signature":[[[0.1,0.1],[0.8,0.8]]]},201)
            self.assertTrue(replay["replayed"])
            document = write("POST", "documents", {"job_id": job, "kind": "service"}, 201)
            self.assertTrue(client.get("/api/v1/documents/" + document["id"] + "/pdf").content.startswith(b"%PDF"))
            write("POST", "jobs/" + job + "/transition", {"status": "technical_complete"})
            self.assertTrue(all(i["ended_at"] for i in client.get("/api/v1/me/time").json()))


if __name__ == "__main__":
    unittest.main()
