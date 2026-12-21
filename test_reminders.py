"""Regression checks. Run with .venv/bin/python -B -m unittest -v test_reminders.

The integration test starts an isolated service on a spare loopback port using
a synthetic store. There is no path from the test server to a real EKEventStore.
"""
import asyncio
import json
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import local_transport as local
import reminders_mcp as app
from due_dates import format_due, parse_due

ROOT = Path(__file__).resolve().parent


class Calendar:
    def __init__(self, uid, name, writable=True):
        self.uid, self.name, self.writable = uid, name, writable

    def calendarIdentifier(self): return self.uid
    def title(self): return self.name
    def allowsContentModifications(self): return self.writable
    def source(self): return SimpleNamespace(title=lambda: "Synthetic")


class Reminder:
    def __init__(self, uid, title, cal, done=False):
        self.uid, self.name, self.cal, self.done = uid, title, cal, done
        self.memo, self.due, self.level, self.rules = None, None, 0, []
        self.modified = 1

    @classmethod
    def reminderWithEventStore_(cls, store):
        store.next_id += 1
        return cls(str(store.next_id), "", None)

    def calendarItemIdentifier(self): return self.uid
    def title(self): return self.name
    def calendar(self): return self.cal
    def isCompleted(self): return self.done
    def notes(self): return self.memo
    def priority(self): return self.level
    def recurrenceRules(self): return self.rules
    def dueDateComponents(self): return self.due
    def lastModifiedDate(self): return self.modified
    def setTitle_(self, v): self.name = v
    def setCalendar_(self, v): self.cal = v
    def setCompleted_(self, v): self.done = v
    def setNotes_(self, v): self.memo = v
    def setPriority_(self, v): self.level = v
    def addRecurrenceRule_(self, rule): self.rules.append(rule)
    def setDueDateComponents_(self, v): self.due = v


class FakeStore:
    def __init__(self):
        self.cals = [Calendar("h", "Home"), Calendar("w", "Work"), Calendar("x", "Home"),
                     Calendar("ro", "Shared", False)]
        rows = [Reminder("a", "Milk", self.cals[0]), Reminder("b", "Milk", self.cals[1]),
                Reminder("c", "Done", self.cals[2], True), Reminder("d", "Private", self.cals[3])]
        self.rows = {r.uid: r for r in rows}
        self.pending = []
        self.next_id = 100
        self.fail_stage = self.fail_commit = False
        self.commits = self.fetches = self.resets = 0

    def calendarsForEntityType_(self, kind): return self.cals
    def defaultCalendarForNewReminders(self): return self.cals[0]
    def calendarItemWithIdentifier_(self, uid): return self.rows.get(uid)
    def predicateForRemindersInCalendars_(self, cals): return cals, None
    def predicateForIncompleteRemindersWithDueDateStarting_ending_calendars_(self, a, b, cals):
        return cals, False

    def predicateForCompletedRemindersWithCompletionDateStarting_ending_calendars_(self, a, b, cals):
        return cals, True

    def fetchRemindersMatchingPredicate_completion_(self, predicate, callback):
        self.fetches += 1
        self.last_predicate = predicate
        cals, done = predicate
        callback([r for r in self.rows.values() if (cals is None or r.cal in cals)
                  and (done is None or r.done == done)])

    def saveReminder_commit_error_(self, r, commit, error):
        assert not commit
        if self.fail_stage and self.pending:
            return False, "mock stage failure"
        self.pending.append(("save", r))
        return True, None

    def removeReminder_commit_error_(self, r, commit, error):
        assert not commit
        self.pending.append(("delete", r))
        return True, None

    def commit_(self, error):
        if self.fail_commit:
            return False, "mock commit failure"
        self.commits += 1
        for op, r in self.pending:
            if op == "save":
                r.modified += 1
                self.rows[r.uid] = r
            else:
                del self.rows[r.uid]
        self.pending.clear()
        return True, None

    def reset(self):
        self.resets += 1
        self.pending.clear()


def substitute(store):
    return patch.multiple(app, _STORE=store, EKEventStore=None, EKReminder=Reminder,
                          _ensure_access=lambda: None, _PREVIEWS={})


class Logic(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        patcher = substitute(self.store)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_all_day_and_offsets(self):
        for value in ["2028-02-29", "2026-12-21T00:00", "2026-12-21T09:01:35-05:00",
                      "2026-12-21T08:00+05:30"]:
            self.assertEqual(format_due(parse_due(value)), value)
        self.assertEqual(format_due(parse_due("2026-12-21T18:33Z")), "2026-12-21T18:33+00:00")
        self.assertEqual(parse_due("2026-12-21").calendar().calendarIdentifier(), "gregorian")
        for bad in ("2026-02-29", "2026-01-02junk", "2026-01-02T09:00+05:75", "  "):
            self.assertRaises(ValueError, parse_due, bad)

    def test_no_ambiguous_changes(self):
        for fn in (app.complete_item, app.delete_item):
            self.assertRaises(ValueError, fn, title="Milk")
        self.assertRaises(ValueError, app.update_item, title="Milk", notes="x")
        self.assertRaises(ValueError, app.add_item, "x", list_name="Home")
        self.assertRaises(ValueError, app.clear_completed, list_name="")
        self.assertRaises(ValueError, app.delete_item, item_id="b", list_id="h")
        self.assertRaises(ValueError, app.complete_items, item_ids=["a", "a"])
        self.assertRaises(ValueError, app.complete_items, item_ids=["a", "b"], list_id="h")
        self.assertRaises(ValueError, app.complete_item, item_id="c")
        self.assertRaises(PermissionError, app.add_item, "x", list_id="ro")
        self.assertRaises(PermissionError, app.delete_item, item_id="d")
        self.assertEqual(self.store.commits, 0)

    def test_scoped_read_and_direct_id(self):
        app.update_item(item_id="a", notes="x")
        self.assertEqual(self.store.fetches, 0)
        self.assertEqual([r["id"] for r in app.list_items(list_id="h")], ["a"])
        self.assertEqual(self.store.last_predicate, ([self.store.cals[0]], False))
        self.assertEqual(app.clear_completed(list_id="h")["deleted_count"], 0)
        self.assertEqual(self.store.last_predicate, ([self.store.cals[0]], True))

    def test_preview_changed_expired_or_replayed(self):
        key = app.delete_item(item_id="a")["confirmation"]
        self.assertRaises(ValueError, app.delete_item, item_id="b", confirmation=key)
        self.assertRaises(ValueError, app.delete_item, item_id="a", confirmation=key)
        key = app.delete_item(item_id="a")["confirmation"]
        self.store.rows["a"].modified += 1
        self.assertRaises(ValueError, app.delete_item, item_id="a", confirmation=key)
        key = app.clear_completed()["confirmation"]
        self.store.rows["b"].done = True
        self.assertRaises(ValueError, app.clear_completed, confirmation=key)
        key = app.clear_completed()["confirmation"]
        with patch.object(app.time, "monotonic", return_value=time.monotonic()+360):
            self.assertRaises(ValueError, app.clear_completed, confirmation=key)
        self.assertEqual(self.store.commits, 0)

    def test_preflight_and_failed_writes(self):
        specs = [app.NewItem(title="One"), app.NewItem(title="Two")]
        self.assertRaises(ValueError, app.add_items, specs + [app.NewItem(title=" ")])
        self.assertEqual(self.store.pending, [])
        for failure in ("fail_stage", "fail_commit"):
            setattr(self.store, failure, True)
            self.assertRaises(RuntimeError, app._invoke, app.add_items, (specs,), {})
            self.assertEqual(self.store.pending, [])
            self.assertEqual(len(self.store.rows), 4)
            setattr(self.store, failure, False)
        self.assertEqual(self.store.resets, 2)
        app.add_items(specs)
        self.assertEqual(self.store.commits, 1)
        self.assertEqual(len(self.store.rows), 6)

    def test_missing_server_or_unsafe_token(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(local, "TOKEN_PATH", Path(tmp)/"token"):
            self.assertRaises(RuntimeError, local.read_token)
            with local.publish_token() as value:
                self.assertEqual(local.read_token(), value)
                local.TOKEN_PATH.chmod(0o644)
                self.assertRaises(RuntimeError, local.read_token)
                local.TOKEN_PATH.chmod(0o600)
            self.assertFalse(local.TOKEN_PATH.exists())


class Integration(unittest.TestCase):
    def test_stdio_http_all_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("reminders_mcp.py", "due_dates.py", "test_reminders.py", "serve_http.py",
                         "bridge_stdio.py", "local_transport.py"):
                shutil.copyfile(ROOT / name, folder / name)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            config = folder / "local_transport.py"
            config.write_text(config.read_text().replace("PORT = 8765", f"PORT = {port}"))
            (folder / "fake.py").write_text(
                "from test_reminders import FakeStore, substitute\n"
                "import serve_http, signal, sys\n"
                "signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))\n"
                "with substitute(FakeStore()): sys.exit(serve_http.main())\n")
            py = [sys.executable, "-E", "-s", "-B"]
            proc = subprocess.Popen(py + ["fake.py"], cwd=folder, stdout=subprocess.DEVNULL)
            token = folder / ".reminders-token"
            try:
                for _ in range(100):
                    if token.exists() or proc.poll() is not None:
                        break
                    time.sleep(0.05)
                self.assertTrue(token.exists(), "Test service failed to start")
                self.assertEqual(token.stat().st_mode & 0o777, 0o600)
                url = f"http://127.0.0.1:{port}/mcp"
                with httpx.Client(trust_env=False) as client:
                    self.assertEqual(client.post(url, json={}).status_code, 401)
                    self.assertEqual(client.post(url, json={}, headers={"Authorization":"Bearer wrong"}).status_code, 401)
                    hdr = {"Authorization":"Bearer "+token.read_text()}
                    self.assertEqual(client.post(url, json={}, headers={**hdr, "Origin":"https://example.invalid"}).status_code, 403)
                    self.assertEqual(client.post(url, json={}, headers={**hdr, "Host":"example.invalid"}).status_code, 421)
                second = subprocess.run(py + ["fake.py"], cwd=folder, timeout=5, capture_output=True)
                self.assertNotEqual(second.returncode, 0)
                self.assertEqual("Bearer "+token.read_text(), hdr["Authorization"])
                asyncio.run(asyncio.wait_for(self.exercise(folder), timeout=45))
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            self.assertFalse(token.exists())

    async def exercise(self, folder):
        params = StdioServerParameters(command=sys.executable,
                     args=["-E", "-s", "-B", str(folder / "bridge_stdio.py")], cwd=folder)
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            definitions = {t.name: t for t in (await session.list_tools()).tools}
            self.assertEqual(set(definitions), local.TOOLS)
            called = set()

            async def call(name, error=False, **kw):
                result = await session.call_tool(name, kw)
                self.assertEqual(result.isError, error, (name, result.content))
                if error:
                    return result.content[0].text
                called.add(name)
                if definitions[name].outputSchema is not None:
                    self.assertIsNotNone(result.structuredContent)
                    return result.structuredContent["result"]
                return json.loads(result.content[0].text)

            self.assertEqual(len(await call("list_lists")), 4)
            self.assertEqual(len(await call("list_items")), 3)
            self.assertEqual(len(await call("search_items", query="milk")), 2)
            self.assertIn("No reminder", await call("delete_item", error=True, item_id="missing"))
            await call("update_item", error=True, title="Milk", notes="no")
            await call("add_item", error=True, title="Test", priority=15)
            await call("add_item", error=True, title="Test", list_nam="Work")
            await call("add_items", error=True, items=[{"title":"Test","lisst":"Work"}])
            added = await call("add_item", title="New", due="2026-12-20", recurrence="weekly", priority=5)
            self.assertEqual(added["due"], "2026-12-20")
            self.assertEqual(added["recurrence"]["frequency"], "weekly")
            ids = [r["id"] for r in (await call("add_items", items=[{"title":"A"},{"title":"B"}]))["created"]]
            updated = await call("update_item", item_id=added["id"], notes="worked", due="")
            self.assertEqual(updated[0]["notes"], "worked")
            self.assertIsNone(updated[0]["due"])
            await call("complete_item", item_id=added["id"])
            await call("complete_items", item_ids=ids)
            for name, fields, count in [("delete_item", {"item_id":"b"}, 1),
                                       ("delete_items", {"item_ids":ids}, 2),
                                       ("clear_completed", {"list_id":"h"}, 1)]:
                preview = await call(name, **fields)
                self.assertEqual(preview["deleted_count"], 0)
                self.assertEqual(preview["matched_count"], count)
                done = await call(name, confirmation=preview["confirmation"], **fields)
                self.assertEqual(done["deleted_count"], count)
            self.assertEqual(called, local.TOOLS)
            self.assertEqual({r["id"] for r in await call("list_items", include_completed=True)}, {"a","c","d"})


if __name__ == "__main__":
    unittest.main()
