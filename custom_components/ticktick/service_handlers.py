"""Actions (services) of the TickTick integration."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import CONF_CONFIG_ENTRY_ID, DOMAIN, ITEM_ID, PROJECT_ID, TASK_ID
from .coordinator import TickTickConfigEntry
from .ticktick_api_python.models.check_list_item import TaskStatus
from .ticktick_api_python.models.task import Task, TaskPriority
from .ticktick_api_python.ticktick_api import TickTickAPIClient

_LOGGER = logging.getLogger(__name__)

type ClientGetter = Callable[[ServiceCall], TickTickAPIClient]
type ServiceHandler = Callable[[ServiceCall], Awaitable[dict[str, Any]]]

# Values are validated loosely on purpose: the handlers below already accept
# several shapes (a single tag or a list, a priority name or number, ...),
# and automations written for earlier versions must keep working.
_ENTRY = {vol.Optional(CONF_CONFIG_ENTRY_ID): cv.string}
_TASK_REF = {vol.Required(PROJECT_ID): cv.string, vol.Required(TASK_ID): cv.string}
_STRING_OR_NONE = vol.Any(None, cv.string)
_TASK_FIELDS = {
    vol.Optional("content"): _STRING_OR_NONE,
    vol.Optional("desc"): _STRING_OR_NONE,
    vol.Optional("isAllDay"): vol.Any(None, cv.boolean),
    vol.Optional("startDate"): vol.Any(None, datetime, cv.string),
    vol.Optional("dueDate"): vol.Any(None, datetime, cv.string),
    vol.Optional("timeZone"): _STRING_OR_NONE,
    vol.Optional("repeatFlag"): _STRING_OR_NONE,
    vol.Optional("reminders"): vol.Any(None, cv.string, [cv.string]),
    vol.Optional("priority"): vol.Any(None, int, cv.string),
    vol.Optional("sortOrder"): vol.Any(None, vol.Coerce(int)),
    vol.Optional("tags"): vol.Any(None, cv.string, [cv.string]),
}

SERVICE_SCHEMAS: dict[str, vol.Schema] = {
    "get_task": vol.Schema({**_ENTRY, **_TASK_REF}),
    "create_task": vol.Schema(
        {
            **_ENTRY,
            vol.Required(PROJECT_ID): cv.string,
            vol.Required("title"): cv.string,
            **_TASK_FIELDS,
        }
    ),
    "update_task": vol.Schema(
        {
            **_ENTRY,
            **_TASK_REF,
            vol.Optional("title"): cv.string,
            **_TASK_FIELDS,
        }
    ),
    "complete_task": vol.Schema({**_ENTRY, **_TASK_REF}),
    "delete_task": vol.Schema({**_ENTRY, **_TASK_REF}),
    "complete_subtask": vol.Schema(
        {**_ENTRY, **_TASK_REF, vol.Required(ITEM_ID): cv.string}
    ),
    "get_projects": vol.Schema(_ENTRY),
}


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the TickTick actions.

    They are registered once for the integration (not per config entry), so
    automations and scripts using them validate even while TickTick isn't
    loaded; calling one then raises a clear error instead.
    """

    def get_client(call: ServiceCall) -> TickTickAPIClient:
        return _async_get_entry(hass, call).runtime_data.client

    handlers: dict[str, tuple[ServiceHandler, SupportsResponse]] = {
        "get_task": (handle_get_task(get_client), SupportsResponse.ONLY),
        "create_task": (handle_create_task(get_client), SupportsResponse.ONLY),
        "complete_task": (handle_complete_task(get_client), SupportsResponse.OPTIONAL),
        "delete_task": (handle_delete_task(get_client), SupportsResponse.OPTIONAL),
        "complete_subtask": (
            handle_complete_subtask(get_client),
            SupportsResponse.OPTIONAL,
        ),
        "update_task": (handle_update_task(get_client), SupportsResponse.OPTIONAL),
        "get_projects": (handle_get_projects(get_client), SupportsResponse.ONLY),
    }
    for service, (handler, supports_response) in handlers.items():
        hass.services.async_register(
            DOMAIN,
            service,
            handler,
            schema=SERVICE_SCHEMAS[service],
            supports_response=supports_response,
        )


@callback
def _async_get_entry(hass: HomeAssistant, call: ServiceCall) -> TickTickConfigEntry:
    """Return the loaded config entry an action call is meant for."""
    if entry_id := call.data.get(CONF_CONFIG_ENTRY_ID):
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="entry_not_found",
                translation_placeholders={"entry_id": entry_id},
            )
        entries = [entry]
    else:
        entries = hass.config_entries.async_entries(DOMAIN)

    loaded = [entry for entry in entries if entry.state is ConfigEntryState.LOADED]
    if not loaded:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="not_loaded"
        )
    if len(loaded) > 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="multiple_entries"
        )
    return loaded[0]


def _service_error(err: Exception) -> HomeAssistantError:
    return HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="service_failed",
        translation_placeholders={"error": str(err)},
    )


# === Task Scope ===
def handle_get_task(get_client: ClientGetter) -> ServiceHandler:
    """Return a handler function for the 'get_task' endpoint."""
    return _create_handler(get_client, "get_task", PROJECT_ID, TASK_ID)


def handle_create_task(get_client: ClientGetter) -> ServiceHandler:
    """Return a handler function for the 'create_task' endpoint."""
    return _create_handler(
        get_client, "create_task", *(Task.get_arg_names()), as_task=True
    )


def handle_complete_task(get_client: ClientGetter) -> ServiceHandler:
    """Return a handler function for the 'complete_task' endpoint."""
    return _create_handler(get_client, "complete_task", PROJECT_ID, TASK_ID)


def handle_delete_task(get_client: ClientGetter) -> ServiceHandler:
    """Return a handler function for the 'delete_task' endpoint."""
    return _create_handler(get_client, "delete_task", PROJECT_ID, TASK_ID)


def handle_complete_subtask(get_client: ClientGetter) -> ServiceHandler:
    """Return a handler function that completes one checklist item of a task.

    TickTick's API has no endpoint for completing a single checklist item -
    the whole task has to be fetched, the matching item's status flipped,
    and the task written back with update_task.
    """
    # Checking off several checklist items of the same task in quick
    # succession (the card's own dashboard flow, or just fast clicking)
    # fires overlapping calls here. Each does its own fetch-mutate-write on
    # the WHOLE task, so without serializing per task_id, two overlapping
    # calls can each fetch before the other's write lands and clobber one
    # another's change (or fail to find an item the other call just
    # completed - TickTick drops completed checklist items from the
    # response, same as it does with completed tasks).
    task_locks: dict[str, asyncio.Lock] = {}
    # Serializing isn't quite enough on its own: TickTick's GET can lag
    # behind a write that was JUST made for the same task (eventual
    # consistency), so a same-task call made moments after a sibling item's
    # write can still fetch a stale snapshot missing that sibling's
    # completion - and then overwrite it right back to incomplete. Caching
    # our own last-written snapshot per task and building the next mutation
    # on top of THAT (instead of re-fetching) sidesteps needing TickTick's
    # read path to reflect our own very recent write. Short TTL so it never
    # goes stale against changes made elsewhere (the TickTick app, etc.).
    task_cache: dict[str, tuple[float, Task]] = {}
    TASK_CACHE_TTL_SECONDS = 90

    async def handler(call: ServiceCall) -> dict[str, Any]:
        """Handle the complete_subtask service call."""
        client = get_client(call)
        project_id = call.data[PROJECT_ID]
        task_id = call.data[TASK_ID]
        item_id = call.data[ITEM_ID]

        lock = task_locks.setdefault(task_id, asyncio.Lock())
        async with lock:
            try:
                cached = task_cache.get(task_id)
                if cached and (time.monotonic() - cached[0]) < TASK_CACHE_TTL_SECONDS:
                    existing_task = cached[1]
                else:
                    existing_task_response = await client.get_task(
                        project_id, task_id, returnAsJson=True
                    )
                    existing_task = Task.from_dict(existing_task_response)

                subitem = next(
                    (i for i in existing_task.items if i.id == item_id), None
                )
                if subitem is None:
                    # Most likely already completed (and dropped from the
                    # response) by an earlier call for this same item - the
                    # end state the caller wants is already true, so treat
                    # it as a no-op success rather than surfacing an error
                    # for something that isn't actually wrong anymore. Drop
                    # any cached snapshot too, since it clearly isn't the
                    # one that actually matches this item's real history.
                    task_cache.pop(task_id, None)
                    _LOGGER.debug(
                        "Checklist item %s not found on task %s - "
                        "assuming already completed",
                        item_id,
                        task_id,
                    )
                    return {"data": {}}
                subitem.status = TaskStatus.COMPLETED

                response = await client.update_task(existing_task, returnAsJson=True)
                task_cache[task_id] = (time.monotonic(), existing_task)
                return {"data": response}  # noqa: TRY300
            except HomeAssistantError:
                raise
            except Exception as e:  # noqa: BLE001
                # The write may or may not have actually landed - don't
                # keep building on a snapshot we're no longer sure about.
                task_cache.pop(task_id, None)
                _LOGGER.exception("Failed to complete checklist item")
                raise _service_error(e) from e

    return handler


def handle_update_task(get_client: ClientGetter) -> ServiceHandler:
    """Return a handler function for the 'update_task' endpoint."""

    async def handler(call: ServiceCall) -> dict[str, Any]:
        """Handle the update_task service call."""
        client = get_client(call)
        project_id = call.data[PROJECT_ID]
        task_id = call.data[TASK_ID]

        try:
            existing_task_response = await client.get_task(
                project_id, task_id, returnAsJson=True
            )
            existing_task = Task.from_dict(existing_task_response)
            _LOGGER.debug("Retrieved existing task: %s", existing_task.title)

            # Only the fields provided in the service call are updated.
            if "title" in call.data:
                existing_task.title = call.data.get("title")

            if "content" in call.data and "desc" in call.data:
                _LOGGER.warning(
                    "Both 'content' and 'desc' fields provided. Using 'content' field."
                )
                existing_task.content = call.data.get("content")
                existing_task.desc = call.data.get("desc")
            elif "content" in call.data:
                existing_task.content = call.data.get("content")
            elif "desc" in call.data:
                existing_task.content = call.data.get("desc")
                existing_task.desc = call.data.get("desc")

            if "dueDate" in call.data:
                due_date = call.data.get("dueDate")
                time_zone = call.data.get("timeZone")
                existing_task.dueDate = (
                    _sanitize_date(due_date, time_zone)
                    if isinstance(due_date, str)
                    else due_date
                )

            if "isAllDay" in call.data:
                existing_task.isAllDay = call.data.get("isAllDay")

            if "startDate" in call.data:
                start_date = call.data.get("startDate")
                time_zone = call.data.get("timeZone")
                existing_task.startDate = (
                    _sanitize_date(start_date, time_zone)
                    if isinstance(start_date, str)
                    else start_date
                )

            if "repeatFlag" in call.data:
                existing_task.repeatFlag = call.data.get("repeatFlag")

            if "reminders" in call.data:
                reminders = call.data.get("reminders")
                if reminders is None:
                    existing_task.reminders = []
                elif isinstance(reminders, list):
                    existing_task.reminders = reminders
                else:
                    existing_task.reminders = [reminders]

            if "priority" in call.data:
                priority = call.data.get("priority")
                if isinstance(priority, str):
                    try:
                        existing_task.priority = TaskPriority[priority.upper()]
                    except KeyError:
                        _LOGGER.warning(
                            "Invalid priority value: %s. Ignoring.", priority
                        )
                else:
                    existing_task.priority = priority

            if "sortOrder" in call.data:
                existing_task.sortOrder = call.data.get("sortOrder")

            if "tags" in call.data:
                tags = call.data.get("tags")
                if tags is None:
                    existing_task.tags = []
                else:
                    existing_task.tags = tags if isinstance(tags, list) else [tags]

            response = await client.update_task(existing_task, returnAsJson=True)
            return {"data": response}  # noqa: TRY300
        except HomeAssistantError:
            raise
        except Exception as e:  # noqa: BLE001
            _LOGGER.exception("Failed to update task")
            raise _service_error(e) from e

    return handler


# === Project Scope ===
def handle_get_projects(get_client: ClientGetter) -> ServiceHandler:
    """Return a handler function for the 'get_projects' endpoint."""
    return _create_handler(get_client, "get_projects")


def _create_handler(
    get_client: ClientGetter,
    method_name: str,
    *arg_names: str,
    as_task: bool = False,
) -> ServiceHandler:
    """Create a reusable handler function for TickTick API endpoints."""

    async def handler(call: ServiceCall) -> dict[str, Any]:
        """Return a generic handler for TickTick API endpoints."""
        client_method = getattr(get_client(call), method_name)
        args = {arg: call.data.get(arg) for arg in arg_names}
        try:
            response = None
            if as_task:
                if "dueDate" in args and isinstance(args["dueDate"], str):
                    args["dueDate"] = _sanitize_date(args["dueDate"], args["timeZone"])
                if "startDate" in args and isinstance(args["startDate"], str):
                    args["startDate"] = _sanitize_date(
                        args["startDate"], args["timeZone"]
                    )
                if "priority" in args and isinstance(args["priority"], str):
                    try:
                        args["priority"] = TaskPriority[args["priority"].upper()]
                    except Exception:
                        args["priority"] = None
                for list_field in ("tags", "reminders"):
                    if isinstance(args.get(list_field), str):
                        args[list_field] = [args[list_field]]
                instance = Task(**args)
                response = await client_method(instance, returnAsJson=True)
            else:
                response = await client_method(**args, returnAsJson=True)

            return {"data": response}  # noqa: TRY300
        except HomeAssistantError:
            raise
        except Exception as e:  # noqa: BLE001
            # Raise instead of returning {"error": ...}: a caught-and-returned
            # error still looks like a successful service call to callers
            # (e.g. the bundled dashboard card's hass.callService(...).catch()
            # never fires), silently hiding failures like a failed complete_task.
            _LOGGER.exception("TickTick service call failed")
            raise _service_error(e) from e

    return handler


def _sanitize_date(date: str, timeZone: str | None) -> str:
    """Sanitize a date string to the format expected by TickTick API."""
    try:
        naive_dt = datetime.strptime(date, "%Y-%m-%d %H:%M:%S")
    except ValueError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="invalid_date",
            translation_placeholders={"value": date},
        ) from err

    if timeZone:
        try:
            zone_info = ZoneInfo(timeZone)
        except (ZoneInfoNotFoundError, ValueError) as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_time_zone",
                translation_placeholders={"value": timeZone},
            ) from err
    else:
        zone_info = dt_util.get_default_time_zone()

    aware_dt = naive_dt.replace(tzinfo=zone_info)

    return aware_dt.strftime("%Y-%m-%dT%H:%M:%S%z")
