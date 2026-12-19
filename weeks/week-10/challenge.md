# The Ceiling

You're a data engineer at an airline. Every airport reports its weather about once an hour as a METAR, a short line of code that pilots read. Collectors logged each METAR as 1 JSON line, and the dispatch team needs 1 clean row per report to study the delays around New Year. Write the code that turns the log into that table.

Each country's weather service writes the code with its own habits. The log is each airport's file for the same 4 days, one after another. An airport that loses its link sends what it missed when it returns. Observers fix a report by sending it again. An older relay covers some airports in a format of its own. Some collectors read a circuit, some a public archive; each logs all it is sent.

## Streamed record examples
1 JSON object per line. Each key carries the type the weather desk documented for it.
  received_at    string   ISO 8601, UTC: when the collector logged it
  feed           string   the collector that logged it
  report         string   1 METAR or SPECI report

## Output schema
Every row is a dict with exactly these keys.
  station        text, KEY, not null   The airport's 4 letter ICAO code, as the report gives it. A string. A number or an object in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  observed_at    text, KEY, not null   When the weather was observed, in UTC. Written like 2025-12-31T18:51:00Z. A string. A number or an object in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  wind_kt        int, nullable   The mean wind speed, to the nearest knot; a gust is not the mean. A whole number, not a string. "4" is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  visibility_m   int, nullable   To the nearest meter, at most 9999: the code's own top value. A statute mile is 1609.344 meters. A whole number, not a string. "4" is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  ceiling_ft     int, nullable   Feet up to the lowest layer covering over half the sky. An obscured sky's vertical visibility counts as its ceiling. A whole number, not a string. "4" is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  temp_c         numeric, nullable   Air temperature in Celsius. To the tenth of a degree where the report states tenths. Small airports type the report by hand. How many ways to write minus 5? A string with exactly 1 decimals. 89 and "89.0" are both wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  altimeter_hpa  numeric, nullable   The altimeter setting in hPa, rounded to 1 decimal. 1 inch of mercury is 33.8639 hPa. A string with exactly 1 decimals. 89 and "89.0" are both wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
- This is the table dispatch gets: exactly these columns, 1 row per record.
- Every cell is compared with the correct value.
- Open the sample rows under the table to see what the sample messages should become.

## Notes from dispatch
- 1 row per airport and observation time.
- When an airport reports a time again, the copy logged last stands.
- A report states its day of the month and its time, never the month.
- received_at, feed and other collector extras are bookkeeping.
- A collector reads its circuit a line at a time; a long report takes 2.

## Sample lines from the stream (10 of 1,000,000)
{"report": "METAR KSFO 300151Z 35015G22KT 10SM FEW040 19/14 A3034 RMK AO1 PK WND 35025/0128 SLP282 T01940140", "feed": "usa-3", "received_at": "2025-12-30T01:58:36Z"}
{"report": "METAR KSFO 300251Z 33012KT 6SM -RA BR FEW010 BKN040 20/14 A3036 RMK AO1 P0015 SLP274 T02020140", "received_at": "2025-12-30T02:58:31Z", "feed": "usa-3"}
{"received_at": "2025-12-30T16:54:44Z", "report": "METAR KSFO 301651Z 35012KT 10SM SCT070 SCT090 17/13 A3051 RMK AO1 SLP335 T01660133=", "feed": "usa-3"}
{"received_at": "2025-12-30T21:58:57Z", "feed": "usa-3", "report": "METAR KSFO 302151Z 01010KT 330V050 10SM -DZ SCT030 OVC080 20/14 A3052 RMK AO1 SLP339 T01960142"}
{"feed": "eur-2", "received_at": "2025-12-30T01:24:45Z", "report": "METAR EGLL 300120Z 20010KT 9999 SCT025 05/01 Q1016"}
{"report": "METAR EGLL 300420Z 15013KT 9999 FEW035 BKN045 06/02 Q1017", "received_at": "2025-12-30T04:22:59Z", "feed": "eur-2", "circuit": "GTS"}
{"feed": "eur-2", "received_at": "2025-12-30T15:26:47Z", "report": "METAR EGLL 301520Z 19017G29KT 4500 -RA BKN025 OVC095 10/08 Q1021"}
{"received_at": "2025-12-31T00:55:19Z", "feed": "eur-2", "report": "SPECI EGLL 310048Z 20010KT 9999 BKN040 OVC060 06/03 Q1021"}
{"received_at": "2025-12-30T01:56:13Z", "feed": "usa-1", "report": "KATL 300154Z AUTO 10010KT 6SM BR BKN030 OVC080 13/10 A2965 RMK AO2 SLP049 T01270100 $"}
{"received_at": "2025-12-30T08:59:11Z", "feed": "usa-1", "report": "KATL 300854Z AUTO 11014KT 1SM BR SCT020 BKN030 OVC060 12/11 A2973 RMK AO2 SLP074 T01180108="}

## The rows those sample lines should produce, in order
{"temp_c": "19.4", "station": "KSFO", "wind_kt": 15, "ceiling_ft": null, "observed_at": "2025-12-30T01:51:00Z", "visibility_m": 9999, "altimeter_hpa": "1027.4"}
{"temp_c": "20.2", "station": "KSFO", "wind_kt": 12, "ceiling_ft": 4000, "observed_at": "2025-12-30T02:51:00Z", "visibility_m": 9656, "altimeter_hpa": "1028.1"}
{"temp_c": "16.6", "station": "KSFO", "wind_kt": 12, "ceiling_ft": null, "observed_at": "2025-12-30T16:51:00Z", "visibility_m": 9999, "altimeter_hpa": "1033.2"}
{"temp_c": "19.6", "station": "KSFO", "wind_kt": 10, "ceiling_ft": 8000, "observed_at": "2025-12-30T21:51:00Z", "visibility_m": 9999, "altimeter_hpa": "1033.5"}
{"temp_c": "5.0", "station": "EGLL", "wind_kt": 10, "ceiling_ft": null, "observed_at": "2025-12-30T01:20:00Z", "visibility_m": 9999, "altimeter_hpa": "1016.0"}
{"temp_c": "6.0", "station": "EGLL", "wind_kt": 13, "ceiling_ft": 4500, "observed_at": "2025-12-30T04:20:00Z", "visibility_m": 9999, "altimeter_hpa": "1017.0"}
{"temp_c": "10.0", "station": "EGLL", "wind_kt": 17, "ceiling_ft": 2500, "observed_at": "2025-12-30T15:20:00Z", "visibility_m": 4500, "altimeter_hpa": "1021.0"}
{"temp_c": "6.0", "station": "EGLL", "wind_kt": 10, "ceiling_ft": 4000, "observed_at": "2025-12-31T00:48:00Z", "visibility_m": 9999, "altimeter_hpa": "1021.0"}
{"temp_c": "12.7", "station": "KATL", "wind_kt": 10, "ceiling_ft": 3000, "observed_at": "2025-12-30T01:54:00Z", "visibility_m": 9656, "altimeter_hpa": "1004.1"}
{"temp_c": "11.8", "station": "KATL", "wind_kt": 14, "ceiling_ft": 3000, "observed_at": "2025-12-30T08:54:00Z", "visibility_m": 1609, "altimeter_hpa": "1006.8"}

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
        groups = record["report"].split(" ")
        return [{
            "station": groups[0],
            "observed_at": groups[1],
            "wind_kt": groups[2],
            "visibility_m": groups[3],
            "ceiling_ft": groups[4],
            "temp_c": groups[5],
            "altimeter_hpa": groups[6],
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

Drops Mon 16 Nov 16:00 UTC · freezes Sun 22 Nov 16:00 UTC · results post at the freeze · next drop Mon 23 Nov 16:00 UTC. Submit as often as you like; the last one counts.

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
