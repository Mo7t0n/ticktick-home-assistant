"""Tests for the TickTick actions."""

from __future__ import annotations

import json

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ticktick.const import DOMAIN

from .conftest import API, PROJECTS, TASK_LIST_ID, TASKS


async def test_get_projects(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """get_projects returns the lists."""
    result = await hass.services.async_call(
        DOMAIN, "get_projects", {}, blocking=True, return_response=True
    )
    assert [p["name"] for p in result["data"]] == [p["name"] for p in PROJECTS]


async def test_create_task(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """create_task sends the fields with the time zone applied."""
    aioclient_mock.post(f"{API}/task", json={"id": "new"})
    result = await hass.services.async_call(
        DOMAIN,
        "create_task",
        {
            "projectId": TASK_LIST_ID,
            "title": "Butter",
            "dueDate": "2026-12-24 18:00:00",
            "timeZone": "Europe/Berlin",
            "priority": "high",
            "tags": "laden",
        },
        blocking=True,
        return_response=True,
    )
    assert result == {"data": {"id": "new"}}
    _, _, data, _ = aioclient_mock.mock_calls[-1]
    body = json.loads(data)
    assert body["dueDate"] == "2026-12-24T18:00:00+0100"
    assert body["priority"] == 5
    assert body["tags"] == ["laden"]


async def test_update_task_clears_tags(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """update_task only changes the fields given, an empty tag list clears tags."""
    aioclient_mock.get(
        f"{API}/project/{TASK_LIST_ID}/task/task1", json=TASKS[TASK_LIST_ID][0]
    )
    aioclient_mock.post(f"{API}/task/task1", json={"id": "task1"})
    await hass.services.async_call(
        DOMAIN,
        "update_task",
        {"projectId": TASK_LIST_ID, "taskId": "task1", "tags": []},
        blocking=True,
    )
    _, _, data, _ = aioclient_mock.mock_calls[-1]
    body = json.loads(data)
    assert body["tags"] == []
    assert body["title"] == "Milch"


async def test_complete_subtask(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """complete_subtask marks the checklist item as completed."""
    aioclient_mock.get(
        f"{API}/project/{TASK_LIST_ID}/task/task2", json=TASKS[TASK_LIST_ID][1]
    )
    aioclient_mock.post(f"{API}/task/task2", json={"id": "task2"})
    await hass.services.async_call(
        DOMAIN,
        "complete_subtask",
        {"projectId": TASK_LIST_ID, "taskId": "task2", "itemId": "item1"},
        blocking=True,
    )
    _, _, data, _ = aioclient_mock.mock_calls[-1]
    assert json.loads(data)["items"][0]["status"] == 1


async def test_complete_task_error(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker,
) -> None:
    """A failed call raises instead of looking successful."""
    aioclient_mock.post(
        f"{API}/project/{TASK_LIST_ID}/task/task1/complete", status=500, text="x"
    )
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(
            DOMAIN,
            "complete_task",
            {"projectId": TASK_LIST_ID, "taskId": "task1"},
            blocking=True,
        )
    assert err.value.translation_key == "service_failed"


async def test_invalid_date(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """A badly formatted date is a validation error."""
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            "create_task",
            {"projectId": TASK_LIST_ID, "title": "x", "dueDate": "tomorrow"},
            blocking=True,
            return_response=True,
        )
    assert err.value.translation_key == "invalid_date"


async def test_not_loaded(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Actions explain that no account is loaded."""
    await hass.config_entries.async_unload(init_integration.entry_id)
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN, "get_projects", {}, blocking=True, return_response=True
        )
    assert err.value.translation_key == "not_loaded"


async def test_unknown_entry(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """An unknown config_entry_id is reported."""
    with pytest.raises(ServiceValidationError) as err:
        await hass.services.async_call(
            DOMAIN,
            "get_projects",
            {"config_entry_id": "nope"},
            blocking=True,
            return_response=True,
        )
    assert err.value.translation_key == "entry_not_found"
