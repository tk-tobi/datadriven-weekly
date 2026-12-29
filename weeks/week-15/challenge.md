# The Span

You're a data engineer at an online store that runs on dozens of small services. Each service times every piece of work it does for a request and reports it as a span, 1 JSON line in a shared log. After last Tuesday's outage, the reliability team needs 1 clean row per span to measure how slow each service was and how often it failed. Write the code that turns the log into that table.

Tracing was added to the services 3 times over the years, and every library still runs somewhere. Each team wrote its own adapter from its library to the log. A long request is reported when it starts and again when it ends. A batch that times out on its way is sent again. The cluster checks every service a few times a minute. Logs and metrics travel through the same pipeline.

## Streamed record examples
1 JSON object per line. Each key carries the type the platform team documented for it.
  trace_id       string   32 hex characters: the request the span belongs to
  span_id        string   16 hex characters
  parent_span_id string   the span that caused this one; null on a request's first span
  service        string   the service that did the work
  name           string   the work, like GET /cart/{id}
  kind           integer   OTLP span kind: 1 INTERNAL, 2 SERVER, 3 CLIENT, 4 PRODUCER, 5 CONSUMER
  start_time     string   Unix time in nanoseconds, as text
  end_time       string   Unix time in nanoseconds, as text
  status_code    integer   OTLP status: 0 unset, 1 ok, 2 error (the library's mark of a failure)
  attributes     object   what the library recorded, like http.response.status_code
  library        string   the tracing library that wrote the span, and its version

## Output schema
Every row is a dict with exactly these keys.
  span_id        text, KEY, not null   16 lowercase hex characters. An id is 8 bytes; each library prints bytes its own way. A string. A number or an object in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  trace_id       text, nullable   32 lowercase hex characters. A 64 bit trace id is padded on the left with zeros. A string. A number or an object in this column is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  service        text, nullable   The service that did the work. A string. A number or an object in this column is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  kind           enum, nullable   A span whose library states no kind is INTERNAL. One of: SERVER, CLIENT, INTERNAL, PRODUCER, CONSUMER. Anything else is null. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  started_at     timestamp, nullable   When the span started, in UTC. Cut to the whole second, never rounded. ISO 8601 in UTC, seconds precision. A different instant is wrong, not close. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  duration_ms    numeric, nullable   Milliseconds from the span's start to its end. Each library keeps every time of a span in 1 unit. A string with exactly 3 decimals. 89 and "89.0" are both wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  error          bool, not null   With an HTTP status, the status decides: any 5xx failed, and a 4xx on a CLIENT. With no HTTP status, the library's own mark of a failure decides. true or false, not a string.
- This is the table the reliability team gets: exactly these columns, 1 row per record.
- Every cell is compared with the correct value.
- Open the sample rows under the table to see what the sample messages should become.

## Notes from the reliability team
- 1 row per span id, whichever library wrote the span.
- A span reported again after it ends replaces its earlier report.
- If both sides of a call log 1 span id, the row is the SERVER side's.
- A health check is not traffic: no row.
- Some libraries time a span with a stopwatch and never log its end.

## Sample lines from the stream (10 of 1,000,000)
{"trace_id": "8b65bfd697117c4229a3be94a11e7089", "span_id": "7d2812a71c27d51c", "parent_span_id": "c7db384e2068ec9e", "service": "storefront", "name": "GET", "kind": 3, "start_time": 1797343200314728000, "end_time": 1797343200326328000, "status_code": 0, "attributes": {"http.request.method": "GET", "server.address": "promotions", "http.response.status_code": 200}, "library": "opentelemetry-js 1.21.0"}
{"trace_id": "a06647506c86912edb926e4ab4f8de3d", "span_id": "462c22fcac76af39", "parent_span_id": "09bd2f89ade1b70f", "service": "catalog", "name": "GET", "kind": 3, "start_time": "1797343200254118000", "end_time": "1797343200254805000", "status_code": 2, "attributes": {"db.system": "redis", "db.operation": "GET", "error.type": "Connection refused"}, "library": "opentelemetry-go 1.24.0"}
{"trace_id": "c261af8106c2a225b997061a1abccd46", "span_id": "57ce7fd39a07495b", "parent_span_id": null, "service": "api-gateway", "name": "GET /v1/shipping/quote", "kind": 2, "start_time": "1797343200311791000", "end_time": "1797343200345427000", "status_code": 2, "attributes": {"http.request.method": "GET", "http.route": "/v1/shipping/quote", "http.response.status_code": 503}, "library": "opentelemetry-go 1.24.0"}
{"trace_id": "cd47b712248a46b3609fae3f10cf966c", "span_id": "3b461b6b8eaf0aab", "parent_span_id": "9d0ea1b20f648e96", "service": "accounts", "name": "POST /login", "kind": 2, "start_time": "1797343200467725000", "end_time": "1797343200493961000", "status_code": 0, "attributes": {"http.request.method": "POST", "http.route": "/login", "http.response.status_code": 429}, "library": "opentelemetry-go 1.24.0"}
{"trace_id": "a06647506c86912edb926e4ab4f8de3d", "span_id": "90df48a3b0b7c6bb", "parent_span_id": "f2a7ceea316d4aa6", "service": "orders", "name": "POST /orders", "kind": 2, "start_time": "1797343200226430000", "end_time": "1797343200246933000", "status_code": 0, "attributes": {"http.request.method": "POST", "http.route": "/orders", "http.response.status_code": 204}, "library": "opentelemetry-java 1.32.0"}
{"start_time": 1797343200690749000, "kind": 2, "parent_span_id": null, "status_code": 0, "span_id": "702d31f05760d911", "end_time": 1797343200761554000, "library": "opentelemetry-js 1.21.0", "trace_id": "5a5a9dc9910f17c3d1f5b836d8165cfc", "attributes": {"http.request.method": "GET", "http.route": "/products/{id}", "http.response.status_code": 200}, "service": "storefront", "name": "GET /products/{id}", "sampled": true, "batch": 1800541}
{"attributes": {"http.request.method": "GET", "server.address": "media", "http.response.status_code": 403}, "end_time": "1797343201038706000", "status_code": 2, "name": "GET", "parent_span_id": "633251399299dd06", "span_id": "7a47b1d90f0e496f", "start_time": "1797343201027148000", "library": "opentelemetry-go 1.24.0", "kind": 3, "trace_id": "ce91088f656f6a0096d016411a66881f", "service": "catalog"}
{"trace_id": "b566ceca41fba61afe0ba05029ffde51", "span_id": "ca6ddb48a2333338", "parent_span_id": "d8b20d7ca7df5290", "service": "orders", "name": "rank", "kind": 1, "start_time": "1797343200959862000", "end_time": "1797343200965253000", "status_code": 1, "attributes": {"code.function": "rank"}, "library": "opentelemetry-java 1.32.0"}
{"trace_id": "cd47b712248a46b3609fae3f10cf966c", "span_id": "525b7c0b0b237714", "parent_span_id": "fed727f8901a1281", "service": "api-gateway", "name": "GET", "kind": 3, "start_time": "1797343200494050000", "end_time": "1797343200509463000", "status_code": 0, "attributes": {"http.request.method": "GET", "server.address": "shipping", "http.response.status_code": 200}, "library": "opentelemetry-go 1.24.0", "collector": "otelcol-4", "received_at": "2026-12-15T14:00:01Z"}
{"trace_id": "a06647506c86912edb926e4ab4f8de3d", "span_id": "cd4e3c16af4cbee5", "parent_span_id": "90df48a3b0b7c6bb", "service": "orders", "name": "shipments publish", "kind": 4, "start_time": "1797343200233109000", "end_time": "1797343200239356000", "status_code": 0, "attributes": {"messaging.system": "kafka", "messaging.destination.name": "shipments"}, "library": "opentelemetry-java 1.32.0", "sampled": true}

## The rows those sample lines should produce, in order
{"kind": "CLIENT", "error": false, "service": "storefront", "span_id": "7d2812a71c27d51c", "trace_id": "8b65bfd697117c4229a3be94a11e7089", "started_at": "2026-12-15T14:00:00Z", "duration_ms": "11.600"}
{"kind": "CLIENT", "error": true, "service": "catalog", "span_id": "462c22fcac76af39", "trace_id": "a06647506c86912edb926e4ab4f8de3d", "started_at": "2026-12-15T14:00:00Z", "duration_ms": "0.687"}
{"kind": "SERVER", "error": true, "service": "api-gateway", "span_id": "57ce7fd39a07495b", "trace_id": "c261af8106c2a225b997061a1abccd46", "started_at": "2026-12-15T14:00:00Z", "duration_ms": "33.636"}
{"kind": "SERVER", "error": false, "service": "accounts", "span_id": "3b461b6b8eaf0aab", "trace_id": "cd47b712248a46b3609fae3f10cf966c", "started_at": "2026-12-15T14:00:00Z", "duration_ms": "26.236"}
{"kind": "SERVER", "error": false, "service": "orders", "span_id": "90df48a3b0b7c6bb", "trace_id": "a06647506c86912edb926e4ab4f8de3d", "started_at": "2026-12-15T14:00:00Z", "duration_ms": "20.503"}
{"kind": "SERVER", "error": false, "service": "storefront", "span_id": "702d31f05760d911", "trace_id": "5a5a9dc9910f17c3d1f5b836d8165cfc", "started_at": "2026-12-15T14:00:00Z", "duration_ms": "70.805"}
{"kind": "CLIENT", "error": true, "service": "catalog", "span_id": "7a47b1d90f0e496f", "trace_id": "ce91088f656f6a0096d016411a66881f", "started_at": "2026-12-15T14:00:01Z", "duration_ms": "11.558"}
{"kind": "INTERNAL", "error": false, "service": "orders", "span_id": "ca6ddb48a2333338", "trace_id": "b566ceca41fba61afe0ba05029ffde51", "started_at": "2026-12-15T14:00:00Z", "duration_ms": "5.391"}
{"kind": "CLIENT", "error": false, "service": "api-gateway", "span_id": "525b7c0b0b237714", "trace_id": "cd47b712248a46b3609fae3f10cf966c", "started_at": "2026-12-15T14:00:00Z", "duration_ms": "15.413"}
{"kind": "PRODUCER", "error": false, "service": "orders", "span_id": "cd4e3c16af4cbee5", "trace_id": "a06647506c86912edb926e4ab4f8de3d", "started_at": "2026-12-15T14:00:00Z", "duration_ms": "6.247"}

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
            "span_id": record["span_id"],
            "trace_id": record["trace_id"],
            "service": record["service"],
            "kind": record["kind"],
            "started_at": record["start_time"],
            "duration_ms": record["end_time"],
            "error": record["status_code"],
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

Drops Mon 21 Dec 16:00 UTC · freezes Sun 27 Dec 16:00 UTC · results post at the freeze · next drop Mon 28 Dec 16:00 UTC. Submit as often as you like; the last one counts.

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
