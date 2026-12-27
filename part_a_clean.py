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


def step5_reject_bad_plans(df, plans):
    """Remove rows whose plan_id is missing or not in plans.csv. Returns (df, rejected)."""
    df = df.copy()
    missing_plan = df["plan_id"].isna()
    unknown_plan = ~missing_plan & ~df["plan_id"].isin(plans["plan_id"])

    rejected = pd.concat([
        pd.DataFrame({"entity": "subscriber", "record_id": df.loc[missing_plan, "subscriber_id"], "reason": "missing_plan_id"}),
        pd.DataFrame({"entity": "subscriber", "record_id": df.loc[unknown_plan, "subscriber_id"], "reason": "unknown_plan_id"}),
    ])
    df = df[~missing_plan & ~unknown_plan]
    return df, rejected


NUMERIC = ["tenure_months", "monthly_charges_inr", "support_calls_30d"]


def step6_numbers(df):
    """Convert to numbers; impossible values become missing."""
    df = df.copy()
    for col in NUMERIC:
        df[col] = pd.to_numeric(df[col], errors="coerce")          # bad text -> NaN
    df.loc[~df["tenure_months"].between(1, 72), "tenure_months"] = None
    df.loc[df["monthly_charges_inr"] <= 0, "monthly_charges_inr"] = None
    return df


def step7_impute(df):
    """Fill missing numbers with a median, and flag which values were filled."""
    df = df.copy()
    for col in NUMERIC:
        df[col + "_imputed"] = df[col].isna()

    df["tenure_months"] = df["tenure_months"].fillna(df["tenure_months"].median())
    df["support_calls_30d"] = df["support_calls_30d"].fillna(df["support_calls_30d"].median())
    plan_median = df.groupby("plan_id")["monthly_charges_inr"].transform("median")
    df["monthly_charges_inr"] = df["monthly_charges_inr"].fillna(plan_median)
    return df


def step8_dates(df):
    """Parse signup_date to YYYY-MM-DD; unreadable dates become "" and are flagged."""
    df = df.copy()
    parsed = pd.to_datetime(df["signup_date"], errors="coerce")
    df["signup_date_invalid"] = parsed.isna()
    df["signup_date"] = parsed.dt.strftime("%Y-%m-%d").fillna("")
    return df


def clean_subscribers(raw, plans):
    """Run the cleaning steps in order. Steps 9-10 are added in round 3."""
    df = step1_trim(raw)
    df = step2_mark_missing(df)
    df = step3_standardise(df)
    df, exact_dropped, stale_dropped = step4_dedupe(df)
    df, rejected = step5_reject_bad_plans(df, plans)
    df = step6_numbers(df)
    df = step7_impute(df)
    df = step8_dates(df)
    log = {
        "exact_duplicates_dropped": exact_dropped,
        "stale_key_duplicates_dropped": stale_dropped,
        "rejected_subscribers": len(rejected),
        "imputed_tenure_months": int(df["tenure_months_imputed"].sum()),
        "imputed_monthly_charges_inr": int(df["monthly_charges_inr_imputed"].sum()),
        "imputed_support_calls_30d": int(df["support_calls_30d_imputed"].sum()),
        "signup_date_invalid_flagged": int(df["signup_date_invalid"].sum()),
    }
    return df, log, rejected


def main():
    raw = pd.read_csv("data/raw_subscribers.csv", dtype=str, keep_default_na=False)
    plans = pd.read_csv("data/plans.csv", dtype=str, keep_default_na=False)

    os.makedirs("outputs", exist_ok=True)
    report = audit(raw, plans)
    report.to_csv("outputs/audit_report.csv", index=False)
    print(report.to_string(index=False))

    # Self-check. Targets: exact 30, stale 20, rejected 12, imputed 96 / 68 / 25, invalid dates 18, rows 2388,
    # and no missing numbers left.
    clean, log, rejected = clean_subscribers(raw, plans)
    for key, value in log.items():
        print(f"{key:32} {value}")
    print("rows:", len(clean), "| rejected reasons:", rejected["reason"].value_counts().to_dict())
    print("missing numbers left:", clean[NUMERIC].isna().sum().to_dict())


if __name__ == "__main__":
    main()
