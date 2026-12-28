"""Contract sincronizare și GPS pe PostgreSQL izolat."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import os
import unittest
from fastapi.testclient import TestClient
from app.access import Role
from app.identity import IdentityStore
from app.main import create_app
from app.store import PostgresStore

class MobileIntegration(unittest.TestCase):
    def test_mobile(self):
        os.environ["CRM_GPS_ENABLED"]="true"
        db=PostgresStore(); db.initialize()
        identity=IdentityStore(db.connect)
        suffix=uuid4().hex[:8]; password="Fictitious-mobile-password-2026"
        names=["admin"+suffix,"tech"+suffix]
        ids=[identity.create_user(n,n,password,{r},"test")["id"] for n,r in zip(names,[Role.ADMIN,Role.TECHNICIAN])]
        with TestClient(create_app(db,identity,bootstrap=False),base_url="https://testserver") as c:
            headers={"X-GC-Dev":"1"}
            def write(path,body,status=200,method="POST"):
                r=c.request(method,"/api/v1/"+path,json=body,headers=headers)
                self.assertEqual(r.status_code,status,r.text)
                return r.json()
            write("auth/login",{"username":names[0],"password":password})
            team=write("teams",{"name":"Mobile "+suffix},201)["id"]
            start=datetime.now(timezone.utc)+timedelta(days=1)
            booking=write("public/bookings",{"name":"Client Test","phone":"0700000000","city":"Oradea","address":"Strada Test 10",
                "service_code":"AC_9_12","preferred_date":start.date().isoformat(),"privacy_acknowledged":True},201)["id"]
            write("bookings/"+booking+"/confirm",{"team_id":team,"starts_at":start.isoformat()},201)
            job=next(j["id"] for j in c.get("/api/v1/jobs").json() if j["team_id"]==team)
            write("jobs/"+job+"/assignees",{"users":[str(ids[1])]},method="PUT")
            write("auth/logout",{})
            write("auth/login",{"username":names[1],"password":password})
            mobile_jobs=c.get("/api/v1/mobile/jobs")
            self.assertEqual(mobile_jobs.status_code,200,mobile_jobs.text)
            self.assertTrue(any(j["id"]==job and "requirements" in j and "documents" in j for j in mobile_jobs.json()))
            key=str(uuid4()); stamp=datetime.now(timezone.utc)-timedelta(seconds=5)
            event={"request_key":key,"action":"travel","occurred_at":stamp.isoformat(),"expected_key":None}
            write("mobile/jobs/"+job+"/clock",event)
            self.assertTrue(write("mobile/jobs/"+job+"/clock",event)["replayed"])
            write("mobile/jobs/"+job+"/clock",dict(event,request_key=str(uuid4())),409)
            vehicle="AUTO-01"
            journey=write("fleet/journeys/start",{"vehicle_code":vehicle,"odometer_start":"10"},201)["id"]
            write("mobile/journeys/"+journey+"/gps",{"consent":False},409)
            gps=write("mobile/journeys/"+journey+"/gps",{"consent":True},201)["id"]
            point={"id":str(uuid4()),"recorded_at":datetime.now(timezone.utc).isoformat(),"latitude":47.0,"longitude":21.9,"accuracy":10}
            write("mobile/gps/"+gps+"/points",{"points":[point]})
            write("mobile/gps/"+gps+"/points",{"points":[point]})
            write("mobile/gps/"+gps+"/stop",{})
            distance=c.get("/api/v1/mobile/gps/"+gps+"/distance")
            self.assertEqual(distance.status_code,200)
            self.assertEqual(distance.json()["points"],1)
            write("fleet/journeys/"+journey+"/stop",{"odometer_end":"11"})

if __name__=="__main__":
    unittest.main()
