# The Handoff

You're a data engineer migrating away from a CRM your company has used since 2019, through 3 rewrites and a change of owner. Its nightly export is the only feed left: 1 JSON object per customer, written by whoever last touched the exporter. The finance team needs 1 clean row per customer to close the fiscal year. Your CRM team all left the company, but before they did, they set up 1 final data stream that you *must* capture accurately. Write the code to turn a messy stream of questionable data into a clean table of actionable financial raw data.

Treat the stream as what it is: 6 years of a product sold into several countries, rewritten 3 times, and maintained at the end by nobody in particular. Fields changed shape and were never migrated back. Free-text boxes stood in for picklists. Regional teams ran their own instance. Integrations wrote on customers' behalf, sometimes twice. And the exporter was patched under pressure, so not every line reads to the end.

## Streamed record examples
1 JSON object per line. Each key carries the type the CRM team documented for it.
  customer_id    string   C-#######
  email          string   may be null
  signup_ts      string   ISO 8601, UTC
  plan           string   free | pro | team | enterprise
  seats          integer   may be null
  mrr            number   USD per month, may be null

## Normalized output schema
Every row is a dict with exactly these keys.
  customer_id    text, KEY, not null   C-#######, uppercase, trimmed. A string. A number or an object in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  email          text, nullable   Lowercase, trimmed, the address only. A string. A number or an object in this column is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  signup_at      timestamp, nullable   ISO 8601 in UTC, seconds precision. A different instant is wrong, not close. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  plan           enum, nullable   Anything else: null. Reps typed it by hand for years. How many ways to write pro? One of: free, pro, team, enterprise. Anything else is null. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  seats          int, nullable   A whole number, not a string. "4" is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  mrr_usd        numeric, nullable   USD per month, 2 decimals. A string with exactly 2 decimals. 89 and "89.0" are both wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
- The table finance receives: 1 row per record, these columns, nothing else.
- Every cell is scored against the truth. The rows under the sheet are what the sample messages must become.

## Notes from finance
- 1 row per customer.
- US product: an ambiguous date is month first.
- A time with no zone is UTC.
- ingested_at and other export extras are bookkeeping.
- Lines are built by string concatenation, never validated.

## Sample lines from the stream (10 of 1,000,000)
{"customer_id": "C-0104553", "email": "maria.lopez@acme.io", "signup_ts": "2022-05-12T00:00:00Z", "plan": "pro", "seats": 12, "mrr": 1204.5}
{"customer_id": "C-0112472", "email": null, "signup_ts": "2019-11-02T09:14:00Z", "plan": "free", "seats": 1, "mrr": 0.0}
{"email": "dev@northwind.co", "plan": "team", "customer_id": "C-0120391", "mrr": 890, "signup_ts": "2024-01-30T18:02:11Z", "seats": 18, "ingested_at": "2026-03-04T11:00:21Z"}
{"customer_id": " c-0128310 ", "email": "SAM@KITE.DEV", "signup_ts": 1652312400, "plan": "Pro", "seats": "4", "mrr": "312.00"}
{"customer_id": "C-0136229", "email": "priya.shah@globex.com", "signup_ts": "2021-06-03T14:22:00Z", "plan": "team", "seats": 25, "mrr": 1225.0}
{"customer_id": "C-0144148", "email": "omar_haddad@initech.net", "signup_ts": "2025-02-14T08:00:00Z", "plan": "enterprise", "seats": 120, "mrr": 11880.0}
{"plan": "free", "seats": null, "mrr": null, "customer_id": "C-0152067", "email": "ivy.chen@gmail.com", "signup_ts": "2020-09-09T21:45:13Z"}
{"customer_id": "C-0159986", "email": "Felix.Berg@umbrella.org", "signup_ts": "2023-12-01T00:00:00Z", "plan": "PRO", "seats": 7, "mrr": "203.00", "source": "crm-v3"}
{"customer_id": "C-0167905", "email": null, "signup_ts": 1700000000, "plan": "team", "seats": "40", "mrr": 1960}
{"customer_id": "C-0175824", "email": "zoe.park@hooli.xyz", "signup_ts": "2018-03-27T16:10:41Z", "plan": "free", "seats": 1, "mrr": 0.0}

## The rows those sample lines should produce, in order
{"plan": "pro", "email": "maria.lopez@acme.io", "seats": 12, "mrr_usd": "1204.50", "signup_at": "2022-05-12T00:00:00Z", "customer_id": "C-0104553"}
{"plan": "free", "email": null, "seats": 1, "mrr_usd": "0.00", "signup_at": "2019-11-02T09:14:00Z", "customer_id": "C-0112472"}
{"plan": "team", "email": "dev@northwind.co", "seats": 18, "mrr_usd": "890.00", "signup_at": "2024-01-30T18:02:11Z", "customer_id": "C-0120391"}
{"plan": "pro", "email": "sam@kite.dev", "seats": 4, "mrr_usd": "312.00", "signup_at": "2022-05-11T23:40:00Z", "customer_id": "C-0128310"}
{"plan": "team", "email": "priya.shah@globex.com", "seats": 25, "mrr_usd": "1225.00", "signup_at": "2021-06-03T14:22:00Z", "customer_id": "C-0136229"}
{"plan": "enterprise", "email": "omar_haddad@initech.net", "seats": 120, "mrr_usd": "11880.00", "signup_at": "2025-02-14T08:00:00Z", "customer_id": "C-0144148"}
{"plan": "free", "email": "ivy.chen@gmail.com", "seats": null, "mrr_usd": null, "signup_at": "2020-09-09T21:45:13Z", "customer_id": "C-0152067"}
{"plan": "pro", "email": "felix.berg@umbrella.org", "seats": 7, "mrr_usd": "203.00", "signup_at": "2023-12-01T00:00:00Z", "customer_id": "C-0159986"}
{"plan": "team", "email": null, "seats": 40, "mrr_usd": "1960.00", "signup_at": "2023-11-14T22:13:20Z", "customer_id": "C-0167905"}
{"plan": "free", "email": "zoe.park@hooli.xyz", "seats": 1, "mrr_usd": "0.00", "signup_at": "2018-03-27T16:10:41Z", "customer_id": "C-0175824"}

Every line is a real customer. The sample is honest and small. The stream holds whatever years of production put there.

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
        record = json.loads(raw)
        return [{
            "customer_id": record["customer_id"],
            "email": record["email"],
            "signup_at": record["signup_ts"],
            "plan": record["plan"],
            "seats": record["seats"],
            "mrr_usd": record["mrr"],
        }]

    def finalize(self):
        return []
```

A shape to grow it into:
```python
import json

def clean(rec):
    ...

class Handler:
    def __init__(self):
        self.held = {}

    def process(self, raw):
        try:
            rec = json.loads(raw)
        except ValueError:
            return []
        row = clean(rec)
        return [row] if row else []

    def finalize(self):
        return list(self.held.values())
```

## How your code is invoked to process the stream: running it
- Run on the sample runs your code against the exposed sample records only, and checks every cell against the rows they should produce. The sample does not show every way the full dataset is messy. As often as you like.
- Submit stores your code for the freeze and runs a short sanity check. Your last submission before the code freeze is run on the full dataset.
- Submit as often as you like; the last one counts.

Drops Thu 10 Sep 20:00 UTC · freezes Sun 20 Sep 23:59 UTC · revealed Mon 21 Sep 16:00 UTC. Submit as often as you like; the last one counts.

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
