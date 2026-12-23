"""Tests for the TickTick sensor and to-do entities."""

from __future__ import annotations

import json

import pytest
from homeassistant.components.todo import DOMAIN as TODO_DOMAIN
from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from .conftest import API, TASK_LIST_ID, mock_ticktick_api


async def test_sensors(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Every list has a sensor with its items."""
    state = hass.states.get("sensor.einkauf")
    assert state.state == "2"
    assert state.attributes["project_id"] == TASK_LIST_ID
    assert state.attributes["project_kind"] == "TASK"
    assert [item["title"] for item in state.attributes["items"]] == ["Milch", "Brot"]
    assert state.attributes["items"][1]["items"][0]["title"] == "Vollkorn"

    note = hass.states.get("sensor.notizen")
    assert note.state == "1"
    assert note.attributes["project_kind"] == "NOTE"


async def test_todo_items(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Task lists are to-do lists."""
    assert hass.states.get("todo.einkauf").state == "2"
    result = await hass.services.async_call(
        TODO_DOMAIN,
        "get_items",
        {ATTR_ENTITY_ID: "todo.einkauf"},
        blocking=True,
        return_response=True,
    )
    assert [item["summary"] for item in result["todo.einkauf"]["items"]] == [
        "Brot",
        "Milch",
    ]


async def test_emptied_list(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """A list whose last task got completed shows no items."""
    aioclient_mock.clear_requests()
    mock_ticktick_api(aioclient_mock, tasks={})
    await init_integration.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("todo.einkauf").state == "0"
    assert hass.states.get("sensor.einkauf").state == "0"


async def test_unavailable_on_error(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Entities become unavailable when TickTick can't be reached."""
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{API}/project", status=500, text="down")
    await init_integration.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("todo.einkauf").state == STATE_UNAVAILABLE
    assert hass.states.get("sensor.einkauf").state == STATE_UNAVAILABLE


async def test_create_item(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Adding an item creates a task in the list."""
    aioclient_mock.post(f"{API}/task", json={"id": "new", "projectId": TASK_LIST_ID})
    await hass.services.async_call(
        TODO_DOMAIN,
        "add_item",
        {ATTR_ENTITY_ID: "todo.einkauf", "item": "Butter", "description": "irisch"},
        blocking=True,
    )
    method, url, data, _ = next(
        call for call in aioclient_mock.mock_calls if str(call[1]).endswith("/task")
    )
    body = json.loads(data)
    assert method == "POST"
    assert body["title"] == "Butter"
    assert body["content"] == "irisch"
    assert body["projectId"] == TASK_LIST_ID


async def test_complete_item(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Checking off an item completes the task in TickTick."""
    url = f"{API}/project/{TASK_LIST_ID}/task/task1/complete"
    aioclient_mock.post(url)
    await hass.services.async_call(
        TODO_DOMAIN,
        "update_item",
        {ATTR_ENTITY_ID: "todo.einkauf", "item": "task1", "status": "completed"},
        blocking=True,
    )
    assert any(str(call[1]) == url for call in aioclient_mock.mock_calls)


async def test_rename_item(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Renaming an item updates the task without touching the cached data."""
    url = f"{API}/task/task1"
    aioclient_mock.post(url, json={})
    await hass.services.async_call(
        TODO_DOMAIN,
        "update_item",
        {ATTR_ENTITY_ID: "todo.einkauf", "item": "task1", "rename": "Hafermilch"},
        blocking=True,
    )
    _, _, data, _ = next(c for c in aioclient_mock.mock_calls if str(c[1]) == url)
    assert json.loads(data)["title"] == "Hafermilch"
    assert json.loads(data)["tags"] == ["laden"]


async def test_delete_items(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """Removing items deletes the tasks."""
    for uid in ("task1", "task2"):
        aioclient_mock.delete(f"{API}/project/{TASK_LIST_ID}/task/{uid}")
    await hass.services.async_call(
        TODO_DOMAIN,
        "remove_item",
        {ATTR_ENTITY_ID: "todo.einkauf", "item": ["task1", "task2"]},
        blocking=True,
    )
    assert sum(1 for call in aioclient_mock.mock_calls if call[0] == "DELETE") == 2


async def test_write_error(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """A failed write is reported as an error."""
    aioclient_mock.post(f"{API}/task", status=500, text="boom")
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            TODO_DOMAIN,
            "add_item",
            {ATTR_ENTITY_ID: "todo.einkauf", "item": "Butter"},
            blocking=True,
        )
    assert err.value.translation_key == "service_failed"


async def test_create_completed_item_rejected(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Only open items can be created."""
    entity = hass.data["entity_components"][TODO_DOMAIN].get_entity("todo.einkauf")
    with pytest.raises(ServiceValidationError) as err:
        await entity.async_create_todo_item(
            TodoItem(summary="x", status=TodoItemStatus.COMPLETED)
        )
    assert err.value.translation_key == "create_completed"
