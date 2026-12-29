title: Which clock, which day
stage: Put records together
summary: The instant is known. The day it belongs to, and whether to believe the clock, are not.
hazards: date_omitted past_midnight local_day clock_change zone_moved night_shift week_end_shift credited_later clock_reset skewed_clock clock_changed clock_back
ask: ? 13/night_shift | Someone clocks in one evening and out the next morning. Which day gets the hours?
ask: ? 07/clock_reset | This event time is 1487. Is the report worthless?
---
An ad shown at 03:30 UTC was shown yesterday evening in New York. A night shift ends on a different date than it began. A bus timetable has a 25:10 departure. In each case the data is right, and grouping by the UTC date is wrong.

## How to spot it

Find the word "day" or "week" in the brief and ask whose. An account's day, a service day and a UTC day are three different things. Then test the hours around midnight, and the nights when clocks change.

## What to do

Work out the owner's day from the instant and the owner's zone. Use a named zone, not a fixed offset, so the clock changes are handled for you.

```python
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

def local_day(moment, zone):
    return moment.astimezone(ZoneInfo(zone)).date()

def departure(service_day, clock):
    """'25:10:00' on the 24th is ten past one on the 25th."""
    hours, minutes, seconds = map(int, clock.split(":"))
    start = datetime(service_day.year, service_day.month, service_day.day)
    return start + timedelta(hours=hours, minutes=minutes, seconds=seconds)

shown = datetime(2026, 11, 2, 3, 30, tzinfo=timezone.utc)
assert local_day(shown, "America/New_York") == date(2026, 11, 1)
assert departure(date(2026, 10, 24), "25:10:00") == datetime(2026, 10, 25, 1, 10)
```

A long event belongs to the day it starts, unless the brief says otherwise. And when a device's own clock is clearly wrong, use a second clock you trust. In week 14 the phone's clock could be off, but the gap between "happened" and "sent" was still right, so it could be taken away from the server's time.
