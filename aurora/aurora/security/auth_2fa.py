"""Cloud-Ready Two-Factor Authentication (2FA/TOTP) and Secure Session Manager.
Enforces bank-grade authentication standards for Aurora SaaS users.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time


class CloudAuth2FA:
    """Handles Time-based One-Time Passwords (TOTP) with drift tolerance."""

    @staticmethod
    def generate_secret_key(num_bytes: int = 20) -> str:
        """Generates a base32 secret key (default 160-bit per RFC 4226) for 2FA enrollment."""
        if num_bytes < 10:
            raise ValueError("num_bytes must be at least 10")
        return base64.b32encode(secrets.token_bytes(num_bytes)).decode("utf-8")

    @classmethod
    def verify_totp(cls, secret_key: str, otp_code: str, window: int = 1, step_seconds: int = 30) -> bool:
        """Verifies a 6-digit TOTP code against server time with drift tolerance window."""
        if not secret_key or not isinstance(otp_code, str) or window < 0 or step_seconds <= 0:
            return False

        normalized_code = otp_code.strip()
        if not (len(normalized_code) == 6 and normalized_code.isdigit()):
            return False

        now = time.time()
        try:
            for drift in range(-window, window + 1):
                expected = cls._compute_totp(secret_key, now + (drift * step_seconds), step_seconds=step_seconds)
                if hmac.compare_digest(expected, normalized_code):
                    return True
        except Exception:
            return False
        return False

    @staticmethod
    def _compute_totp(secret_key: str, timestamp: float, step_seconds: int = 30) -> str:
        raw_secret = secret_key.strip().replace(" ", "").upper()
        # Pad base32 string if needed for robust decoding
        padding = (-len(raw_secret)) % 8
        key = base64.b32decode(raw_secret + ("=" * padding), casefold=True)
        if not key:
            raise ValueError("Invalid secret key")

        counter = int(timestamp // step_seconds)
        msg = counter.to_bytes(8, "big")
        digest = hmac.new(key, msg, hashlib.sha1).digest()
        offset = digest[19] & 0x0F
        code = (
            ((digest[offset] & 0x7F) << 24)
            | ((digest[offset + 1] & 0xFF) << 16)
            | ((digest[offset + 2] & 0xFF) << 12)
            | (digest[offset + 3] & 0xFF)
        ) % 1_000_000
        return f"{code:06d}"
