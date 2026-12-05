"""Phase 6: Master Bias (SITT has no AI, no alerts and no per-user data)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

import pytest

from chartnexus.contexts.sitt.domain.config import BiasConfig
from chartnexus.contexts.sitt.domain.engines.bias import compute_bias, label_for, structure_lean
from chartnexus.contexts.sitt.domain.result import ModuleResult

pytestmark = pytest.mark.unit

DAY = date(2026, 12, 7)
#: Monday 7 Dec, 08:55 IST.
MORNING = datetime(2026, 12, 7, 3, 25, tzinfo=UTC)
#: Monday 7 Dec, 09:20 IST.
OPENED = datetime(2026, 12, 7, 3, 50, tzinfo=UTC)
CFG = BiasConfig()


def module(name: str, score: float | None, **payload: Any) -> ModuleResult:
    return ModuleResult(
        module=name,
        trade_date=DAY,
        run_slot="t",
        underlying="NIFTY",
        score=score,
        label=name.upper(),
        confidence=1.0 if score is not None else 0.0,
        stale=score is None and name != "structure",
        data_ts=None,
        payload=payload,
    )


STRUCTURE = module(
    "structure",
    None,
    cpr={"tc": 25_800.0, "bc": 25_760.0, "p": 25_780.0},
    profile={"vah": 25_820.0, "val": 25_700.0, "poc": 25_760.0},
)


# -- Master Bias -----------------------------------------------------------------


def test_bias_labels() -> None:
    assert [label_for(s, CFG) for s in (60, 50, 20, 0, -15, -49, -50)] == [
        "STRONG BULL",
        "STRONG BULL",
        "MILD BULL",
        "NEUTRAL",
        "MILD BEAR",
        "MILD BEAR",
        "STRONG BEAR",
    ]


def test_structure_leans_by_the_expected_open() -> None:
    assert structure_lean(STRUCTURE, 25_850.0, CFG) == 100.0  # above CPR and value
    assert structure_lean(STRUCTURE, 25_810.0, CFG) == 50.0  # above CPR, inside value
    assert structure_lean(STRUCTURE, 25_650.0, CFG) == -100.0
    assert structure_lean(STRUCTURE, None, CFG) is None


def test_bias_renormalises_without_stale_modules_and_scores_confidence() -> None:
    modules = [
        module("gamma", 40.0),
        module("gap", 20.0),
        module("macro", None),  # stale: dropped, -1
        STRUCTURE,
        module("flow", -10.0),
        module("global", -30.0),
        module("events", 0.0, risk="HIGH"),  # -2
        module("daytype", 0.0, sample=120),
    ]
    result = compute_bias(
        underlying="NIFTY",
        modules=modules,
        expected_open=25_850.0,
        expiry_day=False,
        trade_date=DAY,
        run_slot="t",
        config=CFG,
    )
    # Weights without macro: gamma .25, gap .2, structure .15, flow .1, global .1 (sum .8).
    expected = (0.25 * 40 + 0.2 * 20 + 0.15 * 100 + 0.1 * -10 + 0.1 * -30) / 0.8
    assert result.score == pytest.approx(round(expected, 1))
    assert result.payload["dropped"] == ["macro"]
    # 10 - 2 (HIGH event risk) - 1 (stale macro); two disagreeing modules is not "more than 2".
    assert result.payload["confidence"] == 7
    assert result.payload["label"] == "MILD BULL"


def test_expiry_weights_gamma_more() -> None:
    modules = [module("gamma", 100.0), module("gap", -100.0)]
    normal = compute_bias(
        underlying="NIFTY",
        modules=modules,
        expected_open=None,
        expiry_day=False,
        trade_date=DAY,
        run_slot="t",
        config=CFG,
    )
    expiry = compute_bias(
        underlying="NIFTY",
        modules=modules,
        expected_open=None,
        expiry_day=True,
        trade_date=DAY,
        run_slot="t",
        config=CFG,
    )
    assert normal.score == pytest.approx(round((25 - 20) / 0.45, 1))
    assert expiry.score == pytest.approx(round((35 - 15) / 0.5, 1))


def test_bias_with_nothing_scored_is_stale() -> None:
    result = compute_bias(
        underlying="NIFTY",
        modules=[module("gamma", None)],
        expected_open=None,
        expiry_day=False,
        trade_date=DAY,
        run_slot="t",
        config=CFG,
    )
    assert result.stale is True
