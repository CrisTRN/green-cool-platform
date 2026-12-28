"""Exporturi autorizate și flux de confidențialitate."""
from datetime import datetime,timedelta,timezone
from uuid import uuid4
import unittest
from fastapi.testclient import TestClient
from app.access import Role
from app.identity import IdentityStore
from app.main import create_app
from app.store import PostgresStore

class ReportsIntegration(unittest.TestCase):
    def test_exports(self):
        db=PostgresStore(); db.initialize()
        identity=IdentityStore(db.connect)
        name="report"+uuid4().hex[:8]; password="Fictitious-reports-password-2026"
        identity.create_user(name,name,password,{Role.ADMIN},"test")
        with TestClient(create_app(db,identity,bootstrap=False),base_url="https://testserver") as c:
            headers={"X-GC-Dev":"1"}
            r=c.post("/api/v1/auth/login",json={"username":name,"password":password},headers=headers)
            self.assertEqual(r.status_code,200)
            now=datetime.now(timezone.utc)
            params={"start":(now-timedelta(days=2)).isoformat(),"end":(now+timedelta(days=2)).isoformat()}
            kinds=c.get("/api/v1/exports").json()
            for kind in kinds:
                r=c.get("/api/v1/exports/"+kind,params=dict(params,format="csv"))
                self.assertEqual(r.status_code,200,(kind,r.text[:300]))
            for fmt,signature in (("pdf",b"%PDF"),("xlsx",b"PK")):
                r=c.get("/api/v1/exports/audit",params=dict(params,format=fmt))
                self.assertEqual(r.status_code,200)
                self.assertTrue(r.content.startswith(signature))
            r=c.post("/api/v1/customer-records",json={"name":"Client Raport","phone":"0700000000"},headers=headers)
            customer=r.json()["id"]
            r=c.post("/api/v1/privacy/customers/"+customer+"/requests",json={"kind":"access","notes":"Test"},headers=headers)
            self.assertEqual(r.status_code,201,r.text)
            self.assertEqual(c.get("/api/v1/privacy/customers/"+customer+"/export").status_code,200)
            r=c.post("/api/v1/privacy/retention-review?days=365",json={},headers=headers)
            self.assertEqual(r.status_code,200,r.text)

if __name__=="__main__": unittest.main()
