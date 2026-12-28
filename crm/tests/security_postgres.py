"""MFA și restaurare criptată într-o bază dispensabilă."""
import base64
from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from uuid import uuid4
import psycopg
from psycopg import sql
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from app.access import Role
from app.identity import IdentityStore
from app.main import create_app
from app.mfa import counter_code
from app.store import PostgresStore

class SecurityIntegration(unittest.TestCase):
    def test_mfa(self):
        os.environ["CRM_MFA_KEY"]=Fernet.generate_key().decode()
        db=PostgresStore(); db.initialize()
        identity=IdentityStore(db.connect)
        name="mfa"+uuid4().hex[:8]; password="Fictitious-mfa-password-2026"
        identity.create_user(name,name,password,{Role.ADMIN},"test")
        with TestClient(create_app(db,identity,bootstrap=False),base_url="https://testserver") as c:
            headers={"X-GC-Dev":"1"}
            def post(path,body,expected=200):
                r=c.post("/api/v1/"+path,json=body,headers=headers)
                self.assertEqual(r.status_code,expected,r.text)
                return r.json()
            post("auth/login",{"username":name,"password":password})
            secret=post("auth/mfa/begin",{"password":password})["secret"]
            code=counter_code(secret,int(time.time())//30)
            recovery=post("auth/mfa/confirm",{"code":code})["recovery_codes"]
            post("auth/logout",{})
            post("auth/login",{"username":name,"password":password},401)
            post("auth/login",{"username":name,"password":password,"otp":recovery[0]})
            post("auth/logout",{})
            post("auth/login",{"username":name,"password":password,"otp":recovery[0]},401)

    def test_backup(self):
        script=Path(__file__).resolve().parents[1]/"ops"/"backup.py"
        env=dict(os.environ,CRM_BACKUP_KEY=base64.urlsafe_b64encode(os.urandom(32)).decode())
        target="greencool_restore_"+uuid4().hex[:12]
        with psycopg.connect(host=env["DB_HOST"],port=env["DB_PORT"],dbname=env["DB_NAME"],
                              user=env["DB_USER"],password=env.get("DB_PASSWORD",""),autocommit=True) as c:
            c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(target)))
        with tempfile.TemporaryDirectory() as temp:
            path=str(Path(temp)/"test.gcb")
            def run(args,e=env,ok=True):
                result=subprocess.run([sys.executable,str(script),*args],env=e,capture_output=True,text=True)
                self.assertEqual(result.returncode==0,ok,result.stderr)
            run(["create",path]); run(["verify",path])
            dest=dict(env,DB_NAME=target)
            run(["restore",path,"--confirm-database",target],dest)
            with psycopg.connect(host=dest["DB_HOST"],port=dest["DB_PORT"],dbname=target,
                                  user=dest["DB_USER"],password=dest.get("DB_PASSWORD","")) as c:
                self.assertGreater(c.execute("SELECT count(*) FROM schema_migrations").fetchone()[0],0)
            selective="greencool_restore_"+uuid4().hex[:12]
            with psycopg.connect(host=env["DB_HOST"],port=env["DB_PORT"],dbname=env["DB_NAME"],
                                  user=env["DB_USER"],password=env.get("DB_PASSWORD",""),autocommit=True) as c:
                c.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(selective)))
            # Setările libpq moștenite nu trebuie să redirecționeze restaurarea.
            selected=dict(env,DB_NAME=selective,PGHOSTADDR="192.0.2.1",PGSERVICE="invalid-service")
            run(["restore",path,"--confirm-database",selective,"--table","schema_migrations"],selected)
            with psycopg.connect(host=selected["DB_HOST"],port=selected["DB_PORT"],dbname=selective,
                                  user=selected["DB_USER"],password=selected.get("DB_PASSWORD","")) as c:
                self.assertGreater(c.execute("SELECT count(*) FROM schema_migrations").fetchone()[0],0)
                self.assertIsNone(c.execute("SELECT to_regclass('public.users')").fetchone()[0])
            invalid="greencool_restore_test host=example.invalid"
            run(["restore",path,"--confirm-database",invalid],dict(env,DB_NAME=invalid),ok=False)
            data=bytearray(Path(path).read_bytes()); data[-1]^=1
            bad=str(Path(temp)/"bad.gcb");Path(bad).write_bytes(data)
            run(["verify",bad],ok=False)
            run(["restore",path,"--confirm-database",target],dest,ok=False)

    def test_backup_prune(self):
        script=Path(__file__).resolve().parents[1]/"ops"/"backup.py"
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            old=root/"old.gcb"; old.write_bytes(b"fixture")
            newest=root/"new.gcb"; newest.write_bytes(b"fixture")
            other=root/"other.txt"; other.write_text("fixture")
            link=root/"link.gcb"; link.symlink_to(other)
            past=time.time()-10*86400
            os.utime(old,(past,past))
            os.utime(newest,(past+1,past+1))
            def prune(*args):
                return subprocess.run([sys.executable,str(script),"prune",str(root),"--days","2",*args],
                                      capture_output=True,text=True)
            preview=prune()
            self.assertEqual(preview.returncode,0,preview.stderr)
            self.assertIn("old.gcb",preview.stdout)
            self.assertTrue(old.exists())
            self.assertNotEqual(prune("--confirm-directory",str(root/"wrong")).returncode,0)
            self.assertTrue(old.exists())
            confirmed=prune("--confirm-directory",str(root))
            self.assertEqual(confirmed.returncode,0,confirmed.stderr)
            self.assertFalse(old.exists())
            self.assertTrue(newest.exists())
            self.assertTrue(link.is_symlink())
            self.assertTrue(other.exists())

if __name__=="__main__": unittest.main()
