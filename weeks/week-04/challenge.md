# The Interface

You're a data engineer at a hospital. Every lab result reaches it as an HL7 message: 1 result per message, text segments, | between the fields, filed under the specimen's accession number. An interface engine logs each message as 1 JSON line, and the quality team needs 1 clean row per result from that log. Write the code that turns the log into that table.

Results come from the hospital's lab and an outside reference lab, over separate links. The lab keeps its own patient index, days behind registration. A result goes out when entered and again each time it is verified or changed. The engine logs its acknowledgements, notes and test runs in the same file. A sender that hears no acknowledgement sends again. Some lines end before their message does.

## Streamed record examples
1 JSON object per line. Each key carries the type the integration team documented for it.
  received_at    string   ISO 8601, UTC: when the engine logged it
  connection     string   lis-results or reflab-results
  message        string   HL7 v2.5.1 ORU^R01: 1 result, segments separated by \r

## Output schema
Every row is a dict with exactly these keys.
  accession      text, KEY, not null   Accession: the 1st component of OBR-3, uppercase, trimmed. 1 row per accession and test. Production messages only: MSH-11 P. A string. A number or an object in this column is wrong. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  test           enum, KEY, not null   OBX-3. LOINC: glucose 2345-7, sodium 2951-2, potassium 2823-3, creatinine 2160-0, hemoglobin 718-7, wbc 6690-2. Local: GLU, NA, K, CREAT, HGB, WBC. Other codes, other tests. One of: glucose, sodium, potassium, creatinine, hemoglobin, wbc. Anything else is null. The row's identity: 1 row per value, matched exactly. A second row for the same value costs 2.
  patient_id     text, nullable   The MR number issued by HOSP, 8 digits: PID-3 or PID-2. A merge keeps the PID number and retires the one in MRG. A string. A number or an object in this column is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  value          numeric, nullable   As the lab reported it, 2 decimals. Below or above the reportable range: null. Posted in error (OBX-11 W): null. A string with exactly 2 decimals. 89 and "89.0" are both wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  unit           text, nullable   UCUM as the lab writes it: mg/dL, mmol/L, g/dL, 10*3/uL. Bench names count: K/uL is 10*3/uL, mEq/L is mmol/L. Units are typed on the bench, where ^ often means a power. A string. A number or an object in this column is wrong. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  observed_at    timestamp, nullable   When the specimen was collected: OBR-7. ISO 8601 in UTC, seconds precision. A different instant is wrong, not close. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
  status         enum, nullable   OBX-11, else OBR-25: F final, P preliminary, C corrected. U makes the last value sent final. One of: final, preliminary, corrected. Anything else is null. null when the source has no usable value. A right null scores +1; a wrong value scores -1.
- The table the quality team receives: 1 row per record, these columns, nothing else.
- Every cell is scored against the truth. The rows under the sheet are what the sample messages must become.

## Notes from the quality team
- For 1 result, corrected beats final beats W beats preliminary.
- A time with no offset is the sender's local time.
- The hospital is in US Eastern, the reference lab in US Central.
- received_at, connection and other engine extras are bookkeeping.
- 2 layers write the log in turn, and each escapes what it gets.

## Sample lines from the stream (10 of 1,000,000)
{"received_at": "2026-09-14T04:00:04Z", "connection": "lis-results", "message": "MSH|^~\\&|LIS|HOSP|ENGINE|HOSP|20260914000004-0400||ORU^R01|LIS0000000001|P|2.5.1\rPID|1||10104553^^^HOSP^MR||KIM^MINA||19931116|F\rOBR|1|ORD00000001|LAB0112472|51990-0^Basic metabolic panel^LN|||20260913171353-0400\rOBX|1|NM|2160-0^Creatinine^LN||3.24|mg/dL|0.6-1.2|H|||F"}
{"received_at": "2026-09-14T04:00:12Z", "connection": "lis-results", "message": "MSH|^~\\&|LIS|HOSP|ENGINE|HOSP|20260914000012-0400||ORU^R01|LIS0000000003|P|2.5.1\rPID|1||10104553^^^HOSP^MR||KIM^MINA||19931116|F\rPV1|1|E|4N^08^A\rOBR|1|ORD00000003|LAB0128310|51990-0^Basic metabolic panel^LN|||20260913173514-0400\rOBX|1|NM|2160-0^Creatinine^LN||0.80|mg/dL|0.6-1.2||||F\rZLB|analyzer=cobas-8000|run=4930"}
{"received_at": "2026-09-14T04:00:42Z", "connection": "reflab-results", "message": "MSH|^~\\&|REFLAB|RLAB|ENGINE|HOSP|20260913230042-0500||ORU^R01|RL0000000001|P|2.3\rPID|1||10112472^^^HOSP^MR||REYES^KAREN||19321007|M\rOBR|1|ORD00000009|RL0175824|CBC^CBC panel^L|||20260913181611-0500\rOBX|1|NM|HGB^Hemoglobin^L||15.0|g/dL|12.0-16.0||||F"}
{"message": "MSH|^~\\&|LIS|HOSP|ENGINE|HOSP|20260914000104-0400||ORU^R01|LIS0000000017|P|2.5.1\rPID|1||10104553^^^HOSP^MR||KIM^MINA||19931116|F\rOBR|1|ORD00000004|  LAB0136229|58410-2^CBC panel^LN|||20260913195250-0400\rOBX|1|NM|6690-2^WBC^LN||7.5|10*3/uL|4.0-11.0||||F", "connection": "lis-results", "received_at": "2026-09-14T04:01:04Z"}
{"received_at": "2026-09-14T04:01:11Z", "connection": "lis-results", "message": "MSH|^~\\&|LIS|HOSP|ENGINE|HOSP|20260914000111-0400||ORU^R01|LIS0000000019|P|2.5.1\rPID|1||10136229^^^HOSP^MR ||KOWALSKI^DAVID^K||19710515|M\rOBR|1|ORD00000014|  LAB0215419|51990-0^Basic metabolic panel^LN|||20260913184556-0400\rOBX|1|NM|2951-2^Sodium^LN||141|mmol/L|136-145||||F", "direction": "in"}
{"received_at": "2026-09-14T04:01:15Z", "connection": "lis-results", "message": "MSH|^~\\&|LIS|HOSP|ENGINE|HOSP|20260914000115-0400||ORU^R01|LIS0000000020|P|2.5.1\rPID|1||10112472^^^HOSP^MR||REYES^KAREN||19321007|M\rORC|RE|ORD00000015|LAB0223338\rOBR|1|ORD00000015|LAB0223338|51990-0^Basic metabolic panel^LN|||20260913184032-0400\rOBX|1|NM|2951-2^Sodium^LN||141|mmol/L|136-145||||F", "ack": "sent", "_seq": 41937628}
{"received_at": "2026-09-14T04:01:31Z", "connection": "reflab-results", "message": "MSH|^~\\&|REFLAB|RLAB|ENGINE|HOSP|20260913230131-0500||ORU^R01|RL0000000003|P|2.3\rPID|1||10128310^^^HOSP^MR||BERG^ROBERT||19320303|F\rOBR|1|ORD00000018|RL0247095|BMP^Basic metabolic panel^L|||20260913164914-0500\rOBX|1|NM|GLU^Glucose^L||86|mg/dL|70-99||||F"}
{"received_at": "2026-09-14T04:01:39Z", "connection": "reflab-results", "message": "MSH|^~\\&|REFLAB|RLAB|ENGINE|HOSP|20260913230139-0500||ORU^R01|RL0000000004|P|2.3\rPID|1||10128310^^^HOSP^MR||BERG^ROBERT||19320303|F\rOBR|1|ORD00000018|RL0247095|BMP^Basic metabolic panel^L|||20260913164914-0500\rOBX|1|NM|CREAT^Creatinine^L||0.84|mg/dL|0.6-1.2||||F|||20260913164914-0500"}
{"received_at": "2026-09-14T04:02:02Z", "connection": "lis-results", "message": "MSH|^~\\&|LIS|HOSP|ENGINE|HOSP|20260914000202-0400||ORU^R01|LIS0000000032|P|2.5.1\rPID|1||10104553^^^HOSP^MR||KIM^MINA||19931116|F\rOBR|1|ORD00000003|LAB0128310|51990-0^Basic metabolic panel^LN|||20260913173514-0400\rOBX|1|NM|2951-2^Sodium^LN|| 139|mmol/L|136-145||||F|||20260913173514-0400\rNTE|1|L|Hemolyzed specimen\rZLB|analyzer=XN-1000|run=9474"}
{"received_at": "2026-09-14T04:02:04Z", "connection": "lis-results", "message": "MSH|^~\\&|LIS|HOSP|ENGINE|HOSP|20260914000204-0400||ORU^R01|LIS0000000033|P|2.5.1\rPID|1||10104553^^^HOSP^MR||KIM^MINA||19931116|F\rOBR|1|ORD00000020|LAB0262933|51990-0^Basic metabolic panel^LN|||20260913220439-0400\rOBX|1|NM|2823-3^Potassium^LN||3.8|mmol/L|3.5-5.1||||F"}

## The rows those sample lines should produce, in order
{"test": "creatinine", "unit": "mg/dL", "value": "3.24", "status": "final", "accession": "LAB0112472", "patient_id": "10104553", "observed_at": "2026-09-13T21:13:53Z"}
{"test": "creatinine", "unit": "mg/dL", "value": "0.80", "status": "final", "accession": "LAB0128310", "patient_id": "10104553", "observed_at": "2026-09-13T21:35:14Z"}
{"test": "hemoglobin", "unit": "g/dL", "value": "15.00", "status": "final", "accession": "RL0175824", "patient_id": "10112472", "observed_at": "2026-09-13T23:16:11Z"}
{"test": "wbc", "unit": "10*3/uL", "value": "7.50", "status": "final", "accession": "LAB0136229", "patient_id": "10104553", "observed_at": "2026-09-13T23:52:50Z"}
{"test": "sodium", "unit": "mmol/L", "value": "141.00", "status": "final", "accession": "LAB0215419", "patient_id": "10136229", "observed_at": "2026-09-13T22:45:56Z"}
{"test": "sodium", "unit": "mmol/L", "value": "141.00", "status": "final", "accession": "LAB0223338", "patient_id": "10112472", "observed_at": "2026-09-13T22:40:32Z"}
{"test": "glucose", "unit": "mg/dL", "value": "86.00", "status": "final", "accession": "RL0247095", "patient_id": "10128310", "observed_at": "2026-09-13T21:49:14Z"}
{"test": "creatinine", "unit": "mg/dL", "value": "0.84", "status": "final", "accession": "RL0247095", "patient_id": "10128310", "observed_at": "2026-09-13T21:49:14Z"}
{"test": "sodium", "unit": "mmol/L", "value": "139.00", "status": "final", "accession": "LAB0128310", "patient_id": "10104553", "observed_at": "2026-09-13T21:35:14Z"}
{"test": "potassium", "unit": "mmol/L", "value": "3.80", "status": "final", "accession": "LAB0262933", "patient_id": "10104553", "observed_at": "2026-09-14T02:04:39Z"}

Every line is a real result. The sample is honest and small. The stream holds whatever years of production put there.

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
The starter copies 7 fields with no cleaning. It runs on the sample lines; the stream will break it.
```python
import json


class Handler:
    def process(self, raw):
        # ties on score: less work per line wins; no work figure ranks last
        record = json.loads(raw)
        segments = {}
        for segment in record["message"].split("\r"):
            fields = segment.split("|")
            segments[fields[0]] = fields
        pid, obr, obx = segments["PID"], segments["OBR"], segments["OBX"]
        return [{
            "accession": obr[3],
            "test": obx[3].split("^")[1],
            "patient_id": pid[3].split("^")[0],
            "value": obx[5],
            "unit": obx[6],
            "observed_at": obr[7],
            "status": obx[11],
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

Drops Mon 05 Oct 16:00 UTC · freezes Sun 11 Oct 16:00 UTC · results post at the freeze · next drop Mon 12 Oct 16:00 UTC. Submit as often as you like; the last one counts.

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
