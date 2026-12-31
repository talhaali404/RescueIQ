"""Persistent Redis-backed WebSocket gateway for scoped RescueIQ notifications."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
import uuid
from urllib.parse import urlparse

import redis
from flask import Flask, request
from flask_sock import Sock

app = Flask(__name__)
# Bound inbound/outbound WebSocket frames before application parsing and keep
# idle connections alive through common reverse-proxy idle timeouts.
app.config["SOCK_SERVER_OPTIONS"] = {
    "max_message_size": 8192,
    "ping_interval": 25,
}
sock = Sock(app)
MAX_TICKET_LIFETIME_SECONDS = 60
MAX_CONVERSATIONS = 10
MAX_CONNECTIONS_PER_USER = 5
CONNECTION_LEASE_SECONDS = 120
AUTH_TIMEOUT_SECONDS = 5


def _decode_part(value: str) -> bytes:
    if not isinstance(value, str) or not value or len(value) > 8192:
        raise ValueError("invalid encoded part")
    padded = value + "=" * (-len(value) % 4)
    return base64.b64decode(padded.encode("ascii"), altchars=b"-_", validate=True)


def _verify_ticket(ticket: str) -> dict:
    secret = os.environ.get("RESCUEIQ_REALTIME_TICKET_SECRET", "")
    if len(secret) < 32 or not isinstance(ticket, str) or len(ticket) > 4096:
        raise ValueError("invalid ticket")
    try:
        encoded, supplied_signature = ticket.split(".", 1)
        expected = hmac.new(secret.encode(), encoded.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(expected, _decode_part(supplied_signature)):
            raise ValueError("invalid signature")
        claims = json.loads(_decode_part(encoded))
    except (ValueError, TypeError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid ticket") from exc
    if not isinstance(claims, dict):
        raise ValueError("invalid claims")
    now = int(time.time())
    expiry = claims.get("exp")
    conversations = claims.get("conversations")
    if (set(claims) != {"sub", "conversations", "exp", "jti"}
            or not isinstance(claims.get("sub"), int) or isinstance(claims.get("sub"), bool) or not 0 < claims["sub"] <= 9223372036854775807
            or not isinstance(expiry, int) or isinstance(expiry, bool) or expiry <= now
            or not isinstance(claims.get("jti"), str) or not 20 <= len(claims["jti"]) <= 128
            or any(char not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-" for char in claims["jti"])
            or expiry > now + MAX_TICKET_LIFETIME_SECONDS + 5
            or not isinstance(conversations, list) or not 1 <= len(conversations) <= MAX_CONVERSATIONS
            or any(not isinstance(item, int) or isinstance(item, bool) or not 0 < item <= 9223372036854775807 for item in conversations)
            or len(set(conversations)) != len(conversations)):
        raise ValueError("invalid claims")
    return claims


def _parse_auth_frame(frame: str) -> str:
    if not isinstance(frame, str) or len(frame.encode("utf-8")) > 8192:
        raise ValueError("invalid authentication frame")
    try:
        auth = json.loads(frame)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid authentication frame") from exc
    if not isinstance(auth, dict) or set(auth) != {"type", "ticket"} or auth.get("type") != "auth":
        raise ValueError("invalid authentication frame")
    ticket = auth.get("ticket")
    if not isinstance(ticket, str) or not ticket or len(ticket) > 4096:
        raise ValueError("invalid authentication ticket")
    return ticket


def _parse_renew_frame(frame: str) -> str:
    if not isinstance(frame, str) or len(frame.encode("utf-8")) > 8192:
        raise ValueError("invalid renewal frame")
    try:
        renewal = json.loads(frame)
    except (TypeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid renewal frame") from exc
    if not isinstance(renewal, dict) or set(renewal) != {"type", "ticket"} or renewal.get("type") != "renew":
        raise ValueError("invalid renewal frame")
    ticket = renewal.get("ticket")
    if not isinstance(ticket, str) or not ticket or len(ticket) > 4096:
        raise ValueError("invalid renewal ticket")
    return ticket


def _parse_notification(raw_event: str, allowed_conversations: list[int]) -> dict | None:
    if not isinstance(raw_event, str) or len(raw_event.encode("utf-8")) > 4096:
        return None
    try:
        payload = json.loads(raw_event)
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    conversation_id = payload.get("conversation_id")
    message_id = payload.get("message_id")
    if (not isinstance(conversation_id, int) or isinstance(conversation_id, bool)
            or not 0 < conversation_id <= 9223372036854775807
            or not isinstance(message_id, int) or isinstance(message_id, bool)
            or not 0 < message_id <= 9223372036854775807
            or conversation_id not in allowed_conversations):
        return None
    return {"conversation_id": conversation_id, "message_id": message_id}


def _origin_allowed(origin: str | None) -> bool:
    allowed = {item.strip() for item in os.environ.get("RESCUEIQ_REALTIME_ALLOWED_ORIGINS", "").split(",") if item.strip()}
    if not origin or not allowed:
        return False
    try:
        parsed = urlparse(origin)
        # Accessing .port validates malformed/out-of-range port values.
        _ = parsed.port
        normalized = f"{parsed.scheme}://{parsed.netloc}"
        # Origin headers are scheme/host/port only; reject malformed values rather than
        # silently normalizing paths, credentials, queries or fragments.
        if (parsed.scheme != "https" or not parsed.hostname or parsed.path
                or parsed.query or parsed.fragment or parsed.username or parsed.password
                or origin != normalized):
            return False
        return normalized in allowed
    except ValueError:
        return False


def _claim_connection(client, user_id: int, connection_id: str) -> bool:
    key = f"rescueiq:realtime:connections:{user_id}"
    count = client.eval(
        "local t = redis.call('TIME'); "
        "local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000); "
        "local expiry_ms = now_ms + tonumber(ARGV[2]); "
        "redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now_ms); "
        "redis.call('ZADD', KEYS[1], expiry_ms, ARGV[1]); "
        "redis.call('PEXPIRE', KEYS[1], ARGV[3]); "
        "local count = redis.call('ZCARD', KEYS[1]); "
        "if count > tonumber(ARGV[4]) then redis.call('ZREM', KEYS[1], ARGV[1]); return 0 end; "
        "return count",
        1, key, connection_id, CONNECTION_LEASE_SECONDS * 1000,
        CONNECTION_LEASE_SECONDS * 2000, MAX_CONNECTIONS_PER_USER
    )
    return 0 < int(count) <= MAX_CONNECTIONS_PER_USER


def _refresh_connection(client, user_id: int, connection_id: str) -> bool:
    key = f"rescueiq:realtime:connections:{user_id}"
    return bool(client.eval(
        "local t = redis.call('TIME'); "
        "local now_ms = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000); "
        "local score = redis.call('ZSCORE', KEYS[1], ARGV[1]); "
        "if score and tonumber(score) > now_ms then "
        "redis.call('ZADD', KEYS[1], now_ms + tonumber(ARGV[2]), ARGV[1]); "
        "redis.call('PEXPIRE', KEYS[1], ARGV[3]); return 1 end; "
        "redis.call('ZREM', KEYS[1], ARGV[1]); return 0",
        1, key, connection_id, CONNECTION_LEASE_SECONDS * 1000,
        CONNECTION_LEASE_SECONDS * 2000
    ))


def notifications(ws):
    if not _origin_allowed(request.headers.get("Origin")):
        ws.close(reason="origin not allowed")
        return

    # Authenticate in the first frame so bearer tickets never enter proxy URLs or access logs.
    try:
        auth_frame = ws.receive(timeout=AUTH_TIMEOUT_SECONDS)
        claims = _verify_ticket(_parse_auth_frame(auth_frame))
    except (ValueError, TypeError, json.JSONDecodeError):
        ws.close(reason="invalid or expired ticket")
        return

    redis_url = os.environ.get("RESCUEIQ_REALTIME_REDIS_URL", "").strip()
    if not redis_url.startswith(("redis://", "rediss://")):
        ws.close(reason="gateway unavailable")
        return
    client = None
    connection_id = uuid.uuid4().hex
    connection_key = f"rescueiq:realtime:connections:{claims['sub']}"
    claimed = False
    pubsub = None
    try:
        client = redis.Redis.from_url(redis_url, socket_connect_timeout=3, socket_timeout=3, decode_responses=True)
        consumed = client.set(
            f"rescueiq:realtime:ticket:{claims['jti']}", "used",
            nx=True, ex=max(1, claims["exp"] - int(time.time()))
        )
        if not consumed:
            ws.close(reason="ticket already used")
            return
        # Recheck expiry immediately before opening the live subscription;
        # a ticket that expires during Redis setup is never promoted to ready.
        if claims["exp"] <= int(time.time()):
            ws.close(reason="ticket expired")
            return
        claimed = _claim_connection(client, claims["sub"], connection_id)
        if not claimed:
            ws.close(reason="connection limit reached")
            return
        pubsub = client.pubsub(ignore_subscribe_messages=True)
        channels = [f"rescueiq:network:conversation:{item}" for item in claims["conversations"]]
        pubsub.subscribe(*channels)
        if claims["exp"] <= int(time.time()):
            ws.close(reason="ticket expired")
            return
        ws.send(json.dumps({"type": "ready", "conversation_ids": claims["conversations"]}))
        deadline = claims["exp"]
        last_lease_refresh = time.monotonic()
        while int(time.time()) < deadline:
            if time.monotonic() - last_lease_refresh >= 30:
                if not _refresh_connection(client, claims["sub"], connection_id):
                    ws.close(reason="connection lease lost")
                    return
                last_lease_refresh = time.monotonic()
            incoming = ws.receive(timeout=0.1)
            if incoming is not None:
                try:
                    renewed_claims = _verify_ticket(_parse_renew_frame(incoming))
                except (ValueError, TypeError, json.JSONDecodeError):
                    ws.close(reason="invalid authorization renewal")
                    return
                if (renewed_claims["sub"] != claims["sub"]
                        or renewed_claims["conversations"] != claims["conversations"]
                        or renewed_claims["exp"] <= int(time.time())):
                    ws.close(reason="authorization scope changed; reconnect")
                    return
                consumed_renewal = client.set(
                    f"rescueiq:realtime:ticket:{renewed_claims['jti']}", "used",
                    nx=True, ex=max(1, renewed_claims["exp"] - int(time.time()))
                )
                if not consumed_renewal:
                    ws.close(reason="authorization renewal already used")
                    return
                # Every renewal ticket is freshly minted by Flask after it
                # rechecks current membership and organization status.
                claims = renewed_claims
                deadline = claims["exp"]
                ws.send(json.dumps({"type": "renewed", "expires_at": deadline},
                                   separators=(",", ":")))
            event = pubsub.get_message(timeout=0.5)
            if event and event.get("type") == "message":
                notification = _parse_notification(event.get("data", ""), claims["conversations"])
                if notification is None:
                    continue
                ws.send(json.dumps({
                    "type": "network.message.created",
                    "conversation_id": notification["conversation_id"],
                    "message_id": notification["message_id"],
                }, separators=(",", ":")))
        ws.close(reason="ticket expired; reconnect for fresh authorization")
    except Exception:
        app.logger.exception("Realtime gateway connection ended")
        try:
            ws.close(reason="gateway connection ended")
        except Exception:
            pass
    finally:
        if pubsub is not None:
            try:
                pubsub.close()
            except Exception:
                app.logger.warning("Realtime Pub/Sub cleanup failed")
        try:
            if claimed:
                client.zrem(connection_key, connection_id)
        except Exception:
            app.logger.warning("Realtime connection lease cleanup failed")
        finally:
            if client is not None:
                client.close()


# Register the handler without replacing its Python name; this also keeps the
# request handler directly testable without a live WebSocket transport.
sock.route("/ws")(notifications)

@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    redis_url = os.environ.get("RESCUEIQ_REALTIME_REDIS_URL", "").strip()
    if not redis_url.startswith(("redis://", "rediss://")):
        return {"status": "not_ready", "reason": "redis_not_configured"}, 503
    client = None
    try:
        client = redis.Redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2)
        client.ping()
    except Exception:
        return {"status": "not_ready", "reason": "redis_unavailable"}, 503
    finally:
        if client is not None:
            client.close()
    if len(os.environ.get("RESCUEIQ_REALTIME_TICKET_SECRET", "")) < 32:
        return {"status": "not_ready", "reason": "ticket_secret_missing"}, 503
    origins = [item.strip() for item in os.environ.get("RESCUEIQ_REALTIME_ALLOWED_ORIGINS", "").split(",") if item.strip()]
    if not origins:
        return {"status": "not_ready", "reason": "origins_missing"}, 503
    if len(origins) > 20 or len(set(origins)) != len(origins) or any(not _origin_allowed(item) for item in origins):
        return {"status": "not_ready", "reason": "origins_invalid"}, 503
    return {"status": "ready"}


if __name__ == "__main__":
    from werkzeug.serving import run_simple
    run_simple("0.0.0.0", int(os.environ.get("PORT", "8080")), app, threaded=True, use_reloader=False)
