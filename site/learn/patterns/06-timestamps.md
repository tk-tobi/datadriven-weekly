title: One moment, many formats
stage: Read one record
summary: Seconds, milliseconds, a 12 hour clock, a year of 2569. All the same instant.
hazards: epoch_ts date_formats local_time interval_start date_forms epoch_forms time_forms static_dates local_offset switch_stamp clock_1904 twelve_hour time_units time_text other_calendar local_digits queue_time no_connect_time micros nanos_number float_seconds text_times length_only
ask: = 01/plan_alias | What should `signup_at` be, in UTC?
ask: = 11/national_numbers | There is no connect time, only the talk time in milliseconds. What should `connected_at` be?
ask: = 14/turkish_casing | The event waited in a queue before it was sent. What should `event_time` be, to the second?
---
Time is the most common hazard here after ids. Every writer is sure its format is the obvious one, and many wrong readings still give a date that looks fine.

## How to spot it

Sort the raw text by length. Ten digits are epoch seconds, 13 are milliseconds, 16 are microseconds. Then look for dates with no zone, slashes (which number is the month?) and years that are far off.

## What to do

Convert to UTC on the way in and keep one type from there on.

```python
import re
from datetime import datetime, timezone

def instant(value):
    """Epoch seconds, millis or micros, or ISO 8601 text, as a UTC datetime."""
    text = str(value).strip()
    if re.fullmatch(r"\d+(\.\d+)?", text):
        seconds = float(text)
        while seconds > 1e11:  # as seconds, that is past the year 5000
            seconds /= 1000
        return datetime.fromtimestamp(seconds, timezone.utc)
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:  # the brief says what a bare time means
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)

noon = datetime(2025, 5, 15, 12, tzinfo=timezone.utc)
assert instant("1747310400") == instant(1747310400000) == noon
assert instant("2025-05-15T08:00:00-04:00") == noon
```

Handle the layouts you know before the general rule. `261101180028` is all digits, but it is a switch writing 1 November 2026, 18:00:28, not a count of anything. A clock can also count from another year: one in week 12 starts at 1904.
