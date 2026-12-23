"""Security primitives: Argon2id password hashing, opaque session tokens, CSRF.

Why opaque DB-backed sessions instead of JWTs?
- Instant server-side revocation on logout and account deletion (no stale tokens).
- Simple to audit and explain: the cookie holds a random 256-bit secret, while
  the database stores only its SHA-256 hash. Even a DB leak cannot hijack logins.
"""

from __future__ import annotations

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

# OWASP-aligned Argon2id defaults provided by argon2-cffi.
_password_hasher = PasswordHasher()

# Pre-computed dummy hash so unknown-email login takes similar CPU time
# and resists email-enumeration timing probes.
_DUMMY_HASH = _password_hasher.hash("dummy-timing-shield-password")


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id with a random per-password salt."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a password in constant time; return False on mismatch or bad hash."""
    try:
        return bool(_password_hasher.verify(password_hash, plain_password))
    except (VerifyMismatchError, InvalidHashError):
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Spend comparable Argon2id time when an email does not exist."""
    verify_password(plain_password, _DUMMY_HASH)


def password_needs_rehash(password_hash: str) -> bool:
    return bool(_password_hasher.check_needs_rehash(password_hash))


def generate_opaque_token() -> str:
    """Return a URL-safe cryptographically random 256-bit token."""
    return secrets.token_urlsafe(32)


def hash_session_token(raw_token: str) -> str:
    """Hash session token with SHA-256 before DB lookup/storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def constant_time_equals(expected: str, provided: str) -> bool:
    """Compare CSRF tokens without leaking prefix match timing."""
    return secrets.compare_digest(expected.encode("utf-8"), provided.encode("utf-8"))
