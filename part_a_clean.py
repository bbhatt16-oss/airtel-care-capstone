"""Part A, Tasks 3, 5 and 6: audit, clean and measure the subscriber data."""
import os

import pandas as pd

from schema_check import is_missing


def count_missing(column):
    """How many values in a column are missing (empty after trimming, NA, null, None)."""
    return int(column.apply(is_missing).sum())


def audit(raw, plans):
    """Task 3: count what is wrong with the raw export. Changes nothing."""
    tenure = pd.to_numeric(raw["tenure_months"], errors="coerce")        # text -> number, bad -> NaN
    charges = pd.to_numeric(raw["monthly_charges_inr"], errors="coerce")
    total = pd.to_numeric(raw["total_billed_inr"], errors="coerce")

    no_exact = raw.drop_duplicates()                                       # used by check 3
    valid = tenure.between(1, 72) & (charges > 0)                          # used by check 12
    plan_present = ~raw["plan_id"].apply(is_missing)                       # used by check 14

    checks = [
        # 1. total number of rows
        ("rows", len(raw)),
        # 2. rows that are an exact copy of an earlier row
        ("exact_duplicate_rows", raw.duplicated().sum()),
        # 3. after dropping exact copies, subscriber_ids that still repeat
        ("key_duplicate_rows_after_exact", no_exact.duplicated("subscriber_id").sum()),
        # 4-7. missing values per column
        ("missing_tenure_months", count_missing(raw["tenure_months"])),
        ("missing_monthly_charges_inr", count_missing(raw["monthly_charges_inr"])),
        ("missing_support_calls_30d", count_missing(raw["support_calls_30d"])),
        ("missing_plan_id", count_missing(raw["plan_id"])),
        # 8-9. distinct raw spellings, spaces and case included
        ("contract_distinct_raw", raw["contract"].nunique()),
        ("city_distinct_raw", raw["city"].nunique()),
        # 10. tenures below 1 or above 72
        ("tenure_out_of_range", ((tenure < 1) | (tenure > 72)).sum()),
        # 11. charges of 0 or less
        ("monthly_charges_not_positive", (charges <= 0).sum()),
        # 12. total != tenure x charges, only on rows with a valid tenure and positive charges
        ("billing_total_mismatch", (valid & (total != tenure * charges)).sum()),
        # 13. dates pandas cannot read
        ("unparseable_signup_date", pd.to_datetime(raw["signup_date"], errors="coerce").isna().sum()),
        # 14. plan_ids that are present but not in plans.csv
        ("unknown_plan_id", (plan_present & ~raw["plan_id"].isin(plans["plan_id"])).sum()),
    ]
    return pd.DataFrame([(name, int(value)) for name, value in checks], columns=["check", "value"])


def main():
    raw = pd.read_csv("data/raw_subscribers.csv", dtype=str, keep_default_na=False)
    plans = pd.read_csv("data/plans.csv", dtype=str, keep_default_na=False)

    os.makedirs("outputs", exist_ok=True)
    report = audit(raw, plans)
    report.to_csv("outputs/audit_report.csv", index=False)
    print(report.to_string(index=False))


if __name__ == "__main__":
    main()
