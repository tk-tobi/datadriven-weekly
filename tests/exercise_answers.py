"""One working answer per set of harder records.

These are not good solutions to the weeks. They exist to prove that every
exercise on a "Try it" page can be solved from the record shown.
"""

WEEK_01 = r'''
import json, re
from datetime import datetime, timezone

NAMES = {
    "customer_id": ["customer_id", "id_cliente", "id_client"],
    "email": ["email", "courriel"],
    "signup_at": ["signup_ts", "data_cadastro", "date_inscription"],
    "seats": ["seats", "billing_seats", "assentos", "sieges"],
}

def find(record, names):
    for level in [record] + [v for v in record.values() if isinstance(v, dict)]:
        for name in names:
            if level.get(name) is not None:
                return level[name]

def read(raw):
    for text in (raw, raw.replace(",}", "}")):
        try:
            return json.loads(text)
        except ValueError:
            pass
    return dict(re.findall(r'"(\w+)": "([^"]*)"', raw))

def moment(value):
    text = str(value)
    if text.isdigit():
        seconds = int(text) / (1000 if len(text) > 11 else 1)
        when = datetime.fromtimestamp(seconds, timezone.utc)
    elif "/" in text and text.index("/") < 3:
        when = datetime.strptime(text, "%m/%d/%Y %H:%M").replace(tzinfo=timezone.utc)
    else:
        when = datetime.fromisoformat(text.replace("/", "-").replace("Z", "+00:00"))
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

class Handler:
    def process(self, raw):
        found = {name: find(read(raw), names) for name, names in NAMES.items()}
        found["customer_id"] = found["customer_id"].strip()
        found["signup_at"] = moment(found["signup_at"])
        if found["seats"] is not None:
            found["seats"] = int(re.sub(r"\D", "", str(found["seats"])))
        return [found]

    def finalize(self):
        return []
'''

WEEK_03 = r'''
import json

def read(raw):
    try:
        value = json.loads(raw)
    except ValueError:
        value = json.loads(raw + "}")
    if isinstance(value, str):
        return read(value)
    return read(value["value"]) if "value" in value else value

class Handler:
    def process(self, raw):
        record = read(raw)
        usage = float(record.get("kwh") or 0) / (1000 if record.get("unit") == "Wh" else 1)
        return [{"meter_id": record["meter_id"], "usage_kwh": f"{usage:.3f}"}]

    def finalize(self):
        return []
'''

WEEK_11 = r'''
import json, re
from datetime import datetime, timedelta, timezone

def moment(text):
    if re.match(r"\d{12}[+-]", text):
        when = datetime.strptime(text, "%y%m%d%H%M%S%z")
    else:
        when = datetime.fromisoformat(re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", text))
    return when.astimezone(timezone.utc)

def phone(text, near=""):
    if not text:
        return None
    text = re.sub(r"\s*x\d+$", "", text).replace("(0)", "")
    digits = re.sub(r"\D", "", text)
    if digits.startswith("011"):
        return "+" + digits[3:]
    if len(digits) == 7:
        return near[:5] + digits
    return "+" + ("1" + digits if len(digits) == 10 else digits)

class Handler:
    def process(self, raw):
        record = json.loads(raw)
        start = record.get("connect_time") and moment(record["connect_time"])
        talk = record.get("billsec") or (record.get("billmsec") or 0) / 1000
        if not start and talk:
            start = moment(record["release_time"]) - timedelta(seconds=talk)
        caller = phone(record["caller"])
        missed = record["cause"] in (16, 18, 19, "NORMAL_CLEARING")
        return [{
            "call_id": record["call_id"],
            "caller": caller,
            "callee": phone(record["callee"], caller or ""),
            "connected_at": start and start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "outcome": "completed" if start else "missed" if missed else "failed",
        }]

    def finalize(self):
        return []
'''

WEEK_14 = r'''
import json
from datetime import datetime, timezone

NAMES = {"Application Opened": "app_open", "SCREEN_VİEW": "screen_view", "APP_OPEN": "app_open"}

class Handler:
    def process(self, raw):
        record = json.loads(raw)
        stamp = str(record["client_ts"])
        when = None
        if stamp.replace(".", "").isdigit():
            seconds = float(stamp)
            if seconds > 1e11:
                seconds /= 1000
            when = datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        user = record["user_id"]
        return [{
            "event_id": record["event_id"].lower(),
            "event_name": NAMES.get(record["event"]),
            "event_time": when,
            "user_id": None if user == record["device_id"] else user,
        }]

    def finalize(self):
        return []
'''

ANSWERS = {"week-01": WEEK_01, "week-03": WEEK_03, "week-11": WEEK_11, "week-14": WEEK_14}
