"""Stable, host-scoped Docker device identifiers."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .const import DOMAIN

if TYPE_CHECKING:
    from collections.abc import Iterable


def device_identifier(entry_id: str, container_name: str) -> tuple[str, str]:
    """Return an identifier unique to a Docker config entry."""
    return DOMAIN, f"{entry_id}:{container_name}"


def container_name_from_identifiers(
    entry_id: str,
    identifiers: Iterable[tuple[str, str]],
) -> str | None:
    """Extract a container name only from an identifier owned by this host."""
    prefix = f"{entry_id}:"
    for domain, identifier in identifiers:
        if domain == DOMAIN and identifier.startswith(prefix):
            return identifier.removeprefix(prefix)
    return None
