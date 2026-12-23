"""Fixtures for the TickTick tests."""

from __future__ import annotations

import time
from collections.abc import Generator
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.components.application_credentials import (
    ClientCredential,
    async_import_client_credential,
)
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ticktick.const import DOMAIN

CLIENT_ID = "client-id"
CLIENT_SECRET = "client-secret"
API = "https://api.ticktick.com/open/v1"

TASK_LIST_ID = "tasklist0000000000000001"
NOTE_LIST_ID = "notelist0000000000000001"


def project(project_id: str, name: str, kind: str = "TASK") -> dict[str, Any]:
    """Return a project as TickTick's API returns it."""
    return {
        "id": project_id,
        "name": name,
        "color": "#4772FA",
        "sortOrder": 0,
        "closed": False,
        "viewMode": "list",
        "permission": "write",
        "kind": kind,
    }


def task(task_id: str, project_id: str, title: str, **extra: Any) -> dict[str, Any]:
    """Return an open task as TickTick's API returns it."""
    return {
        "id": task_id,
        "projectId": project_id,
        "title": title,
        "content": "",
        "priority": 0,
        "status": 0,
        "sortOrder": 0,
        "tags": [],
        **extra,
    }


PROJECTS = [project(TASK_LIST_ID, "Einkauf"), project(NOTE_LIST_ID, "Notizen", "NOTE")]
TASKS = {
    TASK_LIST_ID: [
        task("task1", TASK_LIST_ID, "Milch", tags=["laden"]),
        task(
            "task2",
            TASK_LIST_ID,
            "Brot",
            items=[{"id": "item1", "title": "Vollkorn", "status": 0}],
        ),
    ],
    NOTE_LIST_ID: [task("note1", NOTE_LIST_ID, "Idee", kind="NOTE")],
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable custom integrations in all tests."""


@pytest.fixture(autouse=True)
def mock_frontend_card() -> Generator[None]:
    """Skip registering the dashboard card, it needs the full frontend."""
    with patch("custom_components.ticktick.register_frontend_card"):
        yield


@pytest.fixture
def expires_at() -> float:
    """Return when the stored token expires."""
    return time.time() + 3600


@pytest.fixture
def config_entry(expires_at: float) -> MockConfigEntry:
    """Return a TickTick config entry."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="TickTick",
        data={
            "auth_implementation": DOMAIN,
            "token": {
                "access_token": "mock-access-token",
                "refresh_token": "mock-refresh-token",
                "expires_in": 3600,
                "expires_at": expires_at,
                "token_type": "bearer",
                "scope": "tasks:read tasks:write",
            },
        },
    )


@pytest.fixture
async def setup_credentials(hass: HomeAssistant) -> None:
    """Set up application credentials."""
    assert await async_setup_component(hass, "application_credentials", {})
    await async_import_client_credential(
        hass, DOMAIN, ClientCredential(CLIENT_ID, CLIENT_SECRET), DOMAIN
    )


def mock_ticktick_api(
    aioclient_mock: AiohttpClientMocker,
    projects: list[dict[str, Any]] | None = None,
    tasks: dict[str, list[dict[str, Any]]] | None = None,
) -> None:
    """Answer the read endpoints the coordinator uses."""
    projects = PROJECTS if projects is None else projects
    tasks = TASKS if tasks is None else tasks
    aioclient_mock.get(f"{API}/project", json=projects)
    for proj in projects:
        aioclient_mock.get(
            f"{API}/project/{proj['id']}/data",
            json={"project": proj, "tasks": tasks.get(proj["id"], []), "columns": []},
        )


@pytest.fixture
def mock_api(aioclient_mock: AiohttpClientMocker) -> AiohttpClientMocker:
    """Mock TickTick's API with the default lists."""
    mock_ticktick_api(aioclient_mock)
    return aioclient_mock


@pytest.fixture
async def init_integration(
    hass: HomeAssistant,
    config_entry: MockConfigEntry,
    setup_credentials: None,
    mock_api: AiohttpClientMocker,
) -> MockConfigEntry:
    """Set up the TickTick integration."""
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry
