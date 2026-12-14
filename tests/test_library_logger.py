"""Library log lines name their appliance."""

from __future__ import annotations

from types import SimpleNamespace

from custom_components.homeconnect_ws.coordinator import _library_logger
from custom_components.homeconnect_ws.log_redact import Redactor


def _entry(vib: str | None, entry_id: str) -> SimpleNamespace:
    info = {"vib": vib} if vib else {}
    return SimpleNamespace(entry_id=entry_id, data={"description": {"info": info}})


def test_logger_names_model_and_entry() -> None:
    """The label is the model plus the end of the entry id."""
    # Made-up entry id, only its last six characters matter.
    logger = _library_logger(_entry("EX851LYV5E", "01TESTENTRY000000000ABC123"))
    assert logger.name == "homeconnect_websocket.EX851LYV5E_abc123"
    assert logger.getChild("socket").parent is logger


def test_logger_without_model() -> None:
    """A profile without a model still gets a label."""
    assert _library_logger(_entry(None, "ABCDEF123456")).name == (
        "homeconnect_websocket.Appliance_123456"
    )


def test_redaction_keeps_the_label() -> None:
    """The export leaves the label readable."""
    line = "[homeconnect_websocket.EX851LYV5E_abc123.socket] Socket closed with code 1000"
    assert Redactor()(line) == line
