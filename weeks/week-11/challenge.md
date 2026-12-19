# The Switchboard

You're a data engineer at a phone company. Every call a customer places leaves a record on the switch that carried it: who called whom, when, and how the call ended. A collection job logs each record as 1 JSON line, and billing needs 1 clean row per call from that log. Write the code that turns the log into that table.

The network grew by buying smaller carriers, and each one kept its switches. 2 software releases are live on the newer switches. Phones and office phone systems fill in the number fields themselves. A switch writes a record for everything it handles, into the same feed. A switch that restarts sends its last files again.

## Streamed record examples
1 JSON object per line. Each key carries the type the network team documented for it.
  record_type    string   MOC: a call a customer placed
  call_id        string   the switch's id for the call
  switch         string   the switch that wrote the record
  caller         string   E.164, like +14155550132
  callee         string   E.164
  setup_time     string   ISO 8601, UTC: the call was placed
  connect_time   string   ISO 8601, UTC: the callee picked up; null if nobody did
  release_time   string   ISO 8601, UTC: the call ended
  cause          integer   the Q.850 cause the call was released with

## Output schema
Every row is a dict with exactly these keys.
  call_id        text, KEY, not null   The switch's id for the call, as logged. A string. A number or an object in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  caller         text, nullable   E.164: a + and digits, nothing else. A number with no country code is a US number. No number for the caller in the record: null. A string. A number or an object in this column is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  callee         text, nullable   E.164, by the same rules as caller. A service code such as 911 is not a phone number: null. The older switches log a number the way it was dialed. A string. A number or an object in this column is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  connected_at   timestamp, nullable   When the callee picked up, in UTC. Never picked up: null. ISO 8601 in UTC, seconds precision. A different instant is wrong, not close. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  talk_s         int, nullable   Whole seconds from pickup to release, across the whole call. Never picked up: 0. A whole number, not a string. "4" is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  outcome        enum, not null   A call that connected is completed, whatever its cause. Never connected: Q.850 cause 17 is busy; 16, 18 and 19 are missed. Any other call that never connected is failed. One of: completed, busy, missed, failed. Anything else is null.
- This is the table billing gets: exactly these columns, 1 row per record.
- Every cell is compared with the correct value.
- Open the sample rows under the table to see what the sample messages should become.

## Notes from billing
- 1 row per call a customer placed, whichever switch carried it.
- A time with an offset is local time; the table is in UTC.
- collected_at, file and other collection extras are bookkeeping.
- The older switches close a long call's record every 15 minutes.

## Sample lines from the stream (10 of 1,000,000)
{"record_type": "MOC", "call_id": "STL0000231257", "switch": "msc-stl-1", "caller": "18329300003", "callee": "61488420069", "setup_time": "261101180028-0600", "connect_time": null, "release_time": "261101180036-0600", "cause": 17}
{"release_time": "2026-11-02T00:00:50Z", "connect_time": null, "cause": 18, "caller": "+16365486587", "setup_time": "2026-11-02T00:00:22Z", "callee": "+33 1165 902 96", "record_type": "MOC", "call_id": "00ec011e-3719-69fe", "switch": "sbc-bos-2"}
{"record_type": "MOC", "call_id": "0f303352-3cc5-8956", "switch": "sbc-chi-2", "caller": "+14805384911", "callee": "+16296405352", "setup_time": "2026-11-02T00:00:08Z", "connect_time": "2026-11-02T00:00:33Z", "release_time": "2026-11-02T00:00:57Z", "cause": 16}
{"record_type": "MOC", "call_id": "b638db77-32d8-527c", "switch": "sbc-atl-3", "caller": "+1 727 894 8591", "callee": " +17206574602", "setup_time": "2026-11-02T00:00:32Z", "connect_time": "2026-11-02T00:00:43Z", "release_time": "2026-11-02T00:00:59Z", "cause": 16}
{"record_type": "MOC", "call_id": "fb78fd55-a835-97b7", "switch": "sbc-chi-2", "caller": "+19718145162", "callee": "+12122386358", "setup_time": "2026-11-02T00:01:00Z", "connect_time": null, "release_time": "2026-11-02T00:01:13Z", "cause": 28}
{"record_type": "MOC", "call_id": "DEN0000302528", "switch": "msc-den-1", "caller": "14695761002", "callee": "34674576221", "setup_time": "261101170046-0700", "connect_time": "261101170105-0700", "release_time": "261101170129-0700", "cause": 16}
{"release_time": "261101170135-0700", "callee": "17734414685", "cause": 16, "caller": "14256310851", "switch": "msc-phx-1", "connect_time": "261101170107-0700", "record_type": "MOC", "call_id": "PHX0000326285", "setup_time": "261101170050-0700"}
{"record_type": "MOC", "call_id": "9f237ad7-b663-e613", "switch": "sbc-nyc-1", "caller": "+16462804805", "callee": "+523328987974", "setup_time": "2026-11-02T00:00:22Z", "connect_time": "2026-11-02T00:00:24Z", "release_time": "2026-11-02T00:01:43Z", "cause": 16}
{"cause": 16, "call_id": "a281a57a-9e48-60dd", "switch": "sbc-chi-2", "caller": "+1 314 510 1031", "callee": "+18785586244", "record_type": "MOC", "connect_time": "2026-11-02T00:01:36Z", "release_time": "2026-11-02T00:01:57Z", "setup_time": "2026-11-02T00:01:30Z", "collected_at": "2026-11-02T00:12:57Z"}
{"record_type": "MOC", "call_id": "STL0000500503", "switch": "msc-stl-1", "caller": "16299138475", "callee": "16024587840", "setup_time": "261101180137-0600", "connect_time": null, "release_time": "261101180203-0600", "cause": 16}

## The rows those sample lines should produce, in order
{"callee": "+61488420069", "caller": "+18329300003", "talk_s": 0, "call_id": "STL0000231257", "outcome": "busy", "connected_at": null}
{"callee": "+33116590296", "caller": "+16365486587", "talk_s": 0, "call_id": "00ec011e-3719-69fe", "outcome": "missed", "connected_at": null}
{"callee": "+16296405352", "caller": "+14805384911", "talk_s": 24, "call_id": "0f303352-3cc5-8956", "outcome": "completed", "connected_at": "2026-11-02T00:00:33Z"}
{"callee": "+17206574602", "caller": "+17278948591", "talk_s": 16, "call_id": "b638db77-32d8-527c", "outcome": "completed", "connected_at": "2026-11-02T00:00:43Z"}
{"callee": "+12122386358", "caller": "+19718145162", "talk_s": 0, "call_id": "fb78fd55-a835-97b7", "outcome": "failed", "connected_at": null}
{"callee": "+34674576221", "caller": "+14695761002", "talk_s": 24, "call_id": "DEN0000302528", "outcome": "completed", "connected_at": "2026-11-02T00:01:05Z"}
{"callee": "+17734414685", "caller": "+14256310851", "talk_s": 28, "call_id": "PHX0000326285", "outcome": "completed", "connected_at": "2026-11-02T00:01:07Z"}
{"callee": "+523328987974", "caller": "+16462804805", "talk_s": 79, "call_id": "9f237ad7-b663-e613", "outcome": "completed", "connected_at": "2026-11-02T00:00:24Z"}
{"callee": "+18785586244", "caller": "+13145101031", "talk_s": 21, "call_id": "a281a57a-9e48-60dd", "outcome": "completed", "connected_at": "2026-11-02T00:01:36Z"}
{"callee": "+16024587840", "caller": "+16299138475", "talk_s": 0, "call_id": "STL0000500503", "outcome": "missed", "connected_at": null}

 The sample is honest and small. The stream holds whatever years of production put there.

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
Your score is accuracy on the stream. When 2 runs have the same score, the one that does less work per record ranks higher. Being fast never beats being right. No line or size limit.

## Starter

```python
import json


class Handler:
    def process(self, raw):
        # ties on score: less work per line wins; no work figure ranks last
        record = json.loads(raw)
        return [{
            "call_id": record["call_id"],
            "caller": record["caller"],
            "callee": record["callee"],
            "connected_at": record["connect_time"],
            "talk_s": record["release_time"],
            "outcome": record["cause"],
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

Drops Mon 23 Nov 16:00 UTC · freezes Sun 29 Nov 16:00 UTC · results post at the freeze · next drop Mon 30 Nov 16:00 UTC. Submit as often as you like; the last one counts.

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
At the freeze, submissions close and each member's last one runs once, in order, over the full dataset in a sandbox with a runtime cap. Every field of every row scores: a right value, a null where the source held a value, a wrong value, a row that should not exist. Your score is accuracy. When 2 runs have the same score, the one that does less work per record ranks higher.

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
