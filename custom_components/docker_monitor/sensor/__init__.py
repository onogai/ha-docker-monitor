"""Sensor platform for docker_monitor."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..discovery import track_removed_devices
from .cpu_sensor import DockerMonitorCpuSensor
from .image_sensor import DockerMonitorImageSensor
from .image_tag_sensor import DockerMonitorImageTagSensor
from .memory_sensor import DockerMonitorMemorySensor
from .state_sensor import DockerMonitorStateSensor
from .uptime_sensor import DockerMonitorUptimeSensor

if TYPE_CHECKING:
    from homeassistant.components.sensor import SensorEntity
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from ..data import DockerMonitorConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: DockerMonitorConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensor entities."""
    coordinator = entry.runtime_data.coordinator
    known_containers: set[str] = set()
    known_states: set[str] = set()
    track_removed_devices(hass, entry, known_containers, known_states)

    def _add_new_entities() -> None:
        containers = coordinator.data["containers"]
        new_names = set(containers) - known_containers
        new_states = set(coordinator.data["container_states"]) - known_states

        entities: list[SensorEntity] = []
        for name in sorted(new_names):
            entities.append(DockerMonitorCpuSensor(coordinator, name))
            entities.append(DockerMonitorMemorySensor(coordinator, name))
            entities.append(DockerMonitorUptimeSensor(coordinator, name))
            entities.append(DockerMonitorImageSensor(coordinator, name))
            entities.append(DockerMonitorImageTagSensor(coordinator, name))

        entities.extend(
            DockerMonitorStateSensor(coordinator, name) for name in sorted(new_states)
        )

        known_containers.update(new_names)
        known_states.update(new_states)
        if entities:
            async_add_entities(entities)

    _add_new_entities()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_entities))
