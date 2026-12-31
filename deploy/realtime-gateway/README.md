> **Vercel + Supabase free-tier note:** This separate gateway is optional and is not part of the no-purchase deployment. Leave RESCUEIQ_REALTIME_WS_URL unset and use the existing REST polling fallback. Supabase Realtime may replace polling later after the custom Flask session/JWT and RLS authorization bridge is designed and accepted. Do not purchase or provision a gateway host for the current target.

# RescueIQ persistent realtime gateway

The hardened Compose definition is available at `deploy/realtime-gateway/docker-compose.yml`. Create a protected environment file in that directory with the three required variables, then run `docker compose -f deploy/realtime-gateway/docker-compose.yml up -d --build`. Do not commit the environment file.

Build manually from the repository root:

```sh
docker build -f deploy/realtime-gateway/Dockerfile -t rescueiq-realtime-gateway .
docker run --rm -p 127.0.0.1:8080:8080 \
  -e RESCUEIQ_REALTIME_TICKET_SECRET="$RESCUEIQ_REALTIME_TICKET_SECRET" \
  -e RESCUEIQ_REALTIME_REDIS_URL="$RESCUEIQ_REALTIME_REDIS_URL" \
  -e RESCUEIQ_REALTIME_ALLOWED_ORIGINS="https://your-rescueiq-origin.example" \
  rescueiq-realtime-gateway
```

Configure the same ticket secret and Redis URL in the Flask web service. Set `RESCUEIQ_REALTIME_WS_URL=wss://your-gateway-host/ws` in the Flask service. The allowed origins list must contain canonical exact HTTPS origins only (for example, `https://your-rescueiq-origin.example`), with no path, trailing slash, query, fragment or credentials. The optional WebSocket URL must be the canonical `wss://host/ws` form without query or fragment. Do not expose Redis or the ticket secret to browsers.

The browser opens the WebSocket without credentials in its URL, then sends the short-lived ticket in its first authentication frame (within five seconds). The gateway accepts only the exact two-field authentication envelope and bounds the frame and ticket sizes. This keeps bearer tickets out of proxy URL/access logs. The gateway consumes each 60-second ticket once through Redis, subscribes only to the ticket's conversation channels, and sends message IDs only. Per-user connection limits use unique expiring Redis sorted-set leases, so stale connections age out without counter underflow. The Network portal then fetches message bodies from the existing access-controlled REST API. On ticket expiry or gateway disconnect, the portal falls back to the existing SSE endpoint and periodic REST refresh.

The Compose service runs read-only, drops Linux capabilities, disables privilege escalation, bounds process/memory/CPU use and rotates container logs. The Compose profile binds gateway port 8080 to host loopback only (127.0.0.1) for the host Nginx template; the gateway is not publicly bound. Keep it behind the TLS-terminating reverse proxy and do not publish Redis. If Nginx is containerized, adapt the upstream to a private shared Docker network rather than publishing the gateway publicly. The root `.dockerignore` excludes environment files, local databases, developer state and tests from Docker build contexts.

This is a deployable code foundation; it is not deployed by this change. Configure a persistent WebSocket-capable host, TLS, private Redis connectivity, secrets and origin allowlist before enabling it.


The container currently starts one Gunicorn gthread worker with 64 threads, so each instance has a bounded initial ceiling for concurrent long-lived sockets. This is a starting resource profile, not a national-scale capacity claim. Set ingress connection limits and scale horizontally after load testing; each replica must use the same private Redis and ticket-signing secret. Keep the per-user five-connection limit enforced by the shared Redis lease set across all replicas.

Gunicorn uses a 25-second graceful shutdown window inside the Compose service's 30-second stop grace period. Existing sockets are given a bounded close window; clients reconnect through a fresh short-lived ticket or use the SSE fallback.


## Private Redis and TLS ingress staging profile

For a same-host staging environment, provision the private Redis service first using deploy/realtime-infrastructure/docker-compose.yml. It creates the named internal-only Docker network rescueiq-realtime and a persistent authenticated Redis volume. The gateway Compose service joins this network and resolves Redis by the redis alias. Configure the gateway's RESCUEIQ_REALTIME_REDIS_URL to the private Redis URL; configure the Flask app's realtime and rate-limit URLs to the same Redis instance (use a separate logical database number for rate limits if desired).

The self-hosted Redis Compose profile is intentionally plaintext only inside its isolated same-host internal bridge. Do not route it across hosts. For hosted or multi-host staging, use a managed authenticated TLS Redis endpoint (rediss://) with provider network allowlists and certificate validation, or configure a separately reviewed private TLS tunnel.

The companion nginx-websocket.conf contains a TLS reverse-proxy server block. Place the map directive in nginx http{} context and the server block in the selected gateway virtual host after replacing the example hostname and certificate paths. Publish only HTTPS/WSS ingress. Keep the gateway's internal port 8080 and Redis 6379 off public interfaces. Proxy idle timeouts are aligned with the gateway's 25-second ping interval; the 75-second proxy read timeout leaves room for missed heartbeats while still bounding stale connections.

Provision TLS certificates and DNS outside this repository. Do not enable the browser WebSocket URL until the gateway host, certificate, Redis URL, shared ticket secret and exact allowed HTTPS origin list are configured.
