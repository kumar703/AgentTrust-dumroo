"""Unit tests for Ed25519 identity generation, signing, and verification."""

import pytest
from app.core.identity import (
    generate_key_pair,
    sign_message,
    verify_signature,
    load_public_key_from_pem,
)


def test_key_generation():
    keys = generate_key_pair()
    assert "private_key_pem" in keys
    assert "public_key_pem" in keys
    assert "BEGIN PRIVATE KEY" in keys["private_key_pem"]
    assert "BEGIN PUBLIC KEY" in keys["public_key_pem"]


def test_sign_and_verify():
    keys = generate_key_pair()
    message = b"Hello, AgentTrust!"
    signature = sign_message(keys["private_key_pem"], message)

    assert isinstance(signature, str)
    assert len(signature) > 0

    # Valid verification
    assert verify_signature(keys["public_key_pem"], message, signature) is True


def test_invalid_signature():
    keys1 = generate_key_pair()
    keys2 = generate_key_pair()
    message = b"Hello, AgentTrust!"
    signature = sign_message(keys1["private_key_pem"], message)

    # Verification with wrong public key should fail
    assert verify_signature(keys2["public_key_pem"], message, signature) is False

    # Verification with altered message should fail
    assert verify_signature(keys1["public_key_pem"], b"Tampered message", signature) is False


def test_public_key_loading():
    keys = generate_key_pair()
    pub_key = load_public_key_from_pem(keys["public_key_pem"])
    assert pub_key is not None