from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.docker_monitor.api import DockerMonitorApiClient
from custom_components.docker_monitor.exceptions import (
    DockerMonitorApiClientCommunicationError,
    DockerMonitorApiClientError,
)


@pytest.fixture
def mock_docker():
    with patch("custom_components.docker_monitor.api.aiodocker") as mock_mod:
        docker_instance = MagicMock()
        docker_instance.version = AsyncMock(return_value={"Version": "27.0.0"})
        docker_instance.close = AsyncMock()
        mock_mod.Docker.return_value = docker_instance
        mock_mod.DockerError = Exception
        yield docker_instance


def _fake_container(raw: dict) -> MagicMock:
    """Build a DockerContainer-like mock keyed by __getitem__ on the raw payload."""
    container = MagicMock()
    container.__getitem__.side_effect = raw.__getitem__
    return container


@pytest.fixture
async def client(mock_docker):
    c = DockerMonitorApiClient("unix:///var/run/docker.sock")
    await c.async_connect()
    return c


async def test_connect_creates_docker_client(mock_docker):
    client = DockerMonitorApiClient("unix:///var/run/docker.sock")
    await client.async_connect()
    assert client._docker is not None


async def test_close_sets_none(client, mock_docker):
    mock_docker.close = AsyncMock()
    await client.async_close()
    assert client._docker is None


async def test_list_container_names_returns_names(client, mock_docker):
    container = _fake_container({"Names": ["/prometheus"], "State": "running"})
    mock_docker.containers.list = AsyncMock(return_value=[container])

    names = await client.async_list_container_names()
    assert names == ["prometheus"]


async def test_list_container_names_skips_anonymous(client, mock_docker):
    named = _fake_container({"Names": ["/prometheus"], "State": "running"})
    anon = _fake_container(
        {"Names": ["/myproject-backup-run-a1b2c3d4e5f6"], "State": "running"}
    )
    mock_docker.containers.list = AsyncMock(return_value=[named, anon])

    names = await client.async_list_container_names()
    assert names == ["prometheus"]


async def test_list_container_names_skips_no_name(client, mock_docker):
    container = _fake_container({"Names": []})
    mock_docker.containers.list = AsyncMock(return_value=[container])

    names = await client.async_list_container_names()
    assert names == []


async def test_list_container_names_skips_missing_names_key(client, mock_docker):
    container = _fake_container({})  # no "Names" key → KeyError path
    mock_docker.containers.list = AsyncMock(return_value=[container])

    names = await client.async_list_container_names()
    assert names == []


async def test_list_container_names_skips_stopped(client, mock_docker):
    running = _fake_container({"Names": ["/prometheus"], "State": "running"})
    stopped = _fake_container({"Names": ["/grafana"], "State": "exited"})
    mock_docker.containers.list = AsyncMock(return_value=[running, stopped])

    names = await client.async_list_container_names()
    assert names == ["prometheus"]


async def test_list_container_states_includes_stopped(client, mock_docker):
    running = _fake_container({"Names": ["/prometheus"], "State": "running"})
    stopped = _fake_container({"Names": ["/grafana"], "State": "exited"})
    anon = _fake_container({"Names": ["/a1b2c3d4e5f6a1b2"], "State": "exited"})
    mock_docker.containers.list = AsyncMock(return_value=[running, stopped, anon])

    states = await client.async_list_container_states()

    assert states == {"prometheus": "running", "grafana": "exited"}
    mock_docker.containers.list.assert_awaited_once_with(all=True)


async def test_list_container_states_without_state_key(client, mock_docker):
    container = _fake_container({"Names": ["/prometheus"]})
    mock_docker.containers.list = AsyncMock(return_value=[container])

    states = await client.async_list_container_states()
    assert states == {"prometheus": ""}


async def test_list_containers_docker_error_raises(client, mock_docker):
    mock_docker.containers.list = AsyncMock(side_effect=OSError("socket gone"))

    with pytest.raises(DockerMonitorApiClientCommunicationError):
        await client.async_list_container_names()


async def test_get_container_data_returns_data(client, mock_docker):
    container = MagicMock()
    container.stats = AsyncMock(
        return_value=[
            {
                "cpu_stats": {
                    "cpu_usage": {"total_usage": 200},
                    "system_cpu_usage": 2000,
                    "online_cpus": 4,
                },
                "precpu_stats": {
                    "cpu_usage": {"total_usage": 100},
                    "system_cpu_usage": 1000,
                },
                "memory_stats": {
                    "usage": 104857600,
                    "limit": 1073741824,
                    "stats": {"inactive_file": 0},
                },
            }
        ],
    )
    inspect = {
        "Id": "346ee219ec9fabcdef123456",
        "Config": {"Image": "prom/prometheus:v2.53.0"},
        "State": {
            "Status": "running",
            "Health": {"Status": "healthy"},
            "StartedAt": "2026-11-10T17:30:18.347365324Z",
        },
    }
    container.__getitem__.side_effect = inspect.__getitem__
    mock_docker.containers.get = AsyncMock(return_value=container)

    data = await client.async_get_container_data("prometheus")
    mock_docker.containers.get.assert_awaited_once_with("prometheus")
    container.show.assert_not_called()
    container.stats.assert_awaited_once_with(stream=False)
    assert data["name"] == "prometheus"
    assert data["cpu_percent"] == 40.0
    assert data["online_cpus"] == 4
    assert data["memory_usage_mb"] == 100.0
    assert data["health_status"] == "healthy"
    assert data["container_id"] == "346ee219ec9f"
    assert data["started_at"] == datetime(2026, 11, 10, 17, 30, 18, 347365, tzinfo=UTC)


async def test_get_container_data_no_health(client, mock_docker):
    container = MagicMock()
    container.stats = AsyncMock(return_value=[{}])
    inspect = {
        "Id": "bed43db69acb",
        "Config": {"Image": "test:latest"},
        "State": {"Status": "running"},
    }
    container.__getitem__.side_effect = inspect.__getitem__
    mock_docker.containers.get = AsyncMock(return_value=container)

    data = await client.async_get_container_data("test")
    assert data["health_status"] is None
    assert data["started_at"] is None


@pytest.mark.parametrize("started_at", ["0001-01-01T00:00:00Z", "not a timestamp", ""])
async def test_get_container_data_unset_start_is_none(client, mock_docker, started_at):
    container = MagicMock()
    container.stats = AsyncMock(return_value=[{}])
    inspect = {
        "Id": "bed43db69acb",
        "Config": {"Image": "test:latest"},
        "State": {"Status": "created", "StartedAt": started_at},
    }
    container.__getitem__.side_effect = inspect.__getitem__
    mock_docker.containers.get = AsyncMock(return_value=container)

    data = await client.async_get_container_data("test")
    assert data["started_at"] is None


async def test_get_container_data_without_stats_skips_the_stats_request(
    client, mock_docker
):
    container = MagicMock()
    container.stats = AsyncMock()
    inspect = {
        "Id": "346ee219ec9fabcdef123456",
        "Config": {"Image": "prom/prometheus:v2.53.0"},
        "State": {"Status": "running", "Health": {"Status": "healthy"}},
    }
    container.__getitem__.side_effect = inspect.__getitem__
    mock_docker.containers.get = AsyncMock(return_value=container)

    data = await client.async_get_container_data("prometheus", include_stats=False)

    container.stats.assert_not_called()
    container.show.assert_not_called()
    assert data["cpu_percent"] is None
    assert data["online_cpus"] is None
    assert data["memory_usage_mb"] is None
    assert data["memory_limit_mb"] is None
    assert data["status"] == "running"
    assert data["health_status"] == "healthy"


async def test_get_container_data_oserror_raises(client, mock_docker):
    mock_docker.containers.get = AsyncMock(side_effect=OSError("gone"))

    with pytest.raises(DockerMonitorApiClientCommunicationError):
        await client.async_get_container_data("test")


async def test_client_property_raises_when_not_connected():
    client = DockerMonitorApiClient("unix:///var/run/docker.sock")
    with pytest.raises(DockerMonitorApiClientError):
        _ = client._client


async def test_connect_oserror_raises():
    # The lazy ``Docker(...)`` constructor succeeds; the failure surfaces on
    # the ``version()`` probe, which async_connect issues to validate the socket.
    docker_instance = MagicMock()
    docker_instance.version = AsyncMock(side_effect=OSError("socket missing"))
    docker_instance.close = AsyncMock()
    with patch(
        "custom_components.docker_monitor.api.aiodocker.Docker",
        return_value=docker_instance,
    ):
        client = DockerMonitorApiClient("unix:///nonexistent")
        with pytest.raises(DockerMonitorApiClientCommunicationError):
            await client.async_connect()
        docker_instance.close.assert_awaited_once()


async def test_connect_passes_url_and_timeout(mock_docker):
    client = DockerMonitorApiClient("tcp://192.168.1.10:2375")
    with patch("custom_components.docker_monitor.api.aiodocker.Docker") as docker:
        docker.return_value = mock_docker
        await client.async_connect()
    assert docker.call_args.kwargs["url"] == "tcp://192.168.1.10:2375"
    assert docker.call_args.kwargs["timeout"].total == 30


async def test_connect_rejected_url_raises():
    with patch(
        "custom_components.docker_monitor.api.aiodocker.Docker",
        side_effect=ValueError("Missing protocol scheme in docker_host."),
    ):
        client = DockerMonitorApiClient("docker.local")
        with pytest.raises(DockerMonitorApiClientCommunicationError):
            await client.async_connect()


async def test_get_container_data_times_out_when_stats_stall(client, mock_docker):
    container = _fake_container(
        {"Id": "bed43db69acb", "Config": {}, "State": {"Status": "running"}},
    )
    never = asyncio.Event()

    async def stalled_stats(**kwargs):
        await never.wait()

    container.stats = AsyncMock(side_effect=stalled_stats)
    mock_docker.containers.get = AsyncMock(return_value=container)

    with (
        patch(
            "custom_components.docker_monitor.api.REQUEST_TIMEOUT",
            timedelta(milliseconds=10),
        ),
        pytest.raises(DockerMonitorApiClientCommunicationError) as exc,
    ):
        await asyncio.wait_for(client.async_get_container_data("test"), timeout=1)
    assert isinstance(exc.value.__cause__, TimeoutError)


def test_cpu_sampling_uses_poll_window_and_resets_on_restart(client):
    def stats(total, system):
        return {
            "cpu_stats": {
                "cpu_usage": {"total_usage": total},
                "system_cpu_usage": system,
                "online_cpus": 4,
            },
            "precpu_stats": {
                "cpu_usage": {"total_usage": total - 10},
                "system_cpu_usage": system - 100,
            },
        }

    assert client._sample_cpu("app", "id1", None, stats(100, 1000)) == 40
    assert client._sample_cpu("app", "id1", None, stats(120, 2000)) == 8
    assert client._sample_cpu("app", "id2", None, stats(50, 3000)) == 40
    restarted = datetime(2026, 12, 15, tzinfo=UTC)
    assert client._sample_cpu("app", "id2", restarted, stats(60, 4000)) == 40


async def test_custom_ca_invalid_pem(mock_docker):
    client = DockerMonitorApiClient("https://docker.local:2376", tls_ca="invalid")
    with pytest.raises(DockerMonitorApiClientCommunicationError):
        await client.async_connect()
    assert client._docker is None


async def test_custom_ca_rejects_plain_http(mock_docker):
    client = DockerMonitorApiClient("http://docker.local:2376", tls_ca="cert")
    with pytest.raises(DockerMonitorApiClientCommunicationError):
        await client.async_connect()
    assert client._docker is None
