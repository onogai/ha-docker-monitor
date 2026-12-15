"""Keep dynamic discovery in sync with device removal."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.core import callback
from homeassistant.helpers.device_registry import EVENT_DEVICE_REGISTRY_UPDATED

from .device_identity import container_name_from_identifiers

if TYPE_CHECKING:
    from homeassistant.core import Event, HomeAssistant
    from homeassistant.helpers.device_registry import EventDeviceRegistryUpdatedData

    from .data import DockerMonitorConfigEntry


@callback
def track_removed_devices(
    hass: HomeAssistant,
    entry: DockerMonitorConfigEntry,
    *known_names: set[str],
) -> None:
    """Forget a removed device so it can be discovered on a later refresh."""

    @callback
    def device_removed(event: Event[EventDeviceRegistryUpdatedData]) -> None:
        if event.data["action"] != "remove":
            return
        name = container_name_from_identifiers(
            entry.entry_id,
            event.data["device"]["identifiers"],
        )
        if name is not None:
            for names in known_names:
                names.discard(name)

    entry.async_on_unload(
        hass.bus.async_listen(EVENT_DEVICE_REGISTRY_UPDATED, device_removed),
    )
