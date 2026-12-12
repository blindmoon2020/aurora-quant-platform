"""Secret hygiene: the platform must be unable to leak a key, not merely careful."""

from __future__ import annotations

import os
import re
from typing import Iterable, List, Mapping, Optional

_KEY_SHAPED = re.compile(r"\b[A-Za-z0-9_\-]{28,}\b")
_KNOWN_PREFIXES = ("sk-", "pk_", "ghp_", "gho_", "github_pat_", "xoxb-", "AIza", "hf_")
_PREFIX_PATTERNS = tuple(re.compile(re.escape(p) + r"\S+") for p in _KNOWN_PREFIXES)
_ENV_NAMES = (
    "FRED_API_KEY",
    "TWELVEDATA_API_KEY",
    "FINNHUB_API_KEY",
    "FMP_API_KEY",
    "EODHD_API_KEY",
    "TIINGO_API_KEY",
    "ALPHAVANTAGE_API_KEY",
    "EIA_API_KEY",
    "GITHUB_ACCESS_TOKEN",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
)
MASK = "***REDACTED***"


def known_secrets(env: Optional[Mapping[str, str]] = None) -> List[str]:
    """The actual secret values this process holds, longest first."""
    source = os.environ if env is None else env
    values = [source.get(name, "") for name in _ENV_NAMES]
    return sorted({v for v in values if v and len(v) >= 8}, key=len, reverse=True)


def redact_secrets(
    text: Optional[str],
    secrets: Optional[Iterable[str]] = None,
    env: Optional[Mapping[str, str]] = None,
) -> str:
    """Mask every known secret value, known key prefix, and key-shaped token."""
    if text is None:
        return ""
    out = str(text)
    active_secrets = known_secrets(env=env) if secrets is None else list(secrets)
    for secret in active_secrets:
        if secret:
            out = out.replace(secret, MASK)
    for pat in _PREFIX_PATTERNS:
        out = pat.sub(MASK, out)
    out = _KEY_SHAPED.sub(MASK, out)
    return out


# Backward-compatible alias
redact = redact_secrets


def contains_secret(
    text: Optional[str],
    secrets: Optional[Iterable[str]] = None,
    env: Optional[Mapping[str, str]] = None,
) -> bool:
    if not text:
        return False
    s_text = str(text)
    active_secrets = known_secrets(env=env) if secrets is None else list(secrets)
    if any(s and s in s_text for s in active_secrets):
        return True
    if any(pat.search(s_text) for pat in _PREFIX_PATTERNS):
        return True
    return bool(_KEY_SHAPED.search(s_text))


def assert_safe(
    payload: str,
    what: str = "payload",
    secrets: Optional[Iterable[str]] = None,
    env: Optional[Mapping[str, str]] = None,
) -> str:
    """Refuse to publish payloads that still contain secret-like material."""
    if contains_secret(payload, secrets=secrets, env=env):
        raise PermissionError(
            f"{what} contains key-shaped material; refusing to publish it "
            f"(redact_secrets() first and inspect why a secret reached this point)"
        )
    return payload
