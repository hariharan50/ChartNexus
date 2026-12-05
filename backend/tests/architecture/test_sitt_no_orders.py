"""SITT reads market data and nothing else (ADR 0003).

The owner chose to drop the Discipline Guard rather than give SITT any view of
the broker account. This keeps it that way: no order, trade, position,
holding, margin or GTT path, and no order verb, may be spelled anywhere in the
SITT context, its adapters, its runtime or its entrypoint.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests.architecture.conftest import SRC

pytestmark = pytest.mark.architecture

SITT_PATHS = (
    SRC / "contexts" / "sitt",
    SRC / "infrastructure" / "sitt",
    SRC / "entrypoints" / "sitt_runtime.py",
    SRC / "entrypoints" / "main_sitt.py",
)

FORBIDDEN = re.compile(
    r"/orders|/portfolio|/positions|/holdings|/margins|/gtt|/trades"
    r"|place_order|modify_order|cancel_order|place_gtt|convert_position"
    r"|get_orders|get_positions|get_holdings|orderbook|tradebook",
    re.IGNORECASE,
)


def _files() -> list[Path]:
    found: list[Path] = []
    for path in SITT_PATHS:
        if path.is_file():
            found.append(path)
        elif path.is_dir():
            found.extend(sorted(path.rglob("*.py")))
    return found


def test_the_sitt_code_exists() -> None:
    # Guards the guard: a moved folder would make the check below vacuous.
    assert all(path.exists() for path in SITT_PATHS)
    assert len(_files()) > 5


def test_sitt_has_no_order_or_account_paths() -> None:
    violations = [
        f"{path.relative_to(SRC).as_posix()}:{number}: {line.strip()}"
        for path in _files()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
        if FORBIDDEN.search(line)
    ]
    if violations:
        listing = "\n  ".join(violations)
        pytest.fail(f"SITT is market-data only; found:\n  {listing}", pytrace=False)
