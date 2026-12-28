"""Flotă și pontaj pe PostgreSQL izolat."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import unittest
from fastapi.testclient import TestClient
from app.access import Role
from app.identity import IdentityStore
from app.main import create_app
from app.store import PostgresStore

class ResourcesIntegration(unittest.TestCase):
    def test_resources(self):
        db=PostgresStore()
        db.initialize()
        identity=IdentityStore(db.connect)
        suffix=uuid4().hex[:8]
        password="Fictitious-resources-password-2026"
        names=["admin"+suffix,"tech"+suffix]
        ids=[identity.create_user(n,n,password,{r},"test")["id"] for n,r in zip(names,[Role.ADMIN,Role.TECHNICIAN])]
        with TestClient(create_app(db,identity,bootstrap=False),base_url="https://testserver") as c:
            headers={"X-GC-Dev":"1"}
            def write(method,path,body,status=200):
                r=c.request(method,"/api/v1/"+path,json=body,headers=headers)
                self.assertEqual(r.status_code,status,r.text)
                return r.json() if r.content else None
            def login(name):
                write("POST","auth/login",{"username":name,"password":password})
            login(names[0])
            vehicle="TEST-"+suffix
            write("PUT","fleet/vehicles",{"code":vehicle})
            write("POST","fleet/vehicles/"+vehicle+"/records",{"kind":"itp","occurred_on":"2025-01-01","expires_on":"2025-12-01"},201)
            tool=write("POST","tools",{"inventory_code":"TOOL-"+suffix},201)["id"]
            write("POST","tools/"+tool+"/events",{"kind":"assign","user_id":str(ids[1])},201)
            write("PUT","employees/"+str(ids[1]),{"hourly_cost":"50","skills":"AC","teams":[]})
            now=datetime.now(timezone.utc)
            write("POST","employees/"+str(ids[1])+"/absences",{"starts_at":(now+timedelta(days=2)).isoformat(),"ends_at":(now+timedelta(days=3)).isoformat(),"reason":"Test"},201)
            c.post("/api/v1/auth/logout",headers=headers)
            login(names[1])
            self.assertEqual(c.get("/api/v1/tools").json()[0]["id"],tool)
            self.assertEqual(c.get("/api/v1/times",params={"start":now.isoformat(),"end":(now+timedelta(days=1)).isoformat()}).status_code,403)
            journey=write("POST","fleet/journeys/start",{"vehicle_code":vehicle,"odometer_start":"100"},201)["id"]
            write("POST","fleet/journeys/start",{"vehicle_code":vehicle,"odometer_start":"100"},409)
            write("POST","fleet/journeys/"+journey+"/stop",{"odometer_end":"110","arrival":"Test"})
            c.post("/api/v1/auth/logout",headers=headers)
            login(names[0])
            write("POST","fleet/journeys/"+journey+"/approve",{})
            self.assertTrue(c.get("/api/v1/fleet/journeys/"+journey+"/pdf").content.startswith(b"%PDF"))
            write("POST","fleet/journeys/manual",{"vehicle_code":vehicle,"driver_id":str(ids[1]),"odometer_start":"100","odometer_end":"110","starts_at":(now-timedelta(hours=1)).isoformat(),"ends_at":(now+timedelta(hours=1)).isoformat()},409)
            team=write("POST","teams",{"name":"Fleet "+suffix},201)["id"]
            booking=write("POST","public/bookings",{"name":"Client Test","phone":"0700000000","city":"Oradea","address":"Test address","service_code":"AC_9_12","preferred_date":(now+timedelta(days=1)).date().isoformat(),"privacy_acknowledged":True},201)["id"]
            write("POST","bookings/"+booking+"/confirm",{"team_id":team,"starts_at":(now+timedelta(days=1)).isoformat()},201)
            job=next(j["id"] for j in c.get("/api/v1/jobs").json() if j["team_id"]==team)
            with db.connect() as conn:
                interval=uuid4()
                conn.execute("INSERT INTO work_intervals(id,user_id,job_id,kind,started_at,ended_at) VALUES (%s,%s,%s,'work',%s,%s)",(interval,ids[1],job,now-timedelta(hours=3),now-timedelta(hours=2)))
            write("POST","times/"+str(interval)+"/corrections",{"starts_at":(now-timedelta(hours=4)).isoformat(),"ends_at":(now-timedelta(hours=3)).isoformat(),"reason":"Corectare test"},201)
            r=c.get("/api/v1/reports/times",params={"start":(now-timedelta(days=1)).isoformat(),"end":now.isoformat(),"format":"xlsx"})
            self.assertEqual(r.status_code,200,r.text[:100])
            self.assertTrue(r.content.startswith(b"PK"))

if __name__=="__main__":
    unittest.main()
