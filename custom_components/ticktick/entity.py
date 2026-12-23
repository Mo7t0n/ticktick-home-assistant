"""Base entity for TickTick."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TickTickCoordinator
from .ticktick_api_python.models.project import Kind
from .ticktick_api_python.models.project_with_tasks import ProjectWithTasks


class TickTickEntity(CoordinatorEntity[TickTickCoordinator]):
    """An entity that belongs to one TickTick list.

    Every list is its own device. The entities take the device's name (the
    list's name), so their friendly names stay exactly the list name.
    """

    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, coordinator: TickTickCoordinator, project_id: str) -> None:
        """Initialize the entity."""
        super().__init__(coordinator)
        self._project_id = project_id
        project = coordinator.data[project_id].project
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, project_id)},
            name=project.name,
            manufacturer="TickTick",
            model="Note list" if project.kind == Kind.NOTE else "Task list",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def project_with_tasks(self) -> ProjectWithTasks | None:
        """Return this entity's list from the latest update."""
        return (self.coordinator.data or {}).get(self._project_id)

    @property
    def available(self) -> bool:
        """Return if the list could be fetched in the latest update."""
        return super().available and self.project_with_tasks is not None
