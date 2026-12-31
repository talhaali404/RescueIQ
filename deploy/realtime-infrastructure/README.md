> **Vercel + Supabase free-tier note:** This Redis service is optional and is not part of the no-purchase deployment. Leave Redis unset and use the REST polling fallback unless an already-owned private Redis endpoint is available. Do not purchase or provision a Redis service for the current target.

# RescueIQ persistent Redis staging service

This Compose profile provides a persistent, authenticated Redis instance for a single-host private staging environment. It is configuration prepared, not provisioned or operationally verified.

## Security and topology

- Redis is bound to host loopback only (127.0.0.1:6379) for a host-based Flask process; it is not reachable from public interfaces. TCP 6379 is also available to trusted containers on the internal Docker network named rescueiq-realtime.
- The network is marked internal and has no direct external route. Attach only trusted application/gateway containers to it.
- Redis requires a long random password. Keep it in an operator-managed environment file with restrictive permissions; never commit it.
- AOF is enabled with every-second fsync and periodic RDB snapshots. Data is stored in the named redis-data volume.
- maxmemory is 512 MiB and maxmemory-policy is noeviction. This avoids silently evicting rate-limit and connection-lease keys; size memory and alert before the limit is reached.
- The container has bounded memory/CPU/PIDs, a read-only root filesystem, dropped capabilities, no-new-privileges and rotated logs.

## Deploy on a private staging host

1. Provision a private Linux Docker host. Restrict host administration to the operator network.
2. Create a protected environment file for this Compose project with REDIS_PASSWORD set to a cryptographically random value (at least 32 bytes).
3. Start with docker compose -f deploy/realtime-infrastructure/docker-compose.yml up -d.
4. Confirm the container is healthy and inspect logs. Keep the 127.0.0.1-only binding; never change it to 0.0.0.0 or add a public firewall rule.
5. Attach the WebSocket gateway Compose service to the same named Docker network. The gateway Compose file in this branch is already configured to join it.
6. For a Flask process running directly on the same host, use 127.0.0.1:6379 in RESCUEIQ_REALTIME_REDIS_URL and RESCUEIQ_RATE_LIMIT_STORAGE_URI. For a container attached to rescueiq-realtime, use the redis service alias. Use a URL-encoded password in the URL and keep it server-side.
7. If Flask is hosted elsewhere, do not expose this container's plain TCP port. Use a managed Redis service with TLS (rediss://), private network access and authentication, or a private authenticated TLS tunnel. The application and gateway must use the same logical Redis database and compatible credentials.

## Resource planning

The initial profile reserves up to 768 MiB container memory with Redis maxmemory at 512 MiB and one CPU. This is a staging starting point only. Monitor used_memory, connected_clients, rejected_connections, evicted_keys (must remain zero), persistence status, AOF rewrite time and host disk capacity. Increase limits only from observed workload and a documented connection/key budget.

## Persistence and recovery

- AOF everysec is the primary restart-recovery mechanism; periodic RDB snapshots provide an additional recovery point.
- The named volume must reside on durable host storage with monitored free space. Docker volume persistence is not an off-host backup.
- Back up Redis configuration and, if required by operational recovery policy, coordinate a consistent Redis data backup. Do not treat Redis as the authoritative store for incidents, dispatch, evidence or messages; PostgreSQL remains authoritative.
- If Redis restarts, application/gateway clients should reconnect with bounded backoff. REST polling remains the fallback for live updates. Connection leases expire automatically; never manually flush production keys as a recovery shortcut.
- Do not use Redis as a durable background-job queue until a separately reviewed queue contract, idempotency, retry and dead-letter design is approved.

## TLS and multi-host deployment

The self-hosted profile is intentionally limited to a private same-host Docker network and does not enable TLS on its internal bridge. For multi-host or managed hosting, use a provider-supported TLS endpoint (rediss://), certificate validation, network allowlists and credentials. If self-hosted Redis must cross host boundaries, terminate TLS with a maintained Redis TLS configuration or authenticated private tunnel; never send the password over a public plaintext connection.

## Required environment

- REDIS_PASSWORD — Compose service authentication.
- RESCUEIQ_REALTIME_REDIS_URL — shared URL used by Flask and the gateway.
- RESCUEIQ_RATE_LIMIT_STORAGE_URI — production rate-limit storage URL, preferably the same authenticated Redis service or a separately isolated database/service.

## Acceptance evidence

Record service version, private network membership, firewall rules, authentication/TLS mode, AOF/RDB status, memory/eviction metrics, persistence across a controlled staging restart, client reconnection, and backup/recovery evidence. Until then, status remains READY FOR PROVISIONING.
