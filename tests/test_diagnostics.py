"""Tests for TickTick diagnostics."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator


async def test_diagnostics(
    hass: HomeAssistant,
    hass_client: ClientSessionGenerator,
    init_integration: MockConfigEntry,
) -> None:
    """Diagnostics contain no token, list names or task contents."""
    result = await get_diagnostics_for_config_entry(hass, hass_client, init_integration)
    assert result["entry"]["data"]["token"] == "**REDACTED**"
    assert result["lists"] == [
        {
            "kind": "TASK",
            "view_mode": "list",
            "permission": "write",
            "open_items": 2,
            "items_with_checklist": 1,
        },
        {
            "kind": "NOTE",
            "view_mode": "list",
            "permission": "write",
            "open_items": 1,
            "items_with_checklist": 0,
        },
    ]
    text = str(result)
    for secret in ("mock-access-token", "Einkauf", "Milch"):
        assert secret not in text
