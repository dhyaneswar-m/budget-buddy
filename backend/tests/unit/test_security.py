"""Unit tests for Argon2id password hashing and opaque token helpers."""

from __future__ import annotations

from app.core.security import (
    constant_time_equals,
    generate_opaque_token,
    hash_password,
    hash_session_token,
    verify_dummy_password,
    verify_password,
)


def test_argon2_hash_and_verify() -> None:
    pw_hash = hash_password("StrongPass@123")
    assert pw_hash.startswith("$argon2id$")
    assert verify_password("StrongPass@123", pw_hash) is True
    assert verify_password("WrongPass@123", pw_hash) is False
    assert verify_password("anything", "not-a-valid-hash") is False


def test_dummy_password_does_not_raise() -> None:
    verify_dummy_password("non-existent-user-pass")


def test_opaque_tokens_are_unique_and_hashed() -> None:
    t1 = generate_opaque_token()
    t2 = generate_opaque_token()
    assert t1 != t2
    assert len(t1) >= 32
    assert hash_session_token(t1) != t1
    assert len(hash_session_token(t1)) == 64
    assert constant_time_equals(t1, t1) is True
    assert constant_time_equals(t1, t2) is False
