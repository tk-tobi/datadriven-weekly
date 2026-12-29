title: Many words for one value
stage: Read one record
summary: One system says "start", the next "DEPARTED". They mean the same thing.
hazards: plan_alias quality_codes event_words slot_words type_names cause_forms unit_words labor_law_words meal_buttons rest_break os_names browser_platform title_names name_styles spec_names turkish_casing flag_text kind_names native_kind word_status flagged_4xx mark_disagrees pod_names agent_service mesh_names
ask: = 14/held_offline | The brief allows 8 event names, such as `app_open` and `screen_view`. What should `event_name` be?
ask: = 08/slot_words | Slots are named like `top-1` and `bottom-2`. What should `slot` be?
---
When two companies merge or an app is rewritten, the vocabulary splits. Each writer is consistent with itself, and none of them agree.

## How to spot it

Any column with a short list of allowed values is a candidate. Group by the raw value and by whatever names the writer: a version, a region, a machine. If the words change with the writer, you have found it.

## What to do

Fold away case and punctuation first. That collapses most of the variants, so the table of real synonyms stays short.

```python
import re

PLANS = {"free": "free", "team": "team", "teamplan": "team", "enterprise": "enterprise", "ent": "enterprise"}

def plan(value):
    """The contract's word for a plan, or None if it is not one of ours."""
    key = re.sub(r"[^a-z0-9]", "", str(value).lower())
    return PLANS.get(key)

assert plan("Team_Plan") == "team"
assert plan(" ENT ") == "enterprise"
assert plan("beta") is None
```

Look up, never guess: a word you have not seen should come out as `null`. And treat text flags with care. `bool("false")` is `True` in Python, because any text that is not empty counts as true.
