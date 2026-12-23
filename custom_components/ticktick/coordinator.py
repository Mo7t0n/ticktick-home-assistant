"""DataUpdateCoordinator for the TickTick component."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_MINUTES, DOMAIN
from .ticktick_api_python.models.project_with_tasks import ProjectWithTasks
from .ticktick_api_python.ticktick_api import (
    TickTickAPIClient,
    TickTickAuthError,
    TickTickError,
)

_LOGGER = logging.getLogger(__name__)

type TickTickConfigEntry = ConfigEntry[TickTickRuntimeData]


@dataclass
class TickTickRuntimeData:
    """Data kept for a loaded TickTick config entry."""

    client: TickTickAPIClient
    coordinator: TickTickCoordinator


class TickTickCoordinator(DataUpdateCoordinator[dict[str, ProjectWithTasks]]):
    """Fetch all open TickTick lists with their open tasks.

    The data is keyed by project (list) id. The list of projects itself is
    fetched on every update, so lists created, renamed or deleted in
    TickTick show up in Home Assistant without a restart.
    """

    config_entry: TickTickConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: TickTickConfigEntry,
        api: TickTickAPIClient,
    ) -> None:
        """Initialize the TickTick coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(
                minutes=entry.options.get(
                    CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL_MINUTES
                )
            ),
        )
        self.api = api

    async def _async_update_data(self) -> dict[str, ProjectWithTasks]:
        """Fetch projects with tasks from the TickTick API."""
        try:
            projects = await self.api.get_projects()
            projects_with_tasks = await asyncio.gather(
                *(self.api.get_project_with_tasks(project.id) for project in projects)
            )
        except TickTickAuthError as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="auth_failed"
            ) from err
        except TickTickError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err

        # /project/{id}/data returns the project itself too, but the entry
        # from the project list is the one that reliably carries all fields
        # (kind, color, ...), so that one is kept.
        result: dict[str, ProjectWithTasks] = {}
        for project, project_with_tasks in zip(
            projects, projects_with_tasks, strict=True
        ):
            project_with_tasks.project = project
            result[project.id] = project_with_tasks
        return result
