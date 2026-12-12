"""Institutional Client Data Security, Encryption Vault & Privacy Compliance (GDPR).
Protects client PII, liquidity records, and API credentials using cryptographic standards.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
from typing import Any, Dict, Optional


class SecurityError(Exception):
    """Raised when cryptographic integrity, key handling, or access validation fails."""


class ClientSecurityVault:
    """Handles cryptographic hashing, authenticated stream encryption, and secure erasure."""

    _NONCE_LEN = 16
    _MAC_LEN = 32
    _MIN_TOKEN_BYTES = _NONCE_LEN + _MAC_LEN

    def __init__(self, master_secret_key: Optional[str] = None, iterations: int = 100_000) -> None:
        if iterations < 10_000:
            raise ValueError("iterations must be at least 10000")

        if master_secret_key is not None:
            if not isinstance(master_secret_key, str) or len(master_secret_key.strip()) < 16:
                raise ValueError("master_secret_key must be a string with at least 16 characters")
            self._master_key = master_secret_key.encode("utf-8")
            self.is_ephemeral_key = False
        else:
            # Ephemeral key for local/test runs; supply a persistent secret in production
            self._master_key = secrets.token_bytes(32)
            self.is_ephemeral_key = True

        self._iterations = iterations
        self._encrypted_store: Dict[str, str] = {}

    def hash_sensitive_id(self, plain_identifier: str, salt_hex: Optional[str] = None) -> str:
        """Creates a salted PBKDF2-HMAC-SHA256 hash formatted as '<salt_hex>:<hash_hex>'."""
        if not isinstance(plain_identifier, str) or not plain_identifier:
            raise ValueError("plain_identifier must be a non-empty string")

        if salt_hex is not None:
            try:
                salt = bytes.fromhex(salt_hex.strip())
            except ValueError as exc:
                raise ValueError("salt_hex must be valid hexadecimal") from exc
            if len(salt) < 8:
                raise ValueError("salt_hex must represent at least 8 bytes")
        else:
            salt = secrets.token_bytes(16)

        dk = hashlib.pbkdf2_hmac(
            "sha256",
            plain_identifier.encode("utf-8"),
            salt,
            self._iterations,
        )
        return f"{salt.hex()}:{dk.hex()}"

    @classmethod
    def verify_sensitive_id(cls, plain_identifier: str, stored_value: str, iterations: int = 100_000) -> bool:
        """Verifies a plain identifier against a '<salt_hex>:<hash_hex>' record."""
        if not isinstance(plain_identifier, str) or not isinstance(stored_value, str):
            return False
        if ":" not in stored_value:
            return False

        salt_hex, expected_hex = stored_value.split(":", 1)
        try:
            computed = cls(master_secret_key="0" * 32, iterations=iterations).hash_sensitive_id(
                plain_identifier, salt_hex=salt_hex
            )
        except ValueError:
            return False

        _, computed_hex = computed.split(":", 1)
        return hmac.compare_digest(computed_hex.lower(), expected_hex.strip().lower())

    def _derive_keystream(self, nonce: bytes, length: int) -> bytes:
        stream = bytearray()
        counter = 0
        while len(stream) < length:
            block = hmac.new(
                self._master_key,
                nonce + counter.to_bytes(4, "big"),
                hashlib.sha256,
            ).digest()
            stream.extend(block)
            counter += 1
        return bytes(stream[:length])

    def encrypt_client_record(self, client_id: str, payload: Dict[str, Any]) -> str:
        """Encrypts client financial and psychometric profile before storage."""
        if not isinstance(client_id, str) or not client_id.strip():
            raise ValueError("client_id must be a non-empty string")
        if not isinstance(payload, dict):
            raise ValueError("payload must be a dictionary")

        raw_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        nonce = secrets.token_bytes(self._NONCE_LEN)
        keystream = self._derive_keystream(nonce, len(raw_bytes))
        ciphertext = bytes(a ^ b for a, b in zip(raw_bytes, keystream))
        mac = hmac.new(self._master_key, nonce + ciphertext, hashlib.sha256).digest()

        token = base64.urlsafe_b64encode(nonce + mac + ciphertext).decode("ascii")
        self._encrypted_store[client_id] = token
        return token

    def decrypt_client_record(self, client_id: str) -> Optional[Dict[str, Any]]:
        """Verifies integrity (HMAC) and decrypts client record for authorized sessions."""
        if not isinstance(client_id, str) or not client_id.strip():
            raise ValueError("client_id must be a non-empty string")

        token = self._encrypted_store.get(client_id)
        if not token:
            return None

        try:
            raw = base64.urlsafe_b64decode(token.encode("ascii"))
        except (ValueError, binascii.Error, UnicodeEncodeError) as exc:
            raise SecurityError("Malformed encrypted token encoding.") from exc

        if len(raw) < self._MIN_TOKEN_BYTES:
            raise SecurityError("Encrypted token is truncated or corrupted.")

        nonce = raw[: self._NONCE_LEN]
        mac = raw[self._NONCE_LEN : self._NONCE_LEN + self._MAC_LEN]
        ciphertext = raw[self._NONCE_LEN + self._MAC_LEN :]

        expected_mac = hmac.new(self._master_key, nonce + ciphertext, hashlib.sha256).digest()
        if not hmac.compare_digest(mac, expected_mac):
            raise SecurityError("Data integrity check failed! Possible tampering detected.")

        keystream = self._derive_keystream(nonce, len(ciphertext))
        plaintext = bytes(a ^ b for a, b in zip(ciphertext, keystream))

        try:
            parsed = json.loads(plaintext.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SecurityError("Decrypted payload is not valid UTF-8 JSON.") from exc

        if not isinstance(parsed, dict):
            raise SecurityError("Decrypted client record must be a JSON object.")
        return parsed

    def purge_client_data(self, client_id: str) -> bool:
        """GDPR Right-to-be-Forgotten: Permanently removes client encrypted record."""
        if not isinstance(client_id, str) or not client_id.strip():
            raise ValueError("client_id must be a non-empty string")
        return self._encrypted_store.pop(client_id, None) is not None
