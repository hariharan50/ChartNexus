"""Direct-signal mode for Hella, and the stream's user-facing error messages."""

from __future__ import annotations

import pytest

from chartnexus.bootstrap.settings import LLMSettings
from chartnexus.contexts.copilot.api.router import _error_message
from chartnexus.contexts.copilot.domain import persona, skills
from chartnexus.shared_kernel.domain.errors import UpstreamError

pytestmark = pytest.mark.unit


def test_default_persona_keeps_the_educational_framing() -> None:
    text = persona.base()
    assert "illustrative" in text
    assert "not investment advice" in text
    assert "Direct-signal mode" not in text


def test_direct_persona_drops_the_softening() -> None:
    text = persona.base(direct_signals=True)
    assert "Direct-signal mode is on" in text
    assert "not investment advice" not in text
    assert "Frame the specific numbers as illustrative" not in text
    # Still grounded and still allowed to stand aside.
    assert "NO TRADE" in text
    assert "Ground every number in a tool result" in text


def test_compose_system_threads_the_mode() -> None:
    ids = ["trade_setup_risk"]
    direct = persona.compose_system(
        skills.titles_for(ids), skills.instructions_block(ids), direct_signals=True
    )
    assert "Direct-signal mode is on" in direct
    assert "premium_entry" in direct


def test_direct_signals_are_off_by_default() -> None:
    assert LLMSettings().agent_direct_signals is False


def test_trade_setup_uses_the_new_tools() -> None:
    tools = skills.tools_for(["trade_setup_risk"])
    assert {skills.GET_OI_CHANGE, skills.GET_VOLATILITY} <= tools
    assert skills.GET_OI_CHANGE in skills.tools_for(["oi_options_flow"])


class _BrokerError(UpstreamError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__("kite", message)
        self.code = code


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (_BrokerError("broker_rejected", "Zerodha rejected this session."), "session has expired"),
        (_BrokerError("broker_rejected", "Insufficient permissions"), "rejected the request"),
        (_BrokerError("broker_unavailable", "The broker is not responding."), "isn't responding"),
        (TimeoutError(), "took too long"),
        (RuntimeError("Your credit balance is too low"), "run out of credits"),
        (RuntimeError("invalid x-api-key"), "looks invalid"),
        (RuntimeError("boom"), "couldn't answer"),
    ],
)
def test_error_messages(exc: Exception, expected: str) -> None:
    assert expected in _error_message(exc)
