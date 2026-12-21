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
from Foundation import NSDate
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import local_transport as local
import organization as org
import planning as plan
import reminders_mcp as app
from due_dates import format_due, parse_due

ROOT = Path(__file__).resolve().parent


class Calendar:
    def __init__(self, uid, name, writable=True):
        self.uid, self.name, self.writable = uid, name, writable

    def calendarIdentifier(self):
        return self.uid

    def title(self):
        return self.name

    def allowsContentModifications(self):
        return self.writable

    def source(self):
        return SimpleNamespace(title=lambda: "Synthetic", sourceIdentifier=lambda: "sample")

    def isImmutable(self):
        return False

    def setTitle_(self, name):
        self.name = name

    def setSource_(self, src):
        assert src.sourceIdentifier() == "sample"

    @classmethod
    def calendarForEntityType_eventStore_(cls, kind, store):
        return cls(str(len(store.cals) + 1), "New list")


class Reminder:
    def __init__(self, uid, title, cal, done=False):
        self.uid, self.name, self.cal, self.done = uid, title, cal, done
        self.memo, self.due, self.level, self.rules = None, None, 0, []
        self.modified = 1
        self.alerts, self.start, self.url = [], None, None

    @classmethod
    def reminderWithEventStore_(cls, store):
        store.next_id += 1
        return cls(str(store.next_id), "", None)

    def calendarItemIdentifier(self):
        return self.uid

    def title(self):
        return self.name

    def calendar(self):
        return self.cal

    def isCompleted(self):
        return self.done

    def notes(self):
        return self.memo

    def priority(self):
        return self.level

    def recurrenceRules(self):
        return self.rules

    def dueDateComponents(self):
        return self.due

    def lastModifiedDate(self):
        return NSDate.dateWithTimeIntervalSince1970_(self.modified)

    def completionDate(self):
        return NSDate.date() if self.done else None

    def creationDate(self):
        return NSDate.dateWithTimeIntervalSince1970_(0)

    def startDateComponents(self):
        return self.start

    def setStartDateComponents_(self, c):
        self.start = c

    def URL(self):
        return self.url

    def setURL_(self, u):
        self.url = u

    def alarms(self):
        return self.alerts

    def setAlarms_(self, values):
        self.alerts = list(values)

    def addAlarm_(self, a):
        self.alerts.append(a)

    def removeAlarm_(self, a):
        self.alerts.remove(a)

    def setRecurrenceRules_(self, rules):
        self.rules = list(rules or [])

    def setTitle_(self, v):
        self.name = v

    def setCalendar_(self, v):
        self.cal = v

    def setCompleted_(self, v):
        self.done = v

    def setNotes_(self, v):
        self.memo = v

    def setPriority_(self, v):
        self.level = v

    def addRecurrenceRule_(self, rule):
        self.rules.append(rule)

    def setDueDateComponents_(self, v):
        self.due = v


class FakeStore:
    def __init__(self):
        self.cals = [
            Calendar("h", "Home"),
            Calendar("w", "Work"),
            Calendar("x", "Home"),
            Calendar("ro", "Shared", False),
        ]
        rows = [
            Reminder("a", "Milk", self.cals[0]),
            Reminder("b", "Milk", self.cals[1]),
            Reminder("c", "Done", self.cals[2], True),
            Reminder("d", "Private", self.cals[3]),
        ]
        self.rows = {r.uid: r for r in rows}
        self.pending = []
        self.next_id = 100
        self.fail_stage = self.fail_commit = False
        self.commits = self.fetches = self.resets = 0

    def saveCalendar_commit_error_(self, c, commit, error):
        if c not in self.cals:
            self.cals.append(c)
        return True, None

    def calendarsForEntityType_(self, kind):
        return self.cals

    def defaultCalendarForNewReminders(self):
        return self.cals[0]

    def calendarItemWithIdentifier_(self, uid):
        return self.rows.get(uid)

    def predicateForRemindersInCalendars_(self, cals):
        return cals, None

    def predicateForIncompleteRemindersWithDueDateStarting_ending_calendars_(self, a, b, cals):
        return cals, False

    def predicateForCompletedRemindersWithCompletionDateStarting_ending_calendars_(self, a, b, cals):
        return cals, True

    def fetchRemindersMatchingPredicate_completion_(self, predicate, callback):
        self.fetches += 1
        self.last_predicate = predicate
        cals, done = predicate
        callback(
            [
                r
                for r in self.rows.values()
                if (cals is None or r.cal in cals) and (done is None or r.done == done)
            ]
        )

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


def fake_automation(mode, uid=None):
    return {"list": "", "parent": "", "on": "true", "off": "false"}[mode]


def substitute(store):
    return patch.multiple(
        app,
        _STORE=store,
        EKEventStore=None,
        EKReminder=Reminder,
        EKCalendar=Calendar,
        _ensure_access=lambda: None,
        _PREVIEWS={},
    )


class Logic(unittest.TestCase):
    def setUp(self):
        self.store = FakeStore()
        patcher = substitute(self.store)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_all_day_and_offsets(self):
        for value in [
            "2028-02-29",
            "2026-12-21T00:00",
            "2026-12-21T09:01:35-05:00",
            "2026-12-21T08:00+05:30",
        ]:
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
        with patch.object(app.time, "monotonic", return_value=time.monotonic() + 360):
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
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(local, "TOKEN_PATH", Path(tmp) / "token"),
        ):
            self.assertRaises(RuntimeError, local.read_token)
            with local.publish_token() as value:
                self.assertEqual(local.read_token(), value)
                local.TOKEN_PATH.chmod(0o644)
                self.assertRaises(RuntimeError, local.read_token)
                local.TOKEN_PATH.chmod(0o600)
            self.assertFalse(local.TOKEN_PATH.exists())

    def test_dates_priority_windows_and_pagination(self):
        from datetime import datetime
        from zoneinfo import ZoneInfo

        ref = datetime(2027, 1, 4, 10, 0, tzinfo=ZoneInfo("America/New_York"))
        with (
            patch.object(plan, "now", return_value=ref),
            patch.object(plan, "zone", return_value=ref.tzinfo),
        ):
            for title, due, p in [
                ("All day", "2027-01-04", 0),
                ("Midnight", "2027-01-04T00:00", 1),
                ("East", "2027-01-05T01:00+09:00", 5),
                ("Sunday", "2027-01-03", 7),
                ("Future", "2027-01-05", 3),
            ]:
                app.add_item(title=title, due=due, priority=p)

            def titles(**kwargs):
                return {r["title"] for r in app.find_items(**kwargs)["items"]}

            self.assertEqual(titles(window="today"), {"All day", "Midnight", "East"})
            self.assertEqual(titles(window="overdue"), {"Midnight", "Sunday"})
            self.assertEqual(titles(window="last_week"), {"Sunday"})
            self.assertEqual(titles(priority="high"), {"Midnight", "Future"})
            self.assertEqual(titles(priority="low"), {"Sunday"})
            self.assertEqual(titles(first="2027-01-05", last="2027-01-05"), {"Future"})
            self.assertEqual(app.find_items(window="today", limit=2)["next_offset"], 2)
            self.assertIsNone(app.find_items(window="today", limit=2, offset=2)["next_offset"])
            self.assertEqual(
                app.daily_briefing()["counts"], dict(overdue=2, today=2, tomorrow=1, later=0, undated=3)
            )
            self.assertRaises(ValueError, app.find_items, first="2027-01-05", last="2027-01-01")
            self.assertRaises(ValueError, app.find_items, first="2027-01-05", window="today")
            self.assertRaises(ValueError, app.find_items, date_field="created", window="overdue")
            self.assertRaises(ValueError, plan.native_date, "2027-03-14T02:15")
            self.assertRaises(ValueError, plan.native_date, "2027-11-07T01:30")
            self.assertNotEqual(
                plan.timestamp(plan.native_date("2027-11-07T01:30-04:00")),
                plan.timestamp(plan.native_date("2027-11-07T01:30-05:00")),
            )

    def test_notes_round_trip_and_duplicate_steps(self):
        note = "First line\n#Blue\nsecond line!\n\n"
        x = app.add_item(
            "Subject #New",
            notes=note,
            tags=["Blue", "#sample"],
            section="Follow up",
            checklist=["Inspect", "Report"],
        )
        uid = x["id"]
        self.assertEqual(x["inline_tags"], ["blue", "new"])
        self.assertEqual(app.list_tags()["tags"][0], {"name": "blue", "count": 1})
        self.assertRaises(ValueError, app.edit_checklist, uid, "add", "inspect")
        self.assertRaises(ValueError, app.edit_checklist, uid, "rename", "Report", "Inspect")
        self.assertRaises(ValueError, app.edit_tags, uid, add=["one\ntwo"])
        self.assertRaises(ValueError, app.set_section, [uid], "bad\nsection")
        app.edit_checklist(uid, "complete", "Inspect")
        app.edit_checklist(uid, "reopen", "Inspect")
        app.edit_checklist(uid, "rename", "Report", "Deliver")
        app.edit_checklist(uid, "remove", "Deliver")
        app.edit_checklist(uid, "remove", "Inspect")
        app.edit_tags(uid, remove=["blue", "sample"])
        app.set_section([uid], "")
        self.assertEqual(app.get_item(uid)["notes"], note)
        app.edit_tags(uid, add=["A"])
        app.update_item(item_id=uid, notes="Body changed")
        result = app.get_item(uid)
        self.assertEqual(result["tags"], ["a"])
        self.assertEqual(org.unpack(result["notes"])[0], "Body changed")
        wrong = "[Lumo Reminders]\nEdited by hand\n[/Lumo Reminders]"
        self.assertEqual(org.unpack(wrong)[0], wrong)

    def test_batched_move_and_shift_guard(self):
        preview = app.move_items(["a"], "w")
        self.assertRaises(ValueError, app.move_items, ["a"], "x", preview["confirmation"])
        self.assertRaises(PermissionError, app.move_items, ["a"], "ro")
        self.assertRaises(ValueError, app.reschedule_items, ["a"], shift_days=1)
        app.update_item(item_id="a", due="2028-02-28T19:45")
        key = app.reschedule_items(["a"], shift_days=1)["confirmation"]
        self.assertRaises(ValueError, app.reschedule_items, ["a"], shift_days=5, confirmation=key)
        self.assertEqual(app.get_item("a")["due"], "2028-02-28T19:45")
        key = app.reschedule_items(["a"], shift_days=1)["confirmation"]
        out = app.reschedule_items(["a"], shift_days=1, confirmation=key)
        self.assertEqual(out["updated"][0]["due"], "2028-02-29T19:45")
        self.assertRaises(ValueError, app.reschedule_items, ["a"], shift_days=1, confirmation=key)
        self.assertRaises(ValueError, app.reschedule_items, ["c"], target_date="2027-01-01")

    def test_recurrence_and_alarms(self):
        self.assertRaises(ValueError, app.set_recurrence, "a", "weekly")
        self.assertRaises(ValueError, app.set_alarm, "a", minutes_before=10)
        self.assertRaises(ValueError, app.set_alarm, "a", at="2027-01-07")
        self.assertRaises(ValueError, app.set_alarm, "a", at="2027-01-07T09:00", in_minutes=10)
        self.assertRaises(ValueError, app.add_item, "New", url="file:///tmp/example")
        self.assertRaises(ValueError, app.add_item, "New", url="https://user:example@example.org/")
        app.update_item(item_id="a", due="2027-01-02T12:00")
        result = app.set_recurrence("a", "monthly", weekdays=["fri"], position=-1, until="2027-12-31")
        self.assertEqual(result["recurrence"]["positions"], [-1])
        self.assertEqual(result["recurrence"]["until"], "2027-12-31")
        self.assertRaises(ValueError, app.set_recurrence, "a", "monthly", month_days=[0])
        self.assertRaises(ValueError, app.set_recurrence, "a", "monthly", until="2026-01-01")
        self.assertRaises(ValueError, app.set_recurrence, "a", "weekly", weekdays=["notaday"])
        self.assertRaises(
            ValueError, app.set_recurrence, "a", "weekly", occurrences=3, until="2029-12-31"
        )
        app.set_alarm("a", minutes_before=20)
        self.assertRaises(ValueError, app.set_alarm, "a", minutes_before=20)
        self.assertRaises(ValueError, app.remove_alarm, "a", 2)
        self.assertRaises(ValueError, plan.Place, name="test", latitude=91, longitude=-50)
        app.set_alarm("a", in_minutes=30)
        key = app.remove_alarm("a", 1)["confirmation"]
        self.assertRaises(ValueError, app.remove_alarm, "a", 2, key)
        self.assertEqual(len(app.get_item("a")["alarms"]), 2)

    def test_native_helper_requires_configuration_and_identity(self):
        from uuid import uuid4

        self.assertRaises(ValueError, app.native_tags, "a")
        uid = str(uuid4()).upper()
        mock = SimpleNamespace(stdout="true")
        with patch.object(org.subprocess, "run", return_value=mock) as run:
            self.assertRaises(ValueError, org.run_flag, "on", "bad id")
            run.assert_not_called()
            self.assertEqual(org.run_flag("on", uid), "true")
            self.assertEqual(run.call_args.args[0][-1], "x-apple-reminder://" + uid)
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(org, "__file__", str(Path(tmp) / "fake.py")),
        ):
            shortcut = Path(tmp) / ".native-tags-shortcut"
            reminder = self.store.rows["b"]
            self.assertRaises(ValueError, org.native_tag_request, reminder, "read", None)
            shortcut.write_text(uid)

            def mock_shortcut(argv, **kw):
                self.assertEqual(argv[:3], ["/usr/bin/shortcuts", "run", uid.lower()])
                request = json.loads(Path(argv[4]).read_text())
                self.assertEqual(request["item_id"], "b")
                self.assertNotIn("notes", request)
                Path(argv[6]).write_text("OK\n#test")

            with patch.object(org.subprocess, "run", side_effect=mock_shortcut):
                self.assertEqual(
                    org.native_tag_request(reminder, "add", "test")["native_tags"], ["test"]
                )
                self.assertRaises(RuntimeError, org.native_tag_request, reminder, "remove", "test")

    def test_extra_write_previews_and_relative_alarm(self):
        self.assertRaises(ValueError, app.set_alarm, "a", minutes_before_start=5)
        app.update_item(item_id="a", start="2027-05-21T15:10")
        result = app.set_alarm("a", minutes_before_start=45)
        self.assertEqual(result["alarms"], [{"kind": "relative", "seconds_from_start": -2700}])
        self.assertRaises(ValueError, app.reopen_items, ["a", "c"])
        self.assertRaises(PermissionError, app.copy_as_template, ["a"], "ro")
        self.assertRaises(ValueError, app.batch_edit_tags, ["a", "b"], remove=["none"])
        self.assertRaises(ValueError, app.append_note, "a", "   ")
        commits = self.store.commits
        key = app.copy_as_template(["a"], "w")["confirmation"]
        self.assertRaises(ValueError, app.copy_as_template, ["a"], "h", key)
        self.assertEqual(len(self.store.rows), 4)
        key = app.set_priorities(["a", "b"], priority=1)["confirmation"]
        self.assertRaises(ValueError, app.set_priorities, ["a", "b"], priority=9, confirmation=key)
        key = app.batch_edit_tags(["a"], add=["one"])["confirmation"]
        self.assertRaises(ValueError, app.batch_edit_tags, ["a"], add=["two"], confirmation=key)
        self.assertEqual(self.store.commits, commits)
        self.assertEqual(app.get_item("a")["tags"], [])
        self.assertEqual(app.get_item("a")["priority"], 0)


class Integration(unittest.TestCase):
    def test_stdio_http_all_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in (
                "reminders_mcp.py",
                "due_dates.py",
                "test_reminders.py",
                "serve_http.py",
                "bridge_stdio.py",
                "local_transport.py",
                "planning.py",
                "organization.py",
            ):
                shutil.copyfile(ROOT / name, folder / name)
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            config = folder / "local_transport.py"
            config.write_text(config.read_text().replace("PORT = 8765", f"PORT = {port}"))
            (folder / "fake.py").write_text(
                "from test_reminders import FakeStore, substitute, fake_automation, org\n"
                "org.run_flag=fake_automation\n"
                "org.native_tag_request=lambda r,op,tag:{'native_tags':[tag]}\n"
                "import serve_http, signal, sys\n"
                "signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))\n"
                "with substitute(FakeStore()): sys.exit(serve_http.main())\n"
            )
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
                    self.assertEqual(
                        client.post(
                            url, json={}, headers={"Authorization": "Bearer wrong"}
                        ).status_code,
                        401,
                    )
                    hdr = {"Authorization": "Bearer " + token.read_text()}
                    self.assertEqual(
                        client.post(
                            url, json={}, headers={**hdr, "Origin": "https://example.invalid"}
                        ).status_code,
                        403,
                    )
                    self.assertEqual(
                        client.post(
                            url, json={}, headers={**hdr, "Host": "example.invalid"}
                        ).status_code,
                        421,
                    )
                second = subprocess.run(py + ["fake.py"], cwd=folder, timeout=5, capture_output=True)
                self.assertNotEqual(second.returncode, 0)
                self.assertEqual("Bearer " + token.read_text(), hdr["Authorization"])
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
        params = StdioServerParameters(
            command=sys.executable, args=["-E", "-s", "-B", str(folder / "bridge_stdio.py")], cwd=folder
        )
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            await session.initialize()
            definitions = {t.name: t for t in (await session.list_tools()).tools}
            self.assertEqual(set(definitions), local.TOOLS)
            called = set()

            async def call(name, /, error=False, **kw):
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
            await call("add_items", error=True, items=[{"title": "Test", "lisst": "Work"}])
            added = await call(
                "add_item", title="New", due="2026-12-20", recurrence="weekly", priority=5
            )
            self.assertEqual(added["due"], "2026-12-20")
            self.assertEqual(added["recurrence"]["frequency"], "weekly")
            ids = [
                r["id"]
                for r in (await call("add_items", items=[{"title": "A"}, {"title": "B"}]))["created"]
            ]
            key = added["id"]
            await call("update_item", error=True, item_id=key, due="")
            await call("set_recurrence", item_id=key, frequency="none")
            updated = await call("update_item", item_id=key, notes="worked", due="")
            self.assertEqual(updated[0]["notes"], "worked")
            self.assertIsNone(updated[0]["due"])
            await call("complete_item", item_id=added["id"])
            await call("complete_items", item_ids=ids)
            for name, fields, count in [
                ("delete_item", {"item_id": "b"}, 1),
                ("delete_items", {"item_ids": ids}, 2),
                ("clear_completed", {"list_id": "h"}, 1),
            ]:
                preview = await call(name, **fields)
                self.assertEqual(preview["deleted_count"], 0)
                self.assertEqual(preview["matched_count"], count)
                done = await call(name, confirmation=preview["confirmation"], **fields)
                self.assertEqual(done["deleted_count"], count)
            self.assertEqual(
                {r["id"] for r in await call("list_items", include_completed=True)}, {"a", "c", "d"}
            )
            await self.extra_tools(call)
            self.assertEqual(called, local.TOOLS)

    async def extra_tools(self, call):
        new = await call("create_list", name="Plans", account_id="sample")
        dest = new["id"]
        self.assertEqual((await call("rename_list", list_id=dest, new_name="Trips"))["title"], "Trips")
        x = await call(
            "add_item",
            list_id="w",
            title="Pack",
            notes="Keep this",
            tags=["travel"],
            checklist=["Tickets"],
            section="Before departure",
            start="2030-01-01",
            due="2030-01-02T10:00",
            minutes_before=30,
            url="https://example.org",
        )
        uid = x["id"]
        self.assertEqual(len(x["alarms"]), 1)
        self.assertEqual((await call("get_item", item_id=uid))["url"], "https://example.org")
        await call("edit_checklist", item_id=uid, action="complete", step="Tickets")
        await call("edit_tags", item_id=uid, add=["Weekend"], remove=["travel"])
        await call("set_section", item_ids=[uid], section="Bags")
        tags = await call("list_tags", list_id="w")
        self.assertEqual(tags["tags"], [{"name": "weekend", "count": 1}])
        self.assertEqual(
            (await call("list_sections", list_id="w"))["lists"][0]["sections"][0]["name"], "Bags"
        )
        rows = await call(
            "find_items", section="bags", tag="#Weekend", first="2030-01-02", last="2030-01-02"
        )
        self.assertTrue(rows["items"][0]["checklist"][0]["done"])
        self.assertEqual(rows["total"], 1)
        await call(
            "set_recurrence",
            item_id=uid,
            frequency="weekly",
            weekdays=["mon", "wed", "fri"],
            occurrences=12,
        )
        await call("set_alarm", item_id=uid, at="2030-01-01T09:00")
        await call(
            "set_location_alarm",
            item_id=uid,
            place={"name": "Departure", "latitude": 45, "longitude": -122, "when": "leave"},
        )
        for op, kw in [
            ("remove_alarm", dict(item_id=uid, alarm_number=3)),
            ("reschedule_items", dict(item_ids=[uid], shift_days=1)),
            ("move_items", dict(item_ids=[uid], destination_list_id=dest)),
        ]:
            preview = await call(op, **kw)
            self.assertEqual(preview["status"], "preview")
            await call(op, **kw, confirmation=preview["confirmation"])
        changed = await call("get_item", item_id=uid)
        self.assertEqual(changed["list_id"], dest)
        self.assertEqual(changed["due"], "2030-01-03T10:00")
        self.assertEqual(changed["start"], "2030-01-02")
        self.assertTrue(changed["alarms"][0]["at"].startswith("2030-01-03T09:30"))
        self.assertEqual(changed["recurrence"]["weekdays"], ["mon", "wed", "fri"])
        self.assertTrue(changed["notes"].startswith("Keep this"))
        self.assertEqual((await call("daily_briefing", list_id=dest))["open"], 1)
        self.assertEqual((await call("completion_history", window="today"))["total"], 1)
        self.assertEqual((await call("productivity_report", window="today"))["completed"], 1)
        self.assertEqual(await call("list_flagged"), [])
        self.assertTrue((await call("set_flag", item_id=uid, flagged=True))["flagged"])
        self.assertIsNone((await call("parent_reminder", item_id=uid))["parent_id"])
        self.assertEqual(
            (await call("native_tags", item_id=uid, operation="add", tag="trip"))["native_tags"],
            ["trip"],
        )
        self.assertEqual((await call("agenda", first="2030-01-03", days=1))["total"], 1)
        await call("append_note", item_id=uid, text="Another line")
        for op, kw in [
            ("set_priorities", dict(item_ids=[uid], priority=1)),
            ("batch_edit_tags", dict(item_ids=[uid], add=["next"])),
            ("reopen_items", dict(item_ids=["c"])),
            ("copy_as_template", dict(item_ids=[uid], destination_list_id=dest)),
        ]:
            preview = await call(op, **kw)
            self.assertEqual(preview["status"], "preview")
            response = await call(op, **kw, confirmation=preview["confirmation"])
            self.assertEqual(response["count"], 1)
        copied = await call("get_item", item_id=response["created"][0]["id"])
        self.assertIsNone(copied["due"])
        self.assertEqual(copied["priority"], 1)
        self.assertEqual(copied["tags"], ["next", "weekend"])
        self.assertEqual(copied["alarms"], [])
        self.assertIsNone(copied["recurrence"])
        self.assertFalse(copied["checklist"][0]["done"])
        self.assertTrue(copied["notes"].startswith("Keep this\n\nAnother line"))
        self.assertTrue((await call("get_item", item_id=uid))["checklist"][0]["done"])
        self.assertFalse((await call("get_item", item_id="c"))["completed"])
        self.assertEqual((await call("find_duplicates", list_id=dest))["total_groups"], 0)
        self.assertEqual(
            (await call("find_duplicates", list_id=dest, same_due=False))["total_groups"], 1
        )


if __name__ == "__main__":
    unittest.main()
