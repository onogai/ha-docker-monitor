# Docker metrics facade (experimental)

An optional separate process for this fork, not a general Docker proxy. The process has privileged access to the local Docker Unix socket; Home Assistant only sees a restricted read-only API. Do not mount the original socket into HA.

Only GET version, container listing, inspect and non-streaming stats are implemented. The server reconstructs JSON from typed allowlisted fields, dropping environment variables, labels, mounts, network details, health logs and other fields. Upstream headers and error bodies are not forwarded. Container names, image references, state and metrics are intentionally exposed, so do not put credentials in names or images.

Build using a supported patched Go toolchain; no third-party dependencies:

    cd proxy
    GO111MODULE=off go test -v
    GO111MODULE=off go build -o docker-metrics-proxy .

By default the listener is loopback-only. For remote use explicitly configure a dedicated bind IP, the actual HA source IP and a server certificate/key:

    ./docker-metrics-proxy --listen <docker-vm-ip>:2376 --allow-client <ha-ip> --tls-cert <cert.pem> --tls-key <key.pem>

Use a certificate trusted by HA (with a matching DNS name or IP SAN) and HTTPS in the integration. Also restrict port 2376 to HA at the VM/network firewall; source-IP checks alone are not cryptographic client authentication. The process should run as an isolated service with no unrelated mounts or credentials, and socket access is still effectively host-admin power. Never expose this port to the Internet. This is not a hardened production deployment manifest.

Limits: 32 concurrent upstream requests, 25s upstream timeout, 8 MiB response limit; unsupported paths and methods are rejected. Test suite uses a fake upstream, not a live Docker engine. Before installation, verify version negotiation, actual request parameters, TLS trust, source IP, firewall behavior and resource overhead against real Docker + HA. Independently review this security boundary.
