# The Manifest

You're a data engineer at a video streaming service. Every title is encoded into several quality levels, called renditions, and a feed has logged 1 JSON line per rendition since 2020. Before a launch weekend, the delivery team needs 1 clean row per rendition to decide what to cache near viewers, and the feed is the only record of what was made. Write the code that turns it into that table.

The feed is 6 years old and nobody owned it. 3 different encoding tools wrote to it in turn, each using its own names for things. When a tool changed, titles were encoded again and the old lines stayed. Quality levels were named by whoever set them up. Lines are written by a logger, not a serializer. A batch goes out again whenever a job is replayed.

## Streamed record examples
1 JSON object per line. Each key carries the type the encoding team documented for it.
  title_id       string   T-#######
  variant        string   240p | 360p | 480p | 720p | 1080p | 2160p
  codec          string   h264 | h265 | av1 | vp9
  bitrate        integer   kbps, may be null
  duration       number   seconds, may be null
  packaged       string   ISO 8601, UTC

## Normalized output schema
Every row is a dict with exactly these keys.
  title_id       text, KEY, not null   T-#######, uppercase, trimmed. A string. A number or an object in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  rendition      text, KEY, not null   240p, 360p, 480p, 720p, 1080p or 2160p. Named by width: 1920 wide is 1080p. A string. A number or an object in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  codec          enum, nullable   h264 is AVC, h265 is HEVC. Anything else: null. 3 encoding tools over 6 years, each naming the codec its own way. One of: h264, h265, av1, vp9. Anything else is null. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  bitrate_kbps   int, nullable   kbps, whole number. A whole number, not a string. "4" is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  duration_s     numeric, nullable   Seconds, 3 decimals. A string with exactly 3 decimals. 89 and "89.0" are both wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  packaged_at    timestamp, nullable   ISO 8601 in UTC, seconds precision. A different instant is wrong, not close. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
- The table the delivery team receives: 1 row per record, these columns, nothing else.
- Every cell is scored against the truth. The rows under the sheet are what the sample messages must become.

## Notes from the delivery team
- 1 row per rendition of a title.
- Latest packaged_at wins for a rendition.
- A time with no zone is UTC.
- packager, ingested_at and other feed extras are bookkeeping.
- Each output logs under its job; the job's close line comes last.

## Sample lines from the stream (10 of 1,000,000)
{"title_id": "T-0104553", "variant": "240p", "codec": "h264", "bitrate": 399, "duration": 10186.24, "packaged": "2025-04-09T23:11:50Z"}
{"variant": "360p", "bitrate": 737, "title_id": "T-0104553", "packaged": "2025-04-09T23:25:25Z", "codec": "h264", "duration": 10186.24, "packager": "shaka-packager/2.6.1"}
{"title_id": "T-0104553", "variant": "480p", "codec": "h264", "bitrate": "943", "duration": "10186.240", "packaged": "2025-04-09T23:15:52Z"}
{"title_id": " t-0104553 ", "variant": "720P", "codec": "H264", "bitrate": 3469, "duration": 10186.24, "packaged": "2025-04-09T23:34:26Z"}
{"title_id": "T-0104553", "variant": "1080p", "codec": "h264", "bitrate": 4821, "duration": 10186.24, "packaged": 1744243442}
{"title_id": "T-0112472", "variant": "360p", "codec": "h264", "bitrate": null, "duration": 8090.625, "packaged": "2025-01-19T08:37:23Z"}
{"packaged": "2025-01-19T08:41:05Z", "duration": 8090.625, "codec": "h264", "bitrate": 1096, "variant": "480p", "title_id": "T-0112472", "ingested_at": "2026-03-04T11:00:21Z"}
{"title_id": "T-0112472", "variant": "720p", "codec": " h264", "bitrate": 3391, "duration": "8090.625", "packaged": "2025-01-19T09:04:19Z"}
{"title_id": "T-0112472", "variant": "1080p", "codec": "h265", "bitrate": 2826, "duration": 8090.625, "packaged": "2025-01-19T08:58:53Z"}
{"title_id": "T-0112472", "variant": "2160p", "codec": "h265", "bitrate": 12682, "duration": 8090.625, "packaged": "1737279187", "_batch": 4471}

## The rows those sample lines should produce, in order
{"codec": "h264", "title_id": "T-0104553", "rendition": "240p", "duration_s": "10186.240", "packaged_at": "2025-04-09T23:11:50Z", "bitrate_kbps": 399}
{"codec": "h264", "title_id": "T-0104553", "rendition": "360p", "duration_s": "10186.240", "packaged_at": "2025-04-09T23:25:25Z", "bitrate_kbps": 737}
{"codec": "h264", "title_id": "T-0104553", "rendition": "480p", "duration_s": "10186.240", "packaged_at": "2025-04-09T23:15:52Z", "bitrate_kbps": 943}
{"codec": "h264", "title_id": "T-0104553", "rendition": "720p", "duration_s": "10186.240", "packaged_at": "2025-04-09T23:34:26Z", "bitrate_kbps": 3469}
{"codec": "h264", "title_id": "T-0104553", "rendition": "1080p", "duration_s": "10186.240", "packaged_at": "2025-04-10T00:04:02Z", "bitrate_kbps": 4821}
{"codec": "h264", "title_id": "T-0112472", "rendition": "360p", "duration_s": "8090.625", "packaged_at": "2025-01-19T08:37:23Z", "bitrate_kbps": null}
{"codec": "h264", "title_id": "T-0112472", "rendition": "480p", "duration_s": "8090.625", "packaged_at": "2025-01-19T08:41:05Z", "bitrate_kbps": 1096}
{"codec": "h264", "title_id": "T-0112472", "rendition": "720p", "duration_s": "8090.625", "packaged_at": "2025-01-19T09:04:19Z", "bitrate_kbps": 3391}
{"codec": "h265", "title_id": "T-0112472", "rendition": "1080p", "duration_s": "8090.625", "packaged_at": "2025-01-19T08:58:53Z", "bitrate_kbps": 2826}
{"codec": "h265", "title_id": "T-0112472", "rendition": "2160p", "duration_s": "8090.625", "packaged_at": "2025-01-19T09:33:07Z", "bitrate_kbps": 12682}

Every line is a real rendition. The sample is honest and small. The stream holds whatever years of production put there.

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
The starter copies 6 fields with no cleaning. It runs on the sample lines; the stream will break it.
```python
import json


class Handler:
    def process(self, raw):
        # ties on score: less work per line wins; no work figure ranks last
        record = json.loads(raw)
        return [{
            "title_id": record["title_id"],
            "rendition": record["variant"],
            "codec": record["codec"],
            "bitrate_kbps": record["bitrate"],
            "duration_s": record["duration"],
            "packaged_at": record["packaged"],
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

Drops Mon 21 Sep 16:00 UTC · freezes Sun 27 Sep 16:00 UTC · results post at the freeze · next drop Mon 28 Sep 16:00 UTC. Submit as often as you like; the last one counts.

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
- Point awards: Every scored finish moves you on the global ladder: 200 for the win, 150 and 120 for the rest of the podium, then by percentile band down to 20 for a scored run.
- First in: The first clean submission of the week is named on the week, and stays there.
- Weeks in a row: 5, 10, 20 and 52 weeks scored back to back, each kept on your profile.
Awarded once, at the reveal, by your final rank. Submitting earns nothing on its own.
