"""Contract simulator SAGA și export XML pe PostgreSQL izolat."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from xml.etree import ElementTree as ET
import unittest
from fastapi.testclient import TestClient
from app.access import Role
from app.identity import IdentityStore
from app.main import create_app
from app.store import PostgresStore

class SagaIntegration(unittest.TestCase):
    def test_simulator(self):
        db=PostgresStore(); db.initialize()
        identity=IdentityStore(db.connect)
        suffix=uuid4().hex[:8]; name="saga"+suffix; password="Fictitious-saga-password-2026"
        identity.create_user(name,name,password,{Role.ADMIN},"test")
        with TestClient(create_app(db,identity,bootstrap=False),base_url="https://testserver") as c:
            headers={"X-GC-Dev":"1"}
            def write(path,body,status=200):
                r=c.post("/api/v1/"+path,json=body,headers=headers)
                self.assertEqual(r.status_code,status,r.text)
                return r.json()
            write("auth/login",{"username":name,"password":password})
            team=write("teams",{"name":"Saga "+suffix},201)["id"]
            start=datetime.now(timezone.utc)+timedelta(days=1)
            booking=write("public/bookings",{"name":"Client Test","phone":"0700000000","city":"Oradea","address":"Strada Test 10",
                "service_code":"AC_9_12","preferred_date":start.date().isoformat(),"privacy_acknowledged":True},201)["id"]
            write("bookings/"+booking+"/confirm",{"team_id":team,"starts_at":start.isoformat()},201)
            job=next(j["id"] for j in c.get("/api/v1/jobs").json() if j["team_id"]==team)
            quote=write("quotes",{"job_id":job,"kind":"final","lines":[{"description":"Serviciu & test","quantity":"2","unit_price":"100","vat":"19"}]},201)
            def party(n,tax):
                return {"name":n,"tax_id":tax,"country":"RO","county":"BH","city":"Oradea","address":"Strada Test 10"}
            draft={"quote_id":quote["id"],"reference":"DEV-"+suffix,"document_date":start.date().isoformat(),
                   "due_date":start.date().isoformat(),"supplier":party("Furnizor Test","RO123456"),
                   "customer":party("Client Test","RO654321"),"reverse_charge":False,"vat_on_receipt":False,"unit":"buc"}
            transfer=write("saga/transfers",draft,201)["id"]
            self.assertTrue(write("saga/transfers",draft,201)["replayed"])
            xml=c.get("/api/v1/saga/transfers/"+transfer+"/xml")
            root=ET.fromstring(xml.content)
            self.assertEqual(root.findtext("./Factura/Antet/FacturaNumar"),draft["reference"])
            self.assertEqual(root.findtext(".//Descriere"),"Serviciu & test")
            write("saga/transfers/"+transfer+"/simulate",{"outcome":"failure"})
            result=write("saga/transfers/"+transfer+"/simulate",{"outcome":"success"})
            write("saga/transfers/"+transfer+"/reconcile",{"external_id":result["external_id"]})
            self.assertEqual(len(c.get("/api/v1/saga/transfers/"+transfer+"/events").json()),4)

if __name__=="__main__":
    unittest.main()
