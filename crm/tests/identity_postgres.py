"""Rulează numai într-o bază DEV nouă, dispensabilă."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import unittest

from app.access import Role, permits
from app.identity import IdentityStore
from app.store import PostgresStore, Conflict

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
