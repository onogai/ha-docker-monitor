"""State sensor for a Docker container."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity

from ..entity import DockerMonitorEntity


class DockerMonitorStateSensor(DockerMonitorEntity, SensorEntity):
    """Report the listed Docker state independently of resource samples."""

    _attr_translation_key = "state"
    _attr_icon = "mdi:docker"

    @property
    def unique_id(self) -> str:
        """Return unique ID."""
        return f"{self.coordinator.config_entry.entry_id}_{self._container_name}_state"

    @property
    def available(self) -> bool:
        """Return whether Docker reported this container."""
        data = self.coordinator.data
        return (
            self.coordinator.last_update_success
            and data is not None
            and self._container_name in data["container_states"]
        )

    @property
    def native_value(self) -> str | None:
        """Return the last listed state."""
        data = self.coordinator.data
        if data is None:
            return None
        return data["container_states"].get(self._container_name) or None
