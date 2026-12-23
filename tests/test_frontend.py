"""Tests for registering the bundled dashboard card."""

from __future__ import annotations

from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.ticktick import CARD_JS_URL, register_frontend_card


async def test_card_registered_as_lovelace_resource(hass: HomeAssistant) -> None:
    """The card is added to the dashboard resources, versioned by file date."""
    assert await async_setup_component(hass, "http", {})
    assert await async_setup_component(hass, "lovelace", {})
    await register_frontend_card(hass)

    resources = hass.data[LOVELACE_DATA].resources
    urls = [item["url"] for item in resources.async_items()]
    assert len(urls) == 1
    assert urls[0].startswith(f"{CARD_JS_URL}?v=")
