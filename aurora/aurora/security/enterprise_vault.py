"""Enterprise Security Vault & Encryption Bridge for Aurora Quant Platform.
Provides bank-grade data protection, API key hashing, and secure token management.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets


class EnterpriseVault:
    """Provides HMAC signing and constant-time hash verification utilities."""

    @staticmethod
    def generate_secure_hmac_signature(secret_key: str, message: str) -> str:
        """Generates a Base64-encoded HMAC-SHA256 signature for API requests."""
        if not isinstance(secret_key, str) or not secret_key:
            raise ValueError("secret_key must be a non-empty string")
        if not isinstance(message, str):
            raise ValueError("message must be a string")

        key_bytes = secret_key.encode("utf-8")
        msg_bytes = message.encode("utf-8")
        signature = hmac.new(key_bytes, msg_bytes, hashlib.sha256).digest()
        return base64.b64encode(signature).decode("ascii")

    @staticmethod
    def verify_secure_hash(stored_hash: str, raw_data: str) -> bool:
        """Verifies integrity of sensitive data using constant-time SHA-256 hex comparison."""
        if not isinstance(stored_hash, str) or not isinstance(raw_data, str):
            return False
        if not stored_hash:
            return False

        current_hash = hashlib.sha256(raw_data.encode("utf-8")).hexdigest().lower()
        return hmac.compare_digest(current_hash, stored_hash.strip().lower())


if __name__ == "__main__":
    print("[INFO] Initializing Enterprise Security Vault...")
    ephemeral_secret = os.environ.get("AURORA_HMAC_DEMO_SECRET") or secrets.token_urlsafe(32)
    sample_message = "EXECUTE_PORTFOLIO_REBALANCE_NODE_US_EAST"
    sig = EnterpriseVault.generate_secure_hmac_signature(ephemeral_secret, sample_message)
    print(f" [SEC-VAULT] Generated Secure HMAC Signature: {sig[:16]}... [OK]")
