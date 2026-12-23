"""Week 14 — The Tap: Mobile & Web Event Stream Normalizer."""

from datetime import datetime, timedelta, timezone
import html
import json
import math
import re
import unicodedata

_UTC = timezone.utc
_MAX_WAIT = 7 * 86400  # 604,800s (7-day SDK offline buffer)
_FLUSH_INTERVAL = 25_000
_FLUSH_SAFETY = _MAX_WAIT + 3600
_APPLE_OFFSET = 978_307_200
_MIN_EPOCH = -62_135_596_800.0
_MAX_EPOCH = 253_402_300_799.0

_EVENTS = ("app_open", "screen_view", "search", "sign_up", "sign_in", "sign_out", "add_to_cart", "purchase")
_SIGN_UP, _SIGN_IN, _SIGN_OUT = 3, 4, 5

_EVENT_FAST = {
    "app_open": 0, "App Open": 0, "AppOpen": 0, "appOpen": 0, "app-open": 0,
    "screen_view": 1, "Screen View": 1, "ScreenView": 1, "screenView": 1, "screen-view": 1,
    "search": 2, "Search": 2, "SEARCH": 2,
    "sign_up": 3, "Sign Up": 3, "SignUp": 3, "signUp": 3, "sign-up": 3,
    "sign_in": 4, "Sign In": 4, "SignIn": 4, "signIn": 4, "sign-in": 4,
    "sign_out": 5, "Sign Out": 5, "SignOut": 5, "signOut": 5, "sign-out": 5,
    "add_to_cart": 6, "Add To Cart": 6, "Add to Cart": 6, "AddToCart": 6, "addToCart": 6, "add-to-cart": 6,
    "purchase": 7, "Purchase": 7, "PURCHASE": 7,
}

_EVENT_NORM = {
    # 0: app_open
    "app_open": 0, "appopen": 0, "app_opened": 0, "appopened": 0, "app_launch": 0, "applaunch": 0, "app_launched": 0, "applaunched": 0, "open_app": 0, "openapp": 0,
    # 1: screen_view
    "screen_view": 1, "screenview": 1, "screen_viewed": 1, "screenviewed": 1, "page_view": 1, "pageview": 1, "page_viewed": 1, "pageviewed": 1, "view_screen": 1, "viewscreen": 1, "view_page": 1, "viewpage": 1,
    # 2: search
    "search": 2, "searched": 2, "search_query": 2, "searchquery": 2,
    # 3: sign_up
    "sign_up": 3, "signup": 3, "signed_up": 3, "signedup": 3, "register": 3, "registered": 3, "registration": 3, "user_register": 3, "user_registered": 3, "account_created": 3, "create_account": 3,
    # 4: sign_in
    "sign_in": 4, "signin": 4, "signed_in": 4, "signedin": 4, "login": 4, "log_in": 4, "logged_in": 4, "loggedin": 4, "user_login": 4, "user_signin": 4, "user_sign_in": 4,
    # 5: sign_out
    "sign_out": 5, "signout": 5, "signed_out": 5, "signedout": 5, "logout": 5, "log_out": 5, "logged_out": 5, "loggedout": 5, "user_logout": 5, "user_signout": 5, "user_sign_out": 5,
    # 6: add_to_cart
    "add_to_cart": 6, "addtocart": 6, "added_to_cart": 6, "addedtocart": 6, "add_to_bag": 6, "addtobag": 6, "added_to_bag": 6, "add_to_basket": 6, "addtobasket": 6, "cart_add": 6, "cartadd": 6,
    # 7: purchase
    "purchase": 7, "purchased": 7, "order_completed": 7, "ordercompleted": 7, "order_complete": 7, "ordercomplete": 7, "complete_purchase": 7, "purchase_completed": 7, "purchase_complete": 7,
}

_PLATFORMS = ("ios", "android", "web")
_PLAT_FAST = {"ios": 0, "android": 1, "web": 2}
_PLAT_NORM = {
    "ios": 0, "iphone": 0, "ipad": 0, "ipod": 0, "ipados": 0, "iphoneos": 0, "iphone os": 0, "ipad os": 0, "darwin": 0, "apple": 0,
    "android": 1, "aos": 1, "droid": 1, "androidos": 1, "android os": 1,
    "web": 2, "browser": 2, "desktop": 2, "mweb": 2, "mobileweb": 2, "mobile_web": 2, "mobile-web": 2, "mobile web": 2,
    "pwa": 2, "html": 2, "html5": 2, "js": 2, "javascript": 2, "pixel": 2, "windows": 2, "win": 2, "win32": 2, "win64": 2,
    "macos": 2, "macosx": 2, "mac os": 2, "mac os x": 2, "osx": 2, "os x": 2, "macintel": 2, "macarm64": 2, "macppc": 2,
    "mac68k": 2, "macintosh": 2, "linux": 2, "linux x86_64": 2, "linux i686": 2, "linux aarch64": 2, "linux armv8l": 2,
    "linux armv7l": 2, "freebsd": 2, "openbsd": 2, "sunos": 2, "x11": 2, "cros": 2, "chromeos": 2, "chrome os": 2,
    "safari": 2, "chrome": 2, "firefox": 2, "edge": 2, "opera": 2, "webkit": 2, "mozilla": 2,
}

_NULLS = frozenset({
    "", "null", "none", "nil", "nan", "n/a", "na", "undefined", "undef", "unknown",
    "unset", "missing", "empty", "-", "--", "?", "(null)", "(none)", "<null>", "\\n",
})
_ANON_USERS = _NULLS | frozenset({
    "0", "-1", "0.0", "-0.0", "-1.0", "anonymous", "anon", "guest", "unauthenticated",
    "signed_out", "signed-out", "signedout", "logged_out", "logged-out", "loggedout",
    "not_logged_in", "not-logged-in", "no_user", "no-user", "nouser", "false", "true",
})
_BAD_DEVICES = _NULLS | frozenset({
    "0", "-1", "9774d56d682e549c", "02:00:00:00:00:00", "020000000000", "00:00:00:00:00:00",
    "00000000-0000-0000-0000-000000000000", "00000000-0000-4000-8000-000000000000",
    "00000000-0000-0000-0000-000000000001", "00000000000000000000000000000000", "0000000000000000",
    "ffffffff-ffff-ffff-ffff-ffffffffffff", "ffffffffffffffffffffffffffffffff", "ffffffffffffffff",
    "01234567-89ab-cdef-0123-456789abcdef", "0123456789abcdef0123456789abcdef", "0123456789abcdef",
    "12345678-1234-1234-1234-123456789012", "deadbeef-dead-beef-dead-beefdeadbeef",
    "anonymous", "anon", "guest", "default", "simulator", "emulator", "optout", "opt-out", "opt_out",
    "limit_ad_tracking", "limit-ad-tracking", "att_denied", "att_restricted", "disabled", "limited", "lat",
    "redacted", "unavailable", "unknown_device", "no_device", "no-device", "not_set", "not-set",
    "placeholder", "no-id", "noid", "no_id", "no-cookie", "nocookie", "no_cookie", "cookieless",
    "blocked", "denied", "not_determined", "restricted", "false", "true",
})
_DBG_TRUE = frozenset({
    "true", "1", "1.0", "01", "yes", "y", "t", "on", "enabled", "debug", "dbg", "dev", "development",
    "local", "localhost", "ja", "wahr", "oui", "vrai", "si", "verdadero", "sim", "vero", "да", "真", "はい", "dogru",
})
_DBG_FALSE = frozenset({"false", "0", "no", "n", "f", "off", "", "prod", "production", "release", "live", "null", "none"})
_DEV_ENVS = frozenset({"dev", "development", "debug", "local", "localhost", "simulator", "emulator", "qa", "test", "testing", "staging", "sandbox"})
_NEG_PREFIXES = frozenset({"fail", "failed", "error", "err", "cancel", "canceled", "cancelled", "abandon", "abandoned", "remove", "removed", "delete", "deleted", "invalid", "reject", "rejected"})

_MONTHS = {
    "jan": 1, "january": 1, "janv": 1, "ene": 1, "enero": 1, "gen": 1, "januar": 1,
    "feb": 2, "february": 2, "fev": 2, "fevr": 2, "februar": 2, "febrero": 2, "fevrier": 2,
    "mar": 3, "march": 3, "mars": 3, "marz": 3, "marzo": 3, "mrz": 3,
    "apr": 4, "april": 4, "avr": 4, "avril": 4, "abr": 4, "abril": 4,
    "may": 5, "mai": 5, "mayo": 5, "maio": 5, "mag": 5,
    "jun": 6, "june": 6, "juin": 6, "juni": 6, "junio": 6, "junho": 6, "giu": 6,
    "jul": 7, "july": 7, "juil": 7, "juillet": 7, "juli": 7, "julio": 7, "julho": 7, "lug": 7,
    "aug": 8, "august": 8, "aout": 8, "ago": 8, "agosto": 8,
    "sep": 9, "sept": 9, "september": 9, "set": 9, "septiembre": 9, "setembro": 9,
    "oct": 10, "october": 10, "okt": 10, "oktober": 10, "out": 10, "octubre": 10, "outubro": 10, "ott": 10,
    "nov": 11, "november": 11, "novembre": 11, "noviembre": 11, "novembro": 11,
    "dec": 12, "december": 12, "dez": 12, "dezember": 12, "dic": 12, "diciembre": 12, "decembre": 12, "dezembro": 12,
}
_TZ_OFFSETS = {
    "Z": 0, "UTC": 0, "GMT": 0, "EST": -18000, "EDT": -14400, "CST": -21600, "CDT": -18000,
    "MST": -25200, "MDT": -21600, "PST": -28800, "PDT": -25200, "BST": 3600, "CET": 3600,
    "CEST": 7200, "EET": 7200, "EEST": 10800, "IST": 19800, "ICT": 25200, "WIB": 25200,
    "SGT": 28800, "HKT": 28800, "PHT": 28800, "JST": 32400, "KST": 32400, "AEST": 36000,
    "AEDT": 39600, "BRT": -10800,
}

_RE_PCT = re.compile(r"(?:%[0-9A-Fa-f]{2})+")
_RE_HEX32 = re.compile(r"^[0-9a-f]{32}$")
_RE_UUID_CLEAN = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_RE_UUID_SEP = re.compile(r"[-_\s{}\u2010-\u2015\u2212]")
_RE_CAMEL1 = re.compile(r"([a-z0-9])([A-Z])")
_RE_CAMEL2 = re.compile(r"([A-Z]+)([A-Z][a-z])")
_RE_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_RE_TRAILING_COMMA = re.compile(r",\s*([}\]])")
_RE_VER_3 = re.compile(r"(?:^|[^0-9])(\d{1,5})\.(\d{1,5})\.(\d{1,5})(?:$|[^0-9])")
_RE_VER_2 = re.compile(r"^(\d{1,5})\.(\d{1,5})(?:[^0-9].*)?$")
_RE_VER_2_SEARCH = re.compile(r"(?:^|[^0-9.])(\d{1,5})\.(\d{1,5})(?:$|[^0-9.])")
_RE_GROUPED_INT = re.compile(r"^\d{1,3}(?:[,\.\s\u00a0\u202f']\d{3})+$")
_RE_FLOAT_INT = re.compile(r"^(\d+)\.0+$")
_RE_DEV_TAG = re.compile(r"(?:^|[-_.+(\s])(?:development|debug|dbg|dev|snapshot|local)(?:$|[-_.)+\s\d])", re.I)
_RE_SIMPLE_NUM = re.compile(r"^[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?$")
_RE_ISO = re.compile(
    r"^\s*(?:(R|令和|BE|พ\.ศ\.|ROC|民國)\s*)?(\d{1,4})[-/.年]\s*(\d{1,2})[-/.月]\s*(\d{1,2})[日.]?"
    r"(?:[Tt\s]+(?:(AM|PM|am|pm|a\.m\.|p\.m\.|午前|午後|上午|下午|오전|오후|vorm\.?|nachm\.?|ص|م)\s*)?"
    r"(\d{1,2}):(\d{2})(?::(\d{2})(?:[.,](\d+))?)?"
    r"(?:\s*(AM|PM|am|pm|a\.?\s*m\.?|p\.?\s*m\.?|午前|午後|上午|下午|오전|오후|vorm\.?|nachm\.?|ص|م))?)?"
    r"(?:\s*(Z|z|(?:GMT|UTC)[+-]\d{1,2}(?::?\d{2})?|[A-Z]{2,5}|[+-]\d{2}:?\d{2}|[+-]\d{2}))?\s*$"
)
_RE_CLF = re.compile(
    r"(\d{1,2})[/\s.-]([A-Za-zÀ-ÿ\.]+)[/\s.-](\d{4})[:\sTt]+(\d{1,2}):(\d{2}):(\d{2})"
    r"(?:\.(\d+))?(?:\s*(Z|z|(?:GMT|UTC)[+-]\d{1,2}(?::?\d{2})?|[A-Z]{2,5}|[+-]\d{2}:?\d{2}|[+-]\d{2}))?"
)
_RE_DMY = re.compile(
    r"^\s*(\d{1,2})[/-](\d{1,2})[/-](\d{4})[\sTt]+(\d{1,2}):(\d{2})(?::(\d{2})(?:[.,](\d+))?)?"
    r"(?:\s*([AaPp]\.?\s*[Mm]\.?))?(?:\s*(Z|z|(?:GMT|UTC)[+-]\d{1,2}(?::?\d{2})?|[A-Z]{2,5}|[+-]\d{2}:?\d{2}|[+-]\d{2}))?\s*$"
)
_RE_HTTP_CLF_TS = re.compile(r"\[(\d{1,2}/[A-Za-z]{3}/\d{4}:\d{2}:\d{2}:\d{2}\s*(?:[+-]\d{4}|Z|UTC|GMT)|\d{4}-\d{2}-\d{2}[Tt\s]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:?\d{2})?)\]")
_RE_LEAD_ISO = re.compile(r"^(\d{4}-\d{2}-\d{2}[Tt\s]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:?\d{2})?)\s+")
_RE_HTTP_REQ = re.compile(r'(?:GET|POST|HEAD)\s+([^\s"\']+)', re.I)
_RE_PIXEL_URL = re.compile(r"(?:https?://[^\s\"']+|/[A-Za-z0-9_./-]*)\?([^\s\"'#]+)")

_DAY_EPOCH_CACHE: dict[str, int] = {}
_DAY_PREFIX_CACHE: dict[int, str] = {}
_SDK_PLAT_CACHE: dict[str, int | None] = {}
_SDK_DBG_CACHE: dict[str, bool] = {}
_VER_CACHE: dict[str, str | None] = {}
_VER_DBG_CACHE: dict[str, bool] = {}


def _bisect_left_ts(anchors: list[tuple[int, str]], target: int) -> int:
    lo, hi = 0, len(anchors)
    while lo < hi:
        mid = (lo + hi) >> 1
        if anchors[mid][0] < target:
            lo = mid + 1
        else:
            hi = mid
    return lo


def _pct_decode(s: str, plus_as_space: bool = True) -> str:
    if plus_as_space and "+" in s:
        s = s.replace("+", " ")
    if "%" not in s:
        return s
    def _repl(m: re.Match[str]) -> str:
        try:
            return bytes.fromhex(m.group(0).replace("%", "")).decode("utf-8", errors="replace")
        except ValueError:
            return m.group(0)
    return _RE_PCT.sub(_repl, s)


def _ascii_digits(s: str) -> str:
    if s.isascii():
        return s
    out: list[str] = []
    for ch in s:
        if ord(ch) < 128:
            out.append(ch)
        elif ch == "\u066b":
            out.append(".")
        elif ch == "\u066c":
            out.append(",")
        elif ch in "\u00a0\u202f\u2009\u2007":
            out.append(" ")
        elif ch in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212":
            out.append("-")
        elif ch in "\u200e\u200f\u202a\u202b\u202c\ufeff":
            continue
        else:
            d = unicodedata.digit(ch, -1)
            out.append(str(d) if d >= 0 else ch)
    return "".join(out)


def _fold_lower(s: str) -> str:
    if s.isascii():
        return s.lower()
    s = unicodedata.normalize("NFKC", s).replace("İ", "i").replace("ı", "i").replace("I\u0307", "i")
    s = "".join(ch for ch in unicodedata.normalize("NFKD", s) if unicodedata.category(ch) != "Mn")
    return _ascii_digits(s).lower()


def _jalali_to_greg(jy: int, jm: int, jd: int) -> tuple[int, int, int]:
    jy += 1595
    days = -355668 + 365 * jy + (jy // 33) * 8 + ((jy % 33) + 3) // 4 + jd + ((jm - 1) * 31 if jm < 7 else (jm - 7) * 30 + 186)
    gy = 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365
    gd = days + 1
    leap = (gy % 4 == 0 and gy % 100 != 0) or (gy % 400 == 0)
    sal = (0, 31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    gm = 1
    while gm <= 12 and gd > sal[gm]:
        gd -= sal[gm]
        gm += 1
    return gy, gm, gd


def _hijri_to_greg(hy: int, hm: int, hd: int) -> tuple[int, int, int]:
    jdn = (11 * hy + 3) // 30 + 354 * hy + 30 * hm - (hm - 1) // 2 + hd + 1948440 - 385
    l = jdn + 68569
    n = (4 * l) // 146097
    l -= (146097 * n + 3) // 4
    i = (4000 * (l + 1)) // 1461001
    l = l - (1461 * i) // 4 + 31
    j = (80 * l) // 2447
    gd = l - (2447 * j) // 80
    l = j // 11
    return 100 * (n - 49) + i + l, j + 2 - 12 * l, gd


def _day_to_epoch(day_str: str) -> int | None:
    val = _DAY_EPOCH_CACHE.get(day_str)
    if val is not None:
        return val
    try:
        y, m, d = int(day_str[0:4]), int(day_str[5:7]), int(day_str[8:10])
        if 2500 <= y <= 2650:
            y -= 543
        elif 100 <= y <= 150:
            y += 1911
        elif 1 <= y <= 15:
            y += 2018
        elif 1380 <= y <= 1425:
            y, m, d = _jalali_to_greg(y, m, d)
        elif 1426 <= y <= 1480:
            y, m, d = _hijri_to_greg(y, m, d)
        ep = int(datetime(y, m, d, tzinfo=_UTC).timestamp())
        if len(_DAY_EPOCH_CACHE) < 4096:
            _DAY_EPOCH_CACHE[day_str] = ep
        return ep
    except (ValueError, OverflowError, OSError):
        return None


def _fmt_utc(ts_sec: int) -> str:
    day_num, rem = divmod(ts_sec, 86400)
    prefix = _DAY_PREFIX_CACHE.get(day_num)
    if prefix is None:
        try:
            prefix = datetime.fromtimestamp(day_num * 86400, tz=_UTC).strftime("%Y-%m-%dT")
        except (ValueError, OverflowError, OSError):
            return "1970-01-01T00:00:00Z"
        if len(_DAY_PREFIX_CACHE) < 4096:
            _DAY_PREFIX_CACHE[day_num] = prefix
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    return f"{prefix}{h:02d}:{m:02d}:{s:02d}Z"


def _scale_epoch(num: float) -> float:
    a = abs(num)
    if a >= 1e17:
        return num / 1e9
    if a >= 1e14:
        return num / 1e6
    if a >= 1e11:
        return num / 1e3
    return num


def _tz_offset(tz_str: str | None) -> int:
    if not tz_str:
        return 0
    t = tz_str.strip().upper()
    if t.startswith(("GMT+", "GMT-", "UTC+", "UTC-")):
        t = t[3:]
    off = _TZ_OFFSETS.get(t)
    if off is not None:
        return off
    if t and t[0] in "+-":
        sign = 1 if t[0] == "+" else -1
        dig = t[1:].replace(":", "")
        if len(dig) == 4 and dig.isdigit():
            return sign * (int(dig[:2]) * 3600 + int(dig[2:]) * 60)
        if len(dig) == 2 and dig.isdigit():
            return sign * int(dig) * 3600
        if len(dig) == 3 and dig.isdigit():
            return sign * (int(dig[0]) * 3600 + int(dig[1:]) * 60)
    return 0


def _apply_ampm(hh: int, ampm: str | None) -> int:
    if not ampm:
        return hh
    ap = ampm.lower().replace(".", "").replace(" ", "")
    if ap in ("pm", "午後", "下午", "오후", "nachm", "م") and hh < 12:
        return hh + 12
    if ap in ("am", "午前", "上午", "오전", "vorm", "ص") and hh == 12:
        return 0
    return hh


def _parse_ts(val: object) -> tuple[float | None, bool]:
    if val is None or isinstance(val, bool):
        return None, False
    if isinstance(val, int):
        return _scale_epoch(float(val)), (abs(val) >= 100_000_000_000 and (val % 1000) != 0)
    if isinstance(val, float):
        if not math.isfinite(val):
            return None, False
        sc = _scale_epoch(val)
        return sc, (sc != int(sc))
    if not isinstance(val, str):
        return None, False

    s = val.strip()
    if not s:
        return None, False

    # Ultra-fast path: "YYYY-MM-DDTHH:MM:SSZ"
    if len(s) == 20 and s[19] == "Z" and s[10] == "T" and s[4] == "-" and s[7] == "-" and s[13] == ":" and s[16] == ":" and s.isascii():
        day_ep = _day_to_epoch(s[:10])
        if day_ep is not None:
            try:
                h, m, sec = int(s[11:13]), int(s[14:16]), int(s[17:19])
                if 0 <= h <= 23 and 0 <= m <= 59 and 0 <= sec <= 60:
                    return float(day_ep + h * 3600 + m * 60 + min(sec, 59)), False
            except ValueError:
                pass

    if "%" in s:
        s = _pct_decode(s, plus_as_space=False)
    if "&" in s:
        s = html.unescape(s)
    s = _ascii_digits(s).strip()
    if not s or s.lower() in _NULLS:
        return None, False

    if _RE_SIMPLE_NUM.match(s):
        try:
            f = float(s)
            if math.isfinite(f):
                return _scale_epoch(f), ("." in s or abs(f) >= 1e11)
        except (ValueError, OverflowError):
            pass
    elif _RE_GROUPED_INT.match(s):
        try:
            iv = int(re.sub(r"[,\.\s\u00a0\u202f']", "", s))
            fv = float(iv)
            if math.isfinite(fv):
                return _scale_epoch(fv), (abs(iv) >= 100_000_000_000)
        except (ValueError, OverflowError):
            pass
    elif "," in s and "." not in s and ":" not in s and "-" not in s and "/" not in s:
        cand = s.replace(" ", "").replace(",", ".")
        if _RE_SIMPLE_NUM.match(cand):
            try:
                f = float(cand)
                if math.isfinite(f):
                    return _scale_epoch(f), True
            except (ValueError, OverflowError):
                pass

    m = _RE_ISO.match(s)
    if m:
        try:
            era, y_raw = m.group(1), m.group(2)
            y, mo, d = int(y_raw), int(m.group(3)), int(m.group(4))
            hh = _apply_ampm(int(m.group(6)) if m.group(6) else 0, m.group(5) or m.group(10))
            mm = int(m.group(7)) if m.group(7) else 0
            ss = min(int(m.group(8)), 59) if m.group(8) else 0
            if era in ("R", "令和"):
                y += 2018
            elif era in ("BE", "พ.ศ."):
                y -= 543
            elif era in ("ROC", "民國"):
                y += 1911
            elif 2500 <= y <= 2650:
                y -= 543
            elif 100 <= y <= 150:
                y += 1911
            elif 1 <= y <= 15 and len(y_raw) == 4:
                y += 2018
            elif 20 <= y <= 99 and len(y_raw) == 2:
                y += 2000
            elif 1380 <= y <= 1425:
                y, mo, d = _jalali_to_greg(y, mo, d)
            elif 1426 <= y <= 1480:
                y, mo, d = _hijri_to_greg(y, mo, d)
            extra = 1 if (hh == 24 and mm == 0 and ss == 0) else 0
            if extra:
                hh = 0
            dt = datetime(y, mo, d, hh, mm, ss, tzinfo=_UTC) + (timedelta(days=1) if extra else timedelta(0))
            ep = dt.timestamp() - _tz_offset(m.group(11))
            frac = float("0." + m.group(9)[:9]) if m.group(9) else 0.0
            return ep + frac, (frac > 0.0)
        except (ValueError, OverflowError, OSError):
            pass

    mc = _RE_CLF.search(s)
    if mc:
        try:
            mo = _MONTHS.get(_fold_lower(mc.group(2).rstrip(".")))
            if mo is not None:
                y = int(mc.group(3))
                if 2500 <= y <= 2650:
                    y -= 543
                dt = datetime(y, mo, int(mc.group(1)), int(mc.group(4)), int(mc.group(5)), min(int(mc.group(6)), 59), tzinfo=_UTC)
                ep = dt.timestamp() - _tz_offset(mc.group(8))
                frac = float("0." + mc.group(7)[:9]) if mc.group(7) else 0.0
                return ep + frac, (frac > 0.0)
        except (ValueError, OverflowError, OSError):
            pass

    md = _RE_DMY.match(s)
    if md:
        try:
            a, b, y = int(md.group(1)), int(md.group(2)), int(md.group(3))
            if 2500 <= y <= 2650:
                y -= 543
            d, mo = (a, b) if a > 12 else (b, a)
            hh = _apply_ampm(int(md.group(4)), md.group(8))
            mm = int(md.group(5))
            ss = min(int(md.group(6)), 59) if md.group(6) else 0
            dt = datetime(y, mo, d, hh, mm, ss, tzinfo=_UTC)
            ep = dt.timestamp() - _tz_offset(md.group(9))
            frac = float("0." + md.group(7)[:9]) if md.group(7) else 0.0
            return ep + frac, (frac > 0.0)
        except (ValueError, OverflowError, OSError):
            pass

    try:
        dt = datetime.fromisoformat(s[:-1] + "+00:00" if s.endswith(("Z", "z")) else s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_UTC)
        return dt.timestamp(), (dt.microsecond != 0)
    except ValueError:
        return None, False


def _parse_dmy_alt(val: object) -> float | None:
    if not isinstance(val, str):
        return None
    md = _RE_DMY.match(_ascii_digits(val).strip())
    if not md:
        return None
    a, b, y = int(md.group(1)), int(md.group(2)), int(md.group(3))
    if a > 12 or b > 12 or a == b:
        return None
    if 2500 <= y <= 2650:
        y -= 543
    try:
        hh = _apply_ampm(int(md.group(4)), md.group(8))
        ss = min(int(md.group(6)), 59) if md.group(6) else 0
        ep = datetime(y, b, a, hh, int(md.group(5)), ss, tzinfo=_UTC).timestamp() - _tz_offset(md.group(9))
        return ep + (float("0." + md.group(7)[:9]) if md.group(7) else 0.0)
    except (ValueError, OverflowError, OSError):
        return None


def _clean_event_id(val: object) -> tuple[str | None, int | None]:
    if not isinstance(val, str):
        return None, None
    s = val.strip()
    if len(s) == 36 and s[8] == "-" and s[13] == "-" and s[18] == "-" and s[23] == "-":
        sl = s.lower()
        if _RE_UUID_CLEAN.match(sl):
            return sl, int(sl.replace("-", ""), 16)
    if not s:
        return None, None
    if "%" in s:
        s = _pct_decode(s, plus_as_space=False)
    if "&" in s:
        s = html.unescape(s)
    if not s.isascii():
        s = unicodedata.normalize("NFKC", s)
    low = _ascii_digits(s).strip().lower()
    if low in _NULLS:
        return None, None
    for pref in ("urn:uuid:", "uuid:"):
        if low.startswith(pref):
            low = low[len(pref):].strip()
    if low.startswith("{") and low.endswith("}"):
        low = low[1:-1].strip()
    hx = _RE_UUID_SEP.sub("", low)
    if len(hx) == 32 and _RE_HEX32.match(hx):
        return f"{hx[:8]}-{hx[8:12]}-{hx[12:16]}-{hx[16:20]}-{hx[20:]}", int(hx, 16)
    return None, None


def _fmt_eid(eid_int: int) -> str:
    h = f"{eid_int:032x}"
    return f"{h[:8]}-{h[8:12]}-{h[12:16]}-{h[16:20]}-{h[20:]}"


def _clean_event_name(val: object) -> int | None:
    if not isinstance(val, str):
        return None
    code = _EVENT_FAST.get(val)
    if code is not None:
        return code
    s = val.strip()
    if not s:
        return None
    code = _EVENT_FAST.get(s)
    if code is not None:
        return code
    if "%" in s or "+" in s:
        s = _pct_decode(s, plus_as_space=True)
    if "&" in s:
        s = html.unescape(s)
    s = _RE_CAMEL2.sub(r"\1_\2", _RE_CAMEL1.sub(r"\1_\2", s))
    low = _fold_lower(s).strip()
    if not low or low in _NULLS:
        return None
    norm = _RE_NON_ALNUM.sub("_", low).strip("_")
    code = _EVENT_NORM.get(norm)
    if code is not None:
        return code
    for pref in ("event_", "evt_", "ev_", "track_", "ui_", "web_", "mobile_"):
        if norm.startswith(pref):
            code = _EVENT_NORM.get(norm[len(pref):])
            if code is not None:
                return code
    for sep in (".", ":", "/"):
        if sep in low:
            head, tail_raw = low.rsplit(sep, 1)
            if any(t in _NEG_PREFIXES for t in _RE_NON_ALNUM.sub("_", head).split("_")):
                return None
            code = _EVENT_NORM.get(_RE_NON_ALNUM.sub("_", tail_raw).strip("_"))
            if code is not None:
                return code
    return None


def _clean_user_id(val: object) -> str | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, dict):
        for k in ("id", "user_id", "userId", "uid", "account_id", "accountId"):
            v = val.get(k)
            if v is not None:
                res = _clean_user_id(v)
                if res is not None:
                    return res
        return None
    if isinstance(val, int):
        return str(val) if val > 0 else None
    if isinstance(val, float):
        if math.isfinite(val) and val > 0 and val == int(val):
            return str(int(val))
        return None
    if not isinstance(val, str):
        return None
    s = val.strip()
    if not s:
        return None
    if s.isascii() and s.isdigit():
        return None if (s == "0" or set(s) == {"0"}) else s
    if "%" in s:
        s = _pct_decode(s, plus_as_space=False)
    if "&" in s:
        s = html.unescape(s)
    s = _ascii_digits(s).strip()
    low = s.lower()
    if low in _ANON_USERS or (s.isdigit() and set(s) == {"0"}):
        return None
    mf = _RE_FLOAT_INT.match(s)
    if mf:
        d = mf.group(1)
        return None if set(d) == {"0"} else d
    if _RE_GROUPED_INT.match(s):
        d = re.sub(r"[,\.\s\u00a0\u202f']", "", s)
        return None if set(d) == {"0"} else d
    if s.startswith("-") and _RE_SIMPLE_NUM.match(s):
        return None
    if ("e" in low) and _RE_SIMPLE_NUM.match(s):
        try:
            f = float(s)
            if math.isfinite(f) and f > 0 and f == int(f):
                return str(int(f))
        except (ValueError, OverflowError):
            pass
    return s


def _clean_device_id(val: object) -> str | None:
    if val is None or isinstance(val, (bool, int, float, list)):
        return None
    if isinstance(val, dict):
        for k in ("id", "device_id", "deviceId", "install_id", "installId", "anonymous_id", "anonymousId", "advertising_id", "advertisingId"):
            v = val.get(k)
            if v is not None:
                res = _clean_device_id(v)
                if res is not None:
                    return res
        return None
    if not isinstance(val, str):
        return None
    n = len(val)
    if n == 36 and val[8] == "-" and val[13] == "-" and val[18] == "-" and val[23] == "-" and val.isascii():
        low = val.lower()
        if low in _BAD_DEVICES or (low[0] == low[1] == low[2] == low[9] == low[35] and len(set(low)) <= 2):
            return None
        return low
    if n == 16 and val.isascii() and val.isalnum():
        low = val.lower()
        if low in _BAD_DEVICES or (low[0] == low[1] == low[15] and len(set(low)) == 1):
            return None
        return low
    s = val.strip()
    if not s:
        return None
    if "%" in s:
        s = _pct_decode(s, plus_as_space=False)
    if "&" in s:
        s = html.unescape(s)
    low = _fold_lower(_ascii_digits(s).strip()).strip()
    for pref in ("urn:uuid:", "idfa:", "idfv:", "gaid:", "adid:"):
        if low.startswith(pref):
            low = low[len(pref):].strip()
    if low.startswith("{") and low.endswith("}"):
        low = low[1:-1].strip()
    if not low or low in _BAD_DEVICES:
        return None
    alnum = re.sub(r"[^a-z0-9]", "", low)
    if not alnum or len(set(alnum)) == 1 or alnum in _BAD_DEVICES:
        return None
    return low


def _extract_sdk(val: object) -> str | None:
    if isinstance(val, str):
        s = val.strip()
        if "%" in s:
            s = _pct_decode(s, plus_as_space=False)
        return s or None
    if isinstance(val, dict):
        name = val.get("name") or val.get("sdk") or val.get("platform")
        ver = val.get("version") or val.get("ver")
        if isinstance(name, str) and name.strip():
            return f"{name.strip()}/{ver}" if ver else name.strip()
    return None


def _plat_from_sdk(sdk_str: str | None) -> int | None:
    if not sdk_str:
        return None
    if sdk_str in _SDK_PLAT_CACHE:
        return _SDK_PLAT_CACHE[sdk_str]
    low = _fold_lower(sdk_str).strip()
    res: int | None = None
    if low and low not in _NULLS:
        head = re.split(r"[/\s:_-]", low, maxsplit=1)[0]
        if head in ("web", "js", "javascript", "browser", "pixel", "mweb", "pwa", "html", "html5", "noscript", "img", "image", "gif", "beacon"):
            res = 2
        elif head in ("ios", "iphone", "ipad", "ipod", "swift", "objc", "apple", "darwin"):
            res = 0
        elif head in ("android", "aos", "kotlin", "droid"):
            res = 1
        elif any(k in low for k in ("web", "pixel", "browser", "noscript", "beacon")):
            res = 2
        elif any(k in low for k in ("ios", "iphone", "swift")):
            res = 0
        elif "android" in low:
            res = 1
    if len(_SDK_PLAT_CACHE) < 2048:
        _SDK_PLAT_CACHE[sdk_str] = res
    return res


def _clean_platform(plat_val: object, sdk_str: str | None, is_pixel: bool) -> int | None:
    sp = _plat_from_sdk(sdk_str)
    if sp is not None:
        return sp
    if is_pixel:
        return 2
    if isinstance(plat_val, dict):
        plat_val = plat_val.get("name") or plat_val.get("os") or plat_val.get("platform")
    if not isinstance(plat_val, str):
        return None
    s = plat_val.strip()
    if not s:
        return None
    code = _PLAT_FAST.get(s)
    if code is not None:
        return code
    if "%" in s or "+" in s:
        s = _pct_decode(s, plus_as_space=True)
    low = _fold_lower(s).strip()
    if not low or low in _NULLS:
        return None
    code = _PLAT_NORM.get(low)
    if code is not None:
        return code
    if low.startswith("mozilla/") or any(k in low for k in ("applewebkit", "gecko/", "chrome/", "safari/", "firefox/", "windows", "win32", "win64", "macintel", "macarm", "macos", "mac os", "os x", "linux x86", "linux aarch", "linux i686", "linux arm", "freebsd", "openbsd", "sunos", "chromeos", "cros", "x11", "web", "browser")):
        return 2
    if any(k in low for k in ("ios", "iphone", "ipad", "ipod", "darwin")):
        return 0
    if "android" in low:
        return 1
    return None


def _clean_ver_str(val: str) -> str | None:
    s = val.strip()
    if not s:
        return None
    if s.isascii() and s.count(".") == 2:
        p0, p1, p2 = s.split(".")
        if p0.isdigit() and p1.isdigit() and p2.isdigit():
            a, b, c = int(p0), int(p1), int(p2)
            return None if (a == 0 and b == 0 and c == 0) else f"{a}.{b}.{c}"
    if "%" in s:
        s = _pct_decode(s, plus_as_space=False)
    if "&" in s:
        s = html.unescape(s)
    s = _ascii_digits(s).strip()
    if not s or s.lower() in _NULLS or (_RE_GROUPED_INT.match(s) and "," in s):
        return None
    cleaned = re.sub(r"^(?:version|release|ver|rel|app|v)[\s:._-]*", "", s, flags=re.I).strip()
    if "," in cleaned and "." not in cleaned:
        cleaned = cleaned.replace(",", ".")
    m3 = _RE_VER_3.search(cleaned)
    if m3:
        a, b, c = int(m3.group(1)), int(m3.group(2)), int(m3.group(3))
        return None if (a == 0 and b == 0 and c == 0) else f"{a}.{b}.{c}"
    m2 = _RE_VER_2.match(cleaned) or _RE_VER_2_SEARCH.search(cleaned)
    if m2:
        a, b = int(m2.group(1)), int(m2.group(2))
        if (a == 0 and b == 0) or (a >= 50 and b == 0 and _RE_FLOAT_INT.match(cleaned)):
            return None
        return f"{a}.{b}.0"
    return None


def _clean_app_version(val: object) -> str | None:
    if val is None or isinstance(val, (bool, int)):
        return None
    if isinstance(val, str):
        if val in _VER_CACHE:
            return _VER_CACHE[val]
        res = _clean_ver_str(val)
        if len(_VER_CACHE) < 4096:
            _VER_CACHE[val] = res
        return res
    if isinstance(val, float):
        if not math.isfinite(val) or val < 0 or val == int(val):
            return None
        s = str(val)
        if "." in s and "e" not in s.lower():
            p = s.split(".")
            if len(p) == 2 and p[0].isdigit() and p[1].isdigit() and not (int(p[0]) == 0 and int(p[1]) == 0):
                return f"{int(p[0])}.{int(p[1])}.0"
        return None
    if isinstance(val, dict):
        maj, mn, pat = val.get("major"), val.get("minor"), val.get("patch")
        if pat is None:
            pat = 0
        if maj is not None and mn is not None and not isinstance(maj, bool) and not isinstance(mn, bool) and not isinstance(pat, bool):
            try:
                if not any(isinstance(x, float) and not math.isfinite(x) for x in (maj, mn, pat)):
                    a, b, c = int(maj), int(mn), int(pat)
                    if a >= 0 and b >= 0 and c >= 0 and not (a == 0 and b == 0 and c == 0):
                        return f"{a}.{b}.{c}"
            except (ValueError, TypeError, OverflowError):
                pass
        for k in ("version", "release", "short_version", "name", "app_version"):
            v = val.get(k)
            if v is not None:
                res = _clean_app_version(v)
                if res is not None:
                    return res
    return None


def _has_dev_tag(s: str, cache: dict[str, bool]) -> bool:
    res = cache.get(s)
    if res is None:
        res = bool(_RE_DEV_TAG.search(s))
        if len(cache) < 4096:
            cache[s] = res
    return res


def _is_debug(dbg: object, env: object, ver_raw: object, sdk_str: str | None) -> bool:
    if dbg is False and env is None:
        if isinstance(ver_raw, str) and _has_dev_tag(ver_raw, _VER_DBG_CACHE):
            return True
        return bool(sdk_str and _has_dev_tag(sdk_str, _SDK_DBG_CACHE))
    if isinstance(dbg, bool):
        if dbg:
            return True
    elif isinstance(dbg, (int, float)):
        if math.isfinite(dbg) and dbg != 0:
            return True
    elif isinstance(dbg, str):
        low = _fold_lower(dbg).strip()
        if low in _DBG_TRUE or (low not in _DBG_FALSE and ("debug" in low or "dev" in low)):
            return True
    if isinstance(env, str) and _fold_lower(env).strip() in _DEV_ENVS:
        return True
    if isinstance(ver_raw, str) and _has_dev_tag(ver_raw, _VER_DBG_CACHE):
        return True
    return bool(sdk_str and _has_dev_tag(sdk_str, _SDK_DBG_CACHE))


def _parse_qs(qs: str) -> dict[str, object]:
    if "&amp;" in qs or "&#" in qs:
        qs = html.unescape(qs)
    out: dict[str, object] = {}
    for part in qs.split("&"):
        if not part:
            continue
        if "=" in part:
            k, v = part.split("=", 1)
            k = _pct_decode(k.strip(), True)
            if k:
                out[k] = _pct_decode(v.strip(), True)
        else:
            k = _pct_decode(part.strip(), True)
            if k:
                out[k] = ""
    return out


def _repair_json(s: str) -> object | None:
    if not s.startswith("{"):
        return None
    cand = _RE_TRAILING_COMMA.sub(r"\1", s)
    if cand != s:
        try:
            return json.loads(cand, strict=False)
        except ValueError:
            pass
    if "'" in cand and '"' not in cand:
        py = _RE_TRAILING_COMMA.sub(r"\1", re.sub(r"\bNone\b", "null", re.sub(r"\bFalse\b", "false", re.sub(r"\bTrue\b", "true", cand.replace("'", '"')))))
        try:
            return json.loads(py, strict=False)
        except ValueError:
            pass
    if not cand.endswith("}"):
        for suf in ("}", "}}", '"}', '"}}'):
            try:
                return json.loads(cand + suf, strict=False)
            except ValueError:
                pass
        lc = cand.rfind(",")
        if lc > 0:
            for suf in ("}", "}}"):
                try:
                    return json.loads(cand[:lc] + suf, strict=False)
                except ValueError:
                    pass
    return None


def _try_json(raw: str) -> object | None:
    s = raw.strip().lstrip("\ufeff").replace("\x00", "").strip()
    if not s:
        return None
    try:
        obj = json.loads(s)
    except ValueError:
        try:
            obj = json.loads(s, strict=False)
        except ValueError:
            obj = _repair_json(s)
    for _ in range(3):
        if isinstance(obj, str):
            inner = obj.strip()
            if inner.startswith(("{", "[")):
                try:
                    obj = json.loads(inner, strict=False)
                except ValueError:
                    obj = _repair_json(inner)
            else:
                break
        else:
            break
    return obj


def _try_pixel(raw: str) -> dict[str, object] | None:
    s = html.unescape(raw.strip()) if "&amp;" in raw else raw.strip()
    if not s:
        return None
    m_ts = _RE_HTTP_CLF_TS.search(s)
    ts_hint = m_ts.group(1) if m_ts else (m_iso.group(1) if (m_iso := _RE_LEAD_ISO.match(s)) else None)
    qs: str | None = None
    m_req = _RE_HTTP_REQ.search(s)
    if m_req and "?" in m_req.group(1):
        qs = m_req.group(1).split("?", 1)[1].split("#", 1)[0]
    elif m_url := _RE_PIXEL_URL.search(s):
        qs = m_url.group(1).split("#", 1)[0]
    elif "=" in s and "&" in s and not s.startswith("{") and " " not in s[:40]:
        qs = s.split("#", 1)[0]
    if not qs:
        return None
    rec = _parse_qs(qs)
    if not rec:
        return None
    if ts_hint and not any(k in rec for k in ("received_at", "ra", "rt")):
        rec["received_at"] = ts_hint
    rec["__is_pixel__"] = True
    return rec


def _detect_pixel(rec: dict[str, object]) -> bool:
    if rec.get("__is_pixel__") or rec.get("pixel") is True:
        return True
    for k in ("transport", "_transport", "via", "_via", "endpoint", "ingest", "collector_type", "source", "_source"):
        hv = rec.get(k)
        if isinstance(hv, str) and any(t in hv.lower() for t in ("pixel", "gif", "img", "image", "beacon", "noscript")):
            return True
    pv = rec.get("path") or rec.get("uri")
    if isinstance(pv, str):
        pl = pv.split("?", 1)[0].lower()
        if pl.endswith((".gif", ".png")) or "pixel" in pl or "1x1" in pl:
            return True
    return False


def _expand_dict(rec: dict[str, object]) -> list[tuple[dict[str, object], bool]]:
    if any(rec.get(k) is not None for k in ("event_id", "eventId", "message_id", "messageId", "eid")):
        return [(rec, _detect_pixel(rec))]
    for bk in ("events", "batch", "records", "messages"):
        inner = rec.get(bk)
        if isinstance(inner, list) and inner and isinstance(inner[0], dict):
            defaults = {k: v for k, v in rec.items() if k != bk}
            out: list[tuple[dict[str, object], bool]] = []
            for item in inner:
                if isinstance(item, dict):
                    merged = dict(defaults)
                    merged.update(item)
                    out.extend(_expand_dict(merged))
            if out:
                return out
    for pk in ("pixel", "query", "qs", "query_string", "url", "uri", "path", "request", "beacon", "raw", "line", "http"):
        pv = rec.get(pk)
        if isinstance(pv, str) and ("=" in pv or "?" in pv):
            qs = pv.split("?", 1)[1] if "?" in pv else pv
            qs = qs.split(" HTTP/", 1)[0].split("#", 1)[0]
            parsed = _parse_qs(qs)
            if parsed:
                merged = dict(parsed)
                for k, v in rec.items():
                    if k != pk:
                        merged[k] = v
                return [(merged, True)]
    params = rec.get("params") or rec.get("query_params")
    if isinstance(params, dict):
        merged = dict(params)
        for k, v in rec.items():
            if k not in ("params", "query_params"):
                merged[k] = v
        return [(merged, True)]
    return [(rec, _detect_pixel(rec))]


def _extract_records(raw: str) -> list[tuple[dict[str, object], bool]]:
    s = raw.strip().lstrip("\ufeff").strip()
    if not s:
        return []
    ch = s[0]
    if ch in ("{", "[", '"'):
        obj = _try_json(s)
        if isinstance(obj, dict):
            return _expand_dict(obj)
        if isinstance(obj, list):
            out: list[tuple[dict[str, object], bool]] = []
            for it in obj:
                if isinstance(it, dict):
                    out.extend(_expand_dict(it))
            return out
        if isinstance(obj, str):
            pix = _try_pixel(obj)
            if pix is not None:
                return [(pix, True)]
        return []
    pix = _try_pixel(s)
    return [(pix, True)] if pix is not None else []


_A_EID = ("event_id", "eventId", "message_id", "messageId", "uuid", "event_uuid", "eid", "id")
_A_EV = ("event", "event_name", "eventName", "event_type", "eventType", "action", "ev", "e", "name", "type")
_A_UID = ("user_id", "userId", "uid", "account_id", "accountId", "member_id", "customer_id", "u", "user")
_A_DID = ("device_id", "deviceId", "install_id", "installId", "anonymous_id", "anonymousId", "anon_id", "anonId", "client_id", "clientId", "advertising_id", "advertisingId", "idfa", "idfv", "gaid", "adid", "android_id", "did", "d", "device")
_A_PLAT = ("platform", "os", "os_name", "osName", "app_platform", "channel", "p", "pl", "user_agent", "userAgent", "ua")
_A_VER = ("app_version", "appVersion", "app_ver", "appVer", "version", "ver", "release", "av", "v")
_A_SDK = ("sdk", "sdk_version", "sdkVersion", "library", "lib", "client_sdk")
_A_DBG = ("debug", "is_debug", "isDebug", "dev", "is_dev", "isDev", "dbg", "development")
_A_ENV = ("env", "environment", "build_type", "buildType", "build_mode", "buildMode", "mode")
_A_CTS = ("client_ts", "clientTs", "client_time", "client_timestamp", "event_ts", "event_time", "event_timestamp", "occurred_at", "original_timestamp", "originalTimestamp", "timestamp", "ts", "ct", "t")
_A_SAT = ("sent_at", "sentAt", "sent_ts", "sent_time", "upload_ts", "uploaded_at", "flushed_at", "dispatched_at", "send_time", "sa", "st")
_A_RAT = ("received_at", "receivedAt", "received_ts", "server_ts", "server_time", "server_timestamp", "ingested_at", "ingest_ts", "ingest_time", "collected_at", "collector_ts", "arrived_at", "arrival_time", "recv_at", "recv_ts", "_received_at", "ra", "rt")


def _getf(rec: dict[str, object], lm: dict[str, object], aliases: tuple[str, ...]) -> object:
    for k in aliases:
        if k in rec:
            return rec[k]
    for k in aliases:
        lk = k.lower()
        if lk in lm:
            return lm[lk]
    return None


def _extract_fields(rec: dict[str, object]) -> tuple[object, ...]:
    if "event_id" in rec and "received_at" in rec and "event" in rec:
        eid, ev, uid, did = rec.get("event_id"), rec.get("event"), rec.get("user_id"), rec.get("device_id")
        plat, aver, sdk, dbg = rec.get("platform"), rec.get("app_version"), rec.get("sdk"), rec.get("debug")
        if dbg is False:
            dbg = rec.get("is_debug") or rec.get("isDebug") or rec.get("dev") or False
        env = rec.get("env") or rec.get("environment") or rec.get("build_type") or rec.get("buildType") or rec.get("build_mode") or rec.get("buildMode")
        cts, sat, rat = rec.get("client_ts"), rec.get("sent_at"), rec.get("received_at")
        if did is not None and plat is not None and cts is not None and sat is not None and sdk is not None and aver is not None and dbg is not None:
            return eid, ev, uid, did, plat, aver, sdk, dbg, env, cts, sat, rat

    lm = {k.strip().lower(): v for k, v in rec.items() if isinstance(k, str)}
    if not any(k in lm for k in ("event_id", "eventid", "eid")):
        for wk in ("payload", "data", "body", "event_data"):
            wv = lm.get(wk)
            if isinstance(wv, str) and wv.strip().startswith("{"):
                pw = _try_json(wv)
                if isinstance(pw, dict):
                    wv = pw
            if isinstance(wv, dict):
                for ik, iv in wv.items():
                    if isinstance(ik, str) and ik.strip().lower() not in lm:
                        lm[ik.strip().lower()] = iv

    eid, ev, uid, did = _getf(rec, lm, _A_EID), _getf(rec, lm, _A_EV), _getf(rec, lm, _A_UID), _getf(rec, lm, _A_DID)
    plat, aver, sdk, dbg = _getf(rec, lm, _A_PLAT), _getf(rec, lm, _A_VER), _getf(rec, lm, _A_SDK), _getf(rec, lm, _A_DBG)
    env, cts, sat, rat = _getf(rec, lm, _A_ENV), _getf(rec, lm, _A_CTS), _getf(rec, lm, _A_SAT), _getf(rec, lm, _A_RAT)

    ctx = lm.get("context")
    if isinstance(ctx, dict):
        if did is None and isinstance(ctx.get("device"), dict):
            did = ctx["device"].get("id") or ctx["device"].get("device_id") or ctx["device"].get("advertisingId")
        if plat is None:
            os_o = ctx.get("os")
            plat = (os_o.get("name") or os_o.get("platform")) if isinstance(os_o, dict) else (os_o if isinstance(os_o, str) else None)
            if plat is None:
                plat = ctx.get("userAgent") or ctx.get("user_agent") or ctx.get("platform")
        if aver is None and isinstance(ctx.get("app"), dict):
            aver = ctx["app"].get("version") or ctx["app"].get("release")
        if sdk is None:
            sdk = ctx.get("library") or ctx.get("sdk")
        if dbg is None:
            dbg = ctx.get("debug") or ctx.get("is_debug") or (ctx["app"].get("debug") or ctx["app"].get("build_type") if isinstance(ctx.get("app"), dict) else None)

    for sub_k, target in (("app", "app"), ("device", "dev"), ("timing", "tim"), ("timestamps", "tim"), ("time", "tim"), ("meta", "meta"), ("header", "meta")):
        sub = lm.get(sub_k)
        if not isinstance(sub, dict):
            continue
        if target == "app":
            aver = aver if aver is not None else (sub.get("version") or sub.get("release"))
            dbg = dbg if dbg is not None else sub.get("debug")
            env = env if env is not None else (sub.get("env") or sub.get("build_type"))
        elif target == "dev":
            did = did if did is not None else (sub.get("id") or sub.get("device_id") or sub.get("install_id"))
            plat = plat if plat is not None else (sub.get("platform") or sub.get("os"))
        elif target == "tim":
            cts = cts if cts is not None else (sub.get("client_ts") or sub.get("client_time") or sub.get("occurred_at"))
            sat = sat if sat is not None else (sub.get("sent_at") or sub.get("sent_ts"))
            rat = rat if rat is not None else (sub.get("received_at") or sub.get("server_ts"))
        elif target == "meta":
            eid = eid if eid is not None else (sub.get("event_id") or sub.get("id") or sub.get("uuid"))
            sdk = sdk if sdk is not None else (sub.get("sdk") or sub.get("library"))
            dbg = dbg if dbg is not None else sub.get("debug")
            rat = rat if rat is not None else sub.get("received_at")
            sat = sat if sat is not None else sub.get("sent_at")
            cts = cts if cts is not None else sub.get("client_ts")

    return eid, ev, uid, did, plat, aver, sdk, dbg, env, cts, sat, rat


def _compute_time(rat_raw: object, cts_raw: object, sat_raw: object) -> tuple[int | None, bool, int]:
    recv_ep, recv_frac = _parse_ts(rat_raw)
    if recv_ep is None or not (_MIN_EPOCH <= recv_ep <= _MAX_EPOCH):
        return None, False, 0
    cts_ep, _ = _parse_ts(cts_raw)
    sat_ep, _ = _parse_ts(sat_raw)
    usable, ev_ep = False, recv_ep
    if cts_ep is not None and sat_ep is not None and not (cts_ep == 0.0 and sat_ep == 0.0):
        wait = sat_ep - cts_ep
        if not (0.0 <= wait <= _MAX_WAIT):
            ac, a_s = _parse_dmy_alt(cts_raw), _parse_dmy_alt(sat_raw)
            if ac is not None or a_s is not None:
                aw = (a_s if a_s is not None else sat_ep) - (ac if ac is not None else cts_ep)
                if 0.0 <= aw <= _MAX_WAIT:
                    wait = aw
        if not (0.0 <= wait <= _MAX_WAIT):
            if 700_000_000 <= cts_ep <= 950_000_000 and 1_650_000_000 <= sat_ep <= 1_950_000_000:
                aw = sat_ep - (cts_ep + _APPLE_OFFSET)
                if 0.0 <= aw <= _MAX_WAIT:
                    wait = aw
            elif 700_000_000 <= sat_ep <= 950_000_000 and 1_650_000_000 <= cts_ep <= 1_950_000_000:
                aw = (sat_ep + _APPLE_OFFSET) - cts_ep
                if 0.0 <= aw <= _MAX_WAIT:
                    wait = aw
        if 0.0 <= wait <= _MAX_WAIT:
            cand = (recv_ep - round(wait)) if (not recv_frac and wait != int(wait)) else (recv_ep - wait)
            if _MIN_EPOCH <= cand <= _MAX_EPOCH:
                usable, ev_ep = True, cand
    return int(math.floor(ev_ep + 1e-6)), usable, int(recv_ep)


class Handler:
    """Memory-bounded streaming handler for Week 14 (The Tap)."""

    def __init__(self) -> None:
        self._emitted: set[int] = set()
        self._held_by_dev: dict[str, list[list[object]]] = {}
        self._held_idx: dict[int, tuple[str, list[object]]] = {}
        self._signins: dict[str, list[tuple[int, str]]] = {}
        self._dirty_devs: set[str] = set()
        self._flushable: set[str] = set()
        self._wm: int = 0
        self._wm_cand: int = 0
        self._wm_cnt: int = 0
        self._seen: int = 0

    def _advance_wm(self, r_int: int) -> None:
        if r_int <= self._wm:
            return
        if self._wm == 0:
            if 1_500_000_000 <= r_int <= 2_200_000_000:
                self._wm = r_int
            return
        if r_int <= self._wm + 172_800:
            self._wm = r_int
            self._wm_cnt = 0
            return
        if self._wm_cnt == 0 or r_int < self._wm_cand:
            self._wm_cand, self._wm_cnt = r_int, 1
        else:
            self._wm_cnt += 1
            if self._wm_cnt >= 10:
                self._wm, self._wm_cnt = self._wm_cand, 0

    def _add_signin(self, dev: str, ts: int, uid: str) -> None:
        lst = self._signins.get(dev)
        if lst is None:
            self._signins[dev] = [(ts, uid)]
        else:
            lts, luid = lst[-1]
            if ts == lts and uid == luid:
                return
            if ts < lts:
                self._dirty_devs.add(dev)
            lst.append((ts, uid))
        if dev in self._held_by_dev:
            self._flushable.add(dev)

    def _next_user(self, dev: str, ev_ts: int) -> str | None:
        anc = self._signins.get(dev)
        if not anc:
            return None
        if dev in self._dirty_devs:
            anc.sort(key=lambda x: x[0])
            self._dirty_devs.discard(dev)
        idx = _bisect_left_ts(anc, ev_ts)
        return anc[idx][1] if idx < len(anc) else None

    def _row(self, eid_str: str, ev_c: int | None, ts: int, uid: str | None, dev: str | None, plat_c: int | None, ver: str | None) -> dict[str, str | None]:
        return {
            "event_id": eid_str,
            "event_name": _EVENTS[ev_c] if ev_c is not None else None,
            "event_time": _fmt_utc(ts),
            "user_id": uid,
            "device_id": dev,
            "platform": _PLATFORMS[plat_c] if plat_c is not None else None,
            "app_version": ver,
        }

    def _flush_settled(self, out: list[dict[str, str | None]]) -> None:
        cutoff = self._wm - _FLUSH_SAFETY
        if cutoff <= 0 or not self._flushable:
            return
        done: list[str] = []
        for dev in self._flushable:
            entries = self._held_by_dev.get(dev)
            anc = self._signins.get(dev)
            if not entries or not anc:
                done.append(dev)
                continue
            if dev in self._dirty_devs:
                anc.sort(key=lambda x: x[0])
                self._dirty_devs.discard(dev)
            rem: list[list[object]] = []
            for e in entries:
                ek = e[0]
                if ek is None or ek in self._emitted:
                    continue
                ev_ts = e[2]
                idx = _bisect_left_ts(anc, ev_ts)
                if idx < len(anc) and anc[idx][0] < cutoff:
                    self._held_idx.pop(ek, None)
                    self._emitted.add(ek)
                    out.append(self._row(_fmt_eid(ek), e[1], ev_ts, anc[idx][1], dev, e[3], e[4]))
                else:
                    rem.append(e)
            if rem:
                self._held_by_dev[dev] = rem
            else:
                del self._held_by_dev[dev]
                done.append(dev)
        for dev in done:
            self._flushable.discard(dev)

    def process(self, raw: str) -> list[dict[str, str | None]]:
        self._seen += 1
        out: list[dict[str, str | None]] = []
        if not isinstance(raw, str) or not raw:
            return out
        try:
            recs = _extract_records(raw)
        except Exception:
            return out
        if not recs:
            return out

        for rec, is_pixel in recs:
            try:
                eid_r, ev_r, uid_r, did_r, plat_r, ver_r, sdk_r, dbg_r, env_r, cts_r, sat_r, rat_r = _extract_fields(rec)
                sdk_s = _extract_sdk(sdk_r)
                if _is_debug(dbg_r, env_r, ver_r, sdk_s):
                    continue
                eid_s, eid_k = _clean_event_id(eid_r)
                if eid_s is None or eid_k is None or eid_k in self._emitted:
                    continue
                ts_int, usable, r_int = _compute_time(rat_r, cts_r, sat_r)
                if ts_int is None:
                    continue
                self._advance_wm(r_int)

                ev_c = _clean_event_name(ev_r)
                uid = _clean_user_id(uid_r)
                dev = _clean_device_id(did_r)
                plat_c = _clean_platform(plat_r, sdk_s, is_pixel)
                ver = _clean_app_version(ver_r)

                if uid is not None and dev is not None and (ev_c == _SIGN_IN or ev_c == _SIGN_UP):
                    self._add_signin(dev, ts_int, uid)

                if eid_k in self._held_idx:
                    old_dev, e = self._held_idx[eid_k]
                    if e[1] is None and ev_c is not None:
                        e[1] = ev_c
                    if not e[5] and usable:
                        e[2], e[5] = ts_int, True
                    if e[3] is None and plat_c is not None:
                        e[3] = plat_c
                    if e[4] is None and ver is not None:
                        e[4] = ver
                    if uid is not None:
                        self._held_idx.pop(eid_k, None)
                        self._emitted.add(eid_k)
                        e[0] = None
                        out.append(self._row(eid_s, e[1], e[2], uid, old_dev, e[3], e[4]))
                    continue

                if uid is not None or dev is None:
                    self._emitted.add(eid_k)
                    out.append(self._row(eid_s, ev_c, ts_int, uid, dev, plat_c, ver))
                else:
                    e = [eid_k, ev_c, ts_int, plat_c, ver, usable]
                    b = self._held_by_dev.get(dev)
                    if b is None:
                        self._held_by_dev[dev] = [e]
                    else:
                        b.append(e)
                    self._held_idx[eid_k] = (dev, e)
                    if dev in self._signins:
                        self._flushable.add(dev)
            except Exception:
                continue

        if self._seen % _FLUSH_INTERVAL == 0:
            self._flush_settled(out)
        return out

    def finalize(self) -> list[dict[str, str | None]]:
        out: list[dict[str, str | None]] = []
        for dev, entries in self._held_by_dev.items():
            for e in entries:
                try:
                    ek = e[0]
                    if ek is None or ek in self._emitted:
                        continue
                    self._emitted.add(ek)
                    out.append(self._row(_fmt_eid(ek), e[1], e[2], self._next_user(dev, e[2]), dev, e[3], e[4]))
                except Exception:
                    continue
        self._held_by_dev.clear()
        self._held_idx.clear()
        self._flushable.clear()
        return out
