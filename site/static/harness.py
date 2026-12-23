"""Runs a reader's Handler over some records.

The browser loads this file into Python (try-python.js) and the test suite
imports it, so both run the same code.
"""

import contextlib
import io
import json
import sys
import traceback

FILENAME = "your code"


def explain(error):
    """The error in one line, with the line of the reader's code it came from."""
    if isinstance(error, SyntaxError) and error.filename == FILENAME:
        return f"Line {error.lineno}: {type(error).__name__}: {error.msg}"
    lines = [f.lineno for f in traceback.extract_tb(error.__traceback__) if f.filename == FILENAME]
    where = f"Line {lines[-1]}: " if lines else ""
    return f"{where}{type(error).__name__}: {error}"


def run(source, records):
    """Feed records to a fresh Handler and collect what it returns.

    Cells are JSON text, so 5, 5.0, "5" and true stay different on the way out.
    Rows emitted before an error are kept, as they are on the platform.
    """
    rows, error, printed = [], None, io.StringIO()
    at = None
    with contextlib.redirect_stdout(printed):
        try:
            space = {"__name__": "answer"}
            exec(compile(source, FILENAME, "exec"), space)
            if "Handler" not in space:
                raise NameError("define a class called Handler")
            handler = space["Handler"]()
            for at, record in enumerate(records, start=1):
                rows.extend(handler.process(record) or [])
            at = None
            rows.extend(handler.finalize() or [])
        except Exception as problem:  # noqa: BLE001 - shown to the reader
            error = explain(problem) + (f" (on record {at})" if at else "")
    cells = []
    for row in rows:
        if isinstance(row, dict):
            cells.append({str(k): json.dumps(v, ensure_ascii=False, default=repr) for k, v in row.items()})
        else:
            error = error or f"process must return a list of dicts, but it held {type(row).__name__}"
    return {"rows": cells, "error": error, "printed": printed.getvalue()[:4000]}


def main(request):
    """Entry point for the browser: JSON in, JSON out."""
    job = json.loads(request)
    sys.modules.pop("answer", None)
    return json.dumps([run(job["source"], records) for records in job["runs"]])
