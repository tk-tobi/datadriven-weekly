from collections import deque
import datetime
import json
import re

NON_MOC_TYPES = {
    "MTC",
    "MT",
    "MTCALL",
    "TERMINATING",
    "TERM",
    "INBOUND",
    "INCOMING",
    "IN",
    "TCDR",
    "SMS",
    "SMO",
    "SMT",
    "SMSMO",
    "SMSMT",
    "MMS",
    "USSD",
    "DATA",
    "GPRS",
    "PDP",
    "LTEDATA",
    "SGW",
    "PGW",
    "PACKET",
    "ROAM",
    "ROAMING",
    "MSR",
    "VLR",
    "HLR",
    "LOC",
    "LOCUPD",
    "LOCATIONUPDATE",
    "LU",
    "ATTACH",
    "DETACH",
    "HANDOVER",
    "HO",
    "CFW",
    "CF",
    "FWD",
    "FORWARD",
    "CALLFORWARD",
    "CALLFORWARDING",
    "REDIRECT",
    "DIVERT",
    "TRANSIT",
    "TANDEM",
    "TRUNK",
    "INTERCONNECT",
    "IXC",
    "RELAY",
    "PASSTHROUGH",
    "SUP",
    "SS",
    "SUPP",
    "SUPPLEMENTARY",
    "FEATURE",
    "FACILITY",
    "REGISTER",
    "REGISTRATION",
    "REG",
    "OPTIONS",
    "SUBSCRIBE",
    "NOTIFY",
    "PUBLISH",
    "MESSAGE",
    "HEARTBEAT",
    "KEEPALIVE",
    "PING",
    "PROBE",
    "STATUS",
    "HEALTH",
    "ALARM",
    "ALERT",
    "FAULT",
    "ERROR",
    "DIAG",
    "DIAGNOSTIC",
    "AUDIT",
    "TEST",
    "TESTCALL",
    "LOOPBACK",
    "HEADER",
    "FILEHEADER",
    "TRAILER",
    "FILETRAILER",
    "SUMMARY",
    "BATCH",
    "CHECKPOINT",
    "SYNC",
    "BOOT",
    "REBOOT",
    "RESTART",
    "STARTUP",
    "SHUTDOWN",
    "BILLING",
    "METERING",
    "STAT",
    "STATS",
    "METRIC",
    "METRICS",
}

MOC_TYPES = {
    "MOC",
    "MO",
    "MOCALL",
    "MOCCALL",
    "ORIG",
    "ORIGINATING",
    "OUTBOUND",
    "OUTGOING",
    "OUT",
    "VOICEMO",
    "VOICEOUT",
    "CALLORIG",
    "OCDR",
    "SCDR",
    "CALL",
    "VOICE",
    "CDR",
    "SIP",
    "INVITE",
    "SIPINVITE",
}

NON_PHONE_WORDS = {
    "ANONYMOUS",
    "RESTRICTED",
    "UNAVAILABLE",
    "UNKNOWN",
    "PRIVATE",
    "WITHHELD",
    "BLOCKED",
    "HIDDEN",
    "CONFIDENTIAL",
    "NONE",
    "NULL",
    "NIL",
    "NA",
    "N/A",
    "TBD",
    "UNSET",
    "EMPTY",
    "MISSING",
    "OPERATOR",
    "VOICEMAIL",
    "VM",
    "EMERGENCY",
    "SOS",
    "INFO",
    "DIRECTORY",
    "TEST",
    "SYSTEM",
    "INTERNAL",
    "TRUNK",
    "PBX",
    "AUTO",
    "IVR",
    "QUEUE",
    "RINGGROUP",
    "CONFERENCE",
    "PAGING",
    "INTERCOM",
    "PARK",
    "PICKUP",
    "DEFAULT",
    "REDACTED",
    "MASKED",
}

N11_CODES = {"211", "311", "411", "511", "611", "711", "811", "911"}

SERVICE_CODES = N11_CODES | {
    "0",
    "00",
    "000",
    "111",
    "112",
    "119",
    "123",
    "933",
    "988",
    "999",
    "1211",
    "1311",
    "1411",
    "1511",
    "1611",
    "1711",
    "1811",
    "1911",
    "1933",
    "1988",
}

CAUSE_NAME_MAP = {
    "NORMAL_CLEARING": 16,
    "NORMALCLEARING": 16,
    "NORMAL": 16,
    "NORMAL_CALL_CLEARING": 16,
    "USER_BUSY": 17,
    "USERBUSY": 17,
    "BUSY": 17,
    "BUSY_HERE": 17,
    "BUSY_EVERYWHERE": 17,
    "NO_USER_RESPONDING": 18,
    "NOUSERRESPONDING": 18,
    "NO_RESPONSE": 18,
    "TEMPORARILY_UNAVAILABLE": 18,
    "NO_ANSWER": 19,
    "NOANSWER": 19,
    "NO_ANSWER_FROM_USER": 19,
    "USER_ALERTING_NO_ANSWER": 19,
    "ALERTING_NO_ANSWER": 19,
    "RING_NO_ANSWER": 19,
    "UNALLOCATED_NUMBER": 1,
    "UNASSIGNED_NUMBER": 1,
    "NO_ROUTE": 3,
    "NO_ROUTE_TO_DESTINATION": 3,
    "CALL_REJECTED": 21,
    "DECLINED": 21,
    "DECLINE": 21,
    "NUMBER_CHANGED": 22,
    "DESTINATION_OUT_OF_ORDER": 27,
    "INVALID_NUMBER_FORMAT": 28,
    "ADDRESS_INCOMPLETE": 28,
    "FACILITY_REJECTED": 29,
    "NORMAL_UNSPECIFIED": 31,
    "NO_CIRCUIT_AVAILABLE": 34,
    "NO_CIRCUIT_CHANNEL_AVAILABLE": 34,
    "NETWORK_OUT_OF_ORDER": 38,
    "TEMPORARY_FAILURE": 41,
    "SWITCH_CONGESTION": 42,
    "SWITCHING_EQUIPMENT_CONGESTION": 42,
    "RESOURCE_UNAVAILABLE": 47,
    "FACILITY_NOT_SUBSCRIBED": 50,
    "INCOMING_CALLS_BARRED": 55,
    "BEARER_CAPABILITY_NOT_AUTHORIZED": 57,
    "BEARER_CAPABILITY_NOT_AVAILABLE": 58,
    "SERVICE_NOT_AVAILABLE": 63,
    "BEARER_CAPABILITY_NOT_IMPLEMENTED": 65,
    "FACILITY_NOT_IMPLEMENTED": 69,
    "INVALID_CALL_REFERENCE": 81,
    "INCOMPATIBLE_DESTINATION": 88,
    "MANDATORY_IE_MISSING": 96,
    "MESSAGE_TYPE_NON_EXISTENT": 97,
    "RECOVERY_ON_TIMER_EXPIRY": 102,
    "TIMER_EXPIRY": 102,
    "REQUEST_TIMEOUT": 19,
    "TIMEOUT": 19,
    "ORIGINATOR_CANCEL": 16,
    "REQUEST_TERMINATED": 16,
    "CANCELED": 16,
    "CANCELLED": 16,
    "PROTOCOL_ERROR": 111,
    "INTERWORKING": 127,
}

SIP_TO_Q850 = {
    200: 16,
    404: 1,
    408: 19,
    410: 22,
    480: 18,
    484: 28,
    486: 17,
    487: 16,
    500: 41,
    502: 38,
    503: 34,
    504: 102,
    600: 17,
    603: 21,
    604: 1,
}

ISO_RE = re.compile(
    r"^(\d{4})[-/](\d{2})[-/](\d{2})[T\s](\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?\s*(?:Z|([+-]\d{2}):?(\d{2})|([+-]\d{2}))?$",
    re.I,
)
COMPACT_YY_RE = re.compile(
    r"^(\d{2})(\d{2})(\d{2})[T\s]?(\d{2})(\d{2})(\d{2})(?:\.(\d+))?\s*(?:Z|([+-]\d{2}):?(\d{2})|([+-]\d{2}))?$",
    re.I,
)
COMPACT_YYYY_RE = re.compile(
    r"^(\d{4})(\d{2})(\d{2})[T\s]?(\d{2})(\d{2})(\d{2})(?:\.(\d+))?\s*(?:Z|([+-]\d{2}):?(\d{2})|([+-]\d{2}))?$",
    re.I,
)

M52 = (1 << 52) - 1
M33 = (1 << 33) - 1
M24 = (1 << 24) - 1
M12 = (1 << 12) - 1


def pack_state(cr_i, ce_i, c_ts, r_ts, dur_s, cause):
    try:
        v = (cr_i or 0) & M52
        v |= ((ce_i or 0) & M52) << 52
        v |= ((c_ts or 0) & M33) << 104
        v |= ((r_ts or 0) & M33) << 137
        v |= (((dur_s + 1) if dur_s is not None else 0) & M24) << 170
        v |= (((cause + 1) if (cause is not None and cause >= 0) else 0) & M12) << 194
        return v
    except Exception:
        return 0


def unpack_state(v):
    try:
        cr_i = v & M52
        ce_i = (v >> 52) & M52
        c_ts = (v >> 104) & M33
        r_ts = (v >> 137) & M33
        d_raw = (v >> 170) & M24
        c_raw = (v >> 194) & M12
        return (
            cr_i if cr_i else None,
            ce_i if ce_i else None,
            c_ts if c_ts else None,
            r_ts if r_ts else None,
            (d_raw - 1) if d_raw else None,
            (c_raw - 1) if c_raw else None,
        )
    except Exception:
        return (None, None, None, None, None, None)


def build_row(call_id, v):
    try:
        cr_i, ce_i, min_c, max_r, dur_s, cause = unpack_state(v)
        connected = min_c is not None
        if connected and max_r is not None and max_r < min_c:
            talk_s = dur_s if dur_s is not None else None
        elif connected and max_r is not None:
            talk_s = int(max_r - min_c)
        elif connected and dur_s is not None:
            talk_s = int(dur_s)
        elif not connected:
            talk_s = 0
        else:
            talk_s = None

        if connected:
            outcome = "completed"
        elif cause == 17:
            outcome = "busy"
        elif cause in (16, 18, 19):
            outcome = "missed"
        else:
            outcome = "failed"

        return {
            "call_id": call_id,
            "caller": f"+{cr_i}" if cr_i else None,
            "callee": f"+{ce_i}" if ce_i else None,
            "connected_at": format_utc(min_c) if connected else None,
            "talk_s": talk_s,
            "outcome": outcome,
        }
    except Exception:
        return None


def parse_timestamp(val):
    try:
        if val is None or isinstance(val, bool):
            return None
        if isinstance(val, (int, float)):
            ts = float(val)
            if ts <= 0:
                return None
            if ts > 1e14:
                ts /= 1e6
            elif ts > 1e11:
                ts /= 1e3
            if ts < 946684800 or ts > 4102444800:
                return None
            return int(ts)
        if not isinstance(val, str):
            return None
        s = val.strip()
        if not s or s.upper() in ("NULL", "NONE", "N/A", "NA", "0", "-", "NEVER", "TBD", "FALSE"):
            return None
        if s.upper().endswith(" UTC") or s.upper().endswith(" GMT"):
            s = s[:-4].strip() + "Z"
        elif s.upper().endswith("UTC") or s.upper().endswith("GMT"):
            s = s[:-3].strip() + "Z"

        for rx, is_yy in ((ISO_RE, False), (COMPACT_YY_RE, True), (COMPACT_YYYY_RE, False)):
            m = rx.match(s)
            if m:
                yr_s, mo, dy, hr, mn, sc, _frac, oh, om, oh_only = m.groups()
                yr = (2000 + int(yr_s)) if is_yy else int(yr_s)
                if yr < 2000 or yr > 2100:
                    return None
                dt = datetime.datetime(
                    yr, int(mo), int(dy), int(hr), int(mn), int(sc), tzinfo=datetime.timezone.utc
                )
                if oh and om:
                    sign = -1 if oh.startswith("-") else 1
                    offset_s = sign * (abs(int(oh)) * 3600 + int(om) * 60)
                    dt -= datetime.timedelta(seconds=offset_s)
                elif oh_only:
                    sign = -1 if oh_only.startswith("-") else 1
                    offset_s = sign * (abs(int(oh_only)) * 3600)
                    dt -= datetime.timedelta(seconds=offset_s)
                ts = int(dt.timestamp())
                if ts < 946684800 or ts > 4102444800:
                    return None
                return ts

        if re.match(r"^\d+(\.\d+)?$", s):
            return parse_timestamp(float(s))
        return None
    except Exception:
        return None


def format_utc(ts):
    try:
        if ts is None:
            return None
        dt = datetime.datetime.fromtimestamp(int(ts), tz=datetime.timezone.utc)
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return None


def clean_phone_int(val):
    try:
        if val is None or isinstance(val, bool):
            return None
        if isinstance(val, int):
            s = str(val)
        elif isinstance(val, float):
            if val != int(val):
                return None
            s = str(int(val))
        elif isinstance(val, dict):
            for k in ("number", "e164", "uri", "user", "phone", "address", "digits", "value", "id"):
                if k in val and val.get(k) is not None:
                    return clean_phone_int(val.get(k))
            return None
        elif isinstance(val, str):
            s = val.strip()
        else:
            return None

        if not s:
            return None

        if "<" in s and ">" in s:
            m_angle = re.search(r"<([^>]+)>", s)
            if m_angle:
                s = m_angle.group(1).strip()

        if ":" in s:
            s = re.sub(r"^(?:sips?|tel|phone|callto|h323):", "", s, flags=re.I).strip()

        if "@" in s:
            s = s.split("@", 1)[0].strip()
        if ";" in s:
            s = s.split(";", 1)[0].strip()
        if "?" in s:
            s = s.split("?", 1)[0].strip()

        s = re.sub(r"(?:[\s,/-]*(?:ext(?:ension)?\.?|x)\s*\d+)\s*$", "", s, flags=re.I).strip()

        upper_word = re.sub(r"[^A-Z0-9/]", "", s.upper())
        if not upper_word or upper_word in NON_PHONE_WORDS or upper_word in SERVICE_CODES:
            return None

        s_nopause = re.sub(r"^([89])[pwPW]+", r"\1,", s)
        if re.search(r"[A-Za-z]", s_nopause):
            return None
        s = s_nopause

        if "*" in s or "#" in s:
            m_star = re.match(r"^(?:\*(?:67|82|31|65|70)|#31#|\*31#)[\s.\-(),]*([+\d].*)$", s)
            if m_star:
                s = m_star.group(1).strip()
            else:
                return None

        has_plus = s.startswith("+")

        if not has_plus and len(s) > 1 and s[0] in ("8", "9"):
            m_pbx = re.match(r"^[89]\s*[,/]\s*(.+)$", s)
            if m_pbx:
                s = m_pbx.group(1).strip()
                has_plus = s.startswith("+")
            else:
                m_pbx2 = re.match(r"^[89][\s.\-]+(1[\s.\-(]*[2-9]\d{2}[\s.\-)]*\d{3}[\s.\-]*\d{4}|011.+|00.+|\+.+)$", s)
                if m_pbx2:
                    s = m_pbx2.group(1).strip()
                    has_plus = s.startswith("+")
                else:
                    m_pbx3 = re.match(r"^[89][\s.\-]+(\(?[2-9]\d{2}\)?[\s.\-]*\d{3}[\s.\-]*\d{4})$", s)
                    if m_pbx3:
                        s = m_pbx3.group(1).strip()

        digits = re.sub(r"\D", "", s)
        if not digits or digits in SERVICE_CODES:
            return None

        if not has_plus and len(digits) >= 12 and (digits.startswith("9011") or digits.startswith("8011")):
            digits = digits[4:]
            has_plus = True

        if digits.startswith("011"):
            digits = digits[3:]
            has_plus = True
        elif digits.startswith("00"):
            digits = digits[2:]
            has_plus = True

        if not digits or digits in SERVICE_CODES:
            return None

        n_dig = len(digits)
        if n_dig < 8 or n_dig > 15:
            return None
        if not has_plus and n_dig < 10:
            return None

        if n_dig == 10 and not has_plus:
            if digits[0] in ("0", "1") or digits[:3] in N11_CODES:
                return None
            digits = "1" + digits
            n_dig = 11

        if digits.startswith("1"):
            if n_dig != 11:
                return None
            if digits[1] in ("0", "1") or digits[1:4] in N11_CODES:
                return None

        if digits[0] == "0":
            return None

        return int(digits)
    except Exception:
        return None


def parse_cause(val):
    try:
        if val is None or isinstance(val, bool):
            return None
        if isinstance(val, (int, float)):
            c = int(val)
            return SIP_TO_Q850.get(c, c)
        if isinstance(val, dict):
            for k in ("q850", "q850_cause", "cause", "code", "cause_code", "id", "value", "sip", "sip_code"):
                if k in val and val.get(k) is not None:
                    res = parse_cause(val.get(k))
                    if res is not None:
                        return res
            return None
        if not isinstance(val, str):
            return None
        s = val.strip()
        if not s or s.upper() in ("NULL", "NONE", "N/A", "NA", "-"):
            return None

        if re.match(r"^-?\d+$", s):
            c = int(s)
            return SIP_TO_Q850.get(c, c)

        m = re.search(r"(?:cause|q\.?850|code)\s*[:=]\s*(\d+)", s, re.I)
        if m:
            c = int(m.group(1))
            return SIP_TO_Q850.get(c, c)

        norm = re.sub(r"[^A-Z0-9]+", "_", s.upper()).strip("_")
        if norm in CAUSE_NAME_MAP:
            return CAUSE_NAME_MAP[norm]

        m2 = re.search(r"\b(\d{1,3})\b", s)
        if m2:
            c = int(m2.group(1))
            return SIP_TO_Q850.get(c, c)

        for k, v in CAUSE_NAME_MAP.items():
            if k in norm:
                return v
        return None
    except Exception:
        return None


def get_first(d, keys):
    try:
        for k in keys:
            if k in d and d.get(k) is not None:
                v = d.get(k)
                if not (isinstance(v, str) and not v.strip()):
                    return v
        return None
    except Exception:
        return None


def flatten_record(obj):
    try:
        if not isinstance(obj, dict):
            return None
        flat = {}
        for k, v in obj.items():
            if isinstance(v, dict) and k.lower() not in ("cause", "release_cause", "caller", "callee"):
                for sk, sv in v.items():
                    if sk not in flat or flat.get(sk) is None:
                        flat[sk] = sv
                    comb = f"{k}_{sk}"
                    if comb not in flat or flat.get(comb) is None:
                        flat[comb] = sv
        for k, v in obj.items():
            flat[k] = v
        lower_map = {}
        for k, v in flat.items():
            lk = str(k).strip().lower().replace("-", "_")
            if lk not in lower_map or lower_map.get(lk) is None:
                lower_map[lk] = v
        return lower_map
    except Exception:
        return None


class Handler:
    def __init__(self):
        self.held = {}
        self.pinned = set()
        self.emitted = set()
        self.q = deque()

    def process(self, raw: str) -> list[dict]:
        try:
            if not raw or not isinstance(raw, str):
                return []
            line = raw.strip()
            if not line:
                return []
            if line.startswith("\ufeff"):
                line = line.lstrip("\ufeff").strip()

            try:
                obj = json.loads(line)
            except Exception:
                m = re.search(r"\{.*\}", line)
                if not m:
                    return []
                obj = json.loads(m.group(0))

            if isinstance(obj, str):
                obj = json.loads(obj)
            if not isinstance(obj, dict):
                return []

            if "call_id" in obj and not any(isinstance(v, dict) for v in obj.values()):
                rec = obj
            else:
                rec = flatten_record(obj)
                if not rec:
                    return []

            rtype = rec.get("record_type")
            if rtype is None:
                rtype = get_first(
                    rec,
                    (
                        "recordtype",
                        "cdr_type",
                        "cdrtype",
                        "call_type",
                        "calltype",
                        "type",
                        "event_type",
                        "eventtype",
                        "service_type",
                        "servicetype",
                        "event",
                    ),
                )
            if rtype is not None and isinstance(rtype, str):
                if rtype != "MOC":
                    rt_norm = re.sub(r"[^A-Z0-9]", "", rtype.upper())
                    if rt_norm in NON_MOC_TYPES:
                        return []
                    if rt_norm and rt_norm not in MOC_TYPES:
                        for bad in (
                            "MTC",
                            "SMS",
                            "MMS",
                            "DATA",
                            "ROAM",
                            "CFW",
                            "FWD",
                            "TRANSIT",
                            "HEARTBEAT",
                            "ALARM",
                            "TEST",
                            "REG",
                            "LOC",
                            "HANDOVER",
                            "SUP",
                        ):
                            if bad in rt_norm:
                                return []

            direction = rec.get("direction") or get_first(
                rec, ("call_direction", "calldirection", "dir", "leg", "call_leg")
            )
            if direction is not None and isinstance(direction, str):
                d_norm = re.sub(r"[^A-Z0-9]", "", direction.upper())
                if d_norm in (
                    "INBOUND",
                    "INCOMING",
                    "IN",
                    "MT",
                    "MTC",
                    "TERMINATING",
                    "TERM",
                    "TRANSIT",
                    "TANDEM",
                    "INTERNAL",
                    "FORWARD",
                    "CFW",
                ):
                    return []

            raw_cid = rec.get("call_id")
            if raw_cid is None:
                raw_cid = get_first(
                    rec,
                    (
                        "callid",
                        "id",
                        "cdr_id",
                        "cdrid",
                        "session_id",
                        "sessionid",
                        "call_ref",
                        "callref",
                        "call_reference",
                        "record_id",
                        "uid",
                        "uuid",
                    ),
                )
            if raw_cid is None or isinstance(raw_cid, (bool, dict, list)):
                return []
            call_id = str(raw_cid).strip()
            if not call_id or call_id.upper() in ("NULL", "NONE", "N/A", "NA"):
                return []

            h_cid = hash(call_id)
            if h_cid in self.emitted:
                return []

            raw_caller = rec.get("caller")
            if raw_caller is None:
                raw_caller = get_first(
                    rec,
                    (
                        "calling_party",
                        "callingparty",
                        "caller_id",
                        "callerid",
                        "calling_number",
                        "callingnumber",
                        "a_number",
                        "anumber",
                        "a_party",
                        "aparty",
                        "from",
                        "from_number",
                        "orig_number",
                        "orignumber",
                        "originator",
                        "orig",
                        "ani",
                        "cgpn",
                        "src",
                        "source",
                        "msisdn",
                    ),
                )
            raw_callee = rec.get("callee")
            if raw_callee is None:
                raw_callee = get_first(
                    rec,
                    (
                        "called_party",
                        "calledparty",
                        "callee_id",
                        "calleeid",
                        "called_number",
                        "callednumber",
                        "dialed_number",
                        "dialednumber",
                        "dialed",
                        "b_number",
                        "bnumber",
                        "b_party",
                        "bparty",
                        "to",
                        "to_number",
                        "dest_number",
                        "destnumber",
                        "destination",
                        "dest",
                        "dnis",
                        "cdpn",
                        "dst",
                        "target",
                    ),
                )

            cr_i = clean_phone_int(raw_caller)
            ce_i = clean_phone_int(raw_callee)

            raw_setup = rec.get("setup_time")
            if raw_setup is None:
                raw_setup = get_first(
                    rec,
                    (
                        "setuptime",
                        "setup_at",
                        "setupat",
                        "setup",
                        "start_time",
                        "starttime",
                        "started_at",
                        "startedat",
                        "seizure_time",
                        "invite_time",
                        "init_time",
                        "created_at",
                    ),
                )
            raw_connect = rec.get("connect_time")
            if raw_connect is None and "connect_time" not in rec:
                raw_connect = get_first(
                    rec,
                    (
                        "connecttime",
                        "connected_at",
                        "connectedat",
                        "connect",
                        "answer_time",
                        "answertime",
                        "answered_at",
                        "answeredat",
                        "answer",
                        "pickup_time",
                        "pickuptime",
                    ),
                )
            raw_release = rec.get("release_time")
            if raw_release is None:
                raw_release = get_first(
                    rec,
                    (
                        "releasetime",
                        "released_at",
                        "releasedat",
                        "release",
                        "end_time",
                        "endtime",
                        "ended_at",
                        "endedat",
                        "disconnect_time",
                        "disconnecttime",
                        "disconnected_at",
                        "hangup_time",
                        "termination_time",
                        "bye_time",
                    ),
                )

            setup_ts = parse_timestamp(raw_setup)
            connect_ts = parse_timestamp(raw_connect)
            release_ts = parse_timestamp(raw_release)

            raw_dur = get_first(
                rec,
                (
                    "talk_s",
                    "talks",
                    "talk_time",
                    "talktime",
                    "duration",
                    "duration_s",
                    "durations",
                    "call_duration",
                    "billable_seconds",
                    "bill_sec",
                    "billsec",
                ),
            )
            dur_s = None
            if raw_dur is not None and not isinstance(raw_dur, bool):
                try:
                    d_val = int(round(float(raw_dur)))
                    if d_val >= 0:
                        dur_s = d_val
                except Exception:
                    pass

            raw_cause = rec.get("cause")
            if raw_cause is None:
                raw_cause = get_first(
                    rec,
                    (
                        "release_cause",
                        "releasecause",
                        "q850_cause",
                        "q850cause",
                        "q850",
                        "cause_code",
                        "causecode",
                        "disconnect_cause",
                        "disconnectcause",
                        "term_cause",
                        "termcause",
                        "termination_cause",
                        "reason",
                        "sip_code",
                        "sip_status",
                        "status_code",
                    ),
                )
            cause = parse_cause(raw_cause)

            if (
                raw_caller is None
                and raw_callee is None
                and setup_ts is None
                and connect_ts is None
                and release_ts is None
                and cause is None
                and dur_s is None
            ):
                return []

            is_long_or_partial = False
            if connect_ts is not None and release_ts is None:
                is_long_or_partial = True
            elif connect_ts is not None and release_ts is not None and (release_ts - connect_ts) >= 600:
                is_long_or_partial = True
            elif setup_ts is not None and release_ts is not None and (release_ts - setup_ts) >= 600:
                is_long_or_partial = True
            elif setup_ts is not None and connect_ts is not None and (connect_ts - setup_ts) >= 300:
                is_long_or_partial = True
            elif dur_s is not None and dur_s >= 600:
                is_long_or_partial = True
            elif cause is None or release_ts is None:
                is_long_or_partial = True
            elif any(k in rec for k in ("seq", "sequence", "segment", "part", "partial", "intermediate", "frag")):
                is_long_or_partial = True

            prev_v = self.held.get(call_id)
            if prev_v is None:
                self.held[call_id] = pack_state(cr_i, ce_i, connect_ts, release_ts, dur_s, cause)
                if is_long_or_partial:
                    self.pinned.add(call_id)
                else:
                    self.q.append(call_id)
            else:
                p_cr, p_ce, p_c, p_r, p_dur, p_cause = unpack_state(prev_v)
                n_cr = p_cr if p_cr is not None else cr_i
                n_ce = p_ce if p_ce is not None else ce_i
                if p_c is not None and connect_ts is not None:
                    n_c = p_c if p_c < connect_ts else connect_ts
                else:
                    n_c = p_c if p_c is not None else connect_ts
                if p_r is not None and release_ts is not None:
                    n_r = p_r if p_r > release_ts else release_ts
                else:
                    n_r = p_r if p_r is not None else release_ts
                if p_dur is not None and dur_s is not None:
                    n_dur = p_dur if p_dur > dur_s else dur_s
                else:
                    n_dur = p_dur if p_dur is not None else dur_s
                if cause is not None and (p_cause is None or (release_ts is not None and n_r == release_ts)):
                    n_cause = cause
                else:
                    n_cause = p_cause
                self.held[call_id] = pack_state(n_cr, n_ce, n_c, n_r, n_dur, n_cause)
                if is_long_or_partial:
                    self.pinned.add(call_id)

            out = []
            while len(self.q) > 32:
                old_id = self.q.popleft()
                if old_id in self.pinned:
                    continue
                v = self.held.pop(old_id, None)
                if v is not None:
                    self.emitted.add(hash(old_id))
                    row = build_row(old_id, v)
                    if row is not None:
                        out.append(row)
            return out
        except Exception:
            return []

    def finalize(self) -> list[dict]:
        try:
            self.q.clear()
            self.pinned.clear()
            self.emitted.clear()
            out = []
            while self.held:
                call_id, v = self.held.popitem()
                row = build_row(call_id, v)
                if row is not None:
                    out.append(row)
            out.reverse()
            return out
        except Exception:
            return []
