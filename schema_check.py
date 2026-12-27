"""Part A, Task 4: validate subscriber records against a schema."""
from collections import Counter

import pandas as pd

MISSING = {"", "NA", "null", "None"}

SCHEMA = {
    "subscriber_id": {"type": "str", "required": True},
    "plan_id": {"type": "str", "required": True, "allowed": ["P01", "P02", "P03", "P04", "P05", "P06", "P07", "P08"]},
    "contract": {"type": "str", "required": True, "allowed": ["month-to-month", "one-year", "two-year"]},
    "tenure_months": {"type": "int", "required": True, "min": 1, "max": 72},
    "monthly_charges_inr": {"type": "float", "required": True, "min": 1, "max": 3000},
    "support_calls_30d": {"type": "int", "required": True, "min": 0, "max": 20},
    "autopay": {"type": "str", "required": True, "allowed": ["Yes", "No"]},
}


def is_missing(value):
    # Check whether the input value is None or contains a placeholder/blank value.
    if value is None or value.strip() in MISSING:
        return True # Treat None and predefined missing-value markers as missing.
    # Return False when the value contains valid, non-missing data.
    return False


def safe_int(value):
    try:
        # Attempt to convert the input value into an integer for consistent numeric processing.
        return int(value)
    except (ValueError, TypeError):
        # Return None if conversion fails because the value is invalid or has an unsupported type.
        return None


def safe_float(value):
        # Attempt to convert the input value into an float for consistent numeric processing.
        try:
            return float(value)
        except (ValueError, TypeError):
            # Return None if conversion fails because the value is invalid or has an unsupported type.
            return None

def validate_record(record, schema):
    errors = []
    for field, rules in schema.items():
        value = record.get(field)

        # Rule 1: required
        if is_missing(value):
            if rules.get("required"):
                errors.append((field, "required"))
            continue

        # Rule 2: type
        number = None
        if rules["type"] == "int":
            number = safe_int(value)
        elif rules["type"] == "float":
            number = safe_float(value)
        if rules["type"] in ("int","float") and number is None:
            errors.append((field,"type"))
            continue

        # Rules 3 and 4: min and max (only for number fields)
        if "min" in rules and number < rules["min"]:
            errors.append((field,"min"))
        elif "max" in rules and number > rules["max"]:
            errors.append((field,"max"))

        # Rule 5: allowed
        if "allowed" in rules and value not in rules["allowed"]:
            errors.append((field,"allowed"))

    return errors


if __name__ == "__main__":
    # Self-check on the raw data. The full validation_report.csv is written later by part_a_clean.py.
    raw = pd.read_csv("data/raw_subscribers.csv", dtype=str, keep_default_na=False)
    counts = Counter()
    bad_rows = 0
    for record in raw.to_dict("records"):
        errors = validate_record(record, SCHEMA)
        counts.update(errors)
        if errors:
            bad_rows += 1
    for (field, rule), n in sorted(counts.items()):
        print(f"{field:22} {rule:10} {n}")
    print("rows_with_any_violation", bad_rows)
