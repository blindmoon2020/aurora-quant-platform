"""Written contract for the core public surface so silent removals are caught."""

from __future__ import annotations

import importlib
import inspect
import json
from pathlib import Path
import sys
from typing import Dict, List, Optional, Tuple

CONTRACT_PATH = Path(__file__).resolve().parent.parent / "docs" / "core_contract.json"

CORE_MODULES: Tuple[str, ...] = (
    "aurora.core.types",
    "aurora.execution.paper_book",
    "aurora.execution.manual_bridge",
    "aurora.execution.fill_capture",
    "aurora.execution.reconcile",
    "aurora.execution.impact",
    "aurora.portfolio.guard",
    "aurora.portfolio.overlay",
    "aurora.portfolio.brakes",
    "aurora.portfolio.scenarios",
    "aurora.portfolio.risk_budget",
    "aurora.portfolio.turnover",
    "aurora.strategies.cross_asset",
    "aurora.privacy",
    "aurora.security",
    "aurora.calibration",
)


class ContractError(RuntimeError):
    """Raised when a core module cannot be imported or its contract is invalid."""


def _signature(obj: object) -> str:
    try:
        return str(inspect.signature(obj))
    except (TypeError, ValueError):
        return "(?)"


def snapshot(
    modules: Optional[Tuple[str, ...]] = None,
    strict_imports: bool = True,
) -> Dict[str, Dict[str, str]]:
    """Capture public functions and classes of every core module."""
    target_modules = modules if modules is not None else CORE_MODULES
    out: Dict[str, Dict[str, str]] = {}
    import_errors: List[str] = []

    for name in target_modules:
        try:
            module = importlib.import_module(name)
        except Exception as exc:
            import_errors.append(f"{name}: {exc}")
            if strict_imports:
                continue
            out[name] = {}
            continue

        surface: Dict[str, str] = {}
        for attr in dir(module):
            if attr.startswith("_"):
                continue
            obj = getattr(module, attr)
            if inspect.isfunction(obj) and getattr(obj, "__module__", "") == module.__name__:
                surface[attr] = _signature(obj)
            elif inspect.isclass(obj) and getattr(obj, "__module__", "") == module.__name__:
                surface[attr] = "class"
        out[name] = surface

    if strict_imports and import_errors:
        raise ContractError("Failed to import core modules:\n - " + "\n - ".join(import_errors))

    return out


def verify(
    current: Dict[str, Dict[str, str]],
    contract: Dict[str, Dict[str, str]],
) -> Tuple[List[str], List[str]]:
    """Return (missing, changed). Additions are allowed."""
    missing: List[str] = []
    changed: List[str] = []
    for module, names in contract.items():
        if module not in current:
            missing.append(f"{module} (whole module)")
            continue
        for name, sig in names.items():
            if name not in current[module]:
                missing.append(f"{module}.{name}")
            elif sig != "class" and current[module][name] != sig:
                changed.append(f"{module}.{name}: {sig} -> {current[module][name]}")
    return missing, changed


def load(path: Optional[Path] = None) -> Dict[str, Dict[str, str]]:
    file = Path(path) if path is not None else CONTRACT_PATH
    data = json.loads(file.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ContractError("Core contract JSON must be an object mapping module -> members.")
    return data


def write(
    path: Optional[Path] = None,
    modules: Optional[Tuple[str, ...]] = None,
) -> Dict[str, Dict[str, str]]:
    """Regenerate and commit the contract file deliberately."""
    file = Path(path) if path is not None else CONTRACT_PATH
    snap = snapshot(modules=modules, strict_imports=True)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(
        json.dumps(snap, indent=1, ensure_ascii=False, sort_keys=True),
        encoding="utf-8",
    )
    return snap


def check(path: Optional[Path] = None) -> Tuple[bool, str]:
    file = Path(path) if path is not None else CONTRACT_PATH
    if not file.exists():
        return False, "core contract missing: run core_contract.write() and commit it"
    try:
        expected = load(file)
        actual = snapshot(modules=tuple(expected.keys()), strict_imports=True)
    except ContractError as exc:
        return False, str(exc)

    missing, changed = verify(actual, expected)
    if missing or changed:
        parts: List[str] = []
        if missing:
            parts.append("حذف‌شده: " + "، ".join(missing))
        if changed:
            parts.append("امضای تغییرکرده: " + "، ".join(changed))
        return False, "؛ ".join(parts)
    protected_count = sum(len(v) for v in expected.values())
    return True, f"قرارداد هسته سالم: {protected_count} عضو محافظت‌شده"


if __name__ == "__main__":
    if "--write" in sys.argv:
        write()
        print("core contract written")
        raise SystemExit(0)
    ok, message = check()
    print(("OK  " if ok else "FAIL") + " " + message)
    raise SystemExit(0 if ok else 1)
