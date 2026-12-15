# Switchboard fork: monitoring hardening

This branch is for a fresh installation. Device identifiers are scoped to the HA config entry, so two Docker hosts can use the same container name. Existing upstream device-registry records are not migrated by this branch. Existing sensor unique IDs are unchanged.

A state sensor reports the result of Docker listing independently of resource samples. Stopped containers keep their devices; deleted devices can be rediscovered. The dashboard distinguishes stopped from unavailable. A failed whole-host refresh (including all stats calls failing) still marks the entry unavailable.

Security deployment gate: do not expose the Docker socket or a broad Docker API to Home Assistant. A read-only method/path allowlist alone does not redact credentials from inspect responses. A narrowly scoped and response-filtering boundary must be designed and tested before production installation. No production deployment is included here.
