"""Sensors exposing TickTick lists and their items."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import TickTickConfigEntry, TickTickCoordinator
from .entity import TickTickEntity
from .ticktick_api_python.models.check_list_item import CheckListItem
from .ticktick_api_python.models.project import Kind
from .ticktick_api_python.models.task import Task

# Entities only read the coordinator's data, they never poll on their own.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TickTickConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up one sensor per TickTick list, including lists added later."""
    coordinator = entry.runtime_data.coordinator
    known: set[str] = set()

    @callback
    def _async_add_new_lists() -> None:
        if coordinator.last_update_success:
            # Lists deleted in TickTick lose their entities (see
            # _async_sync_devices); forget them so they come back if the
            # list is restored.
            known.intersection_update(coordinator.data or {})
        new_ids = set(coordinator.data or {}) - known
        if not new_ids:
            return
        known.update(new_ids)
        async_add_entities(
            TickTickListSensor(coordinator, project_id) for project_id in new_ids
        )

    _async_add_new_lists()
    entry.async_on_unload(coordinator.async_add_listener(_async_add_new_lists))


def _iso(value: datetime | str | None) -> str | None:
    """Format a date value as an ISO string, handling different source types."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _serialize_subitem(item: CheckListItem) -> dict[str, Any]:
    """Convert a checklist sub-item into a JSON-ready dict."""
    return {
        "id": item.id,
        "title": item.title,
        "status": "completed" if item.status else "open",
        "sort_order": item.sortOrder,
    }


def _serialize_task(task: Task) -> dict[str, Any]:
    """Convert a Task into a JSON-ready dict for use as a sensor attribute."""
    return {
        "id": task.id,
        "title": task.title,
        "content": task.content,
        "desc": task.desc,
        "due_date": _iso(task.dueDate),
        "start_date": _iso(task.startDate),
        "priority": task.priority.name if task.priority else None,
        "priority_value": task.priority.value if task.priority else 0,
        "status": "completed" if task.status else "open",
        "tags": list(task.tags) if task.tags else [],
        "kind": task.kind.value if task.kind else None,
        "sort_order": task.sortOrder,
        "items": [_serialize_subitem(i) for i in task.items] if task.items else [],
    }


class TickTickListSensor(TickTickEntity, SensorEntity):
    """A sensor exposing a TickTick list (task or note) and its items.

    The state is the number of open items, the items themselves are in the
    `items` attribute (used by the bundled dashboard card).
    """

    _attr_native_unit_of_measurement = "items"
    # The item list can get large and changes all the time, keeping it in
    # the recorder database only costs space.
    _unrecorded_attributes = frozenset({"items"})

    def __init__(self, coordinator: TickTickCoordinator, project_id: str) -> None:
        """Initialize TickTickListSensor."""
        super().__init__(coordinator, project_id)
        # Unchanged from earlier versions, so existing entities keep their
        # entity IDs and history.
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}-{project_id}-list"
        self._attr_translation_key = (
            "note_list"
            if coordinator.data[project_id].project.kind == Kind.NOTE
            else "task_list"
        )

    @property
    def native_value(self) -> int | None:
        """Return the number of open items in the list."""
        if (project_with_tasks := self.project_with_tasks) is None:
            return None
        return len(project_with_tasks.tasks or [])

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the list's metadata and items."""
        if (project_with_tasks := self.project_with_tasks) is None:
            return None
        project = project_with_tasks.project
        return {
            "project_id": project.id,
            "project_kind": project.kind.value if project.kind else Kind.TASK.value,
            "project_color": project.color,
            "items": [_serialize_task(task) for task in project_with_tasks.tasks or []],
        }
