"""The Terminal service and the stdio bridge share a short-lived local credential."""

import os
import secrets
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path

HOST = "127.0.0.1"
PORT = 8765
URL = f"http://{HOST}:{PORT}/mcp"
TOKEN_PATH = Path(__file__).resolve().with_name(".reminders-token")
TOOLS = frozenset(
    {
        "list_lists",
        "list_items",
        "search_items",
        "add_item",
        "add_items",
        "update_item",
        "complete_item",
        "complete_items",
        "delete_item",
        "delete_items",
        "clear_completed",
        "get_item",
        "find_items",
        "daily_briefing",
        "completion_history",
        "productivity_report",
        "create_list",
        "rename_list",
        "move_items",
        "reschedule_items",
        "set_recurrence",
        "set_alarm",
        "set_location_alarm",
        "remove_alarm",
        "list_tags",
        "edit_tags",
        "list_sections",
        "set_section",
        "edit_checklist",
        "list_flagged",
        "set_flag",
        "parent_reminder",
        "native_tags",
        "append_note",
        "set_priorities",
        "copy_as_template",
        "agenda",
        "reopen_items",
        "batch_edit_tags",
        "find_duplicates",
    }
)


def read_token() -> str:
    try:
        fd = os.open(TOKEN_PATH, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        raise RuntimeError(
            "Reminders server is offline. Run bash start.command in the project folder."
        ) from None
    with os.fdopen(fd, "r", encoding="ascii") as f:
        info = os.fstat(f.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
            or info.st_size != 64
        ):
            raise RuntimeError("Unsafe Reminders credential file. Restart the local service.")
        token = f.read(65)
        if len(token) != 64 or not all(c in "0123456789abcdef" for c in token):
            raise RuntimeError("Invalid Reminders credential. Restart the local service.")
        return token


@contextmanager
def publish_token():
    """Publish only after owning the listening socket. Never log this value."""
    value = secrets.token_hex(32)
    with tempfile.NamedTemporaryFile(dir=TOKEN_PATH.parent, prefix=".token-", delete=False) as f:
        tmp = Path(f.name)
        f.write(value.encode("ascii"))
    try:
        os.replace(tmp, TOKEN_PATH)
        try:
            yield value
        finally:
            # A later process may already have restarted after a clean shutdown.
            if TOKEN_PATH.exists() and secrets.compare_digest(read_token(), value):
                TOKEN_PATH.unlink(missing_ok=True)
    finally:
        tmp.unlink(missing_ok=True)
