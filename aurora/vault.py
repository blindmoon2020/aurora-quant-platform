"""Customer data vault: four data classes with strict protection and minor-unit money."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
import os
from pathlib import Path
import stat
from typing import Any, Dict, List, Optional, Sequence

from aurora import asset_universe as au
from aurora.privacy import AuditLog, pseudonym
from aurora.security import redact_secrets

FIELD_POLICY: Dict[str, str] = {
    # bank
    "iban": "personal",
    "sheba": "personal",
    "account_number": "personal",
    "card_number": "personal",
    "bank_name": "confidential",
    # identity
    "national_id": "personal",
    "national_code": "personal",
    "passport": "personal",
    "email": "personal",
    "phone": "personal",
    "mobile": "personal",
    "address": "personal",
    "birth_date": "personal",
    "full_name": "personal",
    # portfolio and trades
    "customer_id": "personal",
    "holdings": "confidential",
    "positions": "confidential",
    "cost_basis": "confidential",
    "pnl": "confidential",
    "cash_balance": "confidential",
    "symbol": "internal",
    "quantity": "confidential",
    "price": "internal",
    "side": "internal",
    "ts": "internal",
    "ticket_id": "internal",
    # project data
    "source": "public",
    "dataset": "public",
    "revision": "public",
    "note": "internal",
}

PERSONAL = tuple(k for k, v in FIELD_POLICY.items() if v == "personal")
CONFIDENTIAL = tuple(k for k, v in FIELD_POLICY.items() if v == "confidential")


class VaultError(RuntimeError):
    """A write that would have stored personal data in the clear."""


def classify(field_name: str) -> str:
    """Unknown fields default to confidential."""
    return FIELD_POLICY.get(field_name, "confidential")


def protect(record: Dict[str, Any], namespace: str = "customer") -> Dict[str, Any]:
    """Return a copy safe to persist: personal identifiers replaced by stable tokens."""
    out: Dict[str, Any] = {}
    for k, v in record.items():
        cls = classify(k)
        if cls == "personal" and v not in (None, ""):
            try:
                out[k] = pseudonym(str(v), namespace=namespace)
            except RuntimeError as exc:
                raise VaultError(str(exc)) from exc
            out[f"{k}__redacted"] = True
        elif cls == "personal":
            out[k] = None
        else:
            out[k] = v
    return out


def aggregate_holdings(records: Sequence[Dict[str, Any]], by: str = "symbol") -> Dict[str, float]:
    """Exposure per instrument with no customer attached."""
    out: Dict[str, float] = {}
    for r in records:
        key = str(r.get(by, "?"))
        out[key] = out.get(key, 0.0) + float(r.get("quantity", 0) or 0)
    return out


@dataclass
class CustomerVault:
    """Append-only JSONL store for protected customer records."""

    path: Path
    log: AuditLog = field(default_factory=lambda: AuditLog(salt="customer-vault"))

    def __post_init__(self) -> None:
        self.path = Path(self.path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.touch()
            os.chmod(self.path, stat.S_IRUSR | stat.S_IWUSR)

    def write(self, event: str, record: Dict[str, Any]) -> Dict[str, Any]:
        safe = protect(record)
        line = redact_secrets(json.dumps(safe, ensure_ascii=False, sort_keys=True))
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        self.log.append(event, line)
        return safe

    def read_rows(self) -> List[Dict[str, Any]]:
        self.log.append("read", self.path.name)
        if not self.path.exists():
            return []
        rows: List[Dict[str, Any]] = []
        for idx, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), start=1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError as exc:
                    raise VaultError(f"Corrupted JSONL line {idx} in {self.path.name}") from exc
        return rows

    def public_view(self, allow: Sequence[str] = ("public", "internal")) -> List[Dict[str, Any]]:
        allowed = set(allow)
        return [{k: v for k, v in row.items() if classify(k) in allowed} for row in self.read_rows()]


MONEY_FIELDS = (
    "cash_balance",
    "cash",
    "fee",
    "fees",
    "commission",
    "cost_basis",
    "proceeds",
    "dividend",
    "deposit",
    "withdrawal",
)


def money(value: Any, decimals: int = 2) -> int:
    """Store money as integer minor units using exact decimal rounding."""
    if decimals < 0:
        raise ValueError("decimals must be non-negative")
    try:
        dec_val = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid monetary value: {value!r}") from exc
    if not dec_val.is_finite():
        raise ValueError("Monetary value must be finite")
    scale = Decimal(10) ** decimals
    return int((dec_val * scale).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def from_minor(units: int, decimals: int = 2) -> float:
    if decimals < 0:
        raise ValueError("decimals must be non-negative")
    return float(Decimal(int(units)) / (Decimal(10) ** decimals))


def protect_account(snapshot: Dict[str, Any], namespace: str = "account") -> Dict[str, Any]:
    """Protect identity fields and convert money fields to integer minor units."""
    out: Dict[str, Any] = {}
    for k, v in snapshot.items():
        if k in MONEY_FIELDS and v is not None:
            out[f"{k}_minor"] = money(v)
            continue
        cls = classify(k)
        if cls == "personal" and v not in (None, ""):
            try:
                out[k] = pseudonym(str(v), namespace=namespace)
            except RuntimeError as exc:
                raise VaultError(str(exc)) from exc
            out[f"{k}__redacted"] = True
        elif cls == "personal":
            out[k] = None
        else:
            out[k] = v

    gross = sum(from_minor(out.get(f, 0)) for f in ("proceeds_minor",))
    fees = from_minor(out.get("fee_minor", 0)) + from_minor(out.get("commission_minor", 0))
    if gross or fees:
        out["net_minor"] = money(gross - fees)
        out["cost_share_pct"] = round((fees / gross) * 100, 4) if gross else 0.0
    return out


def account_total(rows: Sequence[Dict[str, Any]], field_name: str = "cash_balance_minor") -> int:
    """Sum an integer minor-unit column across account rows."""
    return sum(int(r.get(field_name, 0) or 0) for r in rows)
