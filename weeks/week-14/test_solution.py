"""Comprehensive local verification suite for Week 14 (The Tap)."""

from __future__ import annotations

import json
import pathlib
import time
import tracemalloc

from solution import Handler

WEEK_DIR = pathlib.Path(__file__).resolve().parent
EXPECTED_KEYS = {
    "event_id",
    "event_name",
    "event_time",
    "user_id",
    "device_id",
    "platform",
    "app_version",
}


def run_stream(lines: list[str]) -> list[dict]:
    h = Handler()
    rows: list[dict] = []
    for line in lines:
        rows.extend(h.process(line))
    rows.extend(h.finalize())
    # Strict schema & uniqueness invariants on every run
    seen = set()
    for r in rows:
        assert set(r.keys()) == EXPECTED_KEYS, f"Bad keys: {r.keys()}"
        for k, v in r.items():
            assert v is None or isinstance(v, str), f"Bad type for {k}: {type(v)} ({v!r})"
        assert r["event_id"] is not None
        assert r["event_time"] is not None
        assert r["event_id"] not in seen, f"Duplicate event_id emitted: {r['event_id']}"
        seen.add(r["event_id"])
    return rows


def by_id(rows: list[dict]) -> dict[str, dict]:
    return {r["event_id"]: r for r in rows}


def make_ev(**overrides) -> str:
    base = {
        "event_id": "11111111-2222-4333-8444-555555555555",
        "event": "screen_view",
        "user_id": "12345678",
        "device_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
        "platform": "ios",
        "app_version": "3.5.0",
        "sdk": "ios/4.2.0",
        "debug": False,
        "client_ts": 1796648400,
        "sent_at": 1796648410,
        "received_at": "2026-12-07T13:00:10Z",
    }
    base.update(overrides)
    return json.dumps(base)


# ---------------------------------------------------------------------------
# Stage 1: Exact Sample Verification
# ---------------------------------------------------------------------------


def test_exact_sample_from_challenge_json():
    cj = json.loads((WEEK_DIR / "challenge.json").read_text(encoding="utf-8"))
    sample_raw = cj["brief"]["sample"]
    sample_lines = sample_raw.splitlines() if isinstance(sample_raw, str) else sample_raw
    expected = cj["brief"]["sample_expected"]
    got = run_stream(sample_lines)
    assert len(got) == len(expected)
    assert by_id(got) == by_id(expected)


# ---------------------------------------------------------------------------
# Stage 2: Adversarial Hazard Suite
# ---------------------------------------------------------------------------


def test_event_id_normalization_and_invalid_drops():
    lines = [
        make_ev(event_id="858FE7A484844539BEA6EE5291CA4B00"),
        make_ev(event_id="{5406FBC2-A3B7-4000-B21D-A44514A2E371}"),
        make_ev(event_id="  urn:uuid:5C0CA285_B465_418E_835D_F2EDC66AE6C3  "),
        make_ev(event_id="e9eb10e5%2D8704%2D41e2%2D83b1%2D475e7c75abf0"),
        make_ev(event_id="not-a-uuid"),
        make_ev(event_id=123456),
        make_ev(event_id=None),
        make_ev(event_id=""),
    ]
    rows = by_id(run_stream(lines))
    assert set(rows.keys()) == {
        "858fe7a4-8484-4539-bea6-ee5291ca4b00",
        "5406fbc2-a3b7-4000-b21d-a44514a2e371",
        "5c0ca285-b465-418e-835d-f2edc66ae6c3",
        "e9eb10e5-8704-41e2-83b1-475e7c75abf0",
    }


def test_event_name_variants_aliases_and_unknowns():
    cases = [
        ("00000001-0000-4000-8000-000000000001", "Screen View", "screen_view"),
        ("00000001-0000-4000-8000-000000000002", "addToCart", "add_to_cart"),
        ("00000001-0000-4000-8000-000000000003", "Add-To-Cart", "add_to_cart"),
        ("00000001-0000-4000-8000-000000000004", "Page View", "screen_view"),
        ("00000001-0000-4000-8000-000000000005", "SİGN_İN", "sign_in"),
        ("00000001-0000-4000-8000-000000000006", "log_out", "sign_out"),
        ("00000001-0000-4000-8000-000000000007", "register", "sign_up"),
        ("00000001-0000-4000-8000-000000000008", "evt_purchase", "purchase"),
        ("00000001-0000-4000-8000-000000000009", "AppLaunch", "app_open"),
        ("00000001-0000-4000-8000-000000000010", "Screen%20View", "screen_view"),
        ("00000001-0000-4000-8000-000000000011", "scroll_depth", None),
        ("00000001-0000-4000-8000-000000000012", "checkout_started", None),
        ("00000001-0000-4000-8000-000000000013", "null", None),
        ("00000001-0000-4000-8000-000000000014", "", None),
    ]
    lines = [make_ev(event_id=eid, event=raw_ev) for eid, raw_ev, _ in cases]
    rows = by_id(run_stream(lines))
    for eid, _, exp in cases:
        assert rows[eid]["event_name"] == exp, f"Failed for {eid}: got {rows[eid]['event_name']}, expected {exp}"


def test_event_time_clocks_calendars_units_and_bounds():
    lines = [
        # 1. Wrong phone clock (year 1999) but valid 30s wait
        make_ev(
            event_id="00000002-0000-4000-8000-000000000001",
            client_ts=946684800,
            sent_at=946684830,
            received_at="2026-12-07T13:00:56Z",
        ),
        # 2. Exact 7-day wait (604800s) -> valid!
        make_ev(
            event_id="00000002-0000-4000-8000-000000000002",
            client_ts=1796043656,
            sent_at=1796648456,
            received_at="2026-12-07T13:00:56Z",
        ),
        # 3. Wait > 7 days (604801s) -> unusable -> fallback to received_at
        make_ev(
            event_id="00000002-0000-4000-8000-000000000003",
            client_ts=1796043655,
            sent_at=1796648456,
            received_at="2026-12-07T13:00:56Z",
        ),
        # 4. Negative wait (sent_at < client_ts) -> unusable -> fallback to received_at
        make_ev(
            event_id="00000002-0000-4000-8000-000000000004",
            client_ts=1796648500,
            sent_at=1796648456,
            received_at="2026-12-07T13:00:56Z",
        ),
        # 5. Milliseconds epoch (13 digits)
        make_ev(
            event_id="00000002-0000-4000-8000-000000000005",
            client_ts=1796648426000,
            sent_at=1796648456000,
            received_at="2026-12-07T13:00:56Z",
        ),
        # 6. Mixed units: client_ts in ms, sent_at in seconds
        make_ev(
            event_id="00000002-0000-4000-8000-000000000006",
            client_ts=1796648426000,
            sent_at=1796648456,
            received_at="2026-12-07T13:00:56Z",
        ),
        # 7. Thai Buddhist Era ISO dates (+543 years, year 2569) with Thai digits
        make_ev(
            event_id="00000002-0000-4000-8000-000000000007",
            client_ts="๒๕๖๙-๑๒-๐๗T๑๓:๐๐:๒๖Z",
            sent_at="2569-12-07T13:00:56Z",
            received_at="2026-12-07T13:00:56Z",
        ),
        # 8. Buddhist Era Unix seconds (~1.893e10, 11 digits — must NOT divide by 1000!)
        make_ev(
            event_id="00000002-0000-4000-8000-000000000008",
            client_ts=18934560000,
            sent_at=18934560030,
            received_at="2026-12-07T13:00:56Z",
        ),
        # 9. Japanese Reiwa year 0008 + Arabic-Indic digits + 12-hour PM
        make_ev(
            event_id="00000002-0000-4000-8000-000000000009",
            client_ts="0008-12-07 01:00:26 PM",
            sent_at="0008-12-07 01:00:56 PM",
            received_at="2026-12-07T13:00:56Z",
        ),
        # 10. Persian Solar Hijri (Jalali 1405-09-16) + Arabic-Indic digits
        make_ev(
            event_id="00000002-0000-4000-8000-000000000010",
            client_ts="١٤٠٥-٠٩-١٦T١٣:٠٠:٢٦Z",
            sent_at="1405-09-16T13:00:56Z",
            received_at="2026-12-07T13:00:56Z",
        ),
        # 11. Received_at with timezone offset + fractional seconds
        make_ev(
            event_id="00000002-0000-4000-8000-000000000011",
            client_ts=1796648426,
            sent_at=1796648456,
            received_at="2026-12-07T08:00:56.789-05:00",
        ),
        # 12. Missing client_ts/sent_at -> fallback to received_at
        make_ev(
            event_id="00000002-0000-4000-8000-000000000012",
            client_ts=None,
            sent_at=None,
            received_at="2026-12-07T13:00:56Z",
        ),
        # 13. Apple Cocoa epoch (2001) on client_ts vs Unix epoch on sent_at
        make_ev(
            event_id="00000002-0000-4000-8000-000000000013",
            client_ts=1796648426 - 978307200,
            sent_at=1796648456,
            received_at="2026-12-07T13:00:56Z",
        ),
    ]
    rows = by_id(run_stream(lines))
    assert rows["00000002-0000-4000-8000-000000000001"]["event_time"] == "2026-12-07T13:00:26Z"
    assert rows["00000002-0000-4000-8000-000000000002"]["event_time"] == "2026-11-30T13:00:56Z"
    assert rows["00000002-0000-4000-8000-000000000003"]["event_time"] == "2026-12-07T13:00:56Z"
    assert rows["00000002-0000-4000-8000-000000000004"]["event_time"] == "2026-12-07T13:00:56Z"
    assert rows["00000002-0000-4000-8000-000000000005"]["event_time"] == "2026-12-07T13:00:26Z"
    assert rows["00000002-0000-4000-8000-000000000006"]["event_time"] == "2026-12-07T13:00:26Z"
    assert rows["00000002-0000-4000-8000-000000000007"]["event_time"] == "2026-12-07T13:00:26Z"
    assert rows["00000002-0000-4000-8000-000000000008"]["event_time"] == "2026-12-07T13:00:26Z"
    assert rows["00000002-0000-4000-8000-000000000009"]["event_time"] == "2026-12-07T13:00:26Z"
    assert rows["00000002-0000-4000-8000-000000000010"]["event_time"] == "2026-12-07T13:00:26Z"
    assert rows["00000002-0000-4000-8000-000000000011"]["event_time"] == "2026-12-07T13:00:26Z"
    assert rows["00000002-0000-4000-8000-000000000012"]["event_time"] == "2026-12-07T13:00:56Z"
    assert rows["00000002-0000-4000-8000-000000000013"]["event_time"] == "2026-12-07T13:00:26Z"


def test_platform_web_browser_override_and_aliases():
    lines = [
        # Old web SDK reports browser OS ("ios" / "android" / "MacIntel" / "Win32")
        make_ev(event_id="00000003-0000-4000-8000-000000000001", platform="ios", sdk="web/1.4.0"),
        make_ev(event_id="00000003-0000-4000-8000-000000000002", platform="Android", sdk="web/1.4.0"),
        make_ev(event_id="00000003-0000-4000-8000-000000000003", platform="MacIntel", sdk=None),
        make_ev(event_id="00000003-0000-4000-8000-000000000004", platform="Win32", sdk=None),
        make_ev(
            event_id="00000003-0000-4000-8000-000000000005",
            platform="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15",
            sdk=None,
        ),
        make_ev(event_id="00000003-0000-4000-8000-000000000006", platform="İOS", sdk=None),
        make_ev(event_id="00000003-0000-4000-8000-000000000007", platform="iPadOS", sdk="ios/3.0.0"),
        make_ev(event_id="00000003-0000-4000-8000-000000000008", platform="AOS", sdk=None),
    ]
    rows = by_id(run_stream(lines))
    assert rows["00000003-0000-4000-8000-000000000001"]["platform"] == "web"
    assert rows["00000003-0000-4000-8000-000000000002"]["platform"] == "web"
    assert rows["00000003-0000-4000-8000-000000000003"]["platform"] == "web"
    assert rows["00000003-0000-4000-8000-000000000004"]["platform"] == "web"
    assert rows["00000003-0000-4000-8000-000000000005"]["platform"] == "web"
    assert rows["00000003-0000-4000-8000-000000000006"]["platform"] == "ios"
    assert rows["00000003-0000-4000-8000-000000000007"]["platform"] == "ios"
    assert rows["00000003-0000-4000-8000-000000000008"]["platform"] == "android"


def test_device_id_non_unique_nullification_and_no_stitching():
    bad_ids = [
        "00000000-0000-0000-0000-000000000000",
        "00000000000000000000000000000000",
        "9774d56d682e549c",
        "FFFFFFFF-FFFF-FFFF-FFFF-FFFFFFFFFFFF",
        "unknown",
        "opt-out",
    ]
    lines = []
    # Anonymous events with zeroed IDFA followed by a sign_in with zeroed IDFA MUST NOT stitch!
    lines.append(
        make_ev(
            event_id="00000004-0000-4000-8000-000000000001",
            event="screen_view",
            user_id=None,
            device_id="00000000-0000-0000-0000-000000000000",
            client_ts=1796648400,
            sent_at=1796648400,
            received_at="2026-12-07T13:00:00Z",
        )
    )
    lines.append(
        make_ev(
            event_id="00000004-0000-4000-8000-000000000002",
            event="sign_in",
            user_id="99999999",
            device_id="00000000-0000-0000-0000-000000000000",
            client_ts=1796648410,
            sent_at=1796648410,
            received_at="2026-12-07T13:00:10Z",
        )
    )
    for i, bid in enumerate(bad_ids, start=10):
        lines.append(make_ev(event_id=f"00000004-0000-4000-8000-0000000000{i}", device_id=bid))
    # Valid 16-hex Android ID must be kept lowercase
    lines.append(make_ev(event_id="00000004-0000-4000-8000-000000000099", device_id="9FF99C108955B4FC"))

    rows = by_id(run_stream(lines))
    assert rows["00000004-0000-4000-8000-000000000001"]["device_id"] is None
    assert rows["00000004-0000-4000-8000-000000000001"]["user_id"] is None
    assert rows["00000004-0000-4000-8000-000000000002"]["device_id"] is None
    assert rows["00000004-0000-4000-8000-000000000002"]["user_id"] == "99999999"
    for i in range(10, 10 + len(bad_ids)):
        assert rows[f"00000004-0000-4000-8000-0000000000{i}"]["device_id"] is None
    assert rows["00000004-0000-4000-8000-000000000099"]["device_id"] == "9ff99c108955b4fc"


def test_app_version_cleaning_and_build_numbers():
    cases = [
        ("00000005-0000-4000-8000-000000000001", "v3.4.1", "3.4.1"),
        ("00000005-0000-4000-8000-000000000002", "3.4.1 (412)", "3.4.1"),
        ("00000005-0000-4000-8000-000000000003", "3.4.1+build.412", "3.4.1"),
        ("00000005-0000-4000-8000-000000000004", "3.4.1.412", "3.4.1"),
        ("00000005-0000-4000-8000-000000000005", "3.5", "3.5.0"),
        ("00000005-0000-4000-8000-000000000006", 3.5, "3.5.0"),
        ("00000005-0000-4000-8000-000000000007", "٣.٥.٠", "3.5.0"),
        ("00000005-0000-4000-8000-000000000008", "3,4,1", "3.4.1"),
        ("00000005-0000-4000-8000-000000000009", "03.04.01", "3.4.1"),
        ("00000005-0000-4000-8000-000000000010", {"major": 5, "minor": 12, "patch": 0}, "5.12.0"),
        ("00000005-0000-4000-8000-000000000011", "412", None),
        ("00000005-0000-4000-8000-000000000012", 412, None),
        ("00000005-0000-4000-8000-000000000013", "build 412", None),
        ("00000005-0000-4000-8000-000000000014", "1,042", None),
        ("00000005-0000-4000-8000-000000000015", "0.0.0", None),
    ]
    lines = [make_ev(event_id=eid, app_version=v) for eid, v, _ in cases]
    rows = by_id(run_stream(lines))
    for eid, _, exp in cases:
        assert rows[eid]["app_version"] == exp, f"Failed {eid}: {rows[eid]['app_version']} != {exp}"


def test_user_id_cleaning_and_debug_drops():
    lines = [
        make_ev(event_id="00000006-0000-4000-8000-000000000001", user_id=69507017),
        make_ev(event_id="00000006-0000-4000-8000-000000000002", user_id=69507017.0),
        make_ev(event_id="00000006-0000-4000-8000-000000000003", user_id="29,590,216"),
        make_ev(event_id="00000006-0000-4000-8000-000000000004", user_id="٢٩٥٩٠٢١٦"),
        make_ev(event_id="00000006-0000-4000-8000-000000000005", user_id=0),
        make_ev(event_id="00000006-0000-4000-8000-000000000006", user_id="anonymous"),
        make_ev(event_id="00000006-0000-4000-8000-000000000007", user_id=True),
        # Debug builds -> MUST ALL BE DROPPED
        make_ev(event_id="00000006-0000-4000-8000-000000000010", debug=True),
        make_ev(event_id="00000006-0000-4000-8000-000000000011", debug="true"),
        make_ev(event_id="00000006-0000-4000-8000-000000000012", debug=1),
        make_ev(event_id="00000006-0000-4000-8000-000000000013", debug="yes"),
        make_ev(event_id="00000006-0000-4000-8000-000000000014", debug=False, env="development"),
        make_ev(event_id="00000006-0000-4000-8000-000000000015", debug=False, app_version="3.4.1-debug"),
    ]
    rows = by_id(run_stream(lines))
    assert len(rows) == 7
    assert rows["00000006-0000-4000-8000-000000000001"]["user_id"] == "69507017"
    assert rows["00000006-0000-4000-8000-000000000002"]["user_id"] == "69507017"
    assert rows["00000006-0000-4000-8000-000000000003"]["user_id"] == "29590216"
    assert rows["00000006-0000-4000-8000-000000000004"]["user_id"] == "29590216"
    assert rows["00000006-0000-4000-8000-000000000005"]["user_id"] is None
    assert rows["00000006-0000-4000-8000-000000000006"]["user_id"] is None
    assert rows["00000006-0000-4000-8000-000000000007"]["user_id"] is None


def test_pixel_beacons_all_formats():
    lines = [
        # 1. Apache CLF pixel line
        '203.0.113.5 - - [07/Dec/2026:13:01:24 +0000] "GET /p.gif?event_id=00000007-0000-4000-8000-000000000001&event=Screen%20View&user_id=55555555&device_id=abc123def4567890&v=5.12.0 HTTP/1.1" 200 43',
        # 2. ISO-prefixed GET line with &amp; HTML entities
        '2026-12-07T13:01:30Z GET /pixel.gif?eid=00000007-0000-4000-8000-000000000002&amp;ev=Search&amp;uid=&amp;did=abc123def4567890&amp;av=5.12.0 HTTP/1.1',
        # 3. JSON-wrapped pixel URL
        json.dumps({
            "pixel": "/1x1.gif?event_id=00000007-0000-4000-8000-000000000003&event=Add+to+Cart&user_id=66666666&app_version=5.12.0",
            "received_at": "2026-12-07T13:01:40Z",
        }),
    ]
    rows = by_id(run_stream(lines))
    assert len(rows) == 3
    r1 = rows["00000007-0000-4000-8000-000000000001"]
    assert r1["platform"] == "web"
    assert r1["event_name"] == "screen_view"
    assert r1["event_time"] == "2026-12-07T13:01:24Z"
    assert r1["user_id"] == "55555555"
    assert r1["app_version"] == "5.12.0"

    r2 = rows["00000007-0000-4000-8000-000000000002"]
    assert r2["platform"] == "web"
    assert r2["event_name"] == "search"
    assert r2["user_id"] is None

    r3 = rows["00000007-0000-4000-8000-000000000003"]
    assert r3["platform"] == "web"
    assert r3["event_name"] == "add_to_cart"
    assert r3["user_id"] == "66666666"


def test_shared_tablet_mid_visit_signin_and_offline_out_of_order_stitching():
    tablet = "fedcba98-7654-4321-89ab-cdef01234567"
    lines = [
        # 10:00 Dad browses anonymously
        make_ev(
            event_id="00000008-0000-4000-8000-000000000001",
            event="app_open", user_id=None, device_id=tablet,
            client_ts=1796637600, sent_at=1796637600, received_at="2026-12-07T10:00:00Z",
        ),
        # 10:05 Dad signs in -> should stitch 10:00 (and late 10:02 below!)
        make_ev(
            event_id="00000008-0000-4000-8000-000000000002",
            event="sign_in", user_id="10000001", device_id=tablet,
            client_ts=1796637900, sent_at=1796637900, received_at="2026-12-07T10:05:00Z",
        ),
        # 10:10 Dad signs out
        make_ev(
            event_id="00000008-0000-4000-8000-000000000003",
            event="sign_out", user_id="10000001", device_id=tablet,
            client_ts=1796638200, sent_at=1796638200, received_at="2026-12-07T10:10:00Z",
        ),
        # 10:20 Mom browses anonymously (MUST NOT get Dad!)
        make_ev(
            event_id="00000008-0000-4000-8000-000000000004",
            event="search", user_id=None, device_id=tablet,
            client_ts=1796638800, sent_at=1796638800, received_at="2026-12-07T10:20:00Z",
        ),
        # 10:25 Mom signs UP (new account) -> should stitch 10:20 to Mom!
        make_ev(
            event_id="00000008-0000-4000-8000-000000000005",
            event="sign_up", user_id="20000002", device_id=tablet,
            client_ts=1796639100, sent_at=1796639100, received_at="2026-12-07T10:25:00Z",
        ),
        # 10:30 Mom signs out
        make_ev(
            event_id="00000008-0000-4000-8000-000000000006",
            event="sign_out", user_id="20000002", device_id=tablet,
            client_ts=1796639400, sent_at=1796639400, received_at="2026-12-07T10:30:00Z",
        ),
        # 10:40 Kid browses anonymously and NEVER signs in -> stays None!
        make_ev(
            event_id="00000008-0000-4000-8000-000000000007",
            event="screen_view", user_id=None, device_id=tablet,
            client_ts=1796640000, sent_at=1796640000, received_at="2026-12-07T10:40:00Z",
        ),
        # LATE ARRIVING OFFLINE EVENT from 10:02 (arrives at 11:00 after Mom signed in!) -> MUST stitch to DAD (10:05), NOT Mom!
        make_ev(
            event_id="00000008-0000-4000-8000-000000000008",
            event="screen_view", user_id=None, device_id=tablet,
            client_ts=1796637720, sent_at=1796641200, received_at="2026-12-07T11:00:00Z",
        ),
        # RETRY of 10:00 event (sent later, same event_id) -> MUST NOT duplicate!
        make_ev(
            event_id="00000008-0000-4000-8000-000000000001",
            event="app_open", user_id=None, device_id=tablet,
            client_ts=1796637600, sent_at=1796641500, received_at="2026-12-07T11:05:00Z",
        ),
        # RETRY of already-emitted 10:05 event -> MUST NOT duplicate!
        make_ev(
            event_id="00000008-0000-4000-8000-000000000002",
            event="sign_in", user_id="10000001", device_id=tablet,
            client_ts=1796637900, sent_at=1796641600, received_at="2026-12-07T11:06:40Z",
        ),
    ]
    rows = by_id(run_stream(lines))
    assert len(rows) == 8
    assert rows["00000008-0000-4000-8000-000000000001"]["user_id"] == "10000001"
    assert rows["00000008-0000-4000-8000-000000000002"]["user_id"] == "10000001"
    assert rows["00000008-0000-4000-8000-000000000003"]["user_id"] == "10000001"
    assert rows["00000008-0000-4000-8000-000000000004"]["user_id"] == "20000002"
    assert rows["00000008-0000-4000-8000-000000000005"]["user_id"] == "20000002"
    assert rows["00000008-0000-4000-8000-000000000006"]["user_id"] == "20000002"
    assert rows["00000008-0000-4000-8000-000000000007"]["user_id"] is None
    assert rows["00000008-0000-4000-8000-000000000008"]["user_id"] == "10000001"
    assert rows["00000008-0000-4000-8000-000000000008"]["event_time"] == "2026-12-07T10:02:00Z"


def test_malformed_json_nested_batch_and_junk():
    lines = [
        "",
        "   ",
        "ERROR: collector timeout",
        "[]",
        "12345",
        # Double-encoded JSON
        json.dumps(make_ev(event_id="00000009-0000-4000-8000-000000000001")),
        # Trailing comma
        '{"event_id": "00000009-0000-4000-8000-000000000002", "event": "search", "user_id": "111", "device_id": "abcd1234abcd1234", "platform": "android", "app_version": "3.4.1", "sdk": "android/4.0.0", "debug": false, "client_ts": 1796648400, "sent_at": 1796648410, "received_at": "2026-12-07T13:00:10Z",}',
        # Nested Segment-style context + camelCase
        json.dumps({
            "messageId": "00000009-0000-4000-8000-000000000003",
            "eventName": "ScreenView",
            "userId": "222",
            "receivedAt": "2026-12-07T13:00:10Z",
            "sentAt": 1796648410,
            "originalTimestamp": 1796648400,
            "context": {
                "app": {"version": "4.1.2"},
                "device": {"id": "AAAA1111-BBBB-4CCC-8DDD-EEEE22223333"},
                "os": {"name": "iOS"},
                "library": {"name": "ios", "version": "4.0.0"},
            },
        }),
        # Batch envelope with 2 events
        json.dumps({
            "received_at": "2026-12-07T13:00:20Z",
            "sent_at": 1796648420,
            "platform": "android",
            "sdk": "android/4.1.0",
            "app_version": "3.4.1",
            "debug": False,
            "events": [
                {"event_id": "00000009-0000-4000-8000-000000000004", "event": "app_open", "user_id": "333", "device_id": "1122334455667788", "client_ts": 1796648400},
                {"event_id": "00000009-0000-4000-8000-000000000005", "event": "purchase", "user_id": "333", "device_id": "1122334455667788", "client_ts": 1796648415},
            ],
        }),
    ]
    rows = by_id(run_stream(lines))
    assert len(rows) == 5
    assert rows["00000009-0000-4000-8000-000000000003"]["app_version"] == "4.1.2"
    assert rows["00000009-0000-4000-8000-000000000003"]["platform"] == "ios"
    assert rows["00000009-0000-4000-8000-000000000004"]["event_time"] == "2026-12-07T13:00:00Z"
    assert rows["00000009-0000-4000-8000-000000000005"]["event_time"] == "2026-12-07T13:00:15Z"


def test_blind_audit_p0_p1_p2_regressions():
    lines = [
        # P0 #1: Extreme numeric received_at (1e25) must NOT crash, just drop cleanly
        make_ev(event_id="00000010-0000-4000-8000-000000000001", received_at=1e25),
        # P0 #1: Inf in app_version dict must NOT crash
        '{"event_id": "00000010-0000-4000-8000-000000000002", "event": "search", "user_id": "111", "device_id": "abcd1234abcd1234", "platform": "ios", "app_version": {"major": Infinity, "minor": 1}, "sdk": "ios/4.0.0", "debug": false, "client_ts": 1796648400, "sent_at": 1796648410, "received_at": "2026-12-07T13:00:10Z"}',
        # P0 #2: Normal purchase event carrying items list + deep-link url + params must NOT drop or mutate!
        make_ev(
            event_id="00000010-0000-4000-8000-000000000003",
            event="purchase",
            platform="ios",
            sdk=None,
            items=["sku-1", "sku-2"],
            url="myapp://checkout?u=999999&e=search",
            params={"event": "screen_view"},
        ),
        # P1 #3: Dev build tags (-development, -dbg, localized debug="ja") -> ALL DROPPED
        make_ev(event_id="00000010-0000-4000-8000-000000000004", app_version="3.5.0-development"),
        make_ev(event_id="00000010-0000-4000-8000-000000000005", app_version="3.5.0-dbg"),
        make_ev(event_id="00000010-0000-4000-8000-000000000006", debug="ja"),
        # P1 #5: JSON array batch line + Linux armv8l navigator.platform + URL-encoded JSON payload pixel
        json.dumps([
            json.loads(make_ev(event_id="00000010-0000-4000-8000-000000000007", platform="Linux armv8l", sdk=None)),
        ]),
        '2026-12-07T13:00:10Z GET /p.gif?payload=%7B%22event_id%22%3A%2200000010-0000-4000-8000-000000000008%22%2C%22event%22%3A%22search%22%7D HTTP/1.1',
        # P1 #6: Lowercase Buddhist t/z + prefix Japanese PM + GMT+09:00 + ambiguous DD/MM/YYYY rollover
        make_ev(
            event_id="00000010-0000-4000-8000-000000000009",
            client_ts="2569-12-07t13:00:26z",
            sent_at="2569-12-07t13:00:56z",
            received_at="2026-12-07T13:00:56Z",
        ),
        make_ev(
            event_id="00000010-0000-4000-8000-000000000010",
            client_ts="2026年12月7日 午後1:00:26 GMT+00:00",
            sent_at="2026年12月7日 午後1:00:56 GMT+00:00",
            received_at="2026-12-07T13:00:56Z",
        ),
        make_ev(
            event_id="00000010-0000-4000-8000-000000000011",
            client_ts="07/12/2026 23:59:50",
            sent_at="08/12/2026 00:00:20",
            received_at="2026-12-08T00:00:20Z",
        ),
        # P2 #7: Non-hex '+' in event_id must be rejected
        make_ev(event_id="+58fe7a4-8484-4539-bea6-ee5291ca4b00"),
        # P2 #8-11: Build "1,234,567" -> None, dummy Android MAC -> None, Arabic zeros user_id -> None, failed.purchase -> None
        make_ev(
            event_id="00000010-0000-4000-8000-000000000012",
            event="failed.purchase",
            user_id="٠٠٠٠",
            device_id="02:00:00:00:00:00",
            app_version="1,234,567",
        ),
    ]
    rows = by_id(run_stream(lines))
    assert "00000010-0000-4000-8000-000000000001" not in rows
    assert rows["00000010-0000-4000-8000-000000000002"]["app_version"] is None
    assert rows["00000010-0000-4000-8000-000000000003"]["event_name"] == "purchase"
    assert rows["00000010-0000-4000-8000-000000000003"]["platform"] == "ios"
    assert rows["00000010-0000-4000-8000-000000000003"]["user_id"] == "12345678"
    assert "00000010-0000-4000-8000-000000000004" not in rows
    assert "00000010-0000-4000-8000-000000000005" not in rows
    assert "00000010-0000-4000-8000-000000000006" not in rows
    assert rows["00000010-0000-4000-8000-000000000007"]["platform"] == "web"
    assert rows["00000010-0000-4000-8000-000000000008"]["platform"] == "web"
    assert rows["00000010-0000-4000-8000-000000000008"]["event_name"] == "search"
    assert rows["00000010-0000-4000-8000-000000000009"]["event_time"] == "2026-12-07T13:00:26Z"
    assert rows["00000010-0000-4000-8000-000000000010"]["event_time"] == "2026-12-07T13:00:26Z"
    assert rows["00000010-0000-4000-8000-000000000011"]["event_time"] == "2026-12-07T23:59:50Z"
    r12 = rows["00000010-0000-4000-8000-000000000012"]
    assert r12["event_name"] is None
    assert r12["user_id"] is None
    assert r12["device_id"] is None
    assert r12["app_version"] is None


# ---------------------------------------------------------------------------
# Stage 3: Scale, Pace & Memory Benchmark (100k realistic mixed records)
# ---------------------------------------------------------------------------


def test_scale_pace_and_memory_100k():
    n = 100_000
    base_ts = 1796648400
    lines: list[str] = []
    for i in range(n):
        eid = f"{i:08x}-1234-4567-89ab-{i:012x}"
        dev = f"{(i % 15000):08x}-aaaa-4bbb-8ccc-dddddddddddd"
        ts = base_ts + (i * 10)  # Spans ~11.5 days to trigger watermark flush!
        day_off = (i * 10) // 86400
        rem = (i * 10) % 86400
        hh, rem = divmod(rem, 3600)
        mm, ss = divmod(rem, 60)
        recv = f"2026-12-{7 + day_off:02d}T{hh:02d}:{mm:02d}:{ss:02d}Z"
        if i % 20 == 0:
            # Anonymous event
            lines.append(
                f'{{"event_id":"{eid}","event":"screen_view","user_id":null,"device_id":"{dev}","platform":"ios","app_version":"3.5.0","sdk":"ios/4.2.0","debug":false,"client_ts":{ts - 20},"sent_at":{ts},"received_at":"{recv}"}}'
            )
        elif i % 20 == 1:
            # Sign-in event for same device
            prev_dev = f"{((i - 1) % 15000):08x}-aaaa-4bbb-8ccc-dddddddddddd"
            lines.append(
                f'{{"event_id":"{eid}","event":"sign_in","user_id":"{10000000 + (i % 15000)}","device_id":"{prev_dev}","platform":"ios","app_version":"3.5.0","sdk":"ios/4.2.0","debug":false,"client_ts":{ts - 5},"sent_at":{ts},"received_at":"{recv}"}}'
            )
        elif i % 25 == 0:
            # Duplicate retry of previous event
            prev_eid = f"{(i - 1):08x}-1234-4567-89ab-{(i - 1):012x}"
            lines.append(
                f'{{"event_id":"{prev_eid}","event":"screen_view","user_id":"12345678","device_id":"{dev}","platform":"web","app_version":"5.12.0","sdk":"web/3.1.0","debug":false,"client_ts":{ts - 50},"sent_at":{ts},"received_at":"{recv}"}}'
            )
        elif i % 50 == 0:
            # Debug build
            lines.append(
                f'{{"event_id":"{eid}","event":"search","user_id":"12345678","device_id":"{dev}","platform":"android","app_version":"3.4.1","sdk":"android/4.1.0","debug":true,"client_ts":{ts - 5},"sent_at":{ts},"received_at":"{recv}"}}'
            )
        else:
            lines.append(
                f'{{"event_id":"{eid}","event":"Search","user_id":{20000000 + (i % 5000)},"device_id":"{dev}","platform":"ios","app_version":"3.5.0","sdk":"web/3.0.2","debug":false,"client_ts":{ts - 15},"sent_at":{ts},"received_at":"{recv}"}}'
            )

    # Pass 1: Pure wall-clock pace (no tracemalloc overhead)
    t0 = time.perf_counter()
    h = Handler()
    emitted_count = 0
    for line in lines:
        emitted_count += len(h.process(line))
    emitted_count += len(h.finalize())
    dt = time.perf_counter() - t0
    del h

    # Pass 2: Peak memory measurement
    tracemalloc.start()
    h2 = Handler()
    for line in lines:
        h2.process(line)
    h2.finalize()
    cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    del h2

    projected_1m_s = dt * 10.0
    print(f"\n[SCALE 100k] emitted={emitted_count}, time={dt:.2f}s (projected 1M={projected_1m_s:.1f}s / 600s cap), peak_mem={peak/1e6:.1f} MB (projected 1M~={peak*10/1e6:.1f} MB / 512 MB cap)")
    assert projected_1m_s < 100.0, f"Too slow: projected {projected_1m_s:.1f}s for 1M lines"
    assert peak < 40_000_000, f"Memory too high for 100k: {peak/1e6:.1f} MB"
