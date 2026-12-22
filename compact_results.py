"""Compact FastMCP replies without changing any JSON values or tool schemas."""
import ctypes
import json
import os
import sys

from mcp.types import TextContent
from pydantic_core import to_json


def _lumo_parent():
    """Check only the launching executable. This selects formatting, never permissions."""
    if sys.platform != "darwin":
        return False
    try:
        path = ctypes.create_string_buffer(4096)
        lookup = ctypes.CDLL("/usr/lib/libproc.dylib").proc_pidpath
        lookup.argtypes = (ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32)
        lookup.restype = ctypes.c_int
        if lookup(os.getppid(), path, len(path)) <= 0:
            return False
        return path.value.endswith((
            b"/Lumo.app/Contents/MacOS/lumo-desktop",
            b"/Lumo Tools.app/Contents/MacOS/lumo-tools",
        ))
    except (AttributeError, OSError, ctypes.ArgumentError):
        return False


def structured_mode():
    """Use both representations for unknown clients and unrecognized settings."""
    mode = os.environ.get("LUMO_MCP_OUTPUT", "auto")
    return mode == "structured" or (mode == "auto" and _lumo_parent())


def compact_result(raw, *, structured=False):
    """Keep all blocks unless they are an exact SDK serialization of the same data."""
    try:
        paired = isinstance(raw, tuple) and len(raw) == 2 and isinstance(raw[1], dict)
        blocks, data = raw if paired else (raw, None)
        if not isinstance(blocks, list) or not blocks:
            return raw
        packed = []
        for block in blocks:
            if not isinstance(block, TextContent) or set(block.model_dump(exclude_none=True)) != {"type", "text"}:
                return raw
            value = json.loads(block.text)
            # Round-trip only the known FastMCP layout. Preserve custom text, duplicate
            # keys, noncanonical numbers, warnings and mixed media verbatim.
            if not isinstance(value, (dict, list)) or to_json(value, indent=2).decode() != block.text:
                return raw
            packed.append(block.model_copy(update={"text": to_json(value).decode()}))
        if not paired:
            return packed
        if structured:
            # FastMCP renders list returns as one text block per row.
            if len(packed) == 1 and to_json(data).decode() == packed[0].text:
                return ([], data)
            if set(data) == {"result"} and isinstance(data["result"], list):
                rows = data["result"]
                if len(rows) == len(packed) and all(
                    to_json(row).decode() == block.text for row, block in zip(rows, packed)
                ):
                    return ([], data)
        return (packed, data)
    except (TypeError, ValueError, OverflowError, RecursionError, UnicodeError):
        # Formatting failure must never cause an operation to be retried.
        return raw
