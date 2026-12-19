# Week 01 — The Handoff

> Turning 1,000,000 messy, multi-era JSON lines from a sunset CRM export into a clean, deduplicated, 6-column financial customer table under strict Python standard-library constraints.

## Scorecard

| Metric | Value |
| :--- | :--- |
| **Week ID** | `week-1` |
| **Shape** | `stream` (Python 3.12, stdlib only) |
| **Rank** | **4 / 11** (36.4th percentile · 40 finish points) |
| **Final Score & Accuracy** | **0.8154** (`81.54%` · `4,639,814 / 5,689,926` points) |
| **Work** | `0.86x median` (`46` statements) |
| **Runtime** | `34.395 s` (cap: `600 s`) |
| **Keys Matched** | `835,179 / 951,089` (`87.81%`) |
| **Spurious / Duplicate Rows** | `0` spurious / `0` duplicate (`0` penalty points) |
| **Submissions** | `2` (Submission `#4` crashed in sanity; Submission `#6` scored) |

---

## 1. Problem Overview

### Domain Story
A company is decommissioning a legacy CRM that has been in production since 2019 across multiple countries, three rewrites, and an ownership transition. The CRM engineering team has departed, leaving one final nightly NDJSON export (`1,000,000` lines) that must be normalized into **one clean row per customer** for Finance to close the fiscal year.

### Input Contract & Dirty-Data Hints
Each line is intended to be a single JSON object with documented fields (`customer_id`, `email`, `signup_ts`, `plan`, `seats`, `mrr`), plus arbitrary export bookkeeping keys (`ingested_at`, `source`, `_export_batch`). The brief deliberately embedded clues about the hidden production hazards:

| Clue in Brief | Underlying Production Hazard |
| :--- | :--- |
| *"through 3 rewrites... Fields changed shape and were never migrated back"* | Nested sub-objects (`account`, `contact`) and prefixed flattened keys (`billing_seats`, `billing_mrr`) |
| *"Free-text boxes stood in for picklists"* | Hand-typed `plan` aliases (e.g., `team_plan`), retired/unknown plans (`beta`), and free-text units (`"46 seats"`) |
| *"sold into several countries... Regional teams ran their own instance"* | Localized key names (French: `id_client`, `courriel`, `date_inscription`, `forfait`, `sieges`; Portuguese/Spanish: `id_cliente`, `data_cadastro`, `plano`, `assentos`, `receita_mensal`) and EU number formats |
| *"Integrations wrote on customers' behalf, sometimes twice"* | Duplicate customer records (`at-least-once` delivery) and 12+ string spellings of `null` |
| *"Lines are built by string concatenation, never validated... not every line reads to the end"* | Broken JSON syntax (trailing commas, unescaped quotes), truncated mid-line writes, and non-record log/junk lines |
| *"US product: an ambiguous date is month first. A time with no zone is UTC."* | Mixed date formats (`M/D/YYYY HH:MM`, `YYYY/MM/DD HH:MM:SS`, timezone offsets) and epoch seconds/milliseconds |

### Output Grain, Schema & Scoring
**Grain:** Exactly 1 row per unique `customer_id`. Every emitted row must be a Python `dict` with strictly these 6 keys and exact Python types:

| Output Column | Required Type | Nullable | Contract & Normalization Rule |
| :--- | :--- | :--- | :--- |
| `customer_id` | `str` (PK) | No | `C-#######`, uppercase, trimmed. Row identity; second row for same key costs `-2`. |
| `email` | `str` | Yes | Lowercase, trimmed, bare email address only (`null` if unusable). |
| `signup_at` | `str` | Yes | ISO 8601 UTC timestamp with seconds precision (`YYYY-MM-DDTHH:MM:SSZ`). |
| `plan` | `str` (enum) | Yes | Strictly one of `free`, `pro`, `team`, `enterprise`; anything else is `null`. |
| `seats` | `int` | Yes | Whole integer (`"4"` is wrong). |
| `mrr_usd` | `str` | Yes | USD/month formatted to exactly 2 decimal places (e.g., `"1204.50"`; `89` and `"89.0"` are wrong). |

**Cell Scoring:** `+1` for an exact match (including a correct `null`), `0` for emitting `null` when a real value existed (*silence is free*), `-1` for emitting a wrong non-null value or wrong type, and `-2` for a spurious or duplicate row. The final score is $\text{net points} / \text{possible points}$ rounded to 4 decimals. When two runs tie on accuracy, lower work per record wins.

### Runtime & Environment Constraints
- **Scale:** `1,000,000` sequential `Handler.process(raw)` calls followed by a single `Handler.finalize()` call.
- **Runtime Cap:** 10 minutes (`600 s`) hard gate.
- **Execution Environment:** Python 3.12, no network, no filesystem I/O, restricted to 18 stdlib modules (`collections`, `csv`, `dataclasses`, `datetime`, `decimal`, `enum`, `functools`, `hashlib`, `html`, `itertools`, `json`, `math`, `re`, `string`, `time`, `typing`, `unicodedata`, `zoneinfo`).
- **Crash Semantics:** Any uncaught exception terminates the run immediately (previously emitted rows still count).

---

## 2. Solution Architecture & Design Rationale

[solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py) implements a lightweight, single-pass streaming `Handler` that prioritizes **zero crashes, zero duplicate/spurious rows, and conservative null-fallback** over aggressive recovery.

```mermaid
flowchart TD
    A["Raw NDJSON Line"] --> B{"json.loads(raw)"}
    B -- "Exception" --> DROP1["Return [] (Drop Line)"]
    B -- "Valid JSON" --> C["Normalize customer_id: upper().strip()"]
    C --> D{"Seen in self.customer_ids OR prefix != 'C'?"}
    D -- "Yes" --> DROP2["Return [] (Skip Duplicate / Invalid Key)"]
    D -- "No" --> E["Record ID in self.customer_ids"]
    E --> F["Clean email: lower().strip(), require 1 '@'"]
    F --> G["Clean signup_ts: strict ISO-Z or numeric epoch"]
    G --> H["Clean plan: lower() against 4-value allowlist"]
    H --> I["Clean seats: int() cast with ValueError -> None"]
    I --> J["Clean mrr: truthy check -> float -> ':.2f'"]
    J --> K["Emit 1 Normalized Row Immediately"]
```

### Stage-by-Stage Design Choices
1. **Strict JSON Parse Guard ([solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L47-L50)):** Wraps `json.loads(raw)` in a `try/except` that returns `[]` on parse failure. This prevented crashes on broken/truncated/junk lines and kept throughput fast (`34.395 s`), at the cost of silently dropping recoverable broken and truncated records.
2. **Eager First-Seen Deduplication ([solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L7), [L53-L56](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L53-L56)):** Maintains an in-memory `set` (`self.customer_ids`) of canonicalized uppercase IDs and emits each valid customer immediately on first sight (`finalize()` returns `[]`). Memory stays small (only ID strings, not full row dicts) and duplicate-row penalties are guaranteed to be `0`. The trade-off is that later copies of a customer cannot update or backfill missing fields from an earlier damaged copy.
3. **Key Prefix Gate ([solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L54)):** Checks `customer_id.split("-")[0] != 'C'`, which rejects `None` (`"NONE"`) and non-customer JSON lines, preventing spurious rows (`rows_spurious = 0`).
4. **Defensive Null Fallback (`0` vs `-1` Trade-Off):** For `email`, `signup_at`, `plan`, `seats`, and `mrr_usd`, the handler leans on the scoring asymmetry (*silence is free, wrong values cost `-1`*) by returning `None` whenever a simple parse or allowlist check fails:
   - `email` ([L59-L61](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L59-L61)): lowercases, strips, and rejects strings that do not split on `"@"` into exactly 2 parts (which incidentally nulls out plain-text null spellings like `"none"` or `"N/A"`).
   - `signup_at` ([L64-L78](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L64-L78)): accepts exact `"%Y-%m-%dT%H:%M:%SZ"` strings or numeric `int`/`float` epoch seconds via `datetime.utcfromtimestamp`.
   - `plan` ([L81-L84](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L81-L84)): checks `record.get('plan').lower()` against `{'pro', 'free', 'team', 'enterprise'}`. *(Latent crash risk: if `plan` were ever JSON `null` or absent on a row with a valid top-level `customer_id`, `.lower()` would raise `AttributeError`; it also omits `.strip()`.)*
   - `seats` ([L87-L94](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L87-L94)): attempts `int(seats)` for `str`/`float`/`int`, returning `None` on `ValueError`.
   - `mrr_usd` ([L97-L102](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L97-L102)): formats truthy values via `f"{float(mrr_usd):.2f}"`, falling back to `None` on `ValueError`/`TypeError`. *(Subtle bug: `if mrr_usd:` is falsy for `0`, `0.0`, and `""`, passing them through unformatted, and `float("NaN")` formats as `"nan"` instead of `None`.)*

### Submission Evolution
Two submissions were made before the freeze:

| Submission | Timestamp (UTC) | Statements | Sanity Result | Key Change |
| :--- | :--- | :---: | :--- | :--- |
| **#4** | `2026-09-14T04:56:01Z` | 44 | **Crashed** at record 94 (`93` rows out) | Initial implementation; crashed with `ValueError: invalid literal for int() with base 10: '10 seats'` at line 89 (`seats = int(seats)`). Also used direct bracket indexing `record["customer_id"]` and `record["email"]`. |
| **#6** *(Final)* | `2026-09-14T12:53:11Z` | 46 | **OK** (`300/300` rows, `0.086 s`, projected `24.1 s`) | Switched `record["customer_id"]` and `record["email"]` to safe `.get(...)` lookups, and wrapped `seats = int(seats)` in `try ... except ValueError: seats = None`. |

---

## 3. Scoring & Per-Field Accuracy

| Field | Possible | Correct (`+1`) | Wrong (`-1`) | Missed (`0`) | Accuracy % (`Correct / Possible`) | Net Score % (`(Correct - Wrong) / Possible`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `customer_id` | 951,089 | 835,179 | 0 | 115,910 | 87.81% | 87.81% |
| `email` | 949,491 | 784,500 | 21,666 | 143,325 | 82.62% | 80.34% |
| `signup_at` | 948,803 | 734,107 | 38 | 214,658 | 77.37% | 77.37% |
| `plan` | 947,845 | 760,192 | 19 | 187,634 | 80.20% | 80.20% |
| `seats` | 946,814 | 777,902 | 0 | 168,912 | 82.16% | 82.16% |
| `mrr_usd` | 945,884 | 775,564 | 5,907 | 164,413 | 81.99% | 81.37% |
| **Total** | **5,689,926** | **4,667,444** | **27,630** | **994,852** | **82.03%** | **81.54%** |

**Key Observations:**
- **Missed cells dominate point loss (`994,852` missed vs `27,630` wrong):** Dropping `115,910` whole customer records (each worth up to 6 points) accounts for ~695k of the missed cells alone.
- **Wrong-value penalties (`-27,630` pts) concentrated in two fields:** `email` (`21,666` wrong from unstripped display names / `mailto:` prefixes) and `mrr_usd` (`5,907` wrong from falsy `""` pass-through and `"nan"` float formatting).
- **`signup_at` had the lowest field accuracy (`77.37%`)** because two independent unhandled hazards (`date_formats` and `epoch_ts`) each hit 8% of the stream.

---

## 4. Hazard Analysis (Post-Reveal)

All 16 hazards from `result.hazards`, sorted from lowest to highest survival rate:

| Hazard | Rate | Records | Survived % | Handled | Threatens |
| :--- | ---: | ---: | ---: | :---: | :--- |
| **Truncated lines** (`truncated`) | 0.8% | 5,938 | 1.8% | No | `customer_id`, `email`, `signup_at`, `plan`, `seats`, `mrr_usd` |
| **Localized key names** (`foreign_keys`) | 5.0% | 47,392 | 1.9% | No | `customer_id`, `email`, `signup_at`, `plan`, `seats`, `mrr_usd` |
| **Broken JSON structure** (`broken_json`) | 6.0% | 57,159 | 11.7% | No | `customer_id`, `email`, `signup_at`, `plan`, `seats`, `mrr_usd` |
| **Nesting and flattening** (`nesting`) | 10.0% | 95,371 | 50.1% | No | `customer_id`, `email`, `plan`, `seats`, `mrr_usd` |
| **Mixed date formats** (`date_formats`) | 8.0% | 69,795 | 69.1% | No | `signup_at` |
| **Plan aliases** (`plan_alias`) | 6.0% | 53,033 | 69.1% | No | `plan` |
| **Emails with display names** (`email_forms`) | 4.0% | 32,210 | 71.1% | No | `email` |
| **Numbers as strings** (`numeric_strings`) | 5.0% | 44,731 | 71.4% | No | `seats`, `mrr_usd` |
| **Epoch seconds or millis** (`epoch_ts`) | 8.0% | 76,438 | 75.0% | No | `signup_at` |
| **Padding and casing** (`whitespace_case`) | 12.0% | 105,397 | 78.5% | Yes | `customer_id`, `plan`, `email` |
| **Export bookkeeping fields** (`extra_fields`) | 10.0% | 94,931 | 82.0% | Yes | *(none)* |
| **Key order changes** (`key_order`) | 30.0% | 284,238 | 82.1% | Yes | *(none)* |
| **Nulls spelled as strings** (`null_spellings`) | 30.0% | 128,801 | 82.6% | Yes | `email`, `seats`, `mrr_usd` |
| **Plans outside the contract** (`plan_unknown`) | 1.0% | 9,564 | 83.5% | Yes | `plan` |
| **Duplicate records** (`duplicates`) | 4.0% | 37,426 | 87.9% | Yes | *(none)* |
| **Lines that are not records** (`junk_lines`) | 1.0% | 0 | 100.0% | No | *(none)* |

> **Why do `handled: true` hazards sit near ~82% survival?** Multiple hazards occur independently on the same record. Even when a hazard like `key_order` or `extra_fields` is 100% handled, ~18% of those rows also carry an unhandled hazard (`broken_json`, `foreign_keys`, `nesting`, etc.), pulling their survival rate toward the `82.03%` stream baseline.

### What Went Wrong & Root Causes

#### A. Structural / Whole-Record Hazards (Biggest Impact)

1. **`broken_json` — Broken JSON structure (`11.7%` survived · `57,159` records · `302,725` lost field points)**
   - **Hidden pattern:** The exporter builds lines via string concatenation instead of a JSON serializer, emitting trailing commas, unescaped quotes, or malformed delimiters.
   - **Concrete failure:** `{"customer_id": "C-0262933", ..., "mrr": 25843.5,}` -> `customer_id`: expected `"C-0262933"`, got `None` (entire row dropped).
   - **Root cause:** [solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L47-L50) runs strict `json.loads(raw)` and immediately returns `[]` on any exception.
   - **Fix:** Add a staged fallback parser when `json.loads` fails: first repair common JSON syntax flaws (strip trailing commas before `}`/`]`, normalize single quotes/unquoted keys, fix unescaped interior quotes) and retry `json.loads`; if that still fails, fall back to a regex/tokenizer key-value extractor.

2. **`nesting` — Nesting and flattening (`50.1%` survived · `95,371` records · `284,611` lost field points)**
   - **Hidden pattern:** Three CRM rewrites moved fields into sub-objects (`account`, `contact`, `billing`) or flattened them with prefixes (`billing_seats`, `billing_mrr`) without backfilling old rows.
   - **Concrete failure:** `{"customer_id": "C-0144148", ..., "contact": {"email": "diego_silva62@umbrella.org"}}` -> `email`: expected `"diego_silva62@umbrella.org"`, got `None`. Similarly, `{"account": {"customer_id": "C-0373799", "plan": "team"}, ...}` dropped the entire row, and `{"billing_seats": 9, "billing_mrr": 301.14, ...}` missed `seats` and `mrr_usd`.
   - **Root cause:** [solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L53-L97) only performs flat top-level `record.get(...)` lookups.
   - **Fix:** Recursively flatten nested `dict` values into a canonical key map before field extraction (keeping leaf keys and stripping known namespace prefixes like `billing_`, `account_`, `contact_`).

3. **`foreign_keys` — Localized key names (`1.9%` survived · `47,392` records · `278,225` lost field points)**
   - **Hidden pattern:** Regional CRM instances localized JSON field labels (e.g., French `id_client`/`courriel`/`date_inscription`/`forfait`/`sieges`, Portuguese/Spanish `id_cliente`/`data_cadastro`/`plano`/`assentos`/`receita_mensal`, and other locales) and pooled them without translation.
   - **Concrete failure:** `{"id_client": "C-0191662", "courriel": "zoe_dubois42@outlook.com", "date_inscription": "1760871094000", "forfait": "free", "sieges": null, "mrr": 0.0}` -> `customer_id`: expected `"C-0191662"`, got `None` (entire row dropped).
   - **Root cause:** [solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L53-L97) hardcodes only the 6 English key names.
   - **Fix:** Maintain a multilingual alias dictionary mapping known localized keys to canonical names, plus value-shape inference as a fallback (e.g., matching `^C-\d+$` for `customer_id` and `@` for `email` when keys are unfamiliar).

4. **`truncated` — Truncated lines (`1.8%` survived · `5,938` records · `18,669` lost field points)**
   - **Hidden pattern:** Buffer/timeout cutoffs terminated lines mid-write; every complete key-value pair before the cut is valid customer data.
   - **Concrete failure:** `{"customer_id": "C-0136229", "email": "minashah@umbrella.org", "signup_ts": "2023-10-05T09:28:25Z", "plan": "f` -> `customer_id`: expected `"C-0136229"`, got `None`.
   - **Root cause:** [solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L47-L50) discards the whole line on `JSONDecodeError`.
   - **Fix:** For unclosed JSON lines, trim back to the last complete `,`-delimited key-value pair (or use a state-machine/regex scanner that only commits values terminated by `,` or `}`), close open braces, and emit the partial record with `None` for any truncated/missing fields.

#### B. Field-Level Parsing & Normalization Hazards

5. **`date_formats` — Mixed date formats (`69.1%` survived · `69,795` records · `129,129` lost field points)**
   - **Hidden pattern:** Multiple writers emitted non-`Z` ISO offsets (`2016-09-17T14:28:33-04:00`), slash dates (`2016/02/21 21:18:38`), US month-first dates (`1/15/2023 03:53`), and zoneless timestamps.
   - **Concrete failure:** `{"customer_id": "C-0223338", ..., "signup_ts": "1/15/2023 03:53"}` -> `signup_at`: expected `"2023-01-15T03:53:00Z"`, got `None`.
   - **Root cause:** [solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L65-L70) only tries a single format string (`"%Y-%m-%dT%H:%M:%SZ"`).
   - **Fix:** Use `datetime.fromisoformat()` first (handles offsets, fractional seconds, space separators, and `Z` in Python 3.12), then cascade through explicit `strptime` formats (US `%m/%d/%Y` before `%d/%m/%Y` per Finance's month-first rule, plus `%Y/%m/%d`, month-name formats, and date-only variants). Attach `timezone.utc` when `tzinfo is None`, convert offsets with `.astimezone(timezone.utc)`, and format to `"%Y-%m-%dT%H:%M:%SZ"`.

6. **`epoch_ts` — Epoch seconds or millis (`75.0%` survived · `76,438` records · `114,190` lost field points)**
   - **Hidden pattern:** Upstream services serialized epochs as seconds or milliseconds, and frequently as numeric strings (`"1747324557"`, `"1760871094000"`).
   - **Concrete failure:** `{"customer_id": "C-0302528", ..., "signup_ts": "1747324557"}` -> `signup_at`: expected `"2025-05-15T15:55:57Z"`, got `None`; `"date_inscription": "1760871094000"` also fails both string handling and `utcfromtimestamp` range limits.
   - **Root cause:** [solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L65-L76) never parses numeric strings as epochs and never scales millisecond values (`>= 1e11`) down by `1000` (and omits `OverflowError` / `OSError` catches alongside `ValueError`).
   - **Fix:** Check for numeric strings (`re.fullmatch(r"-?\d+(?:\.\d+)?", s)`) and numeric `int`/`float` (excluding `bool`). If `abs(val) >= 1e11`, divide by `1000` (and `1e6` if microseconds). Convert with `datetime.fromtimestamp(ts, tz=timezone.utc)` inside a reasonable year guard (e.g., `2000–2035`).

7. **`plan_alias` — Plan aliases (`69.1%` survived · `53,033` records · `98,039` lost field points)**
   - **Hidden pattern:** Years of free-text input and picklist renames produced synonyms, suffixes, abbreviations, and localized tier names (e.g., `team_plan`, `professional`, `ent`, `starter`, `business`, etc.).
   - **Concrete failure:** `{"customer_id": "C-0302528", ..., "plan": "team_plan"}` -> `plan`: expected `"team"`, got `None` (example reported `signup_at` first, while `plan_alias` directly caused `plan` to miss).
   - **Root cause:** [solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L81-L84) only checks exact membership in `{'pro', 'free', 'team', 'enterprise'}`.
   - **Fix:** Normalize `plan` by stripping whitespace, lowercasing, removing common noise words/separators (`_plan`, `-plan`, ` plan`, `tier`), and mapping a curated alias table (plus safe prefix/keyword matching while keeping retired plans like `beta`, `trial`, `legacy`, `internal` mapped to `None`).

8. **`numeric_strings` — Numbers as strings (`71.4%` survived · `44,731` records · `76,578` lost field points)**
   - **Hidden pattern:** Human-formatted numbers include trailing units (`"46 seats"`), currency symbols (`"$1,200.50"`, `"€89,00"`), thousands separators, and European decimal commas (`"1.204,50"` or `"89,50"`).
   - **Concrete failure:** `{"customer_id": "C-0294609", ..., "seats": "46 seats"}` -> `seats`: expected `46`, got `None`.
   - **Root cause:** [solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L88-L92) calls `int(seats)` directly and [L98-L102](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L98-L102) calls `float(mrr_usd)` directly with no stripping of units, currency markers, or locale separators.
   - **Fix:** Write dedicated parsers: for `seats`, strip whitespace and unit suffixes (`seats`, `users`, `licenses`), remove thousands commas, parse via `Decimal`, and confirm the value is a non-negative whole integer (excluding `bool`); for `mrr_usd`, strip currency symbols/codes (`$`, `USD`, `/mo`), detect EU comma-decimal vs US thousands-comma conventions, parse with `Decimal` (avoiding binary float rounding), and quantize to `Decimal("0.01")`.

9. **`email_forms` — Emails with display names (`71.1%` survived · `32,210` records · `55,638` lost field points & ~`21,666` wrong-value penalties)**
   - **Hidden pattern:** Emails copied from mail clients include display names, angle brackets (`"Luca Haddad <luca_haddad@globex.com>"`), or `mailto:` prefixes.
   - **Concrete failure:** `{"id_client": "C-0500503", "courriel": "Luca Haddad <luca_haddad@globex.com>", ...}` -> on English-keyed rows, `solution.py` passed `"luca haddad <luca_haddad@globex.com>"` straight through as a **wrong** (`-1`) value because it contains exactly one `"@"`.
   - **Root cause:** [solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L59-L61) only validates `len(email.split("@")) == 2`, without extracting the bare address or rejecting spaces/brackets.
   - **Fix:** Extract the address inside `<...>` if present, strip any leading `mailto:` prefix, lowercase and trim, then validate strictly against a bare email regex (`^[^\s<>@]+@[^\s<>@]+\.[^\s<>@]+$`).

#### C. Residual Gaps & Compounding on Handled / Low-Survival Hazards

- **`whitespace_case` (`78.5%` survived · `handled: true`):** Handled for `customer_id` and `email`, but [solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L82) wrote `record.get('plan').lower()` **without `.strip()`**, dropping padded plan strings (e.g., `" pro "`) to `None` and depressing survival ~3.5% below the stream baseline. *(Failure example also compounded with Portuguese key `"id_cliente": "C-0350042 "` -> got `None`, expected `"C-0350042"`.)* **Fix:** Guard `isinstance(plan, str)` and call `plan.strip().lower()`.
- **`null_spellings` (`82.6%` survived · `handled: true`):** Most string nulls (`"none"`, `"N/A"`, `"null"`) failed validation and became `None` by accident, but [solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L98-L102) has two concrete bugs on `mrr_usd`: `if mrr_usd:` is falsy for `""` (emitting `""` verbatim instead of `None`) and `0`/`0.0` (leaving `0.0` unformatted instead of `"0.00"`), while `float("NaN")` succeeds and formats as `"nan"` instead of `None` — directly explaining the `5,907` wrong `mrr_usd` cells. *(Failure example compounded with nested `"account": {"customer_id": "C-0373799"}`.)* **Fix:** Normalize an explicit set of null tokens (`""`, `"null"`, `"none"`, `"n/a"`, `"na"`, `"nan"`, `"-"`, `"nil"`, `"undefined"`, `"unknown"`) to `None` before type parsing, check `if mrr_usd is not None:` instead of truthiness, and reject non-finite numbers (`not math.isfinite(val)`).
- **`duplicates` (`87.9%` survived · `handled: true`):** Keeping a `set` prevented all duplicate-row penalties (`rows_duplicate = 0`), but first-seen-wins discards later copies. If the first record was missing/corrupted or later updated (recall: *"The last row for a key is the one scored"*), the handler kept stale/null fields (`38` wrong `signup_at`, `19` wrong `plan`, plus missed `signup_at` on `C-0508422`). **Fix:** Hold a `dict[str, dict]` keyed by `customer_id` and merge incoming duplicates (overwriting with newer non-null values or preferring later timestamps), emitting all rows in `finalize()`.
- **`extra_fields` (`82.0%`), `key_order` (`82.1%`), `plan_unknown` (`83.5%`) — Pure Compounding (`handled: true`):** All three were handled cleanly by `solution.py` (dict lookup ignores key order, explicit 6-key output drops bookkeeping fields like `_export_batch`/`ingested_at`, and the 4-plan allowlist maps unknown plans like `"beta"` to `None`). Their <95% survival rates reflect co-occurring unhandled hazards on the same rows (e.g., `extra_fields` example had `"2016-09-17T14:28:33-04:00"` -> `date_formats`; `key_order` example had `"id_cliente"` -> `foreign_keys`; `plan_unknown` example had `"billing_seats": 9` -> `nesting`).
- **`junk_lines` (`100.0%` survived · `handled: false` · `0` records):** Produced `0` spurious rows because non-JSON log lines failed `json.loads` and non-customer dicts failed the `'C'` prefix check. However, [solution.py](file:///Users/tobiadeyefa/Desktop/datadriven-weekly.nosync/weeks/week-01/solution.py#L53) does not verify `isinstance(record, dict)` before calling `record.get(...)`—any valid JSON scalar/array junk line (e.g., `[]`, `null`, `"ok"`) would have crashed the stream with `AttributeError`. **Fix:** Add `if not isinstance(record, dict): return []` immediately after parsing.

### What Worked Well
- **Zero crashes across 1,000,000 lines:** Switching bracket lookups to `.get()` and wrapping `int(seats)` in Submission `#6` let the pipeline run cleanly to completion (`run_status: ok`).
- **Zero duplicate or spurious row penalties (`0` / `0`):** The `self.customer_ids` set and `C-` prefix gate completely eliminated `-2` row-level penalties.
- **Clean schema projection and order independence:** Dict-based extraction and explicit 6-column output neutralized `key_order` (30% of stream), `extra_fields` (10%), and `plan_unknown` (1%).
- **High efficiency (`34.395 s` · `0.86x median` work):** Lightweight stdlib logic finished at ~5.7% of the 600-second runtime cap with low memory overhead.

---

## 5. Key Takeaways

1. **Read every sentence of the domain story as a specification.** Every major missed hazard (`broken_json`, `truncated`, `nesting`, `foreign_keys`, `date_formats`, `plan_alias`, `numeric_strings`) was directly telegraphed in the narrative ("string concatenation", "3 rewrites", "regional teams", "free-text boxes", "month first"). Treat narrative clues as a mandatory engineering checklist before coding.
2. **Never let strict JSON parsing be a single point of failure on messy streams.** On string-concatenated or truncated exports, `except: return []` silently sacrifices 7%+ of the entire dataset. Build a layered parser: fast-path `json.loads` -> syntax repair (trailing commas, quotes) -> partial/regex key-value recovery for truncated lines.
3. **Flatten and canonicalize keys before cleaning values.** When schemas evolve across rewrites and locales, separate *structural extraction* (recursively flattening nested dicts, mapping localized/prefixed aliases, and guarding `isinstance(record, dict)`) from *field normalization* so downstream cleaners only handle one canonical shape.
4. **Never use Python truthiness (`if x:`) for nullable numeric fields, and always centralize null-token normalization.** Using `if mrr_usd:` silently skips `0`, `0.0`, and `""`, while `float("NaN")` emits `"nan"`. Normalize an explicit null-spelling set first, check `is not None`, exclude `bool` from `int`/`float` checks, and use `Decimal` for currency.
5. **Merge duplicates in `finalize()` instead of blindly dropping repeats.** In at-least-once streams with partial corruption, holding per-key state and merging/updating fields across duplicate records recovers missing columns and respects last-write-wins semantics—at the cost of memory that still easily fits 1M compact customer rows in Python.
