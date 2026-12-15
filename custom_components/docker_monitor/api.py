"""Docker Monitor API Client — wraps aiodocker."""

from __future__ import annotations

import asyncio
import re
import ssl
from typing import TYPE_CHECKING

import aiodocker
import aiohttp
from homeassistant.util import dt as dt_util

from .const import REQUEST_TIMEOUT, RUNNING_STATE
from .exceptions import (
    DockerMonitorApiClientCommunicationError,
    DockerMonitorApiClientError,
)

if TYPE_CHECKING:
    from datetime import datetime

    from aiodocker.containers import DockerContainer

    from .data import DockerMonitorContainerData

type JsonPrimitive = str | int | float | bool | None
type JsonValue = JsonPrimitive | list["JsonValue"] | dict[str, "JsonValue"]
type JsonObject = dict[str, JsonValue]

_MIN_HASH_LENGTH = 12
_UNSET_TIMESTAMP_YEAR = 1
_HEX_DIGITS = frozenset("0123456789abcdef")
_GENERATED_BUILDX_NODE_NAME = re.compile(
    r"buildx_buildkit_builder-"
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\d+",
)


class DockerMonitorApiClient:
    """Async client that talks to the Docker Engine over a socket or TCP."""

    def __init__(self, docker_host_url: str, tls_ca: str = "") -> None:
        """Initialize."""
        self._docker_host_url = docker_host_url
        self._tls_ca = tls_ca.strip()
        self._docker: aiodocker.Docker | None = None
        self._cpu_samples: dict[str, tuple[str, datetime | None, JsonObject]] = {}

    async def async_connect(self) -> None:
        """
        Open a connection to the Docker daemon and verify it responds.

        ``aiodocker.Docker(...)`` is lazy — constructing it never touches
        the daemon — so a bad address only surfaces on the first request.
        Issue a lightweight ``version()`` here so an unreachable daemon
        fails fast at connect time (which is what the config flow relies on
        to validate the address).
        """
        if self._tls_ca and not self._docker_host_url.startswith("https://"):
            msg = "A custom CA requires an HTTPS Docker host"
            raise DockerMonitorApiClientCommunicationError(msg)
        try:
            context = None
            if self._tls_ca:
                context = await asyncio.to_thread(
                    ssl.create_default_context,
                    cadata=self._tls_ca,
                )
            docker = aiodocker.Docker(
                url=self._docker_host_url,
                ssl_context=context,
                timeout=aiohttp.ClientTimeout(
                    total=REQUEST_TIMEOUT.total_seconds(),
                ),
            )
        except (ValueError, ssl.SSLError) as exception:
            msg = f"Failed to connect to Docker at {self._docker_host_url}: {exception}"
            raise DockerMonitorApiClientCommunicationError(msg) from exception
        try:
            await docker.version()
        except (aiodocker.DockerError, OSError, ValueError) as exception:
            await docker.close()
            msg = f"Failed to connect to Docker at {self._docker_host_url}: {exception}"
            raise DockerMonitorApiClientCommunicationError(msg) from exception
        self._docker = docker

    async def async_close(self) -> None:
        """Close the connection."""
        self._cpu_samples.clear()
        if self._docker is not None:
            await self._docker.close()
            self._docker = None

    async def async_list_container_names(self) -> list[str]:
        """Return the names of all running named containers."""
        states = await self.async_list_container_states()
        return [name for name, state in states.items() if state == RUNNING_STATE]

    async def async_list_container_states(self) -> dict[str, str]:
        """Return the state of every named container, stopped ones included."""
        try:
            containers = await self._client.containers.list(all=True)
        except (aiodocker.DockerError, OSError) as exception:
            self._cpu_samples.clear()
            msg = f"Failed to list containers: {exception}"
            raise DockerMonitorApiClientCommunicationError(msg) from exception

        states: dict[str, str] = {}
        for container in containers:
            name = _read_name(container)
            if name is None or _is_anonymous(name):
                continue
            try:
                states[name] = container["State"]
            except KeyError:
                states[name] = ""
        self._cpu_samples = {
            name: sample
            for name, sample in self._cpu_samples.items()
            if states.get(name) == RUNNING_STATE
        }
        return states

    async def async_get_container_data(
        self,
        name: str,
        *,
        include_stats: bool = True,
    ) -> DockerMonitorContainerData:
        """
        Fetch health and, unless skipped, resource stats for a container by name.

        Docker holds a non-streamed stats request for about a second to take
        the second sample its CPU figure needs, so skipping stats leaves CPU
        and memory as ``None`` in exchange for an almost instant answer.
        """
        try:
            # get() already performs an inspect and retains its response.
            # Bound the entire operation: aiodocker treats stats as a
            # long-running request even when stream=False.
            async with asyncio.timeout(REQUEST_TIMEOUT.total_seconds()):
                container = await self._client.containers.get(name)
                inspect = {key: container[key] for key in ("Id", "Config", "State")}
                stats_list = (
                    await container.stats(stream=False) if include_stats else []
                )
        except (aiodocker.DockerError, OSError, KeyError) as exception:
            self._cpu_samples.pop(name, None)
            msg = f"Failed to get data for container {name}: {exception}"
            raise DockerMonitorApiClientCommunicationError(msg) from exception

        stats = stats_list[0] if stats_list else {}

        online_cpus = _read_online_cpus(stats)
        memory_usage_mb, memory_limit_mb = _calculate_memory(stats)

        health_obj = inspect.get("State", {}).get("Health")
        health_status: str | None = (
            health_obj.get("Status") if isinstance(health_obj, dict) else None
        )

        image: str = inspect.get("Config", {}).get("Image", "")
        status: str = inspect.get("State", {}).get("Status", "unknown")
        full_id: str = inspect.get("Id", "")
        container_id = full_id[:12]
        started_at = _parse_started_at(inspect.get("State", {}).get("StartedAt"))
        cpu_percent = self._sample_cpu(name, full_id, started_at, stats)

        return {
            "name": name,
            "container_id": container_id,
            "image": image,
            "status": status,
            "cpu_percent": cpu_percent,
            "online_cpus": online_cpus,
            "memory_usage_mb": memory_usage_mb,
            "memory_limit_mb": memory_limit_mb,
            "health_status": health_status,
            "started_at": started_at,
        }

    def _sample_cpu(
        self,
        name: str,
        container_id: str,
        started_at: datetime | None,
        stats: JsonObject,
    ) -> float | None:
        """Average CPU over successive polls of the same container generation."""
        previous = self._cpu_samples.pop(name, None)
        current = stats.get("cpu_stats")
        if not isinstance(current, dict) or not container_id:
            return None

        self._cpu_samples[name] = (container_id, started_at, current)
        if previous is not None and previous[:2] == (container_id, started_at):
            result = _calculate_cpu_percent(stats, previous[2])
            if result is not None:
                return result
        # First sample, restart, or counter reset: use Docker's short window.
        return _calculate_cpu_percent(stats)

    @property
    def _client(self) -> aiodocker.Docker:
        """Return the active Docker client or raise."""
        if self._docker is None:
            msg = "Docker client is not connected"
            raise DockerMonitorApiClientError(msg)
        return self._docker


def _read_name(container: DockerContainer) -> str | None:
    """Return the primary name of a listed container, without its leading slash."""
    # ``DockerContainer`` exposes the raw daemon payload via ``__getitem__``;
    # ``Names`` is the list of "/name" aliases.
    try:
        raw_names: list[str] = container["Names"]
    except KeyError:
        return None
    if not raw_names:
        return None
    return raw_names[0].lstrip("/")


def _is_anonymous(name: str) -> bool:
    """
    Return True for auto-generated container names.

    Matches the auto-generated shapes Docker actually produces — Compose
    one-off containers (``<project>-<service>-run-<hash>``), fully hex,
    id-like names, and the BuildKit nodes of throwaway buildx builders
    (``buildx_buildkit_builder-<uuid><node index>``, one per CI job) — without
    hiding a user-named container that merely ends in a hex-looking segment or
    a buildx builder that was given a name.
    """
    if _is_hex_hash(name) or _GENERATED_BUILDX_NODE_NAME.fullmatch(name):
        return True
    _, separator, suffix = name.rpartition("-run-")
    return bool(separator) and _is_hex_hash(suffix)


def _is_hex_hash(text: str) -> bool:
    """Return True when the text is a hex string long enough to be a hash."""
    return len(text) >= _MIN_HASH_LENGTH and set(text) <= _HEX_DIGITS


def _parse_started_at(value: str | None) -> datetime | None:
    """
    Return when the container last started, or None when it never did.

    Docker reports a never-started container as ``0001-01-01T00:00:00Z``.
    """
    if not value:
        return None
    started_at = dt_util.parse_datetime(value)
    if started_at is None or started_at.year == _UNSET_TIMESTAMP_YEAR:
        return None
    return started_at


def _calculate_cpu_percent(
    stats: JsonObject,
    previous: JsonObject | None = None,
) -> float | None:
    """Calculate CPU usage percentage over the supplied sampling window."""
    cpu_stats = stats.get("cpu_stats")
    precpu_stats = previous if previous is not None else stats.get("precpu_stats")
    if not isinstance(cpu_stats, dict) or not isinstance(precpu_stats, dict):
        return None

    cpu_usage = cpu_stats.get("cpu_usage")
    precpu_usage = precpu_stats.get("cpu_usage")
    if not isinstance(cpu_usage, dict) or not isinstance(precpu_usage, dict):
        return None

    cpu_total = cpu_usage.get("total_usage")
    precpu_total = precpu_usage.get("total_usage")
    sys_usage = cpu_stats.get("system_cpu_usage")
    presys_usage = precpu_stats.get("system_cpu_usage")
    online_cpus = cpu_stats.get("online_cpus")

    if (
        not isinstance(cpu_total, int | float)
        or not isinstance(precpu_total, int | float)
        or not isinstance(sys_usage, int | float)
        or not isinstance(presys_usage, int | float)
        or not isinstance(online_cpus, int | float)
    ):
        return None

    cpu_delta = float(cpu_total) - float(precpu_total)
    sys_delta = float(sys_usage) - float(presys_usage)

    if cpu_delta < 0 or sys_delta <= 0 or float(online_cpus) <= 0:
        return None

    # Official `docker stats` formula: the container's share of total CPU
    # time over the sampling window, scaled by the number of online CPUs so
    # 100% means one fully-saturated core (matches the Docker CLI / API docs).
    return round((cpu_delta / sys_delta) * float(online_cpus) * 100.0, 2)


def _read_online_cpus(stats: JsonObject) -> int | None:
    """Return the number of CPUs available to the container."""
    cpu_stats = stats.get("cpu_stats")
    if not isinstance(cpu_stats, dict):
        return None
    online_cpus = cpu_stats.get("online_cpus")
    if not isinstance(online_cpus, int | float) or online_cpus <= 0:
        return None
    return int(online_cpus)


def _calculate_memory(
    stats: JsonObject,
) -> tuple[float | None, float | None]:
    """Calculate memory usage in MB from Docker stats."""
    mem_stats = stats.get("memory_stats")
    if not isinstance(mem_stats, dict):
        return None, None

    usage = mem_stats.get("usage")
    limit = mem_stats.get("limit")
    if not isinstance(usage, int | float) or not isinstance(limit, int | float):
        return None, None

    used_mb = round((usage - _page_cache(mem_stats, usage)) / 1024 / 1024, 1)
    limit_mb = round(limit / 1024 / 1024, 1)
    return used_mb, limit_mb


def _page_cache(mem_stats: JsonObject, usage: float) -> float:
    """
    Return the page cache to exclude from the usage, as ``docker stats`` does.

    cgroup v1 reports it as ``total_inactive_file`` and cgroup v2 as
    ``inactive_file``; the CLI only subtracts it when it is below the usage.
    """
    inner_stats = mem_stats.get("stats")
    if not isinstance(inner_stats, dict):
        return 0
    for key in ("total_inactive_file", "inactive_file"):
        value = inner_stats.get(key)
        if isinstance(value, int | float) and value < usage:
            return value
    return 0
