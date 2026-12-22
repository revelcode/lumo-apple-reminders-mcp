"""Connect only to a private, single-use, local MCP socket."""
import os
from pathlib import Path
import socket
import stat
import sys


def run(key):
    root = Path("/private/tmp") / ("lumo-rem-" + key)
    sock = root / "session"
    for path, kind in [(root, stat.S_ISDIR), (sock, stat.S_ISSOCK)]:
        info = path.lstat()
        if not kind(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise PermissionError("The session must be private.")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(12)
        conn.connect(str(sock))
        conn.sendall(b"R2\n")
        mode = conn.recv(1)
        if mode not in (b"M", b"L"):
            return
        conn.settimeout(None)
        # LaunchServices may attach seekable /dev/null streams. Replace the
        # stream objects too, so the MCP SDK sees a non-seekable socket.
        sys.stdin = conn.makefile("r", encoding="utf-8")
        sys.stdout = conn.makefile("w", encoding="utf-8")
    from reminders_mcp import mcp
    mcp.structured_results = mode == b"L"
    mcp.run(transport="stdio")
