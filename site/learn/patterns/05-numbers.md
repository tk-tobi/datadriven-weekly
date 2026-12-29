title: Numbers in disguise
stage: Read one record
summary: The number is there, wearing a currency sign, a comma or the wrong unit.
hazards: numeric_strings energy_units price_units scrap_weighed scrap_other_units scrap_shots cavity_blocked early_departure text_codes
ask: = 01/numeric_strings | What should `seats` be?
ask: = 03/energy_units | Usage is in kWh with 3 decimals. What should `usage_kwh` be?
---
A number formatted for people is text: `$1,204.50`, `46 seats`, `1.204,50 €`. A number in the wrong unit is worse, because it parses. Reading 411 watt hours as 411 kilowatt hours is wrong by a thousand and raises no error.

## How to spot it

Check the range of every measure. A cluster of values 100, 1,000 or 1,000,000 times larger than the rest is a unit, not an outlier. Look for a unit column, or a suffix.

## What to do

Parse to an exact decimal, then convert the unit in a separate step.

```python
import re
from decimal import Decimal, InvalidOperation

def number(value):
    """'$1,204.50', '1.204,50 €' and '46 seats' as exact numbers."""
    text = re.sub(r"[^\d.,-]", "", str(value))
    if "," in text and "." in text:  # the later mark is the decimal one
        cut = max(text.rfind(","), text.rfind("."))
        text = re.sub(r"[.,]", "", text[:cut]) + "." + text[cut + 1:]
    elif re.fullmatch(r"-?\d+,\d{1,2}", text):
        text = text.replace(",", ".")
    else:
        text = text.replace(",", "")
    try:
        return Decimal(text)
    except InvalidOperation:
        return None

TO_KWH = {"kwh": 1, "wh": Decimal("0.001")}

assert number("$1,204.50") == number("1.204,50 €") == Decimal("1204.50")
assert number("46 seats") == 46
assert number("411") * TO_KWH["wh"] == Decimal("0.411")
```

Use decimals for money. Floats cannot hold most cents exactly, and the answer is compared to the last digit. And do not "fix" a negative number on sight: a bus that leaves early has a negative delay, and that is right.
