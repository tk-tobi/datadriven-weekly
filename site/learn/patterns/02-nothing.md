title: Nothing, spelled many ways
stage: Read one record
summary: The value is missing, but the field says "N/A", 0, "undefined" or thirty-two zeros.
hazards: null_spellings null_tokens plan_unknown quality_unknown zero_connect no_caller no_device_id placeholder_user no_sent_time service_codes other_events no_kind no_response unnamed
ask: ? 07/null_tokens | The route is `\N` on both rows. What is that?
ask: = 14/no_sent_time | The user id looks fine at first. Compare it with the device id. What should `user_id` be?
---
Every tool has its own way to write "no value". Loaded into a text column, each one becomes a value like any other: it joins, it counts, it groups. Nothing fails. The answer is just wrong.

## How to spot it

List the most common values of each column. A real column rarely has one value far ahead of the rest. Look for words such as `none`, `unknown` and `-`, and for all-zero ids.

## What to do

Turn every spelling into a real null once, at the door, before any other rule runs.

```python
NOTHING = {"", "null", "none", "nil", "nan", "n/a", "na", "-", "\\n", "undefined", "unknown"}

def clean(value):
    """The value without padding, or None for any spelling of nothing."""
    if isinstance(value, str):
        value = value.strip()
        if value.lower() in NOTHING:
            return None
    return value

assert clean(" N/A ") is None
assert clean("\\N") is None
assert clean(0) == 0
```

That last line matters. Zero seats and no seats are different facts, so `if not value` is the wrong test. Decide column by column whether a zero is a count or a gap: a connect time of 0 means nobody picked up.

The same goes for values outside the contract. If the brief allows four plans and the record says `beta`, the answer is `null`, not the nearest plan.
