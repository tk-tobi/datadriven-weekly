"""week-10 — NOT SOLVED ON PLATFORM (practice backlog)."""
# Starter template from challenge.json:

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
