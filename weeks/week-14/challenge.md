# The Tap

You're a data engineer at a company whose app runs on iPhones, on Android phones and on the web. Each app logs what people do in it (a screen opened, a search, a purchase) and sends every event to a collector, which writes 1 JSON line per event. The analytics team counts users and measures sign-ups and sales from those events, and needs 1 clean row for each. Write the code that turns the collector's log into that table.

The 3 apps have each shipped several SDK releases, and old ones stay in use for years. A phone's owner picks its language, its calendar and its clock. The older iOS release takes the phone's advertising id as its device id. The web app's older release asks the browser what it runs on. People sign in part way through a visit, and families share a tablet. An upload that gets no reply is sent again.

## Streamed record examples
1 JSON object per line. Each key carries the type the app teams documented for it.
  event_id       string   a UUID the SDK makes for the event; a retry sends it again
  event          string   the event's name, like screen_view
  user_id        string   the signed-in user's id; null when nobody is signed in
  device_id      string   the SDK's id for this install of the app
  platform       string   ios, android or web
  app_version    string   the app's release, like 3.4.1
  sdk            string   the SDK that logged it and its release, like ios/4.2.0
  debug          boolean   true on a development build
  client_ts      integer   the device's clock when the event happened, Unix seconds
  sent_at        integer   the device's clock when the SDK sent the event, Unix seconds
  received_at    string   the collector's clock when it arrived, ISO 8601 UTC

## Output schema
Every row is a dict with exactly these keys.
  event_id       text, KEY, not null   The SDK's UUID for the event: lower case, with its hyphens. A string. A number or an object in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  event_name     enum, nullable   The event's name in snake case. One of: app_open, screen_view, search, sign_up, sign_in, sign_out, add_to_cart, purchase. Anything else is null. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  event_time     timestamp, not null   When it happened: the collector's time less the wait on the device. No usable wait in the record: the collector's time. A phone keeps whatever time its owner last set it to. ISO 8601 in UTC, seconds precision. A different instant is wrong, not close.
  user_id        text, nullable   The signed-in user's id, as text. No user for the event: null. A string. A number or an object in this column is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  device_id      text, nullable   The SDK's id for the install, in lower case. An id that cannot single out 1 install is null. A string. A number or an object in this column is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  platform       enum, not null   Which of the 3 apps sent the event. One of: ios, android, web. Anything else is null.
  app_version    text, nullable   The app's release as major.minor.patch, like 3.4.1. A build number alone does not say the release: null. A string. A number or an object in this column is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
- This is the table analytics gets: exactly these columns, 1 row per record.
- Every cell is compared with the correct value.
- Open the sample rows under the table to see what the sample messages should become.

## Notes from analytics
- An event with no user belongs to whoever signs in next on its device.
- The SDK keeps an event it cannot send for up to 7 days, then drops it.
- A development build's events are not user activity: no row.
- With scripts blocked, the web app reports through a 1 pixel image.
- ip_country, collector and the like are the collector's bookkeeping.

## Sample lines from the stream (10 of 1,000,000)
{"event_id": "858FE7A4-8484-4539-BEA6-EE5291CA4B00", "event": "app_open", "user_id": "29590216", "device_id": "4B9F26C5-3B5A-4818-900D-646A495E81B6", "platform": "ios", "app_version": "3.5.0", "sdk": "ios/4.2.0", "debug": false, "client_ts": 1796648426, "sent_at": 1796648456, "received_at": "2026-12-07T13:00:56Z"}
{"event_id": "5406fbc2-a3b7-4000-b21d-a44514a2e371", "event": "Search", "user_id": "89837813", "device_id": "3489c625-bee6-4151-87da-e1d17b25aa4e", "platform": "web", "app_version": "5.12.0", "sdk": "web/3.0.2", "debug": false, "client_ts": 1796648451, "sent_at": 1796648464, "received_at": "2026-12-07T13:01:04Z"}
{"received_at": "2026-12-07T13:01:09Z", "device_id": "79C9E804-3443-45A5-B2BD-F4AA962B7A41", "user_id": "39010823", "event_id": "5C0CA285-B465-418E-835D-F2EDC66AE6C3", "sdk": "ios/3.4.2", "app_version": "3.4.1", "client_ts": 1796648439, "event": "app_open", "sent_at": 1796648469, "platform": "ios", "debug": false, "_batch": "b-59e1f4"}
{"event_id": "e9eb10e5-8704-41e2-83b1-475e7c75abf0", "event": "Screen View", "user_id": "68762226", "device_id": "cd4e3c16-af4c-4bee-a56b-11e6ea14a7d2", "platform": "web", "app_version": "5.12.0", "sdk": "web/3.1.0", "debug": false, "client_ts": 1796648454, "sent_at": 1796648484, "received_at": "2026-12-07T13:01:24Z"}
{"event_id": "e1e56a22-7656-4054-b270-f8b5caada89d", "event": "purchase", "user_id": 69507017, "device_id": "e9d6a07e-baa4-4fd9-a53f-e7031797591d", "platform": "android", "app_version": "3.3.2", "sdk": "android/4.1.3", "debug": false, "client_ts": 1796648465, "sent_at": 1796648495, "received_at": "2026-12-07T13:01:35Z"}
{"event_id": "48556c89-1fd5-4274-94f9-5f6933ed2ab2", "event": "screen_view", "user_id": null, "device_id": "f2a7ceea-316d-44aa-b6b3-29f1a18c2694", "platform": "android", "app_version": "3.3.2", "sdk": "android/3.3.1", "debug": false, "client_ts": 1796648479, "sent_at": 1796648499, "received_at": "2026-12-07T13:01:39Z", "_batch": "b-3d9dc1", "ip_country": "DE"}
{"event_id": "a00372e6-e8dd-43ad-a1a7-5fff9bbe3dbd", "event": "screen_view", "user_id": "19424818", "device_id": "264593f1-b939-4f5b-8fc5-4c5f91e702f4", "platform": "web", "app_version": "5.12.0", "sdk": "web/2.9.1", "debug": false, "client_ts": 1796648475, "sent_at": 1796648505, "received_at": "2026-12-07T13:01:45Z"}
{"client_ts": 1796648490, "received_at": "2026-12-07T13:01:46Z", "sdk": "android/3.2.4", "debug": false, "platform": "android", "user_id": null, "event": "add_to_cart", "app_version": "3.4.1", "event_id": "5cd82a2e-1a7f-44d1-83d9-70eb60032267", "device_id": "9ff99c108955b4fc", "sent_at": 1796648506, "collector": "col-4"}
{"user_id": null, "app_version": "3.5.0", "sent_at": 1796648514, "platform": "ios", "device_id": "A7F4A943-2D2C-4332-942D-C495273C7CBD", "event": "screen_view", "event_id": "746B54A2-71BE-4A89-A947-7A21C94459EF", "sdk": "ios/4.1.2", "received_at": "2026-12-07T13:01:54Z", "debug": false, "client_ts": 1796648504}
{"event_id": "3354E50F-4A60-4125-98F1-96072E3DAF42", "event": "screen_view", "user_id": "49176221", "device_id": "9F237AD7-B663-4E61-83BA-81A69D47AF46", "platform": "ios", "app_version": "3.4.1", "sdk": "ios/3.1.1", "debug": false, "client_ts": 1796648512, "sent_at": 1796648516, "received_at": "2026-12-07T13:01:56Z"}

## The rows those sample lines should produce, in order
{"user_id": "29590216", "event_id": "858fe7a4-8484-4539-bea6-ee5291ca4b00", "platform": "ios", "device_id": "4b9f26c5-3b5a-4818-900d-646a495e81b6", "event_name": "app_open", "event_time": "2026-12-07T13:00:26Z", "app_version": "3.5.0"}
{"user_id": "89837813", "event_id": "5406fbc2-a3b7-4000-b21d-a44514a2e371", "platform": "web", "device_id": "3489c625-bee6-4151-87da-e1d17b25aa4e", "event_name": "search", "event_time": "2026-12-07T13:00:51Z", "app_version": "5.12.0"}
{"user_id": "39010823", "event_id": "5c0ca285-b465-418e-835d-f2edc66ae6c3", "platform": "ios", "device_id": "79c9e804-3443-45a5-b2bd-f4aa962b7a41", "event_name": "app_open", "event_time": "2026-12-07T13:00:39Z", "app_version": "3.4.1"}
{"user_id": "68762226", "event_id": "e9eb10e5-8704-41e2-83b1-475e7c75abf0", "platform": "web", "device_id": "cd4e3c16-af4c-4bee-a56b-11e6ea14a7d2", "event_name": "screen_view", "event_time": "2026-12-07T13:00:54Z", "app_version": "5.12.0"}
{"user_id": "69507017", "event_id": "e1e56a22-7656-4054-b270-f8b5caada89d", "platform": "android", "device_id": "e9d6a07e-baa4-4fd9-a53f-e7031797591d", "event_name": "purchase", "event_time": "2026-12-07T13:01:05Z", "app_version": "3.3.2"}
{"user_id": null, "event_id": "48556c89-1fd5-4274-94f9-5f6933ed2ab2", "platform": "android", "device_id": "f2a7ceea-316d-44aa-b6b3-29f1a18c2694", "event_name": "screen_view", "event_time": "2026-12-07T13:01:19Z", "app_version": "3.3.2"}
{"user_id": "19424818", "event_id": "a00372e6-e8dd-43ad-a1a7-5fff9bbe3dbd", "platform": "web", "device_id": "264593f1-b939-4f5b-8fc5-4c5f91e702f4", "event_name": "screen_view", "event_time": "2026-12-07T13:01:15Z", "app_version": "5.12.0"}
{"user_id": null, "event_id": "5cd82a2e-1a7f-44d1-83d9-70eb60032267", "platform": "android", "device_id": "9ff99c108955b4fc", "event_name": "add_to_cart", "event_time": "2026-12-07T13:01:30Z", "app_version": "3.4.1"}
{"user_id": null, "event_id": "746b54a2-71be-4a89-a947-7a21c94459ef", "platform": "ios", "device_id": "a7f4a943-2d2c-4332-942d-c495273c7cbd", "event_name": "screen_view", "event_time": "2026-12-07T13:01:44Z", "app_version": "3.5.0"}
{"user_id": "49176221", "event_id": "3354e50f-4a60-4125-98f1-96072e3daf42", "platform": "ios", "device_id": "9f237ad7-b663-4e61-83ba-81a69d47af46", "event_name": "screen_view", "event_time": "2026-12-07T13:01:52Z", "app_version": "3.4.1"}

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
            "event_id": record["event_id"],
            "event_name": record["event"],
            "event_time": record["client_ts"],
            "user_id": record["user_id"],
            "device_id": record["device_id"],
            "platform": record["platform"],
            "app_version": record["app_version"],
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

Drops Mon 14 Dec 16:00 UTC · freezes Sun 20 Dec 16:00 UTC · results post at the freeze · next drop Mon 21 Dec 16:00 UTC. Submit as often as you like; the last one counts.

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
