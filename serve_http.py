#!/usr/bin/env python3
"""Run from Terminal to keep Reminders permission with the Mac's Terminal app."""
import secrets
import signal
import socket
import sys

import uvicorn
from starlette.datastructures import Headers
from starlette.responses import PlainTextResponse

import local_transport as local
from reminders_mcp import mcp


def application(server, token):
    backend = server.streamable_http_app()
    expected = ("Bearer " + token).encode("ascii")

    async def secured(scope, receive, send):
        if scope["type"] == "http":
            headers = Headers(scope=scope)
            values = headers.getlist("authorization")
            if "origin" in headers:
                return await PlainTextResponse("Browser access disabled", 403)(scope, receive, send)
            if len(values) != 1 or not secrets.compare_digest(values[0].encode("latin1"), expected):
                return await PlainTextResponse("Unauthorized", 401)(scope, receive, send)
        await backend(scope, receive, send)

    return secured


def main():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((local.HOST, local.PORT))
            sock.listen()
        except OSError as exc:
            print(f"Cannot start on {local.URL}: {exc}. If already running, use bridge_stdio.py --check.",
                  file=sys.stderr)
            return 1
        with local.publish_token() as token:
            config = uvicorn.Config(application(mcp, token), host=local.HOST, port=local.PORT,
                                    proxy_headers=False, access_log=False, log_level="warning",
                                    ws="none", lifespan="on", timeout_graceful_shutdown=5)
            service = uvicorn.Server(config)
            print(f"Reminders MCP on {local.URL}. Leave this window open. Press Ctrl+C to stop.",
                  flush=True)
            service.run(sockets=[sock])
            return 0 if service.started else 1


if __name__ == "__main__":
    # Uvicorn replays SIGTERM after graceful shutdown. Unwind the token context first.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    signal.signal(signal.SIGHUP, lambda *_: sys.exit(0))
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(0)
