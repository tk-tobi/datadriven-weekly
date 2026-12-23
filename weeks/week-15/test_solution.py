"""Local verification suite for week 15 (The Span)."""

from __future__ import annotations

import ast
import base64
import importlib.util
import json
import pathlib
import random
import re
import time
import tracemalloc

import pytest

WEEK_DIR = pathlib.Path(__file__).resolve().parent

# Loaded by path: every week has a module named solution.
_spec = importlib.util.spec_from_file_location("week15_solution", WEEK_DIR / "solution.py")
sol = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sol)
Handler = sol.Handler

CHALLENGE = json.loads((WEEK_DIR / "challenge.json").read_text(encoding="utf-8"))
COLUMNS = {"span_id", "trace_id", "service", "kind", "started_at", "duration_ms", "error"}
KINDS = {"SERVER", "CLIENT", "INTERNAL", "PRODUCER", "CONSUMER", None}

SID, TID = "7d2812a71c27d51c", "8b65bfd697117c4229a3be94a11e7089"
SID_INT, TID_INT = int(SID, 16), int(TID, 16)
START_US = 1797343200314728  # 2026-12-15T14:00:00.314728Z
START_NS = START_US * 1000


def check_rows(rows):
    seen = set()
    for r in rows:
        assert set(r) == COLUMNS
        assert re.fullmatch(r"[0-9a-f]{16}", r["span_id"])
        assert r["trace_id"] is None or re.fullmatch(r"[0-9a-f]{32}", r["trace_id"])
        assert r["service"] is None or (isinstance(r["service"], str) and r["service"])
        assert r["kind"] in KINDS
        assert r["started_at"] is None or re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", r["started_at"])
        assert r["duration_ms"] is None or re.fullmatch(r"\d+\.\d{3}", r["duration_ms"])
        assert type(r["error"]) is bool
        assert r["span_id"] not in seen, "second row for a key"
        seen.add(r["span_id"])
    return rows


def run(*lines):
    h, rows = Handler(), []
    for line in lines:
        got = h.process(line if isinstance(line, str) else json.dumps(line))
        assert type(got) is list
        rows += got
    last = h.finalize()
    assert type(last) is list
    return check_rows(rows + last)


def one(*lines):
    rows = run(*lines)
    assert len(rows) == 1, rows
    return rows[0]


def span(drop=(), **over):
    rec = {
        "trace_id": TID,
        "span_id": SID,
        "parent_span_id": "c7db384e2068ec9e",
        "service": "storefront",
        "name": "GET /cart/{id}",
        "kind": 2,
        "start_time": str(START_NS),
        "end_time": str(START_NS + 11_600_000),
        "status_code": 0,
        "attributes": {"http.request.method": "GET", "http.response.status_code": 200},
        "library": "opentelemetry-go 1.24.0",
    }
    rec.update(over)
    return {k: v for k, v in rec.items() if k not in drop}


BASE = {
    "span_id": SID, "trace_id": TID, "service": "storefront", "kind": "SERVER",
    "started_at": "2026-12-15T14:00:00Z", "duration_ms": "11.600", "error": False,
}  # fmt: skip


# ---------------------------------------------------------------------------
# Stage 1: contract
# ---------------------------------------------------------------------------


def test_sample_matches_every_cell_in_order():
    assert run(*CHALLENGE["brief"]["sample"]) == CHALLENGE["brief"]["sample_expected"]


def test_only_allowed_imports():
    tree = ast.parse((WEEK_DIR / "solution.py").read_text(encoding="utf-8"))
    used = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            used |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            used.add(node.module.split(".")[0])
    assert used <= set(CHALLENGE["contract"]["allowed_modules"])


# ---------------------------------------------------------------------------
# Stage 2: hazards
# ---------------------------------------------------------------------------


def signed(n, bits=64):
    return n - (1 << bits) if n >> (bits - 1) else n


BIG_SID = "fd2812a71c27d51c"  # negative as a signed long

SPAN_IDS = [
    (SID.upper(), SID),
    ("0x" + SID, SID),
    (f" {SID} ", SID),
    ("7D-28-12-A7-1C-27-D5-1C", SID),  # .NET BitConverter
    ("7d:28:12:a7:1c:27:d5:1c", SID),
    (SID_INT, SID),
    (str(SID_INT), SID),
    (signed(int(BIG_SID, 16)), BIG_SID),
    (str(signed(int(BIG_SID, 16))), BIG_SID),
    (int(BIG_SID, 16), BIG_SID),
    (base64.b64encode(bytes.fromhex(SID)).decode(), SID),
    (base64.b64encode(bytes.fromhex(SID)).decode().rstrip("="), SID),
    (base64.urlsafe_b64encode(bytes.fromhex("fbff12a71c27d5ff")).decode(), "fbff12a71c27d5ff"),
    (base64.b64encode(SID.encode()).decode(), SID),  # base64 over the hex text
    (list(bytes.fromhex(BIG_SID)), BIG_SID),
    ([signed(b, 8) for b in bytes.fromhex(BIG_SID)], BIG_SID),  # Java bytes
    (str([signed(b, 8) for b in bytes.fromhex(BIG_SID)]), BIG_SID),
    ("[" + " ".join(map(str, bytes.fromhex(SID))) + "]", SID),  # Go %v
    ({"type": "Buffer", "data": list(bytes.fromhex(SID))}, SID),
    ({str(i): b for i, b in enumerate(bytes.fromhex(SID))}, SID),
    ({"low": signed(SID_INT & 0xFFFFFFFF, 32), "high": signed(SID_INT >> 32, 32), "unsigned": True}, SID),
    ("d2812a71c27d51c", "0d2812a71c27d51c"),  # Jaeger's %x drops leading zeros
    ("0000000000000000" + SID, SID),
]


@pytest.mark.parametrize("printed,want", SPAN_IDS, ids=lambda v: str(v)[:28])
def test_span_id_spellings(printed, want):
    assert one(span(span_id=printed)) == {**BASE, "span_id": want}


@pytest.mark.parametrize(
    "bad",
    [None, "", "0000000000000000", 0, "null", "not-an-id", 1.5, True, [], {}, [1, 2, 3], "7d2812a71c27d51c7d28",
     1 << 64, "zz2812a71c27d51c"],
    ids=repr,
)  # fmt: skip
def test_no_row_without_a_usable_span_id(bad):
    assert run(span(span_id=bad)) == []


TRACE_IDS = [
    (TID.upper(), TID),
    ("0x" + TID, TID),
    ("8b65bfd6-9711-7c42-29a3-be94a11e7089", TID),
    ("1-8b65bfd6-97117c4229a3be94a11e7089", TID),  # AWS X-Ray
    (f"00-{TID}-{SID}-01", TID),
    (TID_INT, TID),
    (str(TID_INT), TID),
    (base64.b64encode(bytes.fromhex(TID)).decode(), TID),
    (list(bytes.fromhex(TID)), TID),
    (TID[16:], "0" * 16 + TID[16:]),
    (TID[19:], "0" * 19 + TID[19:]),
    (int(TID[16:], 16), "0" * 16 + TID[16:]),
    (base64.b64encode(bytes.fromhex(TID[16:])).decode(), "0" * 16 + TID[16:]),
    ("0" * 32, None),
    ("", None),
    (None, None),
    ("unknown!", None),
]


@pytest.mark.parametrize("printed,want", TRACE_IDS, ids=lambda v: str(v)[:28])
def test_trace_id_spellings(printed, want):
    assert one(span(trace_id=printed)) == {**BASE, "trace_id": want}


def test_all_digit_ids_follow_the_other_ids_of_the_record():
    # A stripped hex id that happens to hold digits only, beside a hex trace id.
    assert one(span(span_id="123456789012345"))["span_id"] == "0123456789012345"
    assert one(span(span_id="1234567890123456"))["span_id"] == "1234567890123456"
    # The same digits beside decimal ids are decimal.
    r = one(span(span_id="123456789012345", trace_id="9018311234567890123", parent_span_id="77665544332211"))
    assert r["span_id"] == "%016x" % 123456789012345
    assert r["trace_id"] == "%032x" % 9018311234567890123


def test_trace_id_in_2_halves():
    hi, lo = TID_INT >> 64, TID_INT & (2**64 - 1)
    jaeger = span(drop=["trace_id"], traceIdHigh=signed(hi), traceIdLow=lo)
    assert one(jaeger)["trace_id"] == TID
    assert one(span(trace_id=str(lo), attributes={"_dd.p.tid": TID[:16]}))["trace_id"] == TID


# -- time ------------------------------------------------------------------

TIMES = [
    (START_NS, START_NS + 11_600_000),
    (str(START_NS), str(START_NS + 11_600_000)),
    (START_US, START_US + 11_600),
    (str(START_US), str(START_US + 11_600)),
    ("1797343200.314728", "1797343200.326328"),
    ("2026-12-15T14:00:00.314728Z", "2026-12-15T14:00:00.326328Z"),
    ("2026-12-15T14:00:00.314728000Z", "2026-12-15T14:00:00.326328Z"),
    ("2026-12-15 15:00:00.314728+01:00", "2026-12-15 15:00:00.326328+01:00"),
    ("2026-12-15 14:00:00.314728 +0000 UTC m=+0.001", "2026-12-15 14:00:00.326328 +0000 UTC m=+0.012"),
    ([1797343200, 314728000], [1797343200, 326328000]),  # Node hrtime
    ({"seconds": "1797343200", "nanos": 314728000}, {"seconds": "1797343200", "nanos": 326328000}),
    ([2026, 12, 15, 14, 0, 0, 314728000], [2026, 12, 15, 14, 0, 0, 326328000]),
    ("639329400003147280", "639329400003263280"),  # .NET ticks
]


@pytest.mark.parametrize("start,end", TIMES, ids=lambda v: str(v)[:34])
def test_time_spellings(start, end):
    assert one(span(start_time=start, end_time=end)) == BASE


def test_float_literals_keep_every_digit():
    line = json.dumps(span()).replace(f'"{START_NS}"', "1797343200.314728").replace(
        f'"{START_NS + 11_600_000}"', "1797343200.326328"
    )
    assert one(line) == BASE
    line = json.dumps(span()).replace(f'"{START_NS}"', "1.797343200314728e+18").replace(
        f'"{START_NS + 11_600_000}"', "1.797343200326328e+18"
    )
    assert one(line) == BASE
    assert one(span(start_time=1797343200314, end_time=1797343200326))["duration_ms"] == "12.000"


def test_started_at_is_cut_not_rounded():
    r = one(span(start_time="1797343200999999999", end_time="1797343201000999999"))
    assert (r["started_at"], r["duration_ms"]) == ("2026-12-15T14:00:00Z", "1.000")
    line = json.dumps(span(drop=["end_time"], start_time=0)).replace('"start_time": 0', '"start_time": 1797343200.9999999')
    assert one(line)["started_at"] == "2026-12-15T14:00:00Z"
    # Midnight and a DST-style offset: the instant decides, not the printed day.
    r = one(span(start_time="2026-12-16T00:30:00.5+02:00", end_time=None))
    assert r["started_at"] == "2026-12-15T22:30:00Z"


@pytest.mark.parametrize(
    "start,duration",
    [
        (START_NS, 11_600_000),
        (str(START_NS), "11600000"),
        (START_US, 11_600),
        (str(START_US), "11600"),
        ("1797343200314.728", "11.6"),
        ("1797343200.314728", "0.0116"),
        ("2026-12-15T14:00:00.314728Z", "11.6ms"),
        ("2026-12-15T14:00:00.314728Z", "0.011600s"),
        ("2026-12-15T14:00:00.314728Z", "11600\u00b5s"),
        ("2026-12-15T14:00:00.314728Z", "PT0.0116S"),
        ("2026-12-15T14:00:00.314728Z", "00:00:00.0116000"),
        ("2026-12-15T14:00:00.314728Z", 11_600),
        ("2026-12-15T14:00:00.314Z", 11.6),
        ([1797343200, 314728000], [0, 11600000]),
    ],
    ids=str,
)
def test_stopwatch_spans_use_the_clock_unit_of_their_start(start, duration):
    assert one(span(drop=["end_time"], start_time=start, duration=duration)) == BASE


def test_stopwatch_keys_that_name_their_unit():
    for key, value in [("duration_ms", 11.6), ("durationMs", "11.6"), ("duration_us", 11600), ("durationNano", 11600000),
                       ("elapsed_ms", 11.6), ("duration_seconds", "0.0116"), ("durationMicros", 11600)]:  # fmt: skip
        assert one(span(drop=["end_time"], **{key: value})) == BASE, key
    assert one(span(drop=["end_time"], duration={"us": 11600})) == BASE
    assert one(span(drop=["end_time"], duration="1m2.5s"))["duration_ms"] == "62500.000"


def test_backwards_end_and_broken_clocks():
    r = one(span(end_time=str(START_NS - 5_000_000)))
    assert r["duration_ms"] is None and r["started_at"] == BASE["started_at"]
    assert one(span(end_time=str(START_NS - 5_000_000), duration=11_600_000)) == BASE
    assert one(span(start_time=None, duration=11_600_000)) == BASE
    r = one(span(start_time=0, end_time=0))
    assert (r["started_at"], r["duration_ms"]) == (None, None)
    r = one(span(start_time="garbage", end_time="2026-99-99T00:00:00Z"))
    assert (r["started_at"], r["duration_ms"]) == (None, None)
    assert one(span(end_time=str(START_NS)))["duration_ms"] == "0.000"


# -- kind, service, error --------------------------------------------------


@pytest.mark.parametrize(
    "kind,want",
    [(1, "INTERNAL"), (2, "SERVER"), (3, "CLIENT"), (4, "PRODUCER"), (5, "CONSUMER"), (0, "INTERNAL"), (None, "INTERNAL"),
     ("", "INTERNAL"), ("2", "SERVER"), ("SPAN_KIND_CLIENT", "CLIENT"), ("SpanKind.SERVER", "SERVER"),
     ("server", "SERVER"), (" Producer ", "PRODUCER"), ("SPAN_KIND_UNSPECIFIED", "INTERNAL"), (2.0, "SERVER"),
     (9, None), ("batch", None)],
    ids=repr,
)  # fmt: skip
def test_kind_spellings(kind, want):
    assert one(span(kind=kind))["kind"] == want


def test_kind_from_a_tag_or_nowhere():
    assert one(span(drop=["kind"], tags={"span.kind": "client"}, attributes=None))["kind"] == "CLIENT"
    assert one(span(drop=["kind"]))["kind"] == "INTERNAL"
    assert one(span(kind=1, library="opencensus-go 0.23.0"))["kind"] == "SERVER"


@pytest.mark.parametrize(
    "service,want",
    [("orders", "orders"), (" orders ", "orders"), ({"name": "orders"}, "orders"), ("unknown_service:java", None),
     ("unknown_service", None), ("", None), (None, None), ("null", None), (7, None)],
    ids=repr,
)  # fmt: skip
def test_service_spellings(service, want):
    assert one(span(service=service))["service"] == want


def test_service_is_never_the_other_side():
    rec = span(drop=["service"], localEndpoint={"serviceName": "orders"}, remoteEndpoint={"serviceName": "catalog"},
               attributes={"peer.service": "catalog", "server.address": "catalog"})  # fmt: skip
    assert one(rec)["service"] == "orders"
    del rec["localEndpoint"]
    assert one(rec)["service"] is None
    assert one(span(service="unknown_service:node", resource={"service.name": "orders"}))["service"] == "orders"


@pytest.mark.parametrize(
    "kind,http,status,want",
    [
        (2, 200, 0, False), (2, 404, 0, False), (2, 404, 2, False), (2, 500, 0, True), (2, 503, 1, True),
        (3, 404, 0, True), (3, 429, 1, True), (3, 200, 2, False), (3, 302, 2, False), (3, 599, 0, True),
        (1, 404, 2, False), (4, 400, 2, False), (5, 500, 0, True),
        (3, "404", 0, True), (2, "503", 0, True), (2, "200", 2, False), (3, 404.0, 0, True),
        (3, None, 2, True), (3, 0, 2, True), (3, "", 2, True), (3, None, 0, False), (3, None, 1, False),
        (3, None, "STATUS_CODE_ERROR", True), (3, None, "Error", True), (3, None, "Unset", False),
        (3, None, "OK", False), (3, None, "2", True), (3, None, {"code": 2, "message": "x"}, True),
        (3, None, {"code": "STATUS_CODE_OK"}, False), (3, None, None, False),
    ],
)  # fmt: skip
def test_error_rule(kind, http, status, want):
    for key in ("http.response.status_code", "http.status_code"):
        assert one(span(kind=kind, status_code=status, attributes={key: http}))["error"] is want


@pytest.mark.parametrize(
    "tags,want",
    [({"error": True}, True), ({"error": "true"}, True), ({"error": "false"}, False), ({"error": False}, False),
     ({"error": "Connection refused"}, True), ({"error": ""}, True), ({}, False),
     ({"otel.status_code": "ERROR"}, True), ({"error.type": "timeout"}, True),
     ({"error": "404", "http.status_code": "404", "span.kind": "server"}, False),
     ({"error": "404", "http.status_code": "404", "span.kind": "client"}, True),
     ({"http.status_code": "200", "error": "true"}, False)],
    ids=repr,
)  # fmt: skip
def test_error_marks_of_older_libraries(tags, want):
    as_list = [{"key": k, "value": v} for k, v in tags.items()]
    for bag in (tags, as_list, json.dumps(tags)):
        assert one(span(drop=["kind", "status_code", "attributes"], tags=bag))["error"] is want


def test_error_type_beside_an_unset_status_is_not_a_mark():
    assert one(span(attributes={"error.type": "x"}, status_code=0))["error"] is False


# -- native shapes ---------------------------------------------------------


def test_zipkin_v2():
    rec = {
        "traceId": TID[16:], "id": SID, "parentId": "c7db384e2068ec9e", "kind": "CLIENT", "name": "get",
        "timestamp": START_US, "duration": 11600, "localEndpoint": {"serviceName": "storefront", "ipv4": "10.0.0.1"},
        "remoteEndpoint": {"serviceName": "catalog"}, "tags": {"http.status_code": "404", "http.path": "/x"},
    }  # fmt: skip
    assert one(rec) == {**BASE, "trace_id": "0" * 16 + TID[16:], "kind": "CLIENT", "error": True}


def test_zipkin_v1_annotations():
    ep = {"serviceName": "storefront"}
    rec = {
        "traceId": TID, "id": SID, "name": "get",
        "annotations": [{"timestamp": START_US, "value": "sr", "endpoint": ep},
                        {"timestamp": START_US + 11600, "value": "ss", "endpoint": ep}],
        "binaryAnnotations": [{"key": "http.status_code", "value": "500", "endpoint": ep}],
    }  # fmt: skip
    assert one(rec) == {**BASE, "error": True}


def test_jaeger():
    rec = {
        "traceID": TID.lstrip("0"), "spanID": SID, "flags": 1, "operationName": "GET",
        "references": [{"refType": "CHILD_OF", "traceID": TID, "spanID": "c7db384e2068ec9e"}],
        "startTime": START_US, "duration": 11600, "logs": [{"timestamp": START_US, "fields": []}],
        "tags": [{"key": "span.kind", "type": "string", "value": "server"},
                 {"key": "http.status_code", "type": "int64", "value": 502},
                 {"key": "error", "type": "bool", "value": True}],
        "process": {"serviceName": "storefront", "tags": []},
    }  # fmt: skip
    assert one(rec) == {**BASE, "error": True}


def test_jaeger_protobuf_json():
    b64 = lambda text: base64.b64encode(bytes.fromhex(text)).decode()
    rec = {
        "traceId": b64(TID), "spanId": b64(SID), "operationName": "GET", "startTime": "2026-12-15T14:00:00.314728Z",
        "duration": "0.011600s", "process": {"serviceName": "storefront"},
        "references": [{"traceId": b64(TID), "spanId": b64("c7db384e2068ec9e")}],
        "tags": [{"key": "span.kind", "vStr": "client"}, {"key": "http.status_code", "vType": "INT64", "vInt64": "404"},
                 {"key": "error", "vType": "BOOL", "vBool": True}],
    }  # fmt: skip
    assert one(rec) == {**BASE, "kind": "CLIENT", "error": True}


def test_datadog():
    rec = {
        "trace_id": str(TID_INT & (2**64 - 1)), "span_id": str(SID_INT), "parent_id": "0", "service": "storefront",
        "name": "web.request", "resource": "GET /cart/{id}", "start": START_NS, "duration": 11600000, "error": 1,
        "type": "web", "meta": {"span.kind": "server", "_dd.p.tid": TID[:16]},
    }  # fmt: skip
    assert one(rec) == {**BASE, "error": True}


def test_otlp_json_and_its_envelope():
    inner = {
        "traceId": TID, "spanId": SID, "name": "GET", "kind": "SPAN_KIND_SERVER",
        "startTimeUnixNano": str(START_NS), "endTimeUnixNano": str(START_NS + 11600000),
        "attributes": [{"key": "http.response.status_code", "value": {"intValue": "503"}}],
        "status": {"code": 0},
    }  # fmt: skip
    resource = {"attributes": [{"key": "service.name", "value": {"stringValue": "storefront"}}]}
    want = {**BASE, "error": True}
    assert one({**inner, "resource": resource}) == want
    assert one({"resourceSpans": [{"resource": resource, "scopeSpans": [{"scope": {}, "spans": [inner]}]}]}) == want


def test_otel_console_and_xray():
    rec = {
        "name": "GET", "context": {"trace_id": "0x" + TID, "span_id": "0x" + SID, "trace_state": "[]"},
        "kind": "SpanKind.SERVER", "parent_id": None, "start_time": "2026-12-15T14:00:00.314728Z",
        "end_time": "2026-12-15T14:00:00.326328Z", "status": {"status_code": "UNSET"},
        "attributes": {"http": {"response": {"status_code": 200}}}, "resource": {"attributes": {"service.name": "storefront"}},
    }  # fmt: skip
    assert one(rec) == BASE
    line = json.dumps({
        "trace_id": "1-8b65bfd6-97117c4229a3be94a11e7089", "id": SID, "name": "storefront", "service": "storefront",
        "start_time": 1, "end_time": 2, "error": False, "fault": True, "kind": "server",
    }).replace('"start_time": 1', '"start_time": 1797343200.314728').replace('"end_time": 2', '"end_time": 1797343200.326328')  # fmt: skip
    assert one(line) == {**BASE, "error": True}


def test_http_object_beside_the_span():
    http = {"request": {"method": "GET", "url": "http://orders/cart"}, "response": {"status": 503}}
    assert one(span(drop=["attributes"], http=http)) == {**BASE, "error": True}
    http = {"request": {"url": "http://orders/healthz"}, "response": {"status": 200}}
    assert run(span(drop=["attributes"], name="orders", http=http)) == []


# -- reports of 1 span -----------------------------------------------------


@pytest.mark.parametrize("no_end", [None, 0, "0", "", "0001-01-01T00:00:00Z", "absent"], ids=repr)
def test_end_report_replaces_the_start_report_in_any_order(no_end):
    drop = ["end_time"] if no_end == "absent" else []
    begun = span(drop=drop, end_time=no_end, attributes={}, status_code=0)
    ended = span(attributes={"http.response.status_code": 500})
    want = {**BASE, "error": True}
    assert one(begun, ended) == want
    assert one(ended, begun) == want  # the start report's batch was sent again
    assert one(begun, ended, begun, ended) == want
    assert one(begun) == {**BASE, "duration_ms": None}


def test_stopwatch_start_report_with_zero_duration():
    begun = span(drop=["end_time"], start_time=START_US, duration=0)
    assert one(begun)["duration_ms"] is None
    ended = span(drop=["end_time"], start_time=START_US, duration=11600)
    assert one(ended, begun) == BASE


def test_later_ended_report_wins_but_a_retry_does_not():
    first, second = span(), span(end_time=str(START_NS + 20_000_000), status_code=2, attributes={})
    want = {**BASE, "duration_ms": "20.000", "error": True}
    assert one(first, second) == want
    assert one(first, second, first) == want


def test_end_report_that_leaves_the_start_out():
    begun = span(end_time=None)
    ended = span(drop=["start_time", "service", "trace_id"])
    assert one(begun, ended) == BASE
    assert one(ended, begun)["started_at"] == BASE["started_at"]


def test_server_side_wins_a_shared_span_id():
    server = span(service="catalog", start_time=str(START_NS + 1_000_000), attributes={"http.response.status_code": 404})
    client = span(kind=3, attributes={"http.response.status_code": 404})
    want = {**BASE, "service": "catalog", "duration_ms": "10.600"}
    assert one(client, server) == want
    assert one(server, client) == want
    assert one(server, client, server, client) == want
    # Even while the server's span still runs, and nothing leaks over from the client's row.
    running = span(service=None, end_time=None)
    for order in ((client, running), (running, client)):
        assert one(*order) == {**BASE, "service": None, "duration_ms": None}


# -- lines that are no traffic ---------------------------------------------


@pytest.mark.parametrize(
    "over",
    [
        {"name": "GET /healthz"},
        {"name": "GET /health"},
        {"name": "/readyz"},
        {"name": "GET", "attributes": {"http.route": "/livez"}},
        {"name": "GET", "attributes": {"http.target": "/health?full=1"}},
        {"name": "GET", "attributes": {"url.path": "/actuator/health/liveness"}},
        {"name": "HTTP GET", "tags": {"http.url": "http://10.0.0.7:8080/healthz"}},
        {"name": "GET", "attributes": {"url.full": "http://orders/ping/"}},
        {"name": "GET /", "attributes": {"user_agent.original": "kube-probe/1.29"}},
        {"name": "GET /", "attributes": [{"key": "http.user_agent", "value": {"stringValue": "ELB-HealthChecker/2.0"}}]},
        {"name": "grpc.health.v1.Health/Check"},
        {"name": "Check", "attributes": {"rpc.service": "grpc.health.v1.Health"}},
        {"name": "web.request", "resource": "GET /_health"},
        {"name": "GET /healthz", "attributes": {"http.response.status_code": 503}},
    ],
    ids=str,
)
def test_health_checks_have_no_row(over):
    assert run(span(**over)) == []


@pytest.mark.parametrize(
    "path",
    ["/products/health", "/categories/health-beauty", "/orders/{id}/status", "/healthy-snacks", "/v1/shipping/status/77",
     "/readyformeals", "/uploads", "/live-events", "/shipping/quote", "/checkout", "/products/ping"],
)  # fmt: skip
def test_store_routes_that_only_look_like_health_checks(path):
    rec = span(name="GET " + path, attributes={"http.route": path, "http.response.status_code": 200, "user_agent.original": "Mozilla/5.0"})
    assert one(rec) == BASE
    assert one(span(name="budget /health report", attributes={})) == BASE


def test_health_check_found_out_at_its_end_removes_the_start_report():
    begun = span(name="GET", end_time=None, attributes={})
    ended = span(name="GET /healthz", attributes={"http.route": "/healthz"})
    assert run(begun, ended) == []
    assert run(begun, ended, begun) == []


@pytest.mark.parametrize(
    "rec",
    [
        {"timestamp": "2026-12-15T14:00:00Z", "level": "error", "message": "boom", "service": "orders",
         "trace_id": TID, "span_id": SID},
        {"timestamp": START_NS, "severity": "INFO", "body": "done", "trace_id": TID, "span_id": SID, "duration_ms": 12,
         "name": "orders.http"},
        {"timeUnixNano": str(START_NS), "observedTimeUnixNano": str(START_NS), "severityNumber": 9,
         "body": {"stringValue": "x"}, "traceId": TID, "spanId": SID, "attributes": []},
        {"metric": "http.server.duration", "value": 12.5, "unit": "ms", "timestamp": START_US, "service": "orders"},
        {"name": "http.server.duration", "kind": "histogram", "start_time": START_NS, "end_time": START_NS + 1,
         "trace_id": TID, "span_id": SID},
        {"name": "rpc", "type": "gauge", "value": 3, "start_time": START_NS, "exemplars": [{"trace_id": TID, "span_id": SID}]},
        {"type": "log", "start_time": START_NS, "trace_id": TID, "span_id": SID},
        {"event": "exception", "timestamp": START_NS, "trace_id": TID, "span_id": SID},
        {"trace_id": TID, "span_id": SID},
    ],
    ids=str,
)  # fmt: skip
def test_logs_and_metrics_have_no_row_and_touch_none(rec):
    assert run(rec) == []
    assert one(span(), rec) == BASE
    assert one(rec, span()) == BASE


def test_bookkeeping_keys_and_key_order_change_nothing():
    rec = span(sampled=True, batch=1800541, collector="otelcol-4", received_at="2027-01-01T00:00:00Z", flags=1, level=None)
    items = list(rec.items())
    random.Random(1).shuffle(items)
    assert one(dict(items)) == BASE


# -- found by the audit against the brief -----------------------------------


def test_zero_duration_placeholder_never_beats_a_real_duration():
    ms = 1797343200314
    begun = span(drop=["end_time"], start_time=ms, duration=0)
    ended = span(drop=["end_time"], start_time=ms, duration=12)
    same = span(end_time=str(START_NS))
    for a, b, want in ((begun, ended, "12.000"), (same, span(), "11.600")):
        assert one(a, b)["duration_ms"] == want
        assert one(b, a)["duration_ms"] == want
        assert one(a, b, a)["duration_ms"] == want
    assert one(begun, span(drop=["end_time"], start_time=ms))["duration_ms"] == "0.000"


def test_logger_names_and_metric_points_are_no_spans():
    ids = {"trace_id": TID, "span_id": SID}
    for rec in ({"timestamp": START_US, "name": "orders.http", "text": "x", **ids},
                {"timestamp": START_US, "name": "orders.http", "note": "x", **ids},
                {"name": "http.server.duration", "start_time": START_NS, "count": 3, "max": 9, "min": 1, **ids}):  # fmt: skip
        assert run(rec) == []
        assert one(span(), rec) == BASE
    # A Zipkin root span that has only begun still counts.
    assert one({"traceId": TID, "id": SID, "name": "get", "timestamp": START_US, "localEndpoint": {"serviceName": "storefront"}})["duration_ms"] is None


def test_shared_flag_marks_the_server_side():
    server = span(drop=["kind"], shared=True, service="catalog")
    for order in ((span(kind=3), server), (server, span(kind=3))):
        assert one(*order) == {**BASE, "service": "catalog"}
    assert one(span(drop=["kind"], shared=False))["kind"] == "INTERNAL"


def test_unusable_http_status_does_not_hide_the_usable_one():
    for blank in (0, "", None):
        assert one(span(kind=3, attributes={"http.response.status_code": blank, "http.status_code": 404}))["error"] is True


def test_resource_as_a_bare_attribute_list():
    resource = [{"key": "service.name", "value": {"stringValue": "orders"}}]
    assert one(span(drop=["service"], resource=resource))["service"] == "orders"


def test_absurd_numbers_do_not_stall_the_run():
    line = json.dumps(span(duration=1, error=0))
    t = time.perf_counter()
    for key in span(duration=1, error=0):
        for number in ("1E+999999", "-1E+999999", "1E-999999", "9" * 4000):
            run(re.sub(rf'"{key}": ("[^"]*"|\{{[^}}]*\}}|\d+)', lambda _: f'"{key}": {number}', line, count=1))
    assert time.perf_counter() - t < 2
    assert one(line.replace('"kind": 2', '"kind": 2.0')) == BASE


# -- broken lines ----------------------------------------------------------


@pytest.mark.parametrize(
    "line",
    ["", " ", "null", "[]", "{}", "{", "}", '"', "42", '"text"', "NaN", "GET /healthz 200", "# HELP http_requests_total",
     'http_requests_total{service="orders",code="200"} 1027', "[" * 5000, '{"a":' * 5000, '{"span_id": }', "\x00\x00",
     '{"span_id": ' + "9" * 6000 + ', "start_time": 1}', '{"span_id": 1E+999999999, "start_time": 1E+999999999}'],
    ids=lambda s: repr(s)[:30],
)  # fmt: skip
def test_junk_lines(line):
    assert run(line) == []
    assert one(line, json.dumps(span()), line) == BASE


def test_junk_types_never_raise():
    h = Handler()
    for raw in (None, 5, b"\xff\xfe", b"{}", [], {}, 1.5, True):
        assert h.process(raw) == []
    junk = [None, "", "x", -1, 0, 1.5, True, [], {}, [None], {"a": None}, [[1]], "9" * 300, "\u0661", 1 << 200, float("nan")]
    for key in span():
        for value in junk:
            run(span(**{key: value}))
    for value in junk:
        for key in ("duration", "tags", "resource", "process", "localEndpoint", "annotations", "error", "context", "http"):
            run(span(**{key: value}))


def test_wrapped_and_dressed_lines():
    line = json.dumps(span())
    assert one("\ufeff" + line + "\r\n") == BASE
    assert one("2026-12-15T14:00:01Z stdout F " + line) == BASE
    assert one(line + ",") == BASE
    assert one(json.dumps(line)) == BASE
    assert one(json.dumps({"log": line + "\n", "stream": "stdout"})) == BASE
    assert one("[" + line + "]") == BASE
    assert one(str(span())) == BASE
    other = json.dumps(span(span_id="1111111111111abc"))
    assert len(run(line + other)) == 2


def test_truncated_line_keeps_what_is_whole_and_yields_to_its_retry():
    line = json.dumps(span(attributes={"http.response.status_code": 500}))
    cut = line[: line.index('"status_code"') + 5]
    assert one(cut) == BASE  # the status never arrived
    for order in ((cut, line), (line, cut)):
        assert one(*order) == {**BASE, "error": True}
    for n in range(len(line)):
        run(line[:n])


# ---------------------------------------------------------------------------
# Stage 3: window, scale and memory
# ---------------------------------------------------------------------------


def synth(n, seed=7):
    """n dirty lines and the rows they should give."""
    rng = random.Random(seed)
    services = ["storefront", "catalog", "api-gateway", "accounts", "orders", "promotions", "media", "shipping"]
    lines, want, waiting = [], {}, []
    us = START_US
    while len(lines) < n:
        us += rng.randrange(2_000, 20_000)
        while waiting and waiting[0][0] <= len(lines):
            lines.append(waiting.pop(0)[1])
        sid, tid = rng.getrandbits(64) | 1, rng.getrandbits(128) | 1
        service, dur = rng.choice(services), rng.randrange(50, 900_000)
        kind = rng.choice(["SERVER", "CLIENT", "INTERNAL"])
        http = rng.choice([200, 200, 201, 404, 503]) if kind != "INTERNAL" else None
        mark = rng.random() < 0.05
        roll = rng.random()
        if roll < 0.04:
            rec = span(span_id="%016x" % sid, name="GET /healthz", attributes={"http.route": "/healthz"})
            lines.append(json.dumps(rec))
            continue
        if roll < 0.10:
            lines.append(json.dumps({"timestamp": us, "level": "info", "message": "ok", "trace_id": "%032x" % tid, "span_id": "%016x" % sid}))
            continue
        lib = rng.randrange(4)
        if lib == 0:
            rec = {"trace_id": "%032x" % tid, "span_id": "%016x" % sid, "service": service, "name": "x",
                   "kind": {"INTERNAL": 1, "SERVER": 2, "CLIENT": 3}[kind], "start_time": str(us * 1000),
                   "end_time": str((us + dur) * 1000), "status_code": 2 if mark else 0,
                   "attributes": {"http.response.status_code": http} if http else {}, "library": "opentelemetry-go 1.24.0"}  # fmt: skip
            begun = {**rec, "end_time": None, "status_code": 0, "attributes": {}}
        elif lib == 1:
            tid &= 2**64 - 1
            rec = {"traceID": "%x" % tid, "spanID": "%x" % sid, "operationName": "x", "startTime": us, "duration": dur,
                   "process": {"serviceName": service}, "library": "jaeger-client-java 1.8.1",
                   "tags": [{"key": "error", "value": mark}] + ([{"key": "http.status_code", "value": http}] if http else [])
                   + ([{"key": "span.kind", "value": kind.lower()}] if kind != "INTERNAL" else [])}  # fmt: skip
            begun = {**rec, "duration": 0}
        elif lib == 2:
            tid &= 2**64 - 1
            rec = {"traceId": "%016x" % tid, "id": "%016x" % sid, "name": "x", "timestamp": us, "duration": dur,
                   "localEndpoint": {"serviceName": service}, "library": "brave 5.16.0",
                   "tags": {**({"http.status_code": str(http)} if http else {}), **({"error": ""} if mark else {})}}  # fmt: skip
            if kind != "INTERNAL":
                rec["kind"] = kind
            begun = {k: v for k, v in rec.items() if k != "duration"}
        else:
            tid &= 2**64 - 1
            rec = {"trace_id": str(tid), "span_id": str(sid), "service": service, "name": "x", "start": us * 1000,
                   "duration": dur * 1000, "error": int(mark), "library": "dd-trace-py 2.3.0",
                   "meta": {**({"http.status_code": str(http)} if http else {}),
                            **({"span.kind": kind.lower()} if kind != "INTERNAL" else {})}}  # fmt: skip
            begun = {k: v for k, v in rec.items() if k != "duration"}
        full = json.dumps(rec)
        if rng.random() < 0.05:
            lines.append(json.dumps(begun))
            waiting.append((len(lines) + 400, full))
        else:
            lines.append(full)
            if rng.random() < 0.04:
                waiting.append((len(lines) + 400, full))
        want["%016x" % sid] = {
            "span_id": "%016x" % sid, "trace_id": "%032x" % tid, "service": service, "kind": kind,
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(us // 1_000_000)),
            "duration_ms": "%d.%03d" % divmod(dur, 1000),
            "error": (http >= 500 or (http >= 400 and kind == "CLIENT")) if http else mark,
        }  # fmt: skip
    lines += [line for _, line in waiting]
    return lines, want


def test_mixed_stream_is_exact():
    lines, want = synth(40_000)
    rows = {r["span_id"]: r for r in run(*lines)}
    assert rows == want


def test_eviction_gives_the_same_rows(monkeypatch):
    lines, want = synth(20_000, seed=3)
    monkeypatch.setattr(sol, "WINDOW", 2_000)
    h, early = Handler(), []
    for line in lines:
        early += h.process(line)
    last = h.finalize()
    assert len(early) > 10_000 and len(last) < 6_000
    assert {r["span_id"]: r for r in check_rows(early + last)} == want


def test_running_spans_outlive_the_window(monkeypatch):
    monkeypatch.setattr(sol, "WINDOW", 10)
    lines = [span(end_time=None)] + [span(span_id="%016x" % i) for i in range(1, 200)] + [span()]
    rows = {r["span_id"]: r for r in run(*lines)}
    assert len(rows) == 200 and rows[SID] == BASE


def test_pace_and_memory():
    lines, want = synth(100_000, seed=11)
    h, rows = Handler(), 0
    t = time.perf_counter()
    for line in lines:
        rows += len(h.process(line))
    rows += len(h.finalize())
    seconds = time.perf_counter() - t
    assert rows == len(want)
    assert seconds < 20, f"{seconds:.1f}s for 100k lines"

    h = Handler()
    tracemalloc.start()
    for line in lines:
        h.process(line)
    held = tracemalloc.get_traced_memory()[0]
    tracemalloc.stop()
    assert held / len(want) < 260, f"{held / len(want):.0f} bytes held per span"
