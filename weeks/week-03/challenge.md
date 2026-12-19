# The Register

You're a data engineer at an electric utility. Each half hour, every smart meter reports the energy it used and its register, the total it has counted since it was installed. A feed forwards each report as 1 JSON line, and billing needs 1 clean row per meter per half hour from it. Write the code that turns the feed into that table.

The meters came from 3 makers over 12 years, and each maker's system reports in its own way. Meters that lose signal keep their reads and send them when it returns. Every line crosses a message queue on its way to you. A collector that times out sends its whole batch again. Some collectors assemble lines by hand, and a few were cut short.

## Streamed record examples
1 JSON object per line. Each key carries the type the metering team documented for it.
  meter_id       string   M-#######
  interval_end   string   ISO 8601, UTC
  kwh            number   energy used in the interval
  register       number   kWh counted since the meter was installed
  quality        string   A (actual) or E (estimated)

## Output schema
Every row is a dict with exactly these keys.
  meter_id       text, KEY, not null   M-#######, uppercase, trimmed. A string. A number or an object in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  interval_end   text, KEY, not null   The END of the 30 minute interval, in UTC. Written like 2026-10-30T14:30:00Z. A string. A number or an object in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  usage_kwh      numeric, nullable   kWh used in the interval: the register's rise over it. Some older meters can only report their register. A string with exactly 3 decimals. 89 and "89.0" are both wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  register_kwh   numeric, nullable   The register at the end of the interval, in kWh. A string with exactly 3 decimals. 89 and "89.0" are both wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  quality        enum, nullable   estimated stands in for a read that was missed. SUB, short for substituted, marks an estimate. One of: actual, estimated. Anything else is null. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
- The table billing receives: 1 row per record, these columns, nothing else.
- Every cell is scored against the truth. The rows under the sheet are what the sample messages must become.

## Notes from billing
- 1 row per meter per 30 minute interval.
- For the same interval, an actual read beats an estimate.
- collector, received_at and other head-end extras are bookkeeping.
- Corrections are copied from the meter database as change events.

## Sample lines from the stream (10 of 1,000,000)
{"meter_id": "M-0231257", "interval_end": "2026-10-29T23:00:00Z", "kwh": 1.872, "register": 41310.757, "quality": "A"}
{"meter_id": "M-0144148", "interval_end": "2026-10-29T23:00:00Z", "kwh": 0.921, "register": 19614.204, "quality": "A"}
{"interval_end": "2026-10-29T23:30:00Z", "quality": "A", "kwh": 1.51, "meter_id": "M-0231257", "register": 41312.267, "received_at": "2026-10-29T23:34:12Z"}
{"interval_end": "2026-10-29T23:30:00Z", "quality": "A", "register": "19616.200", "meter_id": "M-0144148", "kwh": "1.996"}
{"meter_id": "M-0231257", "interval_end": 1793318400, "kwh": 2.294, "register": 41314.561, "quality": "A"}
{"meter_id": "  m-0144148", "interval_end": "2026-10-30T00:00:00Z", "kwh": 0.989, "register": 19617.189, "quality": "a"}
{"meter_id": "M-0231257", "interval_end": "2026-10-30T00:30:00Z", "kwh": 1.329, "register": 41315.89, "quality": "A", "collector": "C-0000"}
{"meter_id": "M-0144148", "interval_end": "2026-10-30T00:30:00Z", "kwh": 1.057, "register": 19618.246, "quality": "A"}
{"meter_id": "M-0231257", "interval_end": "1793322000", "kwh": "1.103", "register": 41316.993, "quality": "A"}
{"kwh": 1.961, "register": 19620.207, "meter_id": "M-0144148 ", "interval_end": "2026-10-30T01:00:00Z", "quality": "A", "_seq": 4471093}

## The rows those sample lines should produce, in order
{"quality": "actual", "meter_id": "M-0231257", "usage_kwh": "1.872", "interval_end": "2026-10-29T23:00:00Z", "register_kwh": "41310.757"}
{"quality": "actual", "meter_id": "M-0144148", "usage_kwh": "0.921", "interval_end": "2026-10-29T23:00:00Z", "register_kwh": "19614.204"}
{"quality": "actual", "meter_id": "M-0231257", "usage_kwh": "1.510", "interval_end": "2026-10-29T23:30:00Z", "register_kwh": "41312.267"}
{"quality": "actual", "meter_id": "M-0144148", "usage_kwh": "1.996", "interval_end": "2026-10-29T23:30:00Z", "register_kwh": "19616.200"}
{"quality": "actual", "meter_id": "M-0231257", "usage_kwh": "2.294", "interval_end": "2026-10-30T00:00:00Z", "register_kwh": "41314.561"}
{"quality": "actual", "meter_id": "M-0144148", "usage_kwh": "0.989", "interval_end": "2026-10-30T00:00:00Z", "register_kwh": "19617.189"}
{"quality": "actual", "meter_id": "M-0231257", "usage_kwh": "1.329", "interval_end": "2026-10-30T00:30:00Z", "register_kwh": "41315.890"}
{"quality": "actual", "meter_id": "M-0144148", "usage_kwh": "1.057", "interval_end": "2026-10-30T00:30:00Z", "register_kwh": "19618.246"}
{"quality": "actual", "meter_id": "M-0231257", "usage_kwh": "1.103", "interval_end": "2026-10-30T01:00:00Z", "register_kwh": "41316.993"}
{"quality": "actual", "meter_id": "M-0144148", "usage_kwh": "1.961", "interval_end": "2026-10-30T01:00:00Z", "register_kwh": "19620.207"}

Every line is a real read. The sample is honest and small. The stream holds whatever years of production put there.

## Your function
class Handler:
    def process(self, raw: str) -> list[dict]: ...
    def finalize(self) -> list[dict]: ...

How your code is invoked to process the stream:

    handler = Handler()
    
    for raw in stream:                 # 1,000,000 lines, in order
        rows.extend(handler.process(raw))
    
    rows.extend(handler.finalize())    # after the last line

- 1,000,000 lines, 1 process call each, in order
- Python 3.12, standard library only, no network and no files
- An exception ends the run, though rows already emitted still count
- 512 MB of memory; a run that needs more is stopped and scored like a crash
- 10-minute cap for the full stream, a gate rather than a score
- Allowed imports, and nothing else: collections, csv, dataclasses, datetime, decimal, enum, functools, hashlib, html, itertools, json, math, re, string, time, typing, unicodedata, zoneinfo.

## How you're scored
- +1 the right value. A right null counts.
-  0 null where the source held a value. Silence is free.
- -1 a wrong value. Silent corruption costs.
- -2 a row that should not exist: no matching key, or a second row for the same key. The last row for a key is the one scored.
Score = points over points possible, 4 decimals. Types are strict: a string where an int belongs is wrong.

## Accuracy, then efficiency
Your score is accuracy on the stream. When 2 runs are equally accurate, the one that does less work per record ranks higher. Being fast never beats being right. No line or size limit.

## Starter
The starter copies 5 fields with no cleaning. It runs on the sample lines; the stream will break it.
```python
import json


class Handler:
    def process(self, raw):
        # ties on score: less work per line wins; no work figure ranks last
        record = json.loads(raw)
        return [{
            "meter_id": record["meter_id"],
            "interval_end": record["interval_end"],
            "usage_kwh": record["kwh"],
            "register_kwh": record["register"],
            "quality": record["quality"],
        }]

    def finalize(self):
        return []  # held back: each key here or in process(), never both
```

A shape to grow it into:
```python
import json

def clean(rec):
    ...

def settled(row):
    ...   # nothing later in the stream can change it

class Handler:
    def __init__(self):
        self.held = {}

    def process(self, raw):
        try:
            rec = json.loads(raw)
        except ValueError:
            return []
        row = clean(rec)
        if not row:
            return []
        if settled(row):
            return [row]                 # emitted now...
        self.held[row["id"]] = row       # ...or held: one row per key, the last one
        return []                        # never both: a key twice is a second row

    def finalize(self):
        return list(self.held.values())  # held back: each key here or in process(), never both
```

## How your code is invoked to process the stream: running it
- Run on the sample runs your code against the exposed sample records only, and checks every cell against the rows they should produce. The sample does not show every way the full dataset is messy. As often as you like.
- Submit stores your code for the freeze and runs a short sanity check. Your last submission before the code freeze is run on the full dataset.
- Submit as often as you like; the last one counts.

Drops Mon 28 Sep 16:00 UTC · freezes Sun 04 Oct 16:00 UTC · results post at the freeze · next drop Mon 05 Oct 16:00 UTC. Submit as often as you like; the last one counts.

## How it works
### 1 challenge a week, scored blind
Every week a new data engineering problem drops with a brief, a small sample, a starter and a freeze. You write code against the sample; your last submission before the freeze runs once against a full hidden dataset you never see, and is scored. The shape of the problem changes from season to season. Each week's brief says what goes in, what must come out, and how every cell is scored.

### What you are given
The brief: what the source team says a record looks like, the exact output schema downstream will load, a handful of real records from the dataset with the rows they should produce, the notes downstream needs stated, and a starter. The sample is honest and small. The dataset holds whatever years of production put there.

### What you write
A Python class Handler with 2 methods. process(raw) receives 1 record and returns the rows it yields, usually 1, sometimes none. finalize() runs after the last record and returns anything you held back. Python 3.12, standard library only, and only the modules listed here: no pandas, no numpy, no dateutil, no network, no files. An import outside the list is rejected at check time.

### Start from the starter
The starter parses a record and copies the fields. It runs on the sample and nothing more: 1 record the source produced differently ends it. Grow it from there: guard the parse, normalize every field to the contract, return a null where there is no usable value, and keep only what a later record can change.

### Run on the sample, then submit
Run on the sample feeds your handler the sample records and checks every cell. The code structure advisory reads your code for the patterns that end a run at scale, since the sample cannot show those. Submit as often as you like; the last accepted submission before the freeze is the one that counts.

### The freeze and the run
At the freeze, submissions close and each member's last one runs once, in order, over the full dataset in a sandbox with a runtime cap. Every field of every row scores: a right value, a null where the source held a value, a wrong value, a row that should not exist. Your score is accuracy. When 2 runs are equally accurate, the one that does less work per record ranks higher.

### The reveal
On reveal day you get your score and rank, every class of damage the dataset held, and which ones beat you. The podium takes gold, silver and bronze; every scored finish earns points by percentile band. The board and the week's thread open for approaches and write-ups. The next week has already dropped.

### Bring your own tools
Copy challenge puts the whole brief on your clipboard as plain text. Work by MCP gives an agent the same brief, the sample run, the check and the submit as tools, on your own endpoint.

## What a week is worth
- Profile badges: Gold, silver and bronze: ranks 1, 2 and 3 of the week, kept on your profile.
- Point awards: Every scored finish moves you on the global ladder: 200 for the win, 150 and 120 for the rest of the podium, then by percentile band down to 20 for a run that scored.
- First in: The first clean submission of the week is named on the week, and stays there.
- Weeks in a row: 5, 10, 20 and 52 weeks scored back to back, each kept on your profile.
Awarded once, at the reveal, by your final rank. Submitting earns nothing on its own.
