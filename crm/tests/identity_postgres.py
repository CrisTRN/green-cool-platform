"""Rulează numai într-o bază DEV nouă, dispensabilă."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import unittest

from app.access import Role, permits
from app.identity import IdentityStore
from app.store import PostgresStore, Conflict
from app.main import create_app
from fastapi.testclient import TestClient

PASSWORD = "Fictitious-test-password-2026"


class IdentityIntegration(unittest.TestCase):
    def test_lifecycle_and_limits(self):
        db = PostgresStore()
        db.initialize()
        with db.connect() as conn:
            self.assertIsNone(conn.execute("SELECT 1 FROM crm_users LIMIT 1").fetchone(),
                              "Requires fresh disposable database")
        identity = IdentityStore(db.connect)
        identity.bootstrap("testadmin", PASSWORD)
        identity.bootstrap("otheradmin", PASSWORD)
        self.assertIsNone(identity.login("otheradmin", PASSWORD))
        admin = identity.users()[0]["id"]
        token = identity.login("testadmin", PASSWORD)
        self.assertTrue(permits(identity.resolve(token), "users.manage"))
        identity.logout(token)
        self.assertIsNone(identity.resolve(token))
        with self.assertRaises(Conflict):
            identity.update_user(admin, "Test", False, {Role.ADMIN}, admin)
        with self.assertRaises(Conflict):
            identity.update_user(admin, "Test", True, {Role.TECHNICIAN}, admin)
        # Editarea propriului cont trebuie să permită continuarea administrării.
        with TestClient(create_app(db, identity, bootstrap=False), base_url="https://testserver") as client:
            headers = {"X-GC-Dev": "1"}
            self.assertEqual(client.post("/api/v1/auth/login", headers=headers,
                json={"username": "testadmin", "password": PASSWORD}).status_code, 200)
            other_session = identity.login("testadmin", PASSWORD)
            endpoint = "/api/v1/users/" + str(admin)
            payload = {"display_name": "Administrator test", "active": True, "roles": ["admin"]}
            self.assertEqual(client.put(endpoint, headers=headers, json=payload).status_code, 200)
            self.assertEqual(client.get("/api/v1/session").status_code, 200)
            payload["roles"] = ["admin", "manager"]
            self.assertEqual(client.put(endpoint, headers=headers, json=payload).status_code, 200)
            self.assertIsNone(identity.resolve(other_session))
            session = client.get("/api/v1/session").json()
            self.assertIn("stock.consume", session["permissions"])
            self.assertIn("documents.assigned", session["permissions"])
            created = client.post("/api/v1/users", headers=headers, json={
                "username": "testoperator", "display_name": "Operator", "password": PASSWORD,
                "roles": ["dispatcher"]})
            self.assertEqual(created.status_code, 201, created.text)
            uid = created.json()["id"]
            self.assertEqual(client.put("/api/v1/users/" + uid, headers=headers, json={
                "display_name": "Operator actualizat", "active": True,
                "roles": ["dispatcher", "technician"]}).status_code, 200)
            users = client.get("/api/v1/users").json()
            self.assertTrue(any(u["id"] == uid and u["display_name"] == "Operator actualizat" for u in users))
        second = identity.create_user("testsecond", "Al doilea", PASSWORD, {Role.ADMIN}, admin)["id"]
        gate = Barrier(2)

        def deactivate(uid):
            gate.wait(timeout=10)
            try:
                identity.update_user(uid, "Test", False, {Role.ADMIN}, admin)
                return "updated"
            except Conflict:
                return "protected"

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(deactivate, [admin, second])), ["protected", "updated"])
        tech = identity.create_user("testtech", "Tehnician", PASSWORD, {Role.TECHNICIAN}, admin)["id"]
        token = identity.login("testtech", PASSWORD)
        self.assertFalse(permits(identity.resolve(token), "users.manage"))
        identity.reset_password(tech, "Replacement-password-2026", admin)
        self.assertIsNone(identity.resolve(token))
        for _ in range(5):
            self.assertIsNone(identity.login("testtech", "incorrect", "test-source"))
        self.assertIsNone(identity.login("testtech", "Replacement-password-2026", "test-source"))
        with db.connect() as conn:
            conn.execute("DELETE FROM crm_auth_limits")  # exclusiv baza izolată de test
        token = identity.login("testtech", "Replacement-password-2026")
        identity.change_password(tech, "Replacement-password-2026", PASSWORD)
        self.assertIsNone(identity.resolve(token))
        self.assertIsNotNone(identity.login("testtech", PASSWORD))


if __name__ == "__main__":
    unittest.main()
