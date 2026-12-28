"""Ed25519 identity utilities for AgentTrust.

Provides Ed25519 key pair generation, PEM serialization, signing and verification.
All private keys remain local to the owning agent and are never exposed
through API responses or logs.
"""

import base64
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from cryptography.exceptions import InvalidSignature


def generate_key_pair() -> dict:
    """Generate a new Ed25519 key pair.

    Returns a dict with 'private_key_pem' and 'public_key_pem' strings.
    The private key is returned in PEM format for storage; keep it secret.
    """
    private_key = ed25519.Ed25519PrivateKey.generate()
    public_key = private_key.public_key()

    private_pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    public_pem = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")

    return {
        "private_key_pem": private_pem,
        "public_key_pem": public_pem,
    }


def load_public_key_from_pem(pem_str: str):
    """Load an Ed25519 public key from PEM string."""
    return serialization.load_pem_public_key(pem_str.encode("utf-8"))


def sign_message(private_key_pem: str, message: bytes) -> str:
    """Sign a message using a private key given in PEM format.

    Returns the base64-encoded signature string.
    """
    private_key = serialization.load_pem_private_key(
        private_key_pem.encode("utf-8"), password=None
    )
    signature = private_key.sign(message)
    return base64.b64encode(signature).decode("utf-8")


def verify_signature(public_key_pem: str, message: bytes, signature_b64: str) -> bool:
    """Verify an Ed25519 signature.

    Returns True if the signature is valid, False otherwise.
    """
    public_key = serialization.load_pem_public_key(public_key_pem.encode("utf-8"))
    signature = base64.b64decode(signature_b64)

    try:
        public_key.verify(signature, message)
        return True
    except InvalidSignature:
        return False
    except Exception:
        return False