"""Coordinator payload type."""

from __future__ import annotations

from typing import TypedDict

from .container_data import DockerMonitorContainerData


class DockerMonitorPayload(TypedDict):
    """Coordinator payload — listed states and successful running samples."""

    containers: dict[str, DockerMonitorContainerData]
    container_states: dict[str, str]
