"""Part A, Tasks 3, 5 and 6: audit, clean and measure the subscriber data."""
import os

import pandas as pd

from schema_check import MISSING, is_missing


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


# ---------------------------------------------------------------------------
# Task 5: cleaning. Each step takes a DataFrame, works on a COPY and returns it,
# so running the whole pipeline twice gives exactly the same result.
# ---------------------------------------------------------------------------

def step1_trim(df):
    """Trim every column and collapse repeated inner spaces ("Asha   Rao" -> "Asha Rao")."""
    df = df.copy()
    df = df.apply(lambda col: col.str.strip().str.replace(r"\s+", " ", regex=True))
    return df


def step2_mark_missing(df):
    """Turn "", NA, null and None into a real missing value (except in cancellation_reason)."""
    df = df.copy()
    for col in df.columns:
        if col == "cancellation_reason":
            continue                      # an empty reason is legitimate: the subscriber did not cancel
        df[col] = df[col].where(~df[col].isin(MISSING))   # keep real values, blank out placeholders
    return df


def step3_standardise(df):
    """Make spellings consistent: name, phone, contract, city."""
    df = df.copy()
    df["name"] = df["name"].str.title()
    df["phone"] = df["phone"].str.replace(r"\D", "", regex=True).str[-10:]   # digits only, last 10
    df["contract"] = df["contract"].str.lower().str.replace(" ", "-").replace("mnth-to-month", "month-to-month")
    df["city"] = df["city"].str.title()
    return df


def step4_dedupe(df):
    """Drop exact copies, then keep only the latest row per subscriber_id. Returns (df, exact, stale)."""
    df = df.copy()
    before = len(df)
    df = df.drop_duplicates()
    exact_dropped = before - len(df)

    before = len(df)
    # newest row last (stable sort keeps file order on a tie), then keep the last row per subscriber
    df = df.sort_values("last_updated", kind="stable").drop_duplicates("subscriber_id", keep="last")
    stale_dropped = before - len(df)
    return df, exact_dropped, stale_dropped


def clean_subscribers(raw):
    """Run the cleaning steps in order. More steps are added in rounds 2 and 3."""
    df = step1_trim(raw)
    df = step2_mark_missing(df)
    df = step3_standardise(df)
    df, exact_dropped, stale_dropped = step4_dedupe(df)
    log = {"exact_duplicates_dropped": exact_dropped, "stale_key_duplicates_dropped": stale_dropped}
    return df, log


def main():
    raw = pd.read_csv("data/raw_subscribers.csv", dtype=str, keep_default_na=False)
    plans = pd.read_csv("data/plans.csv", dtype=str, keep_default_na=False)

    os.makedirs("outputs", exist_ok=True)
    report = audit(raw, plans)
    report.to_csv("outputs/audit_report.csv", index=False)
    print(report.to_string(index=False))

    # Round 1 self-check (targets: 30, 20, 2400 rows, 3 contracts, 8 cities, phones all 10 digits)
    clean, log = clean_subscribers(raw)
    print("\n", log, "| rows:", len(clean))
    print("contracts:", sorted(clean["contract"].dropna().unique()))
    print("cities:", clean["city"].nunique(), "| phone lengths:", clean["phone"].str.len().unique())


if __name__ == "__main__":
    main()
