"""Config entry data type."""

from __future__ import annotations

from typing import NotRequired, TypedDict


class DockerMonitorConfigData(TypedDict):
    """Shape of the data persisted on the config entry."""

    docker_host: str
    tls_ca: NotRequired[str]
