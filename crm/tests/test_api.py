"""Teste de contract HTTP fără PostgreSQL; nu înlocuiesc testele runtime."""
from datetime import datetime, timedelta, timezone
from uuid import uuid4
import unittest
from fastapi.testclient import TestClient
from app.main import create_app
from app.models import BUCHAREST, end_at
from app.store import Conflict
from app.access import Principal, Role
from uuid import UUID

class FakeStore:
    def initialize(self): pass
    def health(self): pass
    def allow_public_request(self,source): return True
    def services(self): return [{'code':'AC_9_12'}]
    def bookings(self): return []
    def teams(self): return []
    def customers(self): return []
    def appointments(self): return []
    def create_team(self,name,actor): return {'name':name,'id':uuid4()}
    def create_booking(self,booking): return {'id':uuid4(),'status':'pending'}
    def confirm(self,booking_id,confirmation,actor): raise Conflict('Interval ocupat.')

class FakeIdentity:
    def __init__(self):
        self.uid=uuid4()
        self.tokens={}
    def login(self,username,password,source,otp=""):
        if (username,password)!=('admin','test-password-12345'): return None
        token=str(uuid4())
        self.tokens[token]=Principal(self.uid,frozenset({Role.ADMIN}))
        return token
    def resolve(self,token): return self.tokens.get(token)
    def logout(self,token): self.tokens.pop(token,None)

class ApiTest(unittest.TestCase):
    def setUp(self):
        self.identity=FakeIdentity()
        self.ctx=TestClient(create_app(FakeStore(),self.identity,bootstrap=False),base_url='https://testserver')
        self.client=self.ctx.__enter__()
        self.header={'X-GC-Dev':'1'}
        self.booking={'name':'Client Test','phone':'0700000000','city':'Oradea','address':'Adresă fictivă','service_code':'AC_9_12','quantity':1,'preferred_date':datetime.now(BUCHAREST).date().isoformat(),'privacy_acknowledged':True}
    def tearDown(self): self.ctx.__exit__(None,None,None)
    def login(self):
        return self.client.post('/api/v1/auth/login',json={'username':'admin','password':'test-password-12345'},headers=self.header)
    def test_health(self): self.assertEqual(self.client.get('/healthz').json(),{'status':'ok'})
    def test_pages(self):
        for path in ('/','/programare','/static/style.css'):
            r=self.client.get(path);self.assertEqual(r.status_code,200);self.assertIn('frame-ancestors',r.headers['content-security-policy'])
    def test_private_and_logout(self):
        for path in ('bookings','teams','customers','appointments','session','users'):
            self.assertEqual(self.client.get('/api/v1/'+path).status_code,401)
        r=self.login()
        self.assertEqual(r.status_code,200)
        for flag in ('HttpOnly','Secure','SameSite=strict'): self.assertIn(flag,r.headers['set-cookie'])
        for path in ('bookings','teams','customers','appointments','session'):
            self.assertEqual(self.client.get('/api/v1/'+path).status_code,200)
        self.assertEqual(self.client.post('/api/v1/auth/logout',headers=self.header).status_code,200)
        self.assertEqual(self.client.get('/api/v1/session').status_code,401)
    def test_role_denied(self):
        self.identity.tokens['tech']=Principal(uuid4(),frozenset({Role.TECHNICIAN}))
        self.client.cookies.set('gc_session','tech')
        for path in ('users','bookings','customers','appointments'):
            self.assertEqual(self.client.get('/api/v1/'+path).status_code,403)
        self.assertEqual(self.client.post('/api/v1/teams',json={'name':'Echipa 1'},headers=self.header).status_code,403)
    def test_booking_pending(self):
        r=self.client.post('/api/v1/public/bookings',json=self.booking,headers=self.header)
        self.assertEqual(r.status_code,201);self.assertEqual(r.json()['status'],'pending')
    def test_booking_invalid(self):
        for updated in ({'quantity':0},{'preferred_date':'2000-01-01'},{'name':'  '},{'phone':'invalid'}):
            self.assertEqual(self.client.post('/api/v1/public/bookings',json={**self.booking,**updated},headers=self.header).status_code,422)
    def test_write_guard(self):
        self.assertEqual(self.client.post('/api/v1/public/bookings',json=self.booking).status_code,403)
        self.assertEqual(self.client.post('/api/v1/teams',json={'name':'Echipa 1'},headers=self.header).status_code,401)
        self.login()
        self.assertEqual(self.client.post('/api/v1/teams',json={'name':'Echipa 1'},headers=self.header).status_code,201)
    def test_confirm_conflict(self):
        self.login()
        url=f'/api/v1/bookings/{uuid4()}/confirm'
        self.assertEqual(self.client.post(url,json={'team_id':str(uuid4()),'starts_at':(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()},headers=self.header).status_code,409)
        self.assertEqual(self.client.post(url,json={'team_id':str(uuid4()),'starts_at':'2030-01-01T08:00:00'},headers=self.header).status_code,422)
    def test_duration(self):
        start=datetime(2027,3,28,1,0,tzinfo=timezone.utc)
        self.assertEqual(end_at(start,180,2)-start,timedelta(hours=6))

if __name__=='__main__': unittest.main()
