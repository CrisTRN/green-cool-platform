"""Credential primitives; callers must enforce rate limits and session expiry."""
import hashlib
import hmac
import secrets

ITERATIONS = 600_000

def hash_password(password: str) -> str:
    raw = password.encode("utf-8")
    if len(password) < 16 or len(raw) > 1024:
        raise ValueError("Parola trebuie să aibă minimum 16 caractere și maximum 1024 octeți.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", raw, salt, ITERATIONS)
    return f"pbkdf2-sha256${ITERATIONS}${salt.hex()}${digest.hex()}"

def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds, salt_hex, digest_hex = encoded.split("$")
        raw = password.encode("utf-8")
        if algorithm != "pbkdf2-sha256" or int(rounds) != ITERATIONS or len(raw) > 1024:
            return False
        salt, expected = bytes.fromhex(salt_hex), bytes.fromhex(digest_hex)
        if len(salt) != 16 or len(expected) != 32:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", raw, salt, ITERATIONS)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError, AttributeError):
        return False

def new_session_token() -> str:
    return secrets.token_urlsafe(32)

def session_digest(token: str) -> bytes:
    return hashlib.sha256(token.encode("ascii")).digest()
