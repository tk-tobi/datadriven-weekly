title: Records that change shape
stage: Read one record
summary: A line is cut short, wrapped in another line, or keeps its fields somewhere new.
hazards: broken_json truncated double_encoded cdc_envelope pixel_hits key_order extra_fields nesting foreign_keys camel_keys kind_tag error_tags agent_flags old_names nested_http
ask: = 01/plan_unknown | What should `seats` be?
ask: = 01/nesting | The email is not where the brief says. What should `email` be?
ask: ? 03/cdc_envelope | This line holds the same reading twice. Which half is true now?
---
Systems get rewritten, and nobody goes back to fix the old records. So one feed holds several generations at once: a field that used to sit at the top is now inside `contact`, one region uses French names, one tool writes its JSON by hand and forgets a brace.

## How to spot it

Count the distinct sets of keys in the sample. More than one means more than one writer. Phrases like "3 rewrites", "a logger, not a serializer" or "each region" say the same thing.

## What to do

Parse in one place, and let the rest of the code ask for a field by meaning, not by position.

```python
import json

def read(line):
    """The record as a dict, or None when the line holds no record."""
    try:
        value = json.loads(line.strip().lstrip("\ufeff"))
    except ValueError:
        return None
    if isinstance(value, str):  # JSON that was quoted a second time
        return read(value)
    return value if isinstance(value, dict) else None

def find(record, *names):
    """The first of these names that has a value, at the top or one level down."""
    levels = [record] + [v for v in record.values() if isinstance(v, dict)]
    for level in levels:
        for name in names:
            if level.get(name) is not None:
                return level[name]
    return None

assert read('"{\\"seats\\": 4}"') == {"seats": 4}
assert read("-- export started --") is None
assert find({"contact": {"email": "a@b.co"}}, "email", "courriel") == "a@b.co"
```

Two warnings. A change record holds the row `before` and `after`: choose `after` yourself, because a search like `find` may return the old value. And a line cut in the middle still has good fields before the cut, so repairing it earns more than dropping it.
