"""Container selection by name glob."""

from __future__ import annotations

from fnmatch import fnmatchcase


def matches_container(name: str, include: str, exclude: str) -> bool:
    """Apply comma-separated include and exclude globs; exclusion wins."""
    includes = [pattern.strip() for pattern in include.split(",") if pattern.strip()]
    excludes = [pattern.strip() for pattern in exclude.split(",") if pattern.strip()]
    return (
        not includes or any(fnmatchcase(name, pattern) for pattern in includes)
    ) and not any(fnmatchcase(name, pattern) for pattern in excludes)
