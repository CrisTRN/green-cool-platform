"""Identitate persistentă și operații administrative tranzacționale."""
import hashlib
import re
from uuid import uuid4

from .access import Principal, Role
from .credentials import hash_password, verify_password, new_session_token, session_digest
from .store import Conflict, NotFound

USERNAME = re.compile(r"[a-z0-9][a-z0-9_.-]{2,63}")


def validate_username(username):
    if not USERNAME.fullmatch(username):
        raise ValueError("Nume de utilizator invalid.")


def audit(conn, action, uid, actor):
    conn.execute("INSERT INTO audit_events(action,entity_id,actor) VALUES (%s,%s,%s)",
                 (action, uid, str(actor)))


class IdentityStore:
    def __init__(self, connect):
        self.connect = connect
        self.dummy_hash = hash_password(new_session_token())

    def bootstrap(self, username, password):
        validate_username(username)
        with self.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(20930402)")
            if conn.execute("SELECT 1 FROM crm_users LIMIT 1").fetchone():
                return
            uid = uuid4()
            conn.execute("INSERT INTO crm_users(id,username,display_name,password_hash) VALUES (%s,%s,%s,%s)",
                         (uid, username, username, hash_password(password)))
            conn.execute("INSERT INTO crm_user_roles(user_id,role) VALUES (%s,'admin')", (uid,))
            audit(conn, "user.bootstrap", uid, "system")

    def login(self, username, password, source="local", otp=""):
        # Cheile există și pentru numele necunoscute. Blocările ordonate evită deadlock.
        keys = sorted([hashlib.sha256(("user:" + username).encode()).hexdigest(),
                       hashlib.sha256(("ip:" + source).encode()).hexdigest()])
        limits = {hashlib.sha256(("user:" + username).encode()).hexdigest(): 5,
                  hashlib.sha256(("ip:" + source).encode()).hexdigest(): 30}
        with self.connect() as conn:
            for key in keys:
                conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (key,))
            for key in keys:
                row = conn.execute("""SELECT failures FROM crm_auth_limits
                    WHERE key=%s AND window_start > now()-interval '15 minutes'""", (key,)).fetchone()
                if row and row["failures"] >= limits[key]:
                    return None
            row = conn.execute("SELECT id,password_hash,active FROM crm_users WHERE username=%s FOR UPDATE",
                               (username,)).fetchone()
            valid = verify_password(password, row["password_hash"] if row else self.dummy_hash)
            if row and valid and row["active"]:
                from .mfa import MFA
                valid=MFA.verify(conn,row["id"],otp)
            if not row or not valid or not row["active"]:
                for key in keys:
                    conn.execute("""INSERT INTO crm_auth_limits(key,failures) VALUES (%s,1)
                        ON CONFLICT(key) DO UPDATE SET
                        failures=CASE WHEN crm_auth_limits.window_start <= now()-interval '15 minutes'
                          THEN 1 ELSE crm_auth_limits.failures+1 END,
                        window_start=CASE WHEN crm_auth_limits.window_start <= now()-interval '15 minutes'
                          THEN now() ELSE crm_auth_limits.window_start END""", (key,))
                return None
            conn.execute("DELETE FROM crm_auth_limits WHERE key=%s",
                         (hashlib.sha256(("user:" + username).encode()).hexdigest(),))
            token = new_session_token()
            conn.execute("INSERT INTO crm_sessions(token_hash,user_id,expires_at) VALUES (%s,%s,now()+interval '8 hours')",
                         (session_digest(token), row["id"]))
            audit(conn, "session.login", row["id"], row["id"])
            return token

    def resolve(self, token):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            return None
        with self.connect() as conn:
            rows = conn.execute("""SELECT u.id,r.role FROM crm_sessions s
                JOIN crm_users u ON u.id=s.user_id
                LEFT JOIN crm_user_roles r ON r.user_id=u.id
                WHERE s.token_hash=%s AND s.revoked_at IS NULL
                AND s.expires_at>now() AND u.active""", (session_digest(token),)).fetchall()
            if not rows:
                return None
            roles=frozenset(Role(r["role"]) for r in rows if r["role"])
            import os
            if Role.ADMIN in roles and os.environ.get("CRM_REQUIRE_ADMIN_MFA","false").lower()=="true":
                if not conn.execute("SELECT 1 FROM user_mfa WHERE user_id=%s AND active",(rows[0]["id"],)).fetchone():
                    return None
            return Principal(rows[0]["id"], roles)

    def logout(self, token):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            return
        with self.connect() as conn:
            row = conn.execute("""UPDATE crm_sessions SET revoked_at=now()
                WHERE token_hash=%s AND revoked_at IS NULL RETURNING user_id""",
                (session_digest(token),)).fetchone()
            if row:
                audit(conn, "session.logout", row["user_id"], row["user_id"])

    def users(self):
        with self.connect() as conn:
            return conn.execute("""SELECT u.id,u.username,u.display_name,u.active,
                ARRAY(SELECT role FROM crm_user_roles WHERE user_id=u.id ORDER BY role) AS roles
                FROM crm_users u ORDER BY u.username""").fetchall()

    def create_user(self, username, display_name, password, roles, actor):
        from psycopg.errors import UniqueViolation
        validate_username(username)
        roles = frozenset(Role(r) for r in roles)
        if not roles:
            raise ValueError("Selectează cel puțin un rol.")
        encoded = hash_password(password)
        uid = uuid4()
        try:
            with self.connect() as conn:
                conn.execute("INSERT INTO crm_users(id,username,display_name,password_hash) VALUES (%s,%s,%s,%s)",
                             (uid, username, display_name, encoded))
                for role in roles:
                    conn.execute("INSERT INTO crm_user_roles(user_id,role) VALUES (%s,%s)", (uid, role.value))
                audit(conn, "user.created", uid, actor)
        except UniqueViolation as exc:
            raise Conflict("Utilizatorul există deja.") from exc
        return {"id": uid, "username": username}

    def update_user(self, uid, display_name, active, roles, actor, current_token=None):
        roles = frozenset(Role(r) for r in roles)
        if not roles:
            raise ValueError("Selectează cel puțin un rol.")
        with self.connect() as conn:
            # Toate modificările de roluri/stare se serializează cu bootstrap-ul.
            conn.execute("SELECT pg_advisory_xact_lock(20930402)")
            row = conn.execute("SELECT active FROM crm_users WHERE id=%s FOR UPDATE", (uid,)).fetchone()
            if not row:
                raise NotFound("Utilizatorul nu există.")
            previous_roles = frozenset(Role(r["role"]) for r in conn.execute(
                "SELECT role FROM crm_user_roles WHERE user_id=%s", (uid,)).fetchall())
            is_admin = conn.execute("SELECT 1 FROM crm_user_roles WHERE user_id=%s AND role='admin'", (uid,)).fetchone()
            if row["active"] and is_admin and (not active or Role.ADMIN not in roles):
                count = conn.execute("""SELECT count(*) AS n FROM crm_users u JOIN crm_user_roles r
                    ON r.user_id=u.id WHERE u.active AND r.role='admin'""").fetchone()["n"]
                if count <= 1:
                    raise Conflict("Ultimul administrator activ nu poate fi dezactivat sau retrogradat.")
            conn.execute("UPDATE crm_users SET display_name=%s,active=%s WHERE id=%s", (display_name, active, uid))
            conn.execute("DELETE FROM crm_user_roles WHERE user_id=%s", (uid,))
            for role in roles:
                conn.execute("INSERT INTO crm_user_roles(user_id,role) VALUES (%s,%s)", (uid, role.value))
            if row["active"] != active or previous_roles != roles:
                # O modificare proprie păstrează sesiunea curentă numai dacă utilizatorul rămâne activ.
                keep = session_digest(current_token) if current_token and str(actor) == str(uid) and active else None
                conn.execute("""UPDATE crm_sessions SET revoked_at=now()
                    WHERE user_id=%s AND revoked_at IS NULL
                    AND (%s::bytea IS NULL OR token_hash<>%s)""", (uid, keep, keep))
            audit(conn, "user.updated", uid, actor)

    def reset_password(self, uid, password, actor):
        encoded = hash_password(password)
        with self.connect() as conn:
            row = conn.execute("UPDATE crm_users SET password_hash=%s WHERE id=%s RETURNING id",
                               (encoded, uid)).fetchone()
            if not row:
                raise NotFound("Utilizatorul nu există.")
            conn.execute("UPDATE crm_sessions SET revoked_at=now() WHERE user_id=%s AND revoked_at IS NULL", (uid,))
            audit(conn, "user.password_reset", uid, actor)

    def change_password(self, uid, current, password):
        encoded = hash_password(password)
        with self.connect() as conn:
            row = conn.execute("SELECT password_hash FROM crm_users WHERE id=%s AND active FOR UPDATE", (uid,)).fetchone()
            if not row or not verify_password(current, row["password_hash"]):
                raise ValueError("Parola curentă este incorectă.")
            conn.execute("UPDATE crm_users SET password_hash=%s WHERE id=%s", (encoded, uid))
            conn.execute("UPDATE crm_sessions SET revoked_at=now() WHERE user_id=%s AND revoked_at IS NULL", (uid,))
            audit(conn, "user.password_changed", uid, uid)
