"""Diagnostics support for TickTick."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from .coordinator import TickTickConfigEntry

TO_REDACT = {"access_token", "refresh_token", "token", "auth_implementation"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: TickTickConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry.

    Only the shape of the data is included (how many lists, of which kind,
    with how many items), never list names or task contents.
    """
    coordinator = entry.runtime_data.coordinator
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "update_interval": str(coordinator.update_interval),
        },
        "lists": [
            {
                "kind": project_with_tasks.project.kind.value
                if project_with_tasks.project.kind
                else None,
                "view_mode": project_with_tasks.project.viewMode.value
                if project_with_tasks.project.viewMode
                else None,
                "permission": project_with_tasks.project.permission.value
                if project_with_tasks.project.permission
                else None,
                "open_items": len(project_with_tasks.tasks or []),
                "items_with_checklist": sum(
                    1 for task in project_with_tasks.tasks or [] if task.items
                ),
            }
            for project_with_tasks in (coordinator.data or {}).values()
        ],
    }
