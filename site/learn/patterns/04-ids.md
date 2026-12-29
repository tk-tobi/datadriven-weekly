title: Ids that do not match
stage: Read one record
summary: Two systems hold the same id. One pads it, one drops the zero, one adds a dash.
hazards: whitespace_case email_forms vehicle_forms trip_padding decimal_ids cid_dashes cid_zeros id_url_safe id_padding national_numbers local_seven routing_number filler_f dial_prefix trunk_zero uri_numbers extensions number_dress bare_digits ticket_job_forms panel_digits run_suffix badge_zeros badge_whole edit_bare_id device_as_user double_ids grouped_ids number_user id_case id_plain version_build build_only split_trace base64_ids whole_ids prefixed_ids short_ids short_trace stamped_trace
ask: = 11/trunk_zero | Phone numbers go out as a plus sign and digits. What should `callee` be?
ask: = 11/local_seven | The callee has only 7 digits. Look at the caller. What should `callee` be?
ask: ? 08/cid_zeros | An account id has 10 digits. These have 9. What happened?
---
This is the largest pattern in the archive. An id passes through a spreadsheet, a keypad or a number column, and comes out changed. The join finds nothing, and an inner join hides that by dropping the row.

## How to spot it

Count the rows that find no partner in each join. Then look at the lengths: if an id should have 10 characters and some have 9, 12 or 13, print a few of each.

## What to do

Pick one canonical form and convert both sides to it before joining.

```python
import re

def account_id(value):
    """Ten digits as text, whatever the writer did to them."""
    text = re.sub(r"\.0+$", "", str(value).strip())  # 554028680.0 from a spreadsheet
    digits = re.sub(r"\D", "", text)
    return digits.zfill(10) if 0 < len(digits) <= 10 else None

forms = ["055-402-8680", 554028680, "554028680.0", " 0554028680 "]
assert {account_id(form) for form in forms} == {"0554028680"}
assert account_id("n/a") is None
```

Order matters. Remove the `.0` before you strip punctuation, or it becomes an extra zero. Keep ids as text all the way through, because a number has no leading zeros to keep.

Some changes are arithmetic, not dress. In week 13 a badge reader put a company code above the card number's low 20 bits, so the real badge was the remainder after dividing by 1,048,576. No amount of trimming finds that.
