"""Portable annotations. Only edit the connector's own block at the end of Notes."""

import json
import re
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from uuid import UUID

_BEGIN = "[Lumo Reminders]"
_END = "[/Lumo Reminders]"
_TAG = re.compile(r"[\w-]{1,64}")
_INLINE = re.compile(r"(?<![\w/#])#([\w-]{1,64})(?![\w-])")


def label(text, field="section"):
    value = text.strip()
    if (
        not value
        or len(value) > 250
        or any(ord(c) < 32 for c in value)
        or len(value.splitlines()) > 1
        or _BEGIN in value
        or _END in value
    ):
        raise ValueError(f"Use a non-empty, single-line {field} of at most 250 characters.")
    return value


def tag_name(value):
    name = value.strip().removeprefix("#")
    if not _TAG.fullmatch(name):
        raise ValueError("Tags accept 1–64 letters, digits, underscores or hyphens.")
    return name.casefold()


def tags_in(text):
    return sorted({v.casefold() for v in _INLINE.findall(text or "")})


def unpack(note):
    """A manually edited or unrecognized block is ordinary text. Never silently remove it."""
    raw = note or ""
    plain, marker, tail = raw.rpartition(_BEGIN + "\n")
    data = dict(tags=[], section=None, checklist=[])
    if not marker or (plain and not plain.endswith("\n\n")) or not tail.endswith("\n" + _END):
        return raw, data
    try:
        parts = tail.split("\n")[:-1]
        if parts and parts[0].startswith("Section: "):
            data["section"] = label(parts.pop(0)[9:])
        if parts and parts[0].startswith("Tags: "):
            data["tags"] = sorted({tag_name(v) for v in parts.pop(0)[6:].split()})
        for line in parts:
            if not line.startswith(("[ ] ", "[x] ", "[X] ")):
                raise ValueError
            data["checklist"].append({"text": label(line[4:], "step"), "done": line[1] != " "})
        body = plain[:-2] if plain else ""
        # Avoid rewriting even a partially edited block that we can't round-trip.
        if pack(body, data) != raw:
            raise ValueError
        return body, data
    except ValueError:
        return raw, dict(tags=[], section=None, checklist=[])


def pack(body, data):
    lines = []
    if data["section"]:
        lines.append("Section: " + label(data["section"]))
    if data["tags"]:
        lines.append("Tags: " + " ".join("#" + name for name in sorted(set(data["tags"]))))
    for item in data["checklist"]:
        lines.append(("[x] " if item["done"] else "[ ] ") + label(item["text"], "step"))
    if not lines:
        return body or None
    return ((body + "\n\n") if body else "") + "\n".join([_BEGIN, *lines, _END])


def metadata(r):
    body, data = unpack(r.notes())
    data["inline_tags"] = tags_in((r.title() or "") + "\n" + body)
    return data


def annotate(r, *, notes=None, tags=None, section=None, checklist=None):
    body, data = unpack(r.notes())
    if notes is not None:
        body = notes
    if tags is not None:
        data["tags"] = sorted({tag_name(v) for v in tags})
    if section is not None:
        data["section"] = label(section) if section else None
    if checklist is not None:
        data["checklist"] = checklist
    r.setNotes_(pack(body, data))


def names(rows, field):
    counts = Counter()
    for r in rows:
        meta = metadata(r)
        if field == "section":
            if meta["section"]:
                counts[meta["section"]] += 1
        else:
            counts.update(set(meta["tags"] + meta["inline_tags"]))
    return [{"name": k, "count": n} for k, n in sorted(counts.items(), key=lambda p: p[0].casefold())]


# Only constant program text goes to osascript. An item ID is a separate argument.
# Fail closed if AppleScript's ID cannot be matched to the EventKit UUID.
_FLAG_SCRIPT = r"""
on run argv
    set mode to item 1 of argv
    tell application "/System/Applications/Reminders.app"
        if mode is "list" then
            set matches to id of every reminder whose flagged is true
            set AppleScript's text item delimiters to linefeed
            return matches as text
        end if
        set targetID to item 2 of argv
        set targetReminder to reminder id targetID
        if (id of targetReminder as text) is not targetID then error "Mismatched reminder"
        if mode is "parent" then
            set parentObject to container of targetReminder
            if class of parentObject is reminder then return id of parentObject as text
            return ""
        end if
        set flagged of targetReminder to (mode is "on")
        return flagged of targetReminder as text
    end tell
end run
"""


def run_flag(mode, item_id=None):
    args = ["/usr/bin/osascript", "-e", _FLAG_SCRIPT, mode]
    if item_id is not None:
        key = UUID(item_id.removeprefix("x-apple-reminder://"))
        args.append("x-apple-reminder://" + str(key).upper())
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=45, check=True)
    except (subprocess.SubprocessError, OSError):
        raise RuntimeError(
            "Reminders automation failed. Check Reminders Helper’s Automation permission "
            "for Reminders and verify the reminder ID before retrying."
        ) from None
    return result.stdout.strip()


def flagged_ids():
    ids = run_flag("list").splitlines()
    return {str(UUID(v.removeprefix("x-apple-reminder://"))) for v in ids if v}


def native_tag_request(r, operation, tag):
    """Only invoke a locally configured Shortcuts UUID. No model-selected program or path."""
    base = Path(__file__).resolve().parent
    if base.parts[-3:] == ("Reminders Helper.app", "Contents", "Resources"):
        base = base.parents[2]
    config = base / ".native-tags-shortcut"
    if not config.is_file():
        raise ValueError(
            "Native tags need a configured Apple Shortcut. See NATIVE-TAGS.md. "
            "Use edit_tags for note tags only if the user requests this."
        )
    try:
        shortcut = str(UUID(config.read_text(encoding="utf-8").strip()))
    except (ValueError, OSError):
        raise ValueError("Invalid native tag Shortcut configuration. See NATIVE-TAGS.md.") from None
    payload = {
        "operation": operation,
        "tag": tag,
        "title": r.title(),
        "list": r.calendar().title(),
        "item_id": r.calendarItemIdentifier(),
    }
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "request.json", Path(tmp) / "result.txt"
        src.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        try:
            subprocess.run(
                [
                    "/usr/bin/shortcuts",
                    "run",
                    shortcut,
                    "-i",
                    str(src),
                    "-o",
                    str(dst),
                    "--output-type",
                    "public.plain-text",
                ],
                check=True,
                timeout=60,
                capture_output=True,
            )
            if not dst.is_file() or dst.stat().st_size > 32768:
                raise ValueError
            result = dst.read_text(encoding="utf-8").strip().splitlines()
            if not result or result[0] != "OK":
                raise ValueError
            names = [t.strip().removeprefix("#") for t in result[1:] if t.strip()]
            if operation != "read" and (tag.casefold() in {v.casefold() for v in names}) != (
                operation == "add"
            ):
                raise ValueError
        except (subprocess.SubprocessError, OSError, ValueError):
            raise RuntimeError(
                "The Shortcut did not confirm the result. Check Reminders before retrying."
            ) from None
    return {"item_id": payload["item_id"], "native_tags": names, "source": "Apple Shortcuts"}
