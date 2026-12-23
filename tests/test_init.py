"""Tests for setting up TickTick."""

from __future__ import annotations

import time
from http import HTTPStatus

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ticktick.const import DOMAIN, OAUTH2_TOKEN

from .conftest import (
    API,
    NOTE_LIST_ID,
    PROJECTS,
    TASK_LIST_ID,
    TASKS,
    mock_ticktick_api,
    project,
)


async def test_setup_and_unload(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Test that the entry loads and unloads."""
    assert init_integration.state is ConfigEntryState.LOADED
    assert await hass.config_entries.async_unload(init_integration.entry_id)
    assert init_integration.state is ConfigEntryState.NOT_LOADED
    # Actions stay registered, they belong to the integration.
    assert hass.services.has_service(DOMAIN, "create_task")


async def test_devices_and_entities(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    entity_registry: er.EntityRegistry,
) -> None:
    """Every list is a device whose entities carry its name."""
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, TASK_LIST_ID), init_integration.entry_id
    )
    assert device is not None
    assert device.name == "Einkauf"
    assert device.entry_type is dr.DeviceEntryType.SERVICE

    entities = er.async_entries_for_device(entity_registry, device.id)
    assert {entity.domain for entity in entities} == {"sensor", "todo"}
    # Unique IDs are unchanged from earlier versions.
    assert entity_registry.async_get_entity_id(
        "todo", DOMAIN, f"{init_integration.entry_id}-{TASK_LIST_ID}"
    )
    assert entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{init_integration.entry_id}-{TASK_LIST_ID}-list"
    )
    # Note lists have no to-do entity.
    assert not entity_registry.async_get_entity_id(
        "todo", DOMAIN, f"{init_integration.entry_id}-{NOTE_LIST_ID}"
    )

    state = hass.states.get("todo.einkauf")
    assert state.attributes["friendly_name"] == "Einkauf"


@pytest.mark.parametrize(
    ("status", "expected_state"),
    [
        (HTTPStatus.UNAUTHORIZED, ConfigEntryState.SETUP_ERROR),
        (HTTPStatus.INTERNAL_SERVER_ERROR, ConfigEntryState.SETUP_RETRY),
    ],
)
async def test_setup_api_errors(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    setup_credentials: None,
    aioclient_mock: AiohttpClientMocker,
    status: HTTPStatus,
    expected_state: ConfigEntryState,
) -> None:
    """An auth error starts reauth, other errors retry."""
    aioclient_mock.get(f"{API}/project", status=status, text="error")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is expected_state

    flows = hass.config_entries.flow.async_progress()
    assert bool(flows) is (status == HTTPStatus.UNAUTHORIZED)
    if flows:
        assert flows[0]["context"]["source"] == "reauth"


async def test_setup_connection_error(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    setup_credentials: None,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """A timeout while fetching the lists retries setup."""
    aioclient_mock.get(f"{API}/project", exc=TimeoutError())
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


@pytest.mark.parametrize("expires_at", [time.time() - 3600])
async def test_expired_token_is_refreshed(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    setup_credentials: None,
    mock_api: AiohttpClientMocker,
) -> None:
    """An expired token is refreshed and the new one is used."""
    mock_api.post(
        OAUTH2_TOKEN,
        json={
            "access_token": "new-access-token",
            "refresh_token": "new-refresh-token",
            "expires_in": 3600,
            "token_type": "bearer",
        },
    )
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.LOADED
    assert config_entry.data["token"]["access_token"] == "new-access-token"
    _, _, _, headers = mock_api.mock_calls[-1]
    assert headers["Authorization"] == "Bearer new-access-token"


@pytest.mark.parametrize("expires_at", [time.time() - 3600])
async def test_refresh_rejected_starts_reauth(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    setup_credentials: None,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """A refused token refresh asks the user to sign in again."""
    aioclient_mock.post(OAUTH2_TOKEN, status=HTTPStatus.BAD_REQUEST)
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert [flow["context"]["source"] for flow in flows] == ["reauth"]


async def test_lists_added_renamed_and_removed(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
    device_registry: dr.DeviceRegistry,
) -> None:
    """New lists appear, renamed lists follow and deleted lists go away."""
    new_list = project("newlist00000000000000001", "Baumarkt")
    renamed = {**PROJECTS[0], "name": "Supermarkt"}
    aioclient_mock.clear_requests()
    mock_ticktick_api(aioclient_mock, projects=[renamed, new_list], tasks=TASKS)

    await init_integration.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get("todo.baumarkt") is not None
    assert (
        device_registry.async_get_device_by_identifier(
            (DOMAIN, TASK_LIST_ID), init_integration.entry_id
        ).name
        == "Supermarkt"
    )
    assert (
        device_registry.async_get_device_by_identifier(
            (DOMAIN, NOTE_LIST_ID), init_integration.entry_id
        )
        is None
    )
    assert hass.states.get("sensor.notizen") is None

    # A restored list comes back.
    aioclient_mock.clear_requests()
    mock_ticktick_api(aioclient_mock)
    await init_integration.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.notizen") is not None


async def test_remove_device(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    device_registry: dr.DeviceRegistry,
    hass_ws_client,
) -> None:
    """Only devices of lists that no longer exist can be removed by hand."""
    assert await async_setup_component(hass, "config", {})
    client = await hass_ws_client(hass)
    device = device_registry.async_get_device_by_identifier(
        (DOMAIN, TASK_LIST_ID), init_integration.entry_id
    )
    await client.send_json_auto_id(
        {
            "type": "config/device_registry/remove_config_entry",
            "config_entry_id": init_integration.entry_id,
            "device_id": device.id,
        }
    )
    response = await client.receive_json()
    assert not response["success"]

    stale = device_registry.async_get_or_create(
        config_entry_id=init_integration.entry_id,
        identifiers={(DOMAIN, "gone")},
    )
    await client.send_json_auto_id(
        {
            "type": "config/device_registry/remove_config_entry",
            "config_entry_id": init_integration.entry_id,
            "device_id": stale.id,
        }
    )
    response = await client.receive_json()
    assert response["success"]
