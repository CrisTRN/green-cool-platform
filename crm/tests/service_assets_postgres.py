"""Echipamente, mentenanță și indicatori pe PostgreSQL izolat."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import unittest
from fastapi.testclient import TestClient
from app.access import Role
from app.identity import IdentityStore
from app.main import create_app
from app.store import PostgresStore

class ServiceAssetsIntegration(unittest.TestCase):
    def test_assets_and_maintenance(self):
        db=PostgresStore(); db.initialize()
        identity=IdentityStore(db.connect)
        suffix=uuid4().hex[:8]; name="assets"+suffix; password="Fictitious-assets-password-2026"
        identity.create_user(name,name,password,{Role.ADMIN},"test")
        with TestClient(create_app(db,identity,bootstrap=False),base_url="https://testserver") as c:
            headers={"X-GC-Dev":"1"}
            def write(method,path,body,status=200):
                r=c.request(method,"/api/v1/"+path,json=body,headers=headers)
                self.assertEqual(r.status_code,status,r.text)
                return r.json() if r.content else None
            write("POST","auth/login",{"username":name,"password":password})
            customer=write("POST","customer-records",{"name":"Client Test","phone":"0700000000"},201)["id"]
            address=write("POST","customer-records/"+customer+"/addresses",{"label":"Sediu","city":"Oradea","address":"Strada Test 10"},201)["id"]
            equipment=write("POST","equipment",{"customer_id":customer,"address_id":address,"kind":"AC"},201)["id"]
            self.assertIn(b"<svg",c.get("/api/v1/equipment/"+equipment+"/qr").content)
            today=datetime.now(timezone.utc).date()
            warranty=write("POST","warranties",{"equipment_id":equipment,"kind":"equipment","starts_on":today.isoformat(),"ends_on":(today+timedelta(days=30)).isoformat(),"conditions":"Condiții test"},201)["id"]
            cert=write("POST","warranties/"+warranty+"/certificate",{},201)["id"]
            self.assertTrue(c.get("/api/v1/warranty-certificates/"+cert).content.startswith(b"%PDF"))
            contract=write("POST","service-contracts",{"customer_id":customer,"reference":"TEST-"+suffix,"starts_on":today.isoformat(),"ends_on":(today+timedelta(days=365)).isoformat(),"terms":"Test"},201)["id"]
            write("POST","service-contracts/"+contract+"/plans",{"equipment_id":equipment,"service_code":"IGIENIZARE","interval_days":90,"next_due":today.isoformat()},201)
            first=write("POST","maintenance/generate",{})["bookings"]
            self.assertEqual(len(first),1)
            self.assertEqual(write("POST","maintenance/generate",{})["bookings"],[])
            now=datetime.now(timezone.utc)
            r=c.get("/api/v1/profitability",params={"start":(now-timedelta(days=1)).isoformat(),"end":(now+timedelta(days=1)).isoformat()})
            self.assertEqual(r.status_code,200,r.text)

if __name__=="__main__":
    unittest.main()
