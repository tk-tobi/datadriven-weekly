"""week-4 — NOT SOLVED ON PLATFORM (practice backlog)."""
# Starter template from challenge.json:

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
