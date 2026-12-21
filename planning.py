"""Calendar-aware date filters, recurrence and alerts. Never access a store here."""

from collections import Counter
from datetime import date, datetime, timedelta
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import objc
from EventKit import (
    EKAlarm,
    EKAlarmProximityEnter,
    EKAlarmProximityLeave,
    EKRecurrenceDayOfWeek,
    EKRecurrenceEnd,
    EKRecurrenceRule,
    EKStructuredLocation,
)
from Foundation import NSURL, NSBundle, NSDate, NSTimeZone
from pydantic import BaseModel, ConfigDict, Field

from due_dates import format_due, parse_due

FREQUENCIES = {"daily": 0, "weekly": 1, "monthly": 2, "yearly": 3}
DAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
Window = Literal[
    "today",
    "yesterday",
    "tomorrow",
    "overdue",
    "this_week",
    "last_week",
    "next_week",
    "next_7_days",
    "last_7_days",
    "this_month",
    "last_month",
    "next_month",
    "undated",
]
DayField = Literal["due", "start", "created", "modified", "completed_at"]
Level = Literal["high", "medium", "low", "none"]


def zone():
    try:
        return ZoneInfo(str(NSTimeZone.localTimeZone().name()))
    except ZoneInfoNotFoundError:
        return datetime.now().astimezone().tzinfo


def now():
    return datetime.now(zone())


def local_dt(text):
    value = datetime.fromisoformat(text)
    if value.tzinfo is not None:
        return value.astimezone(zone())
    return value.replace(tzinfo=zone())


def native_date(text, *, require_time=True):
    if not text or not parse_due(text) or (require_time and len(text.strip()) <= 10):
        raise ValueError("Include a date and time, for example 2027-01-15T09:00.")
    raw = datetime.fromisoformat(text.strip())
    dt = local_dt(text.strip())
    if raw.tzinfo is None:
        if datetime.fromtimestamp(dt.timestamp(), dt.tzinfo).replace(tzinfo=None) != raw:
            raise ValueError("This local time does not exist. Choose another time.")
        if dt.replace(fold=1).utcoffset() != dt.utcoffset():
            raise ValueError("Ambiguous local time. Provide an explicit UTC offset.")
    return NSDate.dateWithTimeIntervalSince1970_(dt.timestamp())


def timestamp(ndate):
    if ndate is not None:
        return datetime.fromtimestamp(ndate.timeIntervalSince1970(), zone()).isoformat(
            timespec="seconds"
        )
    return None


def date_only(s):
    if not s or len(s) != 10 or not parse_due(s):
        raise ValueError("Expected a calendar date (YYYY-MM-DD).")
    return date.fromisoformat(s)


def dates(window, first, last, ref):
    if window and (first or last):
        raise ValueError("Choose a relative window or explicit inclusive bounds.")
    if not window:
        a = date_only(first) if first is not None else None
        b = date_only(last) if last is not None else None
        if a and b and a > b:
            raise ValueError("The first date must not follow the last.")
        return a, b
    d = ref.date()
    day = timedelta(days=1)
    if window in ("overdue", "undated"):
        return None, None
    if window in ("today", "yesterday", "tomorrow"):
        d += {"today": 0, "yesterday": -1, "tomorrow": 1}[window] * day
        return d, d
    if window.endswith("_week"):
        start = d + (7 * {"last_week": -1, "this_week": 0, "next_week": 1}[window] - d.weekday()) * day
        return start, start + 6 * day
    if window in ("next_7_days", "last_7_days"):
        return (d, d + 6 * day) if window == "next_7_days" else (d - 6 * day, d)
    if window.endswith("_month"):
        start = d.replace(day=1)
        if window == "last_month":
            start = (start - day).replace(day=1)
        if window == "next_month":
            start = (start + 32 * day).replace(day=1)
        return start, (start + 32 * day).replace(day=1) - day
    raise ValueError("Unknown date window.")


def late(due, ref):
    if not due:
        return False
    if len(due) == 10:
        return date.fromisoformat(due) < ref.date()
    return local_dt(due).timestamp() < ref.timestamp()


def in_range(value, bounds):
    if not value:
        return False
    when = local_dt(value).date()
    return (bounds[0] is None or when >= bounds[0]) and (bounds[1] is None or when <= bounds[1])


def priority_name(n):
    return "none" if not n else "high" if n < 5 else "medium" if n == 5 else "low"


def order(row):
    due = row["due"]
    return (
        not due,
        local_dt(due).timestamp() if due else 0,
        row["priority"] or 10,
        row["title"] or "",
        row["id"],
    )


def web_link(text):
    if not text:
        return None
    parts = urlsplit(text)
    if (
        parts.scheme not in ("https", "http")
        or not parts.hostname
        or parts.username is not None
        or any(c.isspace() or ord(c) < 32 for c in text)
    ):
        raise ValueError("Use an HTTP(S) link without embedded credentials or whitespace.")
    _ = parts.port
    url = NSURL.URLWithString_(text)
    if url is None:
        raise ValueError("Invalid URL.")
    return url


def schedule(
    frequency,
    interval=1,
    weekdays=None,
    month_days=None,
    months=None,
    position=None,
    count=None,
    until=None,
):
    key = frequency.strip().lower()
    if key not in FREQUENCIES or interval < 1:
        raise ValueError("Use daily, weekly, monthly or yearly with a positive interval.")
    if count is not None and until is not None:
        raise ValueError("Use either count or until.")
    if count is not None and count < 1:
        raise ValueError("Occurrence count must be positive.")
    if weekdays and key == "daily":
        raise ValueError("Use weekly for selected weekdays.")
    days = []
    for name in weekdays or []:
        n = name.lower().strip()
        if n not in DAYS:
            raise ValueError("Use sun, mon, tue, wed, thu, fri, sat.")
        days.append(EKRecurrenceDayOfWeek.dayOfWeek_(DAYS.index(n) + 1))
    if month_days and (key != "monthly" or any(not 1 <= abs(n) <= 31 for n in month_days)):
        raise ValueError("Use month_days with monthly. Enter 1–31 or -1 through -31.")
    if months and (key != "yearly" or any(not 1 <= n <= 12 for n in months)):
        raise ValueError("Use months 1–12 with yearly.")
    if position is not None and (
        not days or key not in ("monthly", "yearly") or not 1 <= abs(position) <= 5
    ):
        raise ValueError("Use position ±1 through ±5 with monthly/yearly weekdays.")
    end = None
    if count is not None:
        end = EKRecurrenceEnd.recurrenceEndWithOccurrenceCount_(count)
    if until is not None:
        end = EKRecurrenceEnd.recurrenceEndWithEndDate_(
            native_date(date_only(until).isoformat() + "T23:59:59")
        )
    init = EKRecurrenceRule.alloc().initRecurrenceWithFrequency_interval_daysOfTheWeek_daysOfTheMonth_monthsOfTheYear_weeksOfTheYear_daysOfTheYear_setPositions_end_
    return init(
        FREQUENCIES[key],
        interval,
        days or None,
        month_days or None,
        months or None,
        None,
        None,
        [position] if position else None,
        end,
    )


def describe_rule(rule):
    frequency = int(rule.frequency())
    data = {
        "frequency": next((k for k, v in FREQUENCIES.items() if v == frequency), str(frequency)),
        "interval": int(rule.interval()),
    }
    if rule.daysOfTheWeek():
        data["weekdays"] = [DAYS[d.dayOfTheWeek() - 1] for d in rule.daysOfTheWeek()]
        if any(d.weekNumber() for d in rule.daysOfTheWeek()):
            data["week_numbers"] = [int(d.weekNumber()) for d in rule.daysOfTheWeek()]
    for field, values in [
        ("month_days", rule.daysOfTheMonth()),
        ("months", rule.monthsOfTheYear()),
        ("positions", rule.setPositions()),
        ("weeks", rule.weeksOfTheYear()),
        ("year_days", rule.daysOfTheYear()),
    ]:
        if values:
            data[field] = [int(v) for v in values]
    end = rule.recurrenceEnd()
    if end is not None:
        if end.endDate() is not None:
            data["until"] = timestamp(end.endDate())[:10]
        elif end.occurrenceCount():
            data["count"] = int(end.occurrenceCount())
    return data


class Place(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    name: str = Field(min_length=1, max_length=180)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radius_m: float = Field(default=150, ge=0, le=100000)
    when: Literal["arrive", "leave"] = "arrive"


def place_alarm(place):
    # CoreLocation is a public macOS framework. Only use supplied coordinates.
    bundle = NSBundle.bundleWithPath_("/System/Library/Frameworks/CoreLocation.framework")
    if not bundle or not bundle.load():
        raise RuntimeError("Core Location is unavailable.")
    point = (
        objc.lookUpClass("CLLocation")
        .alloc()
        .initWithLatitude_longitude_(place.latitude, place.longitude)
    )
    loc = EKStructuredLocation.locationWithTitle_(place.name)
    loc.setGeoLocation_(point)
    loc.setRadius_(place.radius_m)
    a = EKAlarm.alloc().init()
    a.setStructuredLocation_(loc)
    a.setProximity_(EKAlarmProximityEnter if place.when == "arrive" else EKAlarmProximityLeave)
    return a


def time_alarm(r, at=None, minutes_before=None, in_minutes=None, minutes_before_start=None):
    if sum(x is not None for x in (at, minutes_before, in_minutes, minutes_before_start)) != 1:
        raise ValueError("Choose at, minutes_before, in_minutes or minutes_before_start.")
    if minutes_before_start is not None:
        start = format_due(r.startDateComponents())
        if minutes_before_start < 0 or not start or len(start) == 10:
            raise ValueError("A relative alert needs a timed start and nonnegative minutes.")
        return EKAlarm.alarmWithRelativeOffset_(-60 * minutes_before_start)
    if at is not None:
        instant = native_date(at)
    elif in_minutes is not None:
        if in_minutes < 1:
            raise ValueError("Use positive minutes.")
        instant = NSDate.dateWithTimeIntervalSinceNow_(in_minutes * 60)
    else:
        anchor = format_due(r.dueDateComponents())
        if minutes_before < 0 or not anchor or len(anchor) == 10:
            raise ValueError("An early alert needs a timed due date and nonnegative minutes.")
        # A Reminders item can have different start and due times. Bind to the requested due instant.
        instant = native_date(anchor).dateByAddingTimeInterval_(-60 * minutes_before)
    return EKAlarm.alarmWithAbsoluteDate_(instant)


def describe_alarm(a):
    place = a.structuredLocation()
    if place is not None:
        return {
            "kind": "location",
            "name": place.title(),
            "radius_m": float(place.radius()),
            "when": "arrive" if a.proximity() == EKAlarmProximityEnter else "leave",
        }
    if a.absoluteDate() is not None:
        return {"kind": "time", "at": timestamp(a.absoluteDate())}
    return {"kind": "relative", "seconds_from_start": int(a.relativeOffset())}


def add_alert(r, alarm):
    if any(describe_alarm(a) == describe_alarm(alarm) for a in r.alarms() or []):
        raise ValueError("An identical alert already exists.")
    r.addAlarm_(alarm)


def shift_due(old, day, delta):
    if (day is None) == (delta is None):
        raise ValueError("Choose either a target date or a day offset.")
    if not old and day is None:
        raise ValueError("An undated item needs an explicit target date.")
    target = date_only(day) if day is not None else date_only(old[:10]) + timedelta(days=delta)
    return target.isoformat() + (old[10:] if old else "")


def daily(rows, ref, limit):
    groups = {k: [] for k in ("overdue", "today", "tomorrow", "later", "undated")}
    urgent = []
    for r in sorted(rows, key=order):
        if late(r["due"], ref):
            key = "overdue"
        elif not r["due"]:
            key = "undated"
        else:
            gap = (local_dt(r["due"]).date() - ref.date()).days
            key = "today" if gap == 0 else "tomorrow" if gap == 1 else "later"
        brief = {k: r[k] for k in ("id", "title", "list", "list_id", "due", "priority")}
        groups[key].append(brief)
        if priority_name(r["priority"]) == "high":
            urgent.append(brief)
    return {
        "as_of": ref.isoformat(timespec="seconds"),
        "open": len(rows),
        "counts": {k: len(v) for k, v in groups.items()},
        "high_priority_count": len(urgent),
        "high_priority": urgent[:limit],
        **{k: v[:limit] for k, v in groups.items()},
    }


def progress(rows, bounds):
    completed = Counter()
    per_list = {}
    missing = 0
    for r in rows:
        uid = r["list_id"]
        totals = per_list.setdefault(
            uid, {"list": r["list"], "list_id": uid, "completed": 0, "open_now": 0}
        )
        if not r["completed"]:
            totals["open_now"] += 1
        elif not r["completed_at"]:
            missing += 1
        elif in_range(r["completed_at"], bounds):
            completed[local_dt(r["completed_at"]).date().isoformat()] += 1
            totals["completed"] += 1
    return {
        "from": str(bounds[0]) if bounds[0] else None,
        "through": str(bounds[1]) if bounds[1] else None,
        "completed": sum(completed.values()),
        "by_day": dict(sorted(completed.items())),
        "open_now": sum(t["open_now"] for t in per_list.values()),
        "by_list": list(per_list.values()),
        "excluded_unknown_completion_date": missing,
    }
