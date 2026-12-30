"""Persistent Redis-backed WebSocket gateway for scoped RescueIQ notifications."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
from urllib.parse import urlparse

import redis
from flask import Flask, request
from flask_sock import Sock

app = Flask(__name__)
sock = Sock(app)
MAX_TICKET_LIFETIME_SECONDS = 60
MAX_CONVERSATIONS = 10
MAX_CONNECTIONS_PER_USER = 5
CONNECTION_LEASE_SECONDS = 120


def _decode_part(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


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
    if (not isinstance(claims.get("sub"), int) or isinstance(claims.get("sub"), bool)
            or not isinstance(expiry, int) or isinstance(expiry, bool) or expiry <= now
            or not isinstance(claims.get("jti"), str) or not 20 <= len(claims["jti"]) <= 128
            or expiry > now + MAX_TICKET_LIFETIME_SECONDS + 5
            or not isinstance(conversations, list) or not 1 <= len(conversations) <= MAX_CONVERSATIONS
            or any(not isinstance(item, int) or isinstance(item, bool) or item <= 0 for item in conversations)
            or len(set(conversations)) != len(conversations)):
        raise ValueError("invalid claims")
    return claims


def _origin_allowed(origin: str | None) -> bool:
    allowed = {item.strip() for item in os.environ.get("RESCUEIQ_REALTIME_ALLOWED_ORIGINS", "").split(",") if item.strip()}
    if not origin or not allowed:
        return False
    parsed = urlparse(origin)
    normalized = f"{parsed.scheme}://{parsed.netloc}"
    return normalized in allowed and parsed.scheme == "https"


@sock.route("/ws")
def notifications(ws):
    if not _origin_allowed(request.headers.get("Origin")):
        ws.close(reason="origin not allowed")
        return
    try:
        claims = _verify_ticket(request.args.get("ticket", ""))
    except ValueError:
        ws.close(reason="invalid or expired ticket")
        return
    redis_url = os.environ.get("RESCUEIQ_REALTIME_REDIS_URL", "").strip()
    if not redis_url.startswith(("redis://", "rediss://")):
        ws.close(reason="gateway unavailable")
        return
    client = redis.Redis.from_url(redis_url, socket_connect_timeout=3, socket_timeout=3, decode_responses=True)
    try:
        consumed = client.set(
            f"rescueiq:realtime:ticket:{claims['jti']}", "used",
            nx=True, ex=max(1, claims["exp"] - int(time.time()))
        )
    except Exception:
        client.close()
        ws.close(reason="gateway unavailable")
        return
    if not consumed:
        client.close()
        ws.close(reason="ticket already used")
        return
    connection_key = "rescueiq:realtime:connections:" + str(claims["sub"])
    try:
        count = client.eval(
            "local n=redis.call('INCR', KEYS[1]); if n==1 then redis.call('EXPIRE', KEYS[1], ARGV[1]); end; return n",
            1, connection_key, CONNECTION_LEASE_SECONDS
        )
    except Exception:
        client.close()
        ws.close(reason="gateway unavailable")
        return
    if count > MAX_CONNECTIONS_PER_USER:
        client.decr(connection_key)
        client.close()
        ws.close(reason="connection limit reached")
        return
    pubsub = client.pubsub(ignore_subscribe_messages=True)
    channels = [f"rescueiq:network:conversation:{item}" for item in claims["conversations"]]
    try:
        pubsub.subscribe(*channels)
        ws.send(json.dumps({"type": "ready", "conversation_ids": claims["conversations"]}))
        deadline = min(claims["exp"], int(time.time()) + MAX_TICKET_LIFETIME_SECONDS)
        last_lease_refresh = time.monotonic()
        while int(time.time()) < deadline:
            if time.monotonic() - last_lease_refresh >= 30:
                client.expire(connection_key, CONNECTION_LEASE_SECONDS)
                last_lease_refresh = time.monotonic()
            incoming = ws.receive(timeout=0.1)
            if incoming is not None:
                # Client frames are deliberately not accepted as commands.
                ws.close(reason="client messages are not supported")
                return
            event = pubsub.get_message(timeout=0.5)
            if event and event.get("type") == "message":
                try:
                    payload = json.loads(event["data"])
                    conversation_id = int(payload.get("conversation_id", 0))
                    message_id = int(payload.get("message_id", 0))
                    if conversation_id not in claims["conversations"] or message_id <= 0:
                        continue
                    ws.send(json.dumps({
                        "type": "network.message.created",
                        "conversation_id": conversation_id,
                        "message_id": message_id,
                    }, separators=(",", ":")))
                except (ValueError, TypeError, json.JSONDecodeError):
                    continue
        ws.close(reason="ticket expired; reconnect for fresh authorization")
    except Exception:
        app.logger.exception("Realtime gateway connection ended")
        try:
            ws.close(reason="gateway connection ended")
        except Exception:
            pass
    finally:
        try:
            pubsub.close()
        finally:
            try:
                client.eval("local n=redis.call('DECR', KEYS[1]); if n<=0 then redis.call('DEL', KEYS[1]); end; return n", 1, connection_key)
            finally:
                client.close()


@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    redis_url = os.environ.get("RESCUEIQ_REALTIME_REDIS_URL", "").strip()
    if not redis_url.startswith(("redis://", "rediss://")):
        return {"status": "not_ready", "reason": "redis_not_configured"}, 503
    try:
        redis.Redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2).ping()
    except Exception:
        return {"status": "not_ready", "reason": "redis_unavailable"}, 503
    if len(os.environ.get("RESCUEIQ_REALTIME_TICKET_SECRET", "")) < 32:
        return {"status": "not_ready", "reason": "ticket_secret_missing"}, 503
    if not os.environ.get("RESCUEIQ_REALTIME_ALLOWED_ORIGINS", "").strip():
        return {"status": "not_ready", "reason": "origins_missing"}, 503
    return {"status": "ready"}


if __name__ == "__main__":
    from simple_websocket.ws import Server
    from werkzeug.serving import run_simple
    run_simple("0.0.0.0", int(os.environ.get("PORT", "8080")), app, threaded=True, use_reloader=False)
