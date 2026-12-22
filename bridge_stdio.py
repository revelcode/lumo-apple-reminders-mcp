#!/usr/bin/env python3
"""Launch one Reminders Helper app per Lumo connection. No HTTP or Terminal."""
import argparse
import asyncio
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading

from compact_results import structured_mode

BASE = Path(__file__).resolve().parent
APP = BASE / "Reminders Helper.app"
BINARY = APP / "Contents/MacOS/RemindersHelper"
TIMEOUT = 12


def verify():
    if APP.is_symlink() or not BINARY.is_file() or not os.access(BINARY, os.X_OK):
        raise RuntimeError("Missing Reminders Helper. Run bash install.sh in the connector folder.")
    result = subprocess.run(
        ["/usr/bin/codesign", "--verify", "--strict", str(APP)],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT,
    )
    if result.returncode:
        raise RuntimeError("Reminders Helper failed verification. Rebuild with bash install.sh.")


def launch(key):
    # LaunchServices gives the app its own macOS permission identity.
    result = subprocess.run(
        ["/usr/bin/open", "-n", "-g", str(APP), "--args", key],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=TIMEOUT,
    )
    if result.returncode:
        raise RuntimeError("macOS could not launch Reminders Helper. Check the installation and reconnect.")


def connect(start):
    # The random rendezvous directory is removed before the first MCP message.
    verify()
    key = secrets.token_hex(16)
    root = Path("/private/tmp") / ("lumo-rem-" + key)
    path = root / "session"
    root.mkdir(mode=0o700)
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
            listener.bind(str(path))
            path.chmod(0o600)
            listener.listen(1)
            listener.settimeout(TIMEOUT)
            start(key)
            peer, _ = listener.accept()
            try:
                peer.settimeout(TIMEOUT)
                hello = peer.recv(3, socket.MSG_WAITALL)
                if hello not in (b"R1\n", b"R2\n"):
                    raise RuntimeError("Unexpected Reminders Helper handshake.")
                # Older signed helpers understand only the original response.
                compact = hello == b"R2\n" and structured_mode()
                peer.sendall(b"L" if compact else b"M")
                peer.settimeout(None)
                return peer
            except BaseException:
                peer.close()
                raise
    finally:
        path.unlink(missing_ok=True)
        root.rmdir()


def relay(start=launch):
    # The app receives EOF even when Lumo abruptly terminates the bridge.
    with connect(start) as peer:
        def forward():
            try:
                while chunk := os.read(0, 65536):
                    peer.sendall(chunk)
            except OSError:
                pass
            finally:
                try:
                    peer.shutdown(socket.SHUT_WR)
                except OSError:
                    pass

        threading.Thread(target=forward, daemon=True).start()
        while chunk := peer.recv(65536):
            sys.stdout.buffer.write(chunk)
            sys.stdout.buffer.flush()


async def check(access):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from local_transport import TOOLS

    params = StdioServerParameters(command=sys.executable, args=["-E", "-s", "-B", str(BASE / "bridge_stdio.py")])
    async with stdio_client(params) as pipes, ClientSession(*pipes) as session:
        await session.initialize()
        tools = (await session.list_tools()).tools
        if {t.name for t in tools} != TOOLS or len(tools) != len(TOOLS):
            raise RuntimeError("Unexpected Reminders tool catalog.")
        print(f"OK: Reminders Helper connected, {len(tools)} tools.")
        if access:
            result = await session.call_tool("list_lists", {})
            if result.isError or not isinstance((result.structuredContent or {}).get("result"), list):
                raise RuntimeError("Allow Reminders Helper in System Settings > Privacy & Security > Reminders.")
            print("OK: Reminders permission and list access. No list names displayed.")


def reason(exc):
    if isinstance(exc, BaseExceptionGroup):
        return " ".join(dict.fromkeys(reason(e) for e in exc.exceptions))
    if isinstance(exc, TimeoutError):
        return "Reminders Helper timed out. Check for a macOS prompt and reconnect."
    return str(exc) or type(exc).__name__


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the connection without reading reminders.")
    parser.add_argument("--check-access", action="store_true", help="Also test list access. May prompt.")
    args = parser.parse_args()
    try:
        if args.check or args.check_access:
            asyncio.run(asyncio.wait_for(check(args.check_access), timeout=100))
        else:
            relay()
    except Exception as exc:
        print("Reminders bridge: " + reason(exc), file=sys.stderr)
        sys.exit(1)
