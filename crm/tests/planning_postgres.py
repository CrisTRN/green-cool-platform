"""Planificare confirmată și notificări interne pe PostgreSQL izolat."""
from datetime import datetime,timedelta,timezone
from uuid import uuid4
import unittest
from fastapi.testclient import TestClient
from app.access import Role
from app.identity import IdentityStore
from app.main import create_app
from app.store import PostgresStore

class PlanningIntegration(unittest.TestCase):
    def test_planning(self):
        db=PostgresStore(); db.initialize()
        identity=IdentityStore(db.connect)
        suffix=uuid4().hex[:8]; name="plan"+suffix; password="Fictitious-planning-password-2026"
        identity.create_user(name,name,password,{Role.ADMIN},"test")
        with TestClient(create_app(db,identity,bootstrap=False),base_url="https://testserver") as c:
            headers={"X-GC-Dev":"1"}
            def write(path,body,status=200):
                r=c.post("/api/v1/"+path,json=body,headers=headers)
                self.assertEqual(r.status_code,status,r.text)
                return r.json()
            write("auth/login",{"username":name,"password":password})
            team=write("teams",{"name":"Plan "+suffix},201)["id"]
            start=datetime.now(timezone.utc)+timedelta(days=1)
            booking=write("public/bookings",{"name":"Client Test","phone":"0700000000","city":"Oradea","address":"Strada Test 10",
                "service_code":"SERVICE","preferred_date":start.date().isoformat(),"privacy_acknowledged":True},201)["id"]
            write("bookings/"+booking+"/confirm",{"team_id":team,"starts_at":start.isoformat()},201)
            job=next(j["id"] for j in c.get("/api/v1/jobs").json() if j["team_id"]==team)
            payload={"jobs":[{"job_id":job,"earliest":start.isoformat(),"latest":(start+timedelta(hours=4)).isoformat()}],
                "teams":[{"team_id":team,"starts_at":start.isoformat(),"ends_at":(start+timedelta(hours=4)).isoformat()}],
                "minutes":{"origin:"+team+"|"+job:15}}
            proposal=write("routes",payload,201)
            self.assertEqual(len(proposal["visits"]),1)
            write("routes/"+proposal["id"]+"/apply",{})
            write("routes/"+proposal["id"]+"/apply",{},409)
            notifications=c.get("/api/v1/notifications").json()
            self.assertTrue(any(n["kind"]=="booking" for n in notifications))
            write("notifications/"+notifications[0]["id"]+"/read",{})
            write("notifications/scan",{})

if __name__=="__main__": unittest.main()
