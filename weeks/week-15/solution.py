"""week-15 solution: The Span.

1 clean row per span id out of a shared log written by 3 generations of tracing
libraries (OpenTelemetry, Jaeger/OpenTracing, Zipkin/Brave, and their cousins).

State per span is 1 packed int. A report replaces the held one when it ranks at
least as high: SERVER side first, then ended over still running, then later over
earlier. Ended spans leave through a FIFO window; running ones wait for finalize.
"""

import json
import re
from collections import deque
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal

# Distinct spans held before the oldest ended one is emitted.
WINDOW = 300_000

_DECODER = json.JSONDecoder(parse_float=Decimal, strict=False)
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_CACHE_MAX = 20_000

NS_S, NS_MS, NS_US = 1_000_000_000, 1_000_000, 1_000
_MIN_NS = 946_684_800 * NS_S  # 2000-01-01
_MAX_NS = 4_102_444_800 * NS_S  # 2100-01-01
_MAX_DUR_US = 30 * 86_400 * 1_000_000  # a month: anything longer is a broken clock


def _norm(key):
    return _NON_ALNUM.sub("", key.lower())


# ---------------------------------------------------------------------------
# Key names -> slots
# ---------------------------------------------------------------------------


def _table(spec):
    return {alias: slot for slot, names in spec.items() for alias in names.split()}


_TOP_NORM = _table(
    {
        "trace": "traceid trace traceidhex xb3traceid b3traceid ddtraceid",
        "trace_hi": "traceidhigh traceidhi",
        "trace_lo": "traceidlow traceidlo",
        "span": "spanid span spanidhex xb3spanid b3spanid ddspanid transaction transactionid",
        "id": "id",
        "parent": "parentspanid parentid parent parentspan xb3parentspanid",
        "ctx": "context spancontext",
        "service": "service servicename svc",
        "local": "localendpoint endpoint",
        "process": "process",
        "resource": "resource",
        "name": "name operationname operation spanname opname",
        "kind": "kind spankind",
        "start": "starttime start startedat starttimeunixnano starttimestamp startts startat "
        "startunixnano startnano startnanos startns startus startms starttimens starttimeus "
        "starttimems starttimenanos starttimemicros begin begintime beginat",
        "start2": "starttimemillis startmillis",
        "ts": "timestamp ts time attimestamp timestampus timestampms timestampmicros "
        "timestampmillis timestampns timestampnanos timeunixnano",
        "end": "endtime end endedat endtimeunixnano endtimestamp endts endat endunixnano endnano "
        "endnanos endns endus endms endtimens endtimeus endtimems endtimenanos endtimemicros "
        "endtimemillis finish finishtime finishedat finishtimestamp stop stoptime stoppedat",
        "status": "statuscode status otelstatuscode spanstatus",
        "error": "error iserror haserror failed err",
        "fault": "fault",
        "http": "http",
        "outcome": "outcome",
        "attrs": "attributes attrs spanattributes",
        "tags": "tags tag spantags binaryannotations",
        "meta": "meta labels",
        "annos": "annotations",
        "library": "library instrumentationlibrary tracer sdk tracerlibrary telemetrysdk",
        "type": "type signal recordtype signaltype datatype doctype eventtype",
        # Keys only a log line or a metric point carries.
        "log": "severity severitytext severitynumber level loglevel lvl logger loggername metric "
        "metricname metrictype value gauge sum histogram counter unit buckets bucketcounts "
        "datapoints exemplar exemplars observedtimeunixnano count min max quantiles temporality "
        "aggregationtemporality ismonotonic",
        "shared": "shared",
        "msg": "message msg body text event eventname log",
    }
)
for _base in "duration dur elapsed elapsedtime latency took timetaken spanduration".split():
    _TOP_NORM[_base] = "dur"
    for _slot_name, _suffixes in (
        ("dur_s", "s sec secs seconds inseconds"),
        ("dur_ms", "ms millis milliseconds msec inms inmillis"),
        ("dur_us", "us micros microseconds usec inus inmicros"),
        ("dur_ns", "ns nano nanos nanoseconds inns innanos"),
    ):
        for _suffix in _suffixes.split():
            _TOP_NORM[_base + _suffix] = _slot_name

_ATTR_NORM = _table(
    {
        "@http": "httpresponsestatuscode httpstatuscode httpstatus httpresponsestatus httpcode "
        "httpresponsecode responsestatuscode responsecode responsestatus httpresponsestatuscodes",
        "@anystatus": "statuscode status",
        "@kind": "spankind kind",
        "@error": "error iserror haserror",
        "@errx": "errortype errormessage errormsg errorstack errorkind exceptiontype "
        "exceptionmessage errorobject",
        "@status": "otelstatuscode",
        "@service": "servicename",
        "@ua": "useragentoriginal httpuseragent useragent httprequestheaderuseragent "
        "httprequestheadersuseragent httprequestuseragent",
        "@path": "httproute httptarget urlpath httppath httpurl urlfull path url uri route httpuri "
        "httprequestpath httprequesturl requestpath requesturi rpcservice grpcservice rpcmethod rpcfullmethod "
        "grpcmethod grpcpath grpcfullmethod resourcename",
        "@tid": "ddptid",
    }
)

_TOP = {}  # raw key -> slot, filled as keys are met
_ATTR = {}


def _top_slot(key):
    """Slot of a top level key; "" when it means nothing here."""
    n = _norm(key)
    slot = _TOP_NORM.get(n)
    if slot is None:
        slot = _ATTR_NORM.get(n)
        if slot is None:
            for prefix in ("attributes", "attribute", "tags", "tag", "meta"):
                if n.startswith(prefix):
                    slot = _ATTR_NORM.get(n[len(prefix) :])
                    break
    slot = slot or ""
    if len(_TOP) < _CACHE_MAX:
        _TOP[key] = slot
    return slot


def _attr_slot(key):
    slot = _ATTR_NORM.get(_norm(key), "")
    if len(_ATTR) < _CACHE_MAX:
        _ATTR[key] = slot
    return slot


# ---------------------------------------------------------------------------
# Ids: 8 or 16 bytes, printed as hex, decimal, base64 or a list of bytes
# ---------------------------------------------------------------------------

_HEX = re.compile(r"[0-9a-fA-F]+")
_SEPARATORS = str.maketrans("", "", "-: ")
_XRAY = re.compile(r"1-([0-9a-fA-F]{8})-([0-9a-fA-F]{24})")
_TRACEPARENT = re.compile(r"[0-9a-fA-F]{2}-([0-9a-fA-F]{32})-([0-9a-fA-F]{16})-[0-9a-fA-F]{2}")
_INTS = re.compile(r"-?\d+")
_B64 = {
    c: i
    for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/")
}
_B64["-"], _B64["_"] = 62, 63
_TWO64 = 1 << 64


def _id_int(v, nib):
    if v < 0:  # a signed 64 bit long
        v = v + _TWO64 if v >= -(1 << 63) else 0
    return v if 0 < v < (1 << (4 * nib)) else None


def _id_bytes(values, nib):
    if len(values) not in ((8,) if nib == 16 else (8, 16)):
        return None
    n = 0
    for b in values:
        if b.__class__ is not int or not -128 <= b <= 255:
            return None
        n = (n << 8) | (b & 255)
    return n or None


def _id_b64(s, nib):
    s = s.rstrip("=")
    size = len(s) * 6 // 8
    if size not in ((8, 16) if nib == 16 else (8, 16, 32)):
        return None
    acc = 0
    for ch in s:
        d = _B64.get(ch)
        if d is None:
            return None
        acc = (acc << 6) | d
    spare = len(s) * 6 - size * 8
    if spare >= 6 or acc & ((1 << spare) - 1):
        return None
    acc >>= spare
    if size == nib or size == 16:  # base64 over the hex text rather than the bytes
        text = acc.to_bytes(size, "big").decode("latin-1")
        if _HEX.fullmatch(text):
            return int(text, 16) or None
    return acc or None if size * 2 <= nib else None


def _is_decimal_record(siblings):
    """Whether a record's all-digit ids are decimal: any hex letter beside them says no."""
    decimal = False
    for o in siblings:
        if o.__class__ is int:
            return True
        if o.__class__ is str:
            t = o.strip()
            if t.lstrip("-").isdecimal():
                if len(t) not in (16, 32):
                    decimal = True
            elif t:
                return False
    return decimal


def _id_text(v, nib, siblings):
    s = v.strip().strip("\"'")
    if not s or len(s) > 160:
        return None
    if s[0] in "[({":
        return _id_bytes([int(x) for x in _INTS.findall(s)], nib)
    if s[:2] in ("0x", "0X"):
        s = s[2:]
        if not _HEX.fullmatch(s):
            return None
        n = int(s, 16)
        return n if 0 < n < (1 << (4 * nib)) else None
    if s.isdecimal():
        size = len(s)
        if size == 32 or (size <= nib and not 17 <= size <= 20 and not _is_decimal_record(siblings)):
            n = int(s, 16)
        else:
            n = int(s)
        return n if 0 < n < (1 << (4 * nib)) else None
    if s[0] == "-" and s[1:].isdecimal():
        return _id_int(int(s), nib)
    m = _XRAY.fullmatch(s)
    if m:
        s = m.group(1) + m.group(2)
    else:
        m = _TRACEPARENT.fullmatch(s)
        if m:
            s = m.group(1 if nib == 32 else 2)
    t = s.translate(_SEPARATORS)
    if _HEX.fullmatch(t):
        n = int(t, 16)
        return n if 0 < n < (1 << (4 * nib)) else None
    return _id_b64(s, nib)


def _id(v, nib, siblings):
    """The id as an int, or None. nib: hex digits of a full id (16 span, 32 trace)."""
    c = v.__class__
    if c is str:
        if len(v) == nib and v.isalnum() and not v.isdecimal():
            try:
                return int(v, 16) or None
            except ValueError:
                pass
        return _id_text(v, nib, siblings)
    if c is int:
        return _id_int(v, nib)
    if c is list:
        return _id_bytes(v, nib)
    if c is Decimal:  # 1.2E18 has already lost digits; 123.0 has not
        return _id_int(int(v), nib) if v.as_tuple().exponent <= 0 and v == v.to_integral_value() else None
    if c is dict:
        if "low" in v and "high" in v:  # a JavaScript Long: 2 signed 32 bit halves
            return _id_int(((v["high"] & 0xFFFFFFFF) << 32) | (v["low"] & 0xFFFFFFFF), nib)
        data = v.get("data")
        if data.__class__ is list:  # a Node.js Buffer
            return _id_bytes(data, nib)
        for key in ("id", "value", "hex"):
            if key in v:
                return _id(v[key], nib, siblings)
        if len(v) in (8, 16) and all(k.isdecimal() for k in v):  # a Uint8Array
            return _id_bytes([v[k] for k in sorted(v, key=int)], nib)
    return None


# ---------------------------------------------------------------------------
# Times
# ---------------------------------------------------------------------------

_NUMBER = re.compile(r"[+-]?\d+(?:\.\d*)?(?:[eE][+-]?\d{1,3})?")
_ISO = re.compile(
    r"(\d{4})[-/]?(\d\d)[-/]?(\d\d)[T _]?(\d\d):?(\d\d)(?::?(\d\d)(?:[.,](\d+))?)?\s*"
    r"(Z|UTC|GMT|[+-]\d\d(?::?\d\d)?)?(?:\s+(?:UTC|GMT|Z))?(?:\[[^\]]*\])?(?:\s+m=\S+)?",
    re.IGNORECASE,
)
_CLOCK = re.compile(r"(\d{1,2}):(\d\d):(\d\d)(?:[.,](\d+))?")
_MONTH = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", re.IGNORECASE)
_MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_YEAR = re.compile(r"\b(20\d\d)\b")
_DAY = re.compile(r"\b(\d{1,2})\b")
_OFFSET = re.compile(r"([+-])(\d\d):?(\d\d)\b")
_EPOCH_DAY = 719_163


def _wall_ns(year, month, day, hour, minute, second, fraction, offset):
    """(ns, -unit): the unit is a guess from the digits printed, hence the sign."""
    second = int(second or 0)
    if int(hour) > 23 or int(minute) > 59 or second > 60:
        return None, 0
    try:
        days = datetime(int(year), int(month), int(day)).toordinal() - _EPOCH_DAY
    except ValueError:  # February 30
        return None, 0
    secs = days * 86_400 + int(hour) * 3_600 + int(minute) * 60 + second
    if offset and offset[0] in "+-":
        digits = offset[1:].replace(":", "")
        shift = int(digits[:2]) * 3_600 + int(digits[2:] or 0) * 60
        secs += shift if offset[0] == "-" else -shift
    fraction = fraction or ""
    ns = secs * NS_S + int((fraction + "000000000")[:9])
    size = len(fraction)
    return ns, -(NS_MS if size <= 3 else NS_US if size <= 6 else 1)


def _text_ns(s):
    m = _ISO.fullmatch(s)
    if m:
        return _wall_ns(*m.groups())
    month, clock = _MONTH.search(s), _CLOCK.search(s)
    if not month or not clock:
        return None, 0
    rest = s[: clock.start()] + " " + s[clock.end() :]
    year, offset = _YEAR.search(rest), _OFFSET.search(rest)
    day = _DAY.search(rest)
    if not year or not day:
        return None, 0
    hour, minute, second, fraction = clock.groups()
    return _wall_ns(
        year.group(1), _MONTHS[month.group(1).lower()], day.group(1), hour, minute, second, fraction,
        "".join(offset.groups()) if offset else None,
    )


def _pair_ns(v):
    """[seconds, nanoseconds] or {"seconds": ..., "nanos": ...} as ns, else None."""
    if v.__class__ is list:
        if len(v) != 2:
            return None
        s, n = v
    else:
        by = {_norm(k): x for k, x in v.items()}
        s = by.get("seconds", by.get("sec", by.get("secs", by.get("s"))))
        n = by.get("nanos", by.get("nanoseconds", by.get("nsec", by.get("nano", by.get("ns", 0)))))
        if s is None and n:
            s = 0
    s, n = _number(s), _number(n)
    if s is None or n is None or s < 0 or not 0 <= n < NS_S or s >= 10**11:
        return None
    return int(s * NS_S + n)


def _number(v):
    c = v.__class__
    if c is int or c is Decimal:
        return v
    if c is str:
        v = v.strip()
        if len(v) > 40:
            return None
        if v.isdecimal():
            return int(v)
        return Decimal(v) if _NUMBER.fullmatch(v) else None
    return Decimal(repr(v)) if c is float and v == v and abs(v) < 1e30 else None


def _instant(v):
    """(ns since 1970, ns per tick) or (None, 0). A negative tick is only a guess."""
    c = v.__class__
    if c is list or c is dict:
        if c is list and len(v) in (6, 7) and all(x.__class__ is int for x in v):  # a Java LocalDateTime
            return _wall_ns(*v[:6], "%09d" % v[6] if len(v) == 7 else "", None)
        ns = _pair_ns(v)
        if ns is not None:
            return (ns, 1) if _MIN_NS <= ns < _MAX_NS else (None, 0)
        if c is dict and len(v) == 1:
            return _instant(next(iter(v.values())))
        return None, 0
    n = _number(v)
    if n is None:
        if c is not str:
            return None, 0
        ns, unit = _text_ns(v.strip())
        if ns is None:
            return None, 0
    elif n < 10**8 or n >= 10**20:
        return None, 0
    elif n < 10**11:
        unit = NS_S
        ns = int(n * NS_S)
    elif n < 10**14:
        unit = NS_MS
        ns = int(n * NS_MS)
    elif n < 10**17:
        unit = NS_US
        ns = int(n * NS_US)
    elif 63 * 10**16 <= n < 66 * 10**16:  # .NET ticks: 100 ns since year 1
        unit = 100
        ns = (int(n) - 621_355_968_000_000_000) * 100
    else:
        unit = 1
        ns = int(n)
    return (ns, unit) if _MIN_NS <= ns < _MAX_NS else (None, 0)


_DUR_PARTS = re.compile(
    r"(\d+(?:\.\d*)?|\.\d+)\s*"
    r"(nanoseconds?|nanos?|ns|microseconds?|micros?|us|\u00b5s|\u03bcs|milliseconds?|millis?|msecs?|ms|"
    r"seconds?|secs?|s|minutes?|mins?|m|hours?|h)\s*"
)
_DUR_CLOCK = re.compile(r"(?:(\d+)\.)?(\d+):(\d\d):(\d\d)(?:\.(\d+))?")


def _unit_ns(name):
    name = name.lower()
    if name[0] == "n":
        return 1
    if name[0] in "u\u00b5\u03bc" or name.startswith("micro"):
        return NS_US
    if name in ("ms", "msec", "msecs") or name.startswith("milli"):
        return NS_MS
    if name[0] == "s":
        return NS_S
    return 60 * NS_S if name[0] == "m" else 3_600 * NS_S


def _micros(ns):
    """ns to whole microseconds, i.e. milliseconds with 3 decimals."""
    if ns.__class__ is int:
        us = (ns + 500) // 1_000
    else:
        us = int((ns / 1_000).to_integral_value(ROUND_HALF_UP))
    return us if 0 <= us <= _MAX_DUR_US else None


def _duration(v, unit):
    """A stopwatch reading in microseconds, or None. unit: ns per tick, 0 unknown."""
    c = v.__class__
    if c is list or c is dict:
        ns = _pair_ns(v)
        if ns is None and c is dict and len(v) <= 2:
            for key, x in v.items():
                key = key.lower()
                if key in ("ns", "us", "ms", "s", "nanos", "micros", "millis", "seconds"):
                    return _duration(x, _unit_ns(key))
            if "value" in v and v.get("unit").__class__ is str and _DUR_PARTS.fullmatch("1" + v["unit"]):
                return _duration(v["value"], _unit_ns(v["unit"]))
        return _micros(ns) if ns else None
    n = _number(v)
    if n is not None:
        if n < 0 or n > 10**19:
            return None
        if unit < 0:
            unit = -unit if n == int(n) else NS_MS
        if not unit or (n == 0 and unit != NS_MS):
            return None  # 0 is how a running span prints, except where 1 ms is the finest tick
        return _micros(n * unit)
    if c is not str:
        return None
    s = v.strip()
    m = _DUR_CLOCK.fullmatch(s)
    if m:
        days, h, mi, sec, frac = m.groups()
        secs = int(days or 0) * 86_400 + int(h) * 3_600 + int(mi) * 60 + int(sec)
        return _micros(secs * NS_S + int(((frac or "") + "000000000")[:9])) or None
    s = s.lower()
    if s[:2] == "pt":
        s = s[2:]
    total, at = Decimal(0), 0
    while at < len(s):
        m = _DUR_PARTS.match(s, at)
        if not m:
            return None
        total += Decimal(m.group(1)) * _unit_ns(m.group(2))
        at = m.end()
    return _micros(total) if total else None


# ---------------------------------------------------------------------------
# Kind, service, status
# ---------------------------------------------------------------------------

SERVER, CLIENT, INTERNAL, PRODUCER, CONSUMER = 1, 2, 3, 4, 5
_KIND_NAMES = (None, "SERVER", "CLIENT", "INTERNAL", "PRODUCER", "CONSUMER")
_UNSTATED = -1
_OTLP_KIND = {0: _UNSTATED, 1: INTERNAL, 2: SERVER, 3: CLIENT, 4: PRODUCER, 5: CONSUMER}
_CENSUS_KIND = {0: _UNSTATED, 1: SERVER, 2: CLIENT}
_KIND_TEXT = {
    "server": SERVER, "client": CLIENT, "internal": INTERNAL, "producer": PRODUCER,
    "consumer": CONSUMER, "entry": SERVER, "exit": CLIENT, "local": INTERNAL,
    "unspecified": _UNSTATED, "": _UNSTATED, "null": _UNSTATED, "none": _UNSTATED,
    "unknown": _UNSTATED, "undefined": _UNSTATED, "unset": _UNSTATED,
}  # fmt: skip
_ANNOTATION_KIND = {
    "sr": SERVER, "ss": SERVER, "cs": CLIENT, "cr": CLIENT, "ms": PRODUCER, "mr": CONSUMER,
}  # fmt: skip


def _kind(v, census):
    """A kind code, _UNSTATED, or 0 for a kind that is none of the 5."""
    if v is None:
        return _UNSTATED
    if v.__class__ is str:
        t = _norm(v)
        if t[:8] == "spankind":
            t = t[8:]
        if not t.isdecimal():
            return _KIND_TEXT.get(t, 0)
        v = int(t[:9])
    if v.__class__ in (int, Decimal):
        # Range first: int() of a number like 1E+999999 would never finish.
        return (_CENSUS_KIND if census else _OTLP_KIND).get(v, 0) if 0 <= v <= 5 else 0
    return 0


_NO_VALUE = {
    "", "null", "none", "nil", "undefined", "nan", "n/a", "na", "-", "unknown", "(unknown)", "<unknown>",
    "default", "?", "unnamed", "unspecified", "unset",
}  # fmt: skip


def _service(v):
    if v.__class__ is dict:
        v = v.get("name", v.get("serviceName", v.get("service_name")))
    if v.__class__ is not str or len(v) > 300:
        return None
    s = v.strip().strip("\"'").lower()
    # unknown_service[:process] is what OpenTelemetry writes when nobody set a name.
    return None if s in _NO_VALUE or s.startswith(("unknown_service", "unknown-service")) else s


_HTTP_TEXT = re.compile(r"\s*(?:http\S*\s+)?([1-5])(\d\d|xx)\b", re.IGNORECASE)


def _http_status(v):
    """100 to 599, or 0 for no HTTP status."""
    c = v.__class__
    if c is str:
        m = _HTTP_TEXT.match(v)
        return int(m.group(1) + m.group(2).lower().replace("xx", "00")) if m else 0
    if c is list and len(v) == 1:
        return _http_status(v[0])
    return int(v) if (c is int or c is Decimal) and 100 <= v <= 599 else 0


_STATUS_BAD = set(
    "error err failed failure fail fault ko exception "
    # gRPC names: OpenCensus and OpenTelemetry before 1.0
    "cancelled canceled invalidargument deadlineexceeded notfound alreadyexists permissiondenied "
    "resourceexhausted failedprecondition aborted outofrange unimplemented internal internalerror "
    "unavailable dataloss unauthenticated timeout unknownerror".split()
)
_FALSE_TEXT = {"false", "0", "0.0", "no", "none", "null", "n", "f", "off", "undefined", "nil"}


def _status_mark(v, grpc_codes):
    """(library says failed, explicitly ok, HTTP status hiding in the field)."""
    if v.__class__ is dict:
        by = {_norm(k): x for k, x in v.items()}
        v = by.get("code", by.get("statuscode", by.get("status", by.get("canonicalcode"))))
    if v.__class__ is str:
        t = _norm(v)
        if t[:10] == "statuscode":
            t = t[10:]
        if not t.isdecimal():
            http = _http_status(v)
            return t in _STATUS_BAD, t in ("ok", "success"), http
        v = int(t[:9])
    if v.__class__ is bool or v.__class__ not in (int, Decimal):
        return False, False, 0
    if 100 <= v <= 599:
        return False, False, int(v)
    if grpc_codes:
        return v != 0, False, 0
    return 2 <= v <= 16, v == 1, 0


def _error_flag(v, blank):
    """An error mark's truth. blank: what an empty text means (a Zipkin tag marks by presence)."""
    c = v.__class__
    if c is bool:
        return v
    if v is None:
        return False
    if c is str:
        t = v.strip().lower()
        return blank if not t else t not in _FALSE_TEXT
    return bool(v)


# ---------------------------------------------------------------------------
# Health checks
# ---------------------------------------------------------------------------

_PROBE_AGENT = re.compile(
    r"kube-probe|health[-_ ]?check|googlehc|elb-health|consul health|envoy/hc|(?:liveness|readiness)[-_ ]?probe",
    re.IGNORECASE,
)
_METHOD = re.compile(r"(?:http[ :/]+)?(?:get|head|post|options)[ :]+", re.IGNORECASE)
_HOST = re.compile(r"[a-z][a-z0-9+.\-]*://[^/?#]*", re.IGNORECASE)
_PROBE_PATH = re.compile(
    r"(?:/(?:api|v\d+|_?internal|actuator|manage|management|admin|system|sys|monitoring|probes?|k8s))*"
    r"/_{0,2}(?:health|healthz|healthy|health[-_.]?checks?|livez?|liveness|alive|readyz?|readiness|"
    r"startupz?|started|ping|heartbeat|statusz?|up|hc)"
    r"(?:/(?:livez?|liveness|readyz?|readiness|checks?|startup|started|status|ping|db|full))*"
    r"|/-/(?:healthy|health|ready|live|liveness|readiness)"
    r"|/.*/(?:healthz|livez|readyz|health[-_]?check)"
)
_PROBE_NAME = re.compile(
    r"healthz?|livez|readyz|health[ _.\-]?checks?|(?:liveness|readiness|startup)(?:[ _\-]?(?:probe|check))?"
)
_HEALTH = {}


def _is_health(text):
    known = _HEALTH.get(text)
    if known is not None:
        return known
    s = text.strip()
    if s[:1] != "/":
        m = _METHOD.match(s)
        if m:
            s = s[m.end() :].strip()
    m = _HOST.match(s)
    if m:
        s = s[m.end() :] or "/"
    s = s.lower()
    if "grpc.health.v1" in s:
        hit = True
    else:
        s = s.split("?", 1)[0].split("#", 1)[0]
        if s[:1] == "/":
            hit = _PROBE_PATH.fullmatch(s.rstrip("/")) is not None
        else:
            hit = _PROBE_NAME.fullmatch(s) is not None
    if len(_HEALTH) >= _CACHE_MAX:
        _HEALTH.clear()
    _HEALTH[text] = hit
    return hit


# ---------------------------------------------------------------------------
# Record shapes
# ---------------------------------------------------------------------------

_TYPED = (
    "stringValue", "intValue", "boolValue", "doubleValue", "vStr", "vInt64", "vBool", "vDouble",
    "string_value", "int_value", "bool_value", "double_value", "v_str", "v_int64", "v_bool",
)  # fmt: skip


def _plain(v):
    """The value inside an OTLP or Jaeger typed wrapper."""
    if v.__class__ is dict:
        for t in _TYPED:
            if t in v:
                return v[t]
        if "value" in v and len(v) <= 3:
            return v["value"]
    return v


def _pairs(attrs):
    """(key, value) pairs of an attribute bag, whatever shape its library gives it."""
    if attrs.__class__ is str:
        s = attrs.strip()
        if s[:1] in ("{", "["):
            attrs = _DECODER.decode(s)
        else:
            attrs = [p for p in re.split(r"[,;\s]+", s) if "=" in p]
    if attrs.__class__ is dict:
        return attrs.items()
    out = []
    if attrs.__class__ is list:
        for a in attrs:
            if a.__class__ is dict:
                key = a.get("key", a.get("Key", a.get("k", a.get("name"))))
                if key.__class__ is str:
                    value = a.get("value", a.get("Value", a.get("v")))
                    out.append((key, _plain(a) if value is None else value))
                elif len(a) == 1:
                    out.extend(a.items())
            elif a.__class__ is list and len(a) == 2 and a[0].__class__ is str:
                out.append((a[0], a[1]))
            elif a.__class__ is str and "=" in a:
                key, _, value = a.partition("=")
                out.append((key, value))
    return out


def _read_attrs(attrs, got, prefix="", depth=0):
    """Copies the few attributes that matter into got; a health check sets got["health"]."""
    for key, v in _pairs(attrs):
        if key.__class__ is not str:
            continue
        if prefix:
            key = prefix + "." + key
        slot = _ATTR.get(key)
        if slot is None:
            slot = _attr_slot(key)
        if v.__class__ is dict:
            inner = _plain(v)
            if inner is v:
                if depth < 4:
                    _read_attrs(v, got, key, depth + 1)
                continue
            v = inner
        if not slot:
            continue
        if slot == "@path":
            if v.__class__ is str and _is_health(v):
                got["health"] = True
        elif slot == "@ua":
            if v.__class__ is str and _PROBE_AGENT.search(v):
                got["health"] = True
        elif got.get(slot) is None or (slot == "@http" and not _http_status(got[slot])):
            got[slot] = v
            if slot == "@error":
                got["error_tag"] = True


def _collect(rec, got):
    for key, v in rec.items():
        slot = _TOP.get(key)
        if slot is None:
            slot = _top_slot(key)
        if slot and got.get(slot) is None:
            got[slot] = v


_WRAPPERS = {
    "resourcespans", "scopespans", "instrumentationlibraryspans", "ilspans", "spans", "data", "batch", "items",
    "records", "payload", "record", "span", "log", "message", "msg", "body", "event", "source", "result",
}  # fmt: skip
_NOT_SPANS = {
    "log", "logs", "logrecord", "metric", "metrics", "event", "gauge", "counter", "histogram", "summary", "sum",
    "exemplar", "profile", "metricset", "delta", "cumulative",
}  # fmt: skip


def _nested_service(got):
    """The service where a library keeps it when the record has no plain service."""
    for slot in ("local", "process", "resource"):
        v = got.get(slot)
        if v.__class__ is list:
            v = {"attributes": v}
        if v.__class__ is not dict:
            continue
        found = v.get("serviceName", v.get("service_name", v.get("service.name")))
        if found is None and v.get("service").__class__ in (dict, str):
            found = v["service"]
        s = _service(found)
        if s:
            return s
        bag = {}
        for name in ("attributes", "tags"):
            if v.get(name):
                _read_attrs(v[name], bag)
        s = _service(bag.get("@service"))
        if s:
            return s
    return _service(got.get("@service"))


# ---------------------------------------------------------------------------
# Broken lines
# ---------------------------------------------------------------------------

_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[{}\[\],]|[^\s{}\[\],"]+')


def _close_truncated(s):
    """The longest prefix of a cut JSON text that ends on a whole value, with its brackets closed."""
    stack, cut, closers = [], 0, ""
    for m in _TOKEN.finditer(s):
        t = m.group()
        if t in "{[":
            stack.append("}" if t == "{" else "]")
        elif t in "}]":
            if not stack or stack.pop() != t:
                break
            cut, closers = m.end(), "".join(reversed(stack))
        elif t == "," and stack:
            cut, closers = m.start(), "".join(reversed(stack))
    return _DECODER.decode(s[:cut] + closers) if cut else None


def _parse(raw):
    """(values, whole): the JSON values on a line and whether it parsed as written."""
    try:
        return [_DECODER.decode(raw)], True
    except ValueError:
        pass
    s = raw.replace("\x00", "").lstrip("\ufeff \t\r\n")
    at = min((i for i in (s.find("{"), s.find("[{")) if i >= 0), default=-1)
    if at < 0:
        return [], False
    s = s[at:]
    out, pos = [], 0
    try:  # text around the object, or several objects on 1 line
        while pos < len(s) and len(out) < 1_000:
            value, pos = _DECODER.raw_decode(s, pos)
            out.append(value)
            nxt = s.find("{", pos)
            if nxt < 0:
                break
            pos = nxt
        return out, True
    except ValueError:
        if out:
            return out, True
    if '"' not in s and "'" in s:  # a Python dict printed as is
        t = re.sub(r"\bNone\b", "null", s.replace("'", '"'))
        t = re.sub(r"\bTrue\b", "true", re.sub(r"\bFalse\b", "false", t))
        try:
            return [_DECODER.decode(t)], True
        except ValueError:
            s = t
    try:
        value = _close_truncated(s)
        return ([] if value is None else [value]), False
    except ValueError:
        return [], False


# ---------------------------------------------------------------------------
# Packed state: trace(128) start_ns+1(64) duration_us+1(44) service(16) rank(3) kind(3) error(1)
# ---------------------------------------------------------------------------

_M64, _M44, _M16 = (1 << 64) - 1, (1 << 44) - 1, (1 << 16) - 1
_START_AT, _TRACE_AT, _DUR_AT, _SERVICE_AT, _RANK_AT = 67, 131, 23, 7, 4
RANK_WHOLE, RANK_ENDED, RANK_SERVER = 1, 2, 4


def _pack(trace, start, dur, service, rank, kind, error):
    return (
        (trace << _TRACE_AT)
        | ((0 if start is None else start + 1) << _START_AT)
        | ((0 if dur is None else dur + 1) << _DUR_AT)
        | (service << _SERVICE_AT)
        | (rank << _RANK_AT)
        | (kind << 1)
        | error
    )


class Handler:
    def __init__(self):
        self._held = {}  # span id -> packed row
        self._queue = deque()  # span ids by first arrival
        self._done = set()  # span ids emitted, or known to be health checks
        self._replaced = {}  # span id -> the ended report a newer one replaced
        self._services = [None]
        self._service_ids = {}
        self._tick = {}  # library -> ns per tick of its clock
        self._library = {}  # library text -> (OpenCensus kinds, gRPC status codes)
        self._seconds = {}  # epoch second -> text

    def process(self, raw):
        try:
            if raw.__class__ is bytes:
                raw = raw.decode("utf-8", "replace")
            if raw.__class__ is str:
                values, whole = _parse(raw)
            else:
                values, whole = [raw], True
            for value in values:
                self._take(value, whole, None, 0)
        except Exception:  # 1 unreadable line must not end the run
            pass
        if len(self._queue) > WINDOW:
            return self._evict()
        return []

    def finalize(self):
        out = []
        held = self._held
        self._queue.clear()
        self._done.clear()
        self._replaced.clear()
        while held:
            sid, packed = held.popitem()
            out.append(self._row(sid, packed))
        out.reverse()
        return out

    # -- reading -----------------------------------------------------------

    def _take(self, rec, whole, service, depth):
        c = rec.__class__
        if c is dict:
            got = {}
            _collect(rec, got)
            if not self._span(got, whole, service):
                self._unwrap(rec, got, whole, service, depth)
        elif c is list and depth < 6:
            for item in rec:
                self._take(item, whole, service, depth + 1)
        elif c is str and depth < 6 and rec.lstrip()[:1] in ("{", "["):
            values, whole = _parse(rec)
            for value in values:
                self._take(value, whole, service, depth + 1)

    def _unwrap(self, rec, got, whole, service, depth):
        """Looks for spans inside an envelope: an OTLP export, a batch, a log driver's line."""
        if depth >= 6 or "log" in got:
            return
        service = _nested_service(got) or service
        for key, v in rec.items():
            if v.__class__ in (dict, list, str) and _norm(key) in _WRAPPERS:
                self._take(v, whole, service, depth + 1)

    def _span(self, got, whole, service):
        """Reads 1 record. False when it holds no span id of its own."""
        for slot in ("ctx", "span"):
            v = got.get(slot)
            if v.__class__ is dict and "low" not in v and "0" not in v and v.get("data").__class__ is not list:
                got[slot] = None
                _collect(v, got)
                if slot == "span" and got.get("span") is None:
                    got["span"] = got.get("id")
        get = got.get
        raw_span, raw_trace = get("span"), get("trace")
        if raw_span is None:
            if raw_trace is None and get("trace_lo") is None:
                return False
            raw_span = get("id")
            if raw_span is None:
                return False
        siblings = (raw_trace, get("parent"), raw_span)
        sid = _id(raw_span, 16, siblings)
        if sid is None:
            return False
        if not self._is_span(got):
            return True

        for slot in ("attrs", "tags", "meta"):
            if get(slot):
                try:
                    _read_attrs(got[slot], got)
                except ValueError:  # a bag of JSON text cut short
                    pass
        if get("http").__class__ is dict:  # AWS X-Ray, Elastic APM
            _read_attrs(got["http"], got, "http")
        self._annotations(got)
        if self._is_health_check(got):
            self._held.pop(sid, None)
            self._done.add(sid)
            return True
        if sid in self._done:
            return True

        library = get("library")
        if library.__class__ is dict:
            library = library.get("name")
        library = library if library.__class__ is str else ""
        census, grpc_codes = self._library_traits(library)

        kind = _kind(get("kind"), census)
        if kind == _UNSTATED:
            kind = _kind(get("@kind"), census)
            if kind == _UNSTATED:
                kind = get("annotation_kind") or (SERVER if get("shared") is True else INTERNAL)

        start, end, dur = self._times(got, library)
        name = _service(get("service")) or _nested_service(got) or service
        packed = _pack(
            self._trace(got, siblings),
            start,
            dur,
            self._service_id(name),
            (RANK_SERVER if kind == SERVER else 0)
            | (RANK_ENDED if dur or (dur is None and end is not None) else 0)  # 0 may be a placeholder
            | (RANK_WHOLE if whole else 0),
            kind,
            self._error(got, kind, grpc_codes),
        )
        self._store(sid, packed, end)
        return True

    @staticmethod
    def _is_span(got):
        t = got.get("type")
        if t.__class__ is str:
            t = _norm(t)
            if t in _NOT_SPANS:
                return False
        k = got.get("kind")
        if k.__class__ is str and _norm(k) in _NOT_SPANS:
            return False
        timed = "end" in got or any(d in got for d in ("dur", "dur_ms", "dur_us", "dur_ns", "dur_s"))
        if "log" in got or "msg" in got:  # a log line about a span carries its ids too
            return "start" in got and (timed or "kind" in got)
        if "start" in got or "start2" in got:
            return True
        named = "kind" in got or "name" in got or "parent" in got
        if "ts" in got:
            # A logger has a name too, so a name and a time alone are no span.
            return timed or any(x in got for x in ("kind", "parent", "local", "annos", "library", "tags"))
        return named and (timed or "annos" in got)

    @staticmethod
    def _annotations(got):
        """Zipkin 1 states kind, start and end as marks: sr and ss, or cs and cr."""
        annos = got.get("annos")
        if annos.__class__ is not list:
            return
        marks = {}
        for a in annos:
            if a.__class__ is dict:
                v = a.get("value")
                if v.__class__ is str and v in _ANNOTATION_KIND:
                    marks.setdefault(v, a)
        for first, last in (("sr", "ss"), ("cs", "cr"), ("mr", ""), ("ms", "")):
            a, b = marks.get(first), marks.get(last)
            if a is None and b is None:
                continue
            got["annotation_kind"] = _ANNOTATION_KIND[first if a else last]
            if first == "sr" and "cs" in marks:  # both sides in 1 record: the server's times
                got["start"], got["end"], got["ts"], got["dur"] = None, None, None, None
            if a and got.get("start") is None and got.get("ts") is None:
                got["start"] = a.get("timestamp")
            if b and got.get("end") is None and got.get("dur") is None:
                got["end"] = b.get("timestamp")
            endpoint = (a or b).get("endpoint")
            if endpoint.__class__ is dict and got.get("local") is None:
                got["local"] = endpoint
            return

    @staticmethod
    def _is_health_check(got):
        if got.get("health"):
            return True
        for slot in ("name", "resource", "@path"):
            v = got.get(slot)
            if v.__class__ is str and _is_health(v):
                return True
        v = got.get("@ua")
        return v.__class__ is str and _PROBE_AGENT.search(v) is not None

    def _library_traits(self, library):
        traits = self._library.get(library)
        if traits is None:
            t = library.strip().lower()
            census = t.startswith("opencensus")
            traits = census, census or re.match(r"opentelemetry\S*\s+v?0\.", t) is not None
            if len(self._library) < _CACHE_MAX:
                self._library[library] = traits
        return traits

    def _times(self, got, library):
        """(start ns, end ns, duration us), each None when the record does not say."""
        get = got.get
        start, unit = _instant(get("start"))
        if start is None:
            start, unit = _instant(get("start2"))
            if start is None:
                start, unit = _instant(get("ts"))
        end, end_unit = _instant(get("end"))
        if unit <= 0 < end_unit or not unit:
            unit = end_unit
        if unit > 0:
            if library not in self._tick and len(self._tick) < _CACHE_MAX:
                self._tick[library] = unit
        else:
            unit = self._tick.get(library, unit)
        watch = None
        for slot, tick in (("dur", unit), ("dur_ns", 1), ("dur_us", NS_US), ("dur_ms", NS_MS), ("dur_s", NS_S)):
            v = get(slot)
            if v is not None:
                watch = _duration(v, tick)
                if watch is not None:
                    break
        dur = _micros(end - start) if start is not None and end is not None else None
        if dur is None or (dur == 0 and watch):
            dur = watch
        if start is None and end is not None and dur is not None:
            start = end - dur * 1_000
        return start, end, dur

    @staticmethod
    def _trace(got, siblings):
        raw = got.get("trace")
        trace = _id(raw, 32, siblings) if raw is not None else None
        if trace is None:
            low = _id(got.get("trace_lo"), 32, siblings)
            if low is None:
                return 0
            trace = low
        if trace < _TWO64:  # the upper half in a field of its own
            high = _id(got.get("trace_hi"), 16, siblings)
            if high is None:
                tid = got.get("@tid")
                high = int(tid, 16) if tid.__class__ is str and len(tid) == 16 and _HEX.fullmatch(tid) else None
            if high is not None:
                trace |= high << 64
        return trace

    def _service_id(self, name):
        if name is None:
            return 0
        i = self._service_ids.get(name)
        if i is None:
            i = len(self._services)
            if i > _M16:
                return 0
            self._services.append(name)
            self._service_ids[name] = i
        return i

    @staticmethod
    def _error(got, kind, grpc_codes):
        get = got.get
        status = get("status")
        failed, fine, hidden = _status_mark(get("@anystatus") if status is None else status, grpc_codes)
        http = _http_status(get("@http")) or _http_status(get("@anystatus")) or hidden
        if http:
            return http >= 500 or (http >= 400 and kind == CLIENT)
        if failed:
            return True
        if fine:
            return False
        if _status_mark(get("@status"), False)[0]:
            return True
        if _error_flag(get("error"), False) or _error_flag(get("fault"), False):
            return True
        if _error_flag(get("@error"), "error_tag" in got):
            return True
        outcome = get("outcome")
        if outcome.__class__ is str:
            return _norm(outcome) in _STATUS_BAD
        # A library with no mark at all still names what went wrong.
        unmarked = not ("status" in got or "error" in got or "@error" in got or "@status" in got)
        return unmarked and _error_flag(get("@errx"), False)

    # -- state -------------------------------------------------------------

    def _store(self, sid, new, end):
        held = self._held
        old = held.get(sid)
        if old is None:
            held[sid] = new
            self._queue.append(sid)
            return
        if new == old:
            return
        new_rank, old_rank = (new >> _RANK_AT) & 7, (old >> _RANK_AT) & 7
        if new_rank < old_rank:
            if (new_rank ^ old_rank) & RANK_SERVER == 0:
                held[sid] = self._fill(old, new, None)
            return
        if new_rank == old_rank and new_rank & RANK_ENDED:
            if self._replaced.get(sid) == new:  # a retry of the report already replaced
                return
            self._replaced[sid] = old
        if (new_rank ^ old_rank) & RANK_SERVER == 0:
            new = self._fill(new, old, end)
        held[sid] = new

    @staticmethod
    def _fill(row, other, end):
        """row, with what it does not say taken from another report of the same side."""
        if not row >> _TRACE_AT:
            row |= (other >> _TRACE_AT) << _TRACE_AT
        if not (row >> _SERVICE_AT) & _M16:
            row |= ((other >> _SERVICE_AT) & _M16) << _SERVICE_AT
        if not (row >> _RANK_AT) & RANK_ENDED and not (row >> _DUR_AT) & _M44:
            row |= ((other >> _DUR_AT) & _M44) << _DUR_AT
        if not (row >> _START_AT) & _M64:
            start = (other >> _START_AT) & _M64
            row |= start << _START_AT
            if start and end is not None and not (row >> _DUR_AT) & _M44:
                dur = _micros(end - start + 1)
                if dur is not None:
                    row |= (dur + 1) << _DUR_AT
        return row

    def _evict(self):
        out = []
        queue, held = self._queue, self._held
        for _ in range(8):
            if len(queue) <= WINDOW:
                break
            sid = queue.popleft()
            packed = held.get(sid)
            # A span still running stays held until its end is reported or the stream ends.
            if packed is None or not (packed >> _RANK_AT) & RANK_ENDED:
                continue
            del held[sid]
            self._replaced.pop(sid, None)
            self._done.add(sid)
            out.append(self._row(sid, packed))
        return out

    def _row(self, sid, packed):
        trace = packed >> _TRACE_AT
        start = (packed >> _START_AT) & _M64
        dur = (packed >> _DUR_AT) & _M44
        started_at = None
        if start:
            second = (start - 1) // NS_S
            started_at = self._seconds.get(second)
            if started_at is None:
                if len(self._seconds) >= 200_000:
                    self._seconds.clear()
                started_at = datetime.fromtimestamp(second, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                self._seconds[second] = started_at
        return {
            "span_id": "%016x" % sid,
            "trace_id": "%032x" % trace if trace else None,
            "service": self._services[(packed >> _SERVICE_AT) & _M16],
            "kind": _KIND_NAMES[(packed >> 1) & 7],
            "started_at": started_at,
            "duration_ms": "%d.%03d" % divmod(dur - 1, 1_000) if dur else None,
            "error": bool(packed & 1),
        }
