"""To-do list entities for TickTick task lists."""

from __future__ import annotations

import asyncio
import copy
from datetime import datetime

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import TickTickConfigEntry, TickTickCoordinator
from .entity import TickTickEntity
from .ticktick_api_python.models.project import Kind
from .ticktick_api_python.models.task import Task
from .ticktick_api_python.ticktick_api import TickTickError

# Writes go to TickTick one at a time.
PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TickTickConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up one to-do list per TickTick task list, including lists added later."""
    coordinator = entry.runtime_data.coordinator
    known: set[str] = set()

    @callback
    def _async_add_new_lists() -> None:
        if coordinator.last_update_success:
            # Lists deleted in TickTick lose their entities (see
            # _async_sync_devices); forget them so they come back if the
            # list is restored.
            known.intersection_update(coordinator.data or {})
        new_ids = {
            project_id
            for project_id, project_with_tasks in (coordinator.data or {}).items()
            if project_with_tasks.project.kind in (Kind.TASK, None)
        } - known
        if not new_ids:
            return
        known.update(new_ids)
        async_add_entities(
            TickTickTodoListEntity(coordinator, project_id) for project_id in new_ids
        )

    _async_add_new_lists()
    entry.async_on_unload(coordinator.async_add_listener(_async_add_new_lists))


def _format_date_for_comparison(date_value) -> str:
    """Format a date value for comparison, handling different types."""
    if date_value is None:
        return ""
    if isinstance(date_value, datetime):
        # Convert datetime to string in a consistent format
        return date_value.isoformat()
    if isinstance(date_value, str):
        return date_value.strip()
    # For any other type, convert to string
    return str(date_value).strip()


def _map_task(
    item: TodoItem, projectId: str, api_task: Task | None = None
) -> tuple[Task, bool]:
    """Convert a TodoItem to Task."""
    modified = False
    if api_task:
        # Work on a copy, the original belongs to the coordinator's data and
        # must stay as TickTick reported it if the write fails.
        api_task = copy.copy(api_task)
        if (item.summary or "").strip() != (api_task.title or "").strip():
            api_task.title = item.summary
            modified = True
        if (item.description or "").strip() != (api_task.content or "").strip():
            api_task.content = item.description
            modified = True

        # Handle due date comparison with proper type checking
        item_due_str = _format_date_for_comparison(item.due)
        api_due_str = _format_date_for_comparison(api_task.dueDate)

        if item_due_str != api_due_str:
            api_task.dueDate = item.due
            modified = True

        return api_task, modified
    return Task(
        projectId=projectId,
        title=item.summary,
        content=item.description,
        dueDate=item.due,
    ), modified


class TickTickTodoListEntity(TickTickEntity, TodoListEntity):
    """A TickTick task list as a to-do list."""

    _attr_translation_key = "task_list"
    _attr_supported_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM
        | TodoListEntityFeature.UPDATE_TODO_ITEM
        | TodoListEntityFeature.DELETE_TODO_ITEM
        | TodoListEntityFeature.SET_DUE_DATE_ON_ITEM
        | TodoListEntityFeature.SET_DUE_DATETIME_ON_ITEM
        | TodoListEntityFeature.SET_DESCRIPTION_ON_ITEM
    )

    def __init__(self, coordinator: TickTickCoordinator, project_id: str) -> None:
        """Initialize TickTickTodoListEntity."""
        super().__init__(coordinator, project_id)
        # Unchanged from earlier versions, so existing entities keep their
        # entity IDs.
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}-{project_id}"

    @property
    def todo_items(self) -> list[TodoItem] | None:
        """Return the open tasks of the list, newest first."""
        if (project_with_tasks := self.project_with_tasks) is None:
            return None
        return [
            TodoItem(
                uid=task.id,
                summary=task.title,
                # TickTick only returns open tasks, completed ones are
                # filtered out before they get here.
                status=TodoItemStatus.COMPLETED
                if task.status
                else TodoItemStatus.NEEDS_ACTION,
                due=task.dueDate,
                description=task.content or None,  # Don't use empty string
            )
            for task in reversed(project_with_tasks.tasks or [])
        ]

    def _find_task(self, uid: str | None) -> Task | None:
        project_with_tasks = self.project_with_tasks
        if project_with_tasks is None:
            return None
        return next(
            (task for task in project_with_tasks.tasks or [] if task.id == uid), None
        )

    async def async_create_todo_item(self, item: TodoItem) -> None:
        """Create a To-do item."""
        if item.status != TodoItemStatus.NEEDS_ACTION:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="create_completed"
            )
        mapped_task, _ = _map_task(item, self._project_id)
        try:
            await self.coordinator.api.create_task(mapped_task, returnAsJson=True)
        except TickTickError as err:
            raise _write_error(err) from err
        await self.coordinator.async_refresh()

    async def async_update_todo_item(self, item: TodoItem) -> None:
        """Update a To-do item."""
        api_task = self._find_task(item.uid)
        try:
            if item.status == TodoItemStatus.COMPLETED and (
                api_task is None or not api_task.status
            ):
                # Completing is its own endpoint in TickTick. Reopening a
                # completed task isn't possible through TickTick's API, and
                # completed tasks aren't listed here anyway.
                await self.coordinator.api.complete_task(
                    projectId=self._project_id, taskId=item.uid
                )
            else:
                mapped_task, is_modified = _map_task(item, self._project_id, api_task)
                if is_modified:
                    await self.coordinator.api.update_task(
                        mapped_task, returnAsJson=True
                    )
        except TickTickError as err:
            raise _write_error(err) from err
        await self.coordinator.async_refresh()

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        """Delete To-do items."""
        try:
            await asyncio.gather(
                *(
                    self.coordinator.api.delete_task(
                        projectId=self._project_id, taskId=uid
                    )
                    for uid in uids
                )
            )
        except TickTickError as err:
            raise _write_error(err) from err
        await self.coordinator.async_refresh()


def _write_error(err: TickTickError) -> HomeAssistantError:
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="service_failed",
        translation_placeholders={"error": str(err)},
    )
