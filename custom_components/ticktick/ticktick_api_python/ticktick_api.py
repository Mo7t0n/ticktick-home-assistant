"""TickTick API Client."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiohttp import ClientError, ClientResponse, ClientSession, ClientTimeout

from ..const import (
    COMPLETE_TASK,
    CREATE_TASK,
    DELETE_TASK,
    GET_PROJECTS,
    GET_PROJECTS_WITH_TASKS,
    GET_TASK,
    UPDATE_TASK,
)
from .models.project import Project
from .models.project_with_tasks import ProjectWithTasks
from .models.task import Task

_REQUEST_TIMEOUT = ClientTimeout(total=30)


class TickTickError(Exception):
    """Base error for TickTick API failures."""


class TickTickConnectionError(TickTickError):
    """TickTick could not be reached."""


class TickTickAuthError(TickTickError):
    """TickTick rejected the access token."""


class TickTickAPIClient:
    """TickTick API Client.

    Takes a coroutine that returns a currently valid access token rather than
    a fixed token, so every request picks up a refreshed token once Home
    Assistant's OAuth2 session renewed it.
    """

    def __init__(
        self,
        token_getter: Callable[[], Awaitable[str]],
        session: ClientSession,
    ) -> None:
        """Initialize the TickTick API client."""
        self._token_getter = token_getter
        self._session = session

    # === Task Scope ===
    async def get_task(
        self, projectId: str, taskId: str, returnAsJson: bool = False
    ) -> Task | dict[str, Any]:
        """Return a task."""
        response = await self._request(
            "GET", GET_TASK.format(projectId=projectId, taskId=taskId)
        )
        if returnAsJson:
            return response

        return Task.from_dict(response)

    async def create_task(
        self, task: Task, returnAsJson: bool = False
    ) -> Task | dict[str, Any]:
        """Create a task."""
        response = await self._request("POST", CREATE_TASK, task.toJSON())
        if returnAsJson:
            return response

        return Task.from_dict(response)

    async def update_task(
        self, task: Task, returnAsJson: bool = False
    ) -> Task | dict[str, Any]:
        """Update a task."""
        response = await self._request(
            "POST", UPDATE_TASK.format(taskId=task.id), task.toJSON()
        )
        if returnAsJson:
            return response

        return Task.from_dict(response)

    async def complete_task(
        self, projectId: str, taskId: str, returnAsJson: bool = False
    ) -> dict[str, Any]:
        """Complete a task."""
        return await self._request(
            "POST", COMPLETE_TASK.format(projectId=projectId, taskId=taskId)
        )

    async def delete_task(
        self, projectId: str, taskId: str, returnAsJson: bool = False
    ) -> dict[str, Any]:
        """Delete a task."""
        return await self._request(
            "DELETE", DELETE_TASK.format(projectId=projectId, taskId=taskId)
        )

    # === Project Scope ===
    async def get_projects(
        self, returnAsJson: bool = False
    ) -> list[Project] | list[dict[str, Any]]:
        """Return all open projects (lists)."""
        response = await self._request("GET", GET_PROJECTS)
        if returnAsJson:
            return response

        return [
            project
            for project in (Project.from_dict(data) for data in response)
            if not project.closed
        ]

    async def get_project_with_tasks(self, projectId: str) -> ProjectWithTasks:
        """Return a project together with its open tasks."""
        response = await self._request(
            "GET", GET_PROJECTS_WITH_TASKS.format(projectId=projectId)
        )
        return ProjectWithTasks.from_dict(response)

    async def _request(
        self, method: str, url: str, json_body: str | None = None
    ) -> Any:
        """Send a request to TickTick and return the decoded JSON body."""
        headers = {"Authorization": f"Bearer {await self._token_getter()}"}
        if json_body is not None:
            headers["Content-Type"] = "application/json"
        try:
            async with self._session.request(
                method,
                f"https://{url}",
                headers=headers,
                data=json_body,
                timeout=_REQUEST_TIMEOUT,
            ) as response:
                return await self._get_response(response)
        except TimeoutError as err:
            raise TickTickConnectionError("Timeout while talking to TickTick") from err
        except ClientError as err:
            raise TickTickConnectionError(
                f"Error while talking to TickTick: {err}"
            ) from err

    @staticmethod
    async def _get_response(response: ClientResponse) -> Any:
        if response.status < 400:
            try:
                json_data = await response.json(content_type=None)
            except ValueError:
                return {"status": "Success"}

            if json_data is None:  # Handle case when the response body is null
                return {"status": "Success"}
            return json_data

        content = await response.text()
        if response.status == 401:
            raise TickTickAuthError(
                f"TickTick rejected the access token (status {response.status})"
            )
        raise TickTickError(
            f"Unsuccessful response from TickTick, status code: {response.status}, "
            f"content: {content}"
        )
