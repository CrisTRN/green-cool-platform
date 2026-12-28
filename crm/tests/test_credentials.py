import unittest
from app.credentials import hash_password, verify_password, new_session_token, session_digest

class CredentialsTest(unittest.TestCase):
    def test_password(self):
        password = "Parolă demonstrativă 123"
        first, second = hash_password(password), hash_password(password)
        self.assertNotEqual(first, second)
        self.assertTrue(verify_password(password, first))
        self.assertFalse(verify_password("wrong", first))
        self.assertFalse(verify_password(password, "invalid"))

    def test_length(self):
        for password in ("short", "a" * 1025):
            with self.assertRaises(ValueError):
                hash_password(password)

    def test_tokens(self):
        first, second = new_session_token(), new_session_token()
        self.assertNotEqual(first, second)
        self.assertEqual(len(session_digest(first)), 32)
        self.assertNotEqual(session_digest(first), session_digest(second))

if __name__ == "__main__":
    unittest.main()
