"""week-2 — NOT SOLVED ON PLATFORM (practice backlog)."""
# Starter template from challenge.json:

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
