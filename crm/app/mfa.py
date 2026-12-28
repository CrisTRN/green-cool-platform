"""TOTP cu secret criptat și coduri de recuperare de unică folosință."""
import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
from urllib.parse import quote, urlencode
from .credentials import verify_password
from .operations import audit
from .store import Conflict

def counter_code(secret,counter):
    key=base64.b32decode(secret,casefold=True)
    digest=hmac.new(key,struct.pack(">Q",counter),hashlib.sha1).digest()
    offset=digest[-1]&15
    value=struct.unpack(">I",digest[offset:offset+4])[0]&0x7fffffff
    return f"{value%1000000:06d}"

def matching_counter(secret,code,last=-1,now=None):
    if not isinstance(code,str) or len(code)!=6 or not code.isascii() or not code.isdigit(): return None
    current=int(time.time() if now is None else now)//30
    for counter in (current,current-1,current+1):
        if counter>last and hmac.compare_digest(counter_code(secret,counter),code): return counter
    return None

def cipher():
    from cryptography.fernet import Fernet
    key=os.environ.get("CRM_MFA_KEY","")
    try:
        return Fernet(key.encode())
    except (ValueError,TypeError):
        raise Conflict("Cheia MFA nu este configurată corect.")

class MFA:
    def __init__(self,store): self.store=store

    @staticmethod
    def verify(conn,uid,code):
        row=conn.execute("SELECT * FROM user_mfa WHERE user_id=%s AND active FOR UPDATE",(uid,)).fetchone()
        if not row:
            return not (os.environ.get("CRM_REQUIRE_ADMIN_MFA","false").lower()=="true" and conn.execute(
                "SELECT 1 FROM crm_user_roles WHERE user_id=%s AND role='admin'",(uid,)).fetchone())
        try:
            secret=cipher().decrypt(bytes(row["secret"])).decode()
        except Exception:
            return False
        counter=matching_counter(secret,code,row["last_counter"])
        if counter is not None:
            conn.execute("UPDATE user_mfa SET last_counter=%s WHERE user_id=%s",(counter,uid))
            return True
        digest=hashlib.sha256(code.encode()).hexdigest() if isinstance(code,str) else ""
        used=conn.execute("""UPDATE mfa_recovery SET used_at=now() WHERE user_id=%s AND digest=%s
            AND used_at IS NULL RETURNING digest""",(uid,digest)).fetchone()
        return bool(used)

    def attempt(self,uid):
        key=hashlib.sha256(("mfa:"+str(uid)).encode()).hexdigest()
        with self.store.connect() as c:
            r=c.execute("""INSERT INTO crm_auth_limits(key,failures) VALUES (%s,1)
                ON CONFLICT(key) DO UPDATE SET failures=CASE WHEN crm_auth_limits.window_start<=now()-interval '15 minutes'
                THEN 1 ELSE crm_auth_limits.failures+1 END, window_start=CASE WHEN
                crm_auth_limits.window_start<=now()-interval '15 minutes' THEN now() ELSE crm_auth_limits.window_start END
                RETURNING failures""",(key,)).fetchone()
        if r["failures"]>10: raise Conflict("Prea multe încercări MFA. Încearcă mai târziu.")

    def status(self,uid):
        with self.store.connect() as c:
            r=c.execute("SELECT active FROM user_mfa WHERE user_id=%s",(uid,)).fetchone()
            return {"active":bool(r and r["active"]),"configured":bool(os.environ.get("CRM_MFA_KEY"))}

    def begin(self,uid,password):
        self.attempt(uid)
        encryption=cipher()
        with self.store.connect() as c:
            user=c.execute("SELECT username,password_hash FROM crm_users WHERE id=%s FOR UPDATE",(uid,)).fetchone()
            if not user or not verify_password(password,user["password_hash"]):
                raise Conflict("Parola curentă este incorectă.")
            old=c.execute("SELECT active FROM user_mfa WHERE user_id=%s",(uid,)).fetchone()
            if old and old["active"]: raise Conflict("MFA este deja activ.")
            secret=base64.b32encode(secrets.token_bytes(20)).decode()
            c.execute("""INSERT INTO user_mfa(user_id,secret,pending_until) VALUES (%s,%s,now()+interval '10 minutes')
                ON CONFLICT(user_id) DO UPDATE SET secret=excluded.secret,pending_until=excluded.pending_until,last_counter=-1""",
                (uid,encryption.encrypt(secret.encode())))
            audit(c,"mfa.enrollment_started",uid,uid)
            uri="otpauth://totp/"+quote("Green Cool:"+user["username"],safe="")+"?"+urlencode(
                {"secret":secret,"issuer":"Green Cool","algorithm":"SHA1","digits":6,"period":30})
            return {"secret":secret,"uri":uri}

    def confirm(self,uid,code,token):
        self.attempt(uid)
        with self.store.connect() as c:
            row=c.execute("""SELECT * FROM user_mfa WHERE user_id=%s AND NOT active
                AND pending_until>now() FOR UPDATE""",(uid,)).fetchone()
            if not row: raise Conflict("Înrolarea a expirat.")
            secret=cipher().decrypt(bytes(row["secret"])).decode()
            counter=matching_counter(secret,code)
            if counter is None: raise Conflict("Cod invalid.")
            codes=[secrets.token_hex(8) for _ in range(8)]
            c.execute("DELETE FROM mfa_recovery WHERE user_id=%s",(uid,))
            for value in codes:
                c.execute("INSERT INTO mfa_recovery(user_id,digest) VALUES (%s,%s)",
                          (uid,hashlib.sha256(value.encode()).hexdigest()))
            c.execute("UPDATE user_mfa SET active=true,pending_until=NULL,last_counter=%s WHERE user_id=%s",(counter,uid))
            from .credentials import session_digest
            if token:
                c.execute("UPDATE crm_sessions SET revoked_at=now() WHERE user_id=%s AND token_hash<>%s AND revoked_at IS NULL",
                          (uid,session_digest(token)))
            audit(c,"mfa.enabled",uid,uid)
            return {"recovery_codes":codes}

    def disable(self,uid,password,code):
        self.attempt(uid)
        with self.store.connect() as c:
            user=c.execute("SELECT password_hash FROM crm_users WHERE id=%s FOR UPDATE",(uid,)).fetchone()
            active=c.execute("SELECT 1 FROM user_mfa WHERE user_id=%s AND active",(uid,)).fetchone()
            if not active or not user or not verify_password(password,user["password_hash"]) or not self.verify(c,uid,code):
                raise Conflict("Date de verificare incorecte.")
            c.execute("DELETE FROM mfa_recovery WHERE user_id=%s",(uid,))
            c.execute("DELETE FROM user_mfa WHERE user_id=%s",(uid,))
            c.execute("UPDATE crm_sessions SET revoked_at=now() WHERE user_id=%s AND revoked_at IS NULL",(uid,))
            audit(c,"mfa.disabled",uid,uid)
