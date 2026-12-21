"""Convert between ISO dates and EventKit components without inventing a time."""
import re
from datetime import datetime

from Foundation import (NSCalendar, NSCalendarIdentifierGregorian, NSDateComponents,
                        NSDateComponentUndefined, NSTimeZone)

_DATE = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
    r"(?:[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2})?(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])?)?"
)
_UNSET = (None, NSDateComponentUndefined)


def parse_due(value):
    if value is None or value == "":
        return None
    text = value.strip()
    try:
        if not _DATE.fullmatch(text):
            raise ValueError
        dt = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError("Use YYYY-MM-DD or YYYY-MM-DDTHH:MM[:SS] with optional Z or ±HH:MM.") from None

    c = NSDateComponents.alloc().init()
    c.setCalendar_(NSCalendar.alloc().initWithCalendarIdentifier_(NSCalendarIdentifierGregorian))
    c.setYear_(dt.year)
    c.setMonth_(dt.month)
    c.setDay_(dt.day)
    if len(text) > 10:
        c.setHour_(dt.hour)
        c.setMinute_(dt.minute)
        c.setSecond_(dt.second)
        if dt.tzinfo:
            seconds = int(dt.utcoffset().total_seconds())
            zone = NSTimeZone.timeZoneForSecondsFromGMT_(seconds)
            if zone is None or zone.secondsFromGMT() != seconds:
                raise ValueError("Unsupported time zone offset.")
            c.setTimeZone_(zone)
    return c


def format_due(c):
    if c is None or any(n in _UNSET for n in (c.year(), c.month(), c.day())):
        return None
    text = f"{c.year():04d}-{c.month():02d}-{c.day():02d}"
    if c.hour() in _UNSET:
        return text
    minute = 0 if c.minute() in _UNSET else c.minute()
    text += f"T{c.hour():02d}:{minute:02d}"
    if c.second() not in _UNSET and c.second():
        text += f":{c.second():02d}"
    zone = c.timeZone()
    if zone is not None:
        date = c.date()
        if date is None:
            calendar = NSCalendar.alloc().initWithCalendarIdentifier_(NSCalendarIdentifierGregorian)
            calendar.setTimeZone_(zone)
            date = calendar.dateFromComponents_(c)
        if date is not None:
            seconds = zone.secondsFromGMTForDate_(date)
            hours, minutes = divmod(abs(seconds) // 60, 60)
            text += ("+" if seconds >= 0 else "-") + f"{hours:02d}:{minutes:02d}"
    return text
