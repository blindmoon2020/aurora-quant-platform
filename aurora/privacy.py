"""Customer data protection: redaction, HMAC pseudonymisation, and hash-chained audit log."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import hmac
import os
import re
from typing import Dict, List, Optional, Sequence

CLASSES = ("public", "internal", "confidential", "personal")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<!\d)(?:\+98|0)?9\d{9}(?!\d)|(?<!\d)\+\d{10,14}(?!\d)")
_NATIONAL_ID = re.compile(r"(?<!\d)\d{10}(?!\d)")
_LONG_NUMBER = re.compile(r"(?<!\d)(?:\d[ -]?){12,19}(?!\d)")
_MASK = "***"


def luhn(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    if len(digits) < 12:
        return False
    checksum = 0
    parity = len(digits) % 2
    for i, d in enumerate(digits):
        if i % 2 == parity:
            d *= 2
            if d > 9:
                d -= 9
        checksum += d
    return checksum % 10 == 0


def iran_national_id_valid(code: str) -> bool:
    """Official 10-digit Iranian national ID checksum."""
    digits = [c for c in str(code) if c.isdigit()]
    if len(digits) != 10:
        return False
    if len(set(digits)) == 1:
        return False
    total = sum(int(digits[i]) * (10 - i) for i in range(9))
    remainder = total % 11
    check = int(digits[9])
    return check == remainder if remainder < 2 else check == 11 - remainder


def redact_pii(text: Optional[str]) -> str:
    """Mask personal identifiers in free text."""
    if not text:
        return ""
    out = _EMAIL.sub(_MASK, str(text))
    out = _PHONE.sub(_MASK, out)
    out = _NATIONAL_ID.sub(
        lambda m: _MASK if iran_national_id_valid(m.group(0)) else m.group(0),
        out,
    )

    def _maybe_card(m: re.Match[str]) -> str:
        digits = "".join(ch for ch in m.group(0) if ch.isdigit())
        return _MASK if luhn(digits) else m.group(0)

    return _LONG_NUMBER.sub(_maybe_card, out)


# Backward-compatible alias
redact = redact_pii


def _key() -> bytes:
    secret = os.environ.get("AURORA_PSEUDONYM_KEY", "").strip()
    if not secret:
        raise RuntimeError(
            "AURORA_PSEUDONYM_KEY is not set: refusing to store "
            "identifiers without a key outside the data"
        )
    return secret.encode("utf-8")


def pseudonym(value: str, namespace: str = "default") -> str:
    """Stable, irreversible HMAC-SHA256 token."""
    mac = hmac.new(
        _key(),
        f"{namespace}:{value}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{namespace}_{mac[:24]}"


@dataclass(frozen=True)
class Field:
    name: str
    classification: str

    def __post_init__(self) -> None:
        if self.classification not in CLASSES:
            raise ValueError(f"{self.name}: unknown classification {self.classification!r}")


def safe_export(
    rows: Sequence[Dict[str, str]],
    schema: Sequence[Field],
    allow: Sequence[str] = ("public", "internal"),
) -> List[Dict[str, str]]:
    """Project rows to allowed classifications only."""
    allowed = {f.name for f in schema if f.classification in allow}
    return [{k: v for k, v in row.items() if k in allowed} for row in rows]


@dataclass
class AuditLog:
    """Append-only, hash-chained audit trail."""

    salt: str = "aurora"
    entries: List[dict] = field(default_factory=list)

    def append(self, event: str, payload: str) -> dict:
        prev = self.entries[-1]["hash"] if self.entries else "genesis"
        sanitized = redact_pii(payload)
        body = f"{self.salt}|{prev}|{event}|{sanitized}"
        entry = {
            "n": len(self.entries),
            "event": event,
            "payload": sanitized,
            "prev": prev,
            "hash": hashlib.sha256(body.encode("utf-8")).hexdigest(),
        }
        self.entries.append(entry)
        return entry

    def verify_chain(self) -> Optional[int]:
        """Return None when intact, otherwise the index of the first broken entry."""
        prev = "genesis"
        for i, e in enumerate(self.entries):
            expected_body = f"{self.salt}|{prev}|{e['event']}|{e['payload']}"
            expected_hash = hashlib.sha256(expected_body.encode("utf-8")).hexdigest()
            if expected_hash != e["hash"] or e["prev"] != prev:
                return i
            prev = e["hash"]
        return None
