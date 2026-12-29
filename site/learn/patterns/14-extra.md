title: Rows that should not exist
stage: Keep up with time
summary: Test runs, log lines and other people's records, all in the same feed.
hazards: junk_lines header_rows partner_serve adtest_serve other_records trial_job never_ran salaried unknown_badge dev_builds other_lines probes
---
A feed is shared. It carries heartbeats, header lines, test traffic and records of a kind nobody asked for. They are often perfectly valid, which is why no error stops them. Each one you emit costs two points, twice what a wrong cell costs.

## How to spot it

Read the first sentence of the output contract and turn it into a question: is this record *that* kind of thing? "One row per call a customer placed" already rules out texts, incoming calls and transfers.

## What to do

Say what belongs, and let everything else fall away. A list of what to exclude is never finished.

```python
def is_call_placed(record):
    """Only outgoing calls with an id. Anything else in the feed is not ours."""
    kind = str(record.get("record_type") or "").strip().upper()
    return kind in {"MOC", "MOBILEORIGINATED"} and bool(record.get("call_id"))

feed = [
    {"record_type": "MOC", "call_id": "a1"},
    {"record_type": "MTC", "call_id": "a2"},  # the receiving side
    {"record_type": "heartbeat"},
]
assert [r["call_id"] for r in feed if is_call_placed(r)] == ["a1"]
```

Keep two things apart: a record that is not ours, and one of ours that we cannot read. The first gets no row. The second gets a row with a `null` in it. Mixing them up loses points in both directions.
