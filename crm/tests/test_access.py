import unittest
from uuid import uuid4
from app.access import ALL_PERMISSIONS, GRANTS, Principal, Role, permits, permits_appointment

class AccessTest(unittest.TestCase):
    def principal(self, *roles, active=True):
        return Principal(uuid4(), frozenset(roles), active)

    def test_admin(self):
        p = self.principal(Role.ADMIN)
        self.assertTrue(permits(p, "users.manage"))
        self.assertFalse(permits(p, "unknown.permission"))
        for role, grants in GRANTS.items():
            self.assertTrue(grants <= ALL_PERMISSIONS)
            for permission in grants:
                self.assertTrue(permits(p, permission), (role, permission))

    def test_dispatcher(self):
        p = self.principal(Role.DISPATCHER)
        self.assertTrue(permits(p, "bookings.confirm"))
        self.assertFalse(permits(p, "users.manage"))
        self.assertFalse(permits(p, "billing.manage"))

    def test_technician_assignment(self):
        p = self.principal(Role.TECHNICIAN)
        self.assertTrue(permits_appointment(p, frozenset({p.user_id})))
        self.assertFalse(permits_appointment(p, frozenset({uuid4()})))
        self.assertFalse(permits(p, "customers.read"))
        self.assertFalse(permits(p, "appointments.read"))

    def test_separation(self):
        self.assertFalse(permits(self.principal(Role.WAREHOUSE), "billing.manage"))
        self.assertFalse(permits(self.principal(Role.ACCOUNTANT), "stock.manage"))

    def test_multiple_roles(self):
        p = self.principal(Role.WAREHOUSE, Role.ACCOUNTANT)
        self.assertTrue(permits(p, "stock.manage"))
        self.assertTrue(permits(p, "billing.manage"))

    def test_inactive_and_empty(self):
        self.assertFalse(permits(self.principal(Role.ADMIN, active=False), "users.manage"))
        self.assertFalse(permits(self.principal(), "appointments.read"))

if __name__ == "__main__":
    unittest.main()
