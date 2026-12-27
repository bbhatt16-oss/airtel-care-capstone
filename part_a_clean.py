"""Part A, Tasks 3, 5 and 6: audit, clean and measure the subscriber data."""
import hashlib
import json
import os
import random
from collections import Counter

import pandas as pd

from mock_api import MockTicketAPI
from part_a_ingest import fetch_all
from schema_check import MISSING, SCHEMA, is_missing, validate_record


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


def step9_billing(df):
    """Flag rows whose total_billed_inr differs from tenure x charges. Totals are NOT changed."""
    df = df.copy()
    total = pd.to_numeric(df["total_billed_inr"], errors="coerce")
    # Only compare where neither number was imputed: a filled-in value cannot prove a mismatch.
    both_real = ~df["tenure_months_imputed"] & ~df["monthly_charges_inr_imputed"]
    df["billing_mismatch"] = both_real & (total != df["tenure_months"] * df["monthly_charges_inr"])
    return df


CLEAN_COLUMNS = ["subscriber_id", "name", "phone", "city", "plan_id", "contract", "tenure_months",
                 "monthly_charges_inr", "support_calls_30d", "autopay", "signup_date", "cancellation_reason",
                 "retention_offer_declined", "churned", "tenure_months_imputed", "monthly_charges_inr_imputed",
                 "support_calls_30d_imputed", "billing_mismatch", "signup_date_invalid"]
INT_COLUMNS = ["tenure_months", "support_calls_30d", "retention_offer_declined", "churned"]


def step10_finalise(df):
    """Sort, cast whole-number columns to int (30, not 30.0) and keep the 19 columns in order."""
    df = df.copy()
    for col in INT_COLUMNS:
        df[col] = df[col].astype(int)
    df = df.sort_values("subscriber_id").reset_index(drop=True)
    return df[CLEAN_COLUMNS]


def clean_subscribers(raw, plans):
    """Run the ten cleaning steps in order."""
    df = step1_trim(raw)
    df = step2_mark_missing(df)
    df = step3_standardise(df)
    df, exact_dropped, stale_dropped = step4_dedupe(df)
    df, rejected = step5_reject_bad_plans(df, plans)
    df = step6_numbers(df)
    df = step7_impute(df)
    df = step8_dates(df)
    df = step9_billing(df)
    df = step10_finalise(df)
    log = {
        "exact_duplicates_dropped": exact_dropped,
        "stale_key_duplicates_dropped": stale_dropped,
        "rejected_subscribers": len(rejected),
        "imputed_tenure_months": int(df["tenure_months_imputed"].sum()),
        "imputed_monthly_charges_inr": int(df["monthly_charges_inr_imputed"].sum()),
        "imputed_support_calls_30d": int(df["support_calls_30d_imputed"].sum()),
        "billing_mismatch_flagged": int(df["billing_mismatch"].sum()),
        "signup_date_invalid_flagged": int(df["signup_date_invalid"].sum()),
    }
    return df, log, rejected


def clean_tickets(subscribers):
    """Fetch tickets (Task 2), drop repeats and tickets of subscribers who were removed."""
    rows, _ = fetch_all(MockTicketAPI(), sleep=lambda s: None)
    tickets = pd.DataFrame(rows).drop_duplicates("ticket_id")
    known = tickets["subscriber_id"].isin(subscribers["subscriber_id"])
    rejected = pd.DataFrame({"entity": "ticket", "record_id": tickets.loc[~known, "ticket_id"],
                             "reason": "orphan_subscriber"})
    tickets = tickets[known].sort_values("ticket_id")
    tickets["created_at"] = pd.to_datetime(tickets["created_at"])
    return tickets[TICKET_COLUMNS], rejected


TICKET_COLUMNS = ["ticket_id", "subscriber_id", "created_at", "category", "channel", "priority", "city",
                  "agent_id", "resolution_hours", "text"]


def clean_usage(subscribers):
    """Drop usage rows of subscribers who are not in the clean table."""
    usage = pd.read_csv("data/monthly_usage.csv", dtype=str, keep_default_na=False)
    known = usage["subscriber_id"].isin(subscribers["subscriber_id"])
    rejected = pd.DataFrame({"entity": "monthly_usage",
                             "record_id": usage.loc[~known, "subscriber_id"] + "|" + usage.loc[~known, "month"],
                             "reason": "orphan_subscriber"})
    return usage[known], rejected


def validation_report(raw, clean):
    """Task 4: run the validator on every raw record and every cleaned record (as strings)."""
    rows = []
    for stage, df in [("raw", raw), ("clean", clean.astype(str))]:
        counts = Counter()
        bad_rows = 0
        for record in df.to_dict("records"):
            errors = validate_record(record, SCHEMA)
            counts.update(errors)
            if errors:
                bad_rows += 1
        for (field, rule), n in sorted(counts.items()):
            rows.append((stage, field, rule, n))
        rows.append((stage, "ALL", "rows_with_any_violation", bad_rows))
    return pd.DataFrame(rows, columns=["stage", "field", "rule", "violations"])


def imputation_experiment(subscribers):
    """Task 6: hide 200 known charges, fill them three ways, and measure the error in rupees."""
    known = subscribers[~subscribers["monthly_charges_inr_imputed"]].sort_values("subscriber_id").reset_index(drop=True)
    rng = random.Random(7)
    hidden = rng.sample(range(len(known)), 200)              # the 200 rows whose charge we pretend not to know
    test = known.loc[hidden]
    rest = known.drop(index=hidden)                          # imputation may only learn from these rows

    truth = test["monthly_charges_inr"]
    guesses = {
        "global_mean": rest["monthly_charges_inr"].mean(),
        "global_median": rest["monthly_charges_inr"].median(),
        "plan_median": test["plan_id"].map(rest.groupby("plan_id")["monthly_charges_inr"].median()),
    }
    rows = [(name, round(float((truth - guess).abs().mean()), 2)) for name, guess in guesses.items()]
    return pd.DataFrame(rows, columns=["strategy", "mae_inr"])


def sha256_of(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def main():
    raw = pd.read_csv("data/raw_subscribers.csv", dtype=str, keep_default_na=False)
    plans = pd.read_csv("data/plans.csv", dtype=str, keep_default_na=False)
    os.makedirs("outputs", exist_ok=True)
    os.makedirs("data/clean", exist_ok=True)

    # Task 3: audit
    audit(raw, plans).to_csv("outputs/audit_report.csv", index=False)

    # Task 5: clean twice and prove both runs write the identical file
    hashes = []
    for _ in range(2):
        subscribers, log, rejected_subs = clean_subscribers(raw, plans)
        subscribers.to_csv(SUBSCRIBERS_OUT, index=False)
        hashes.append(sha256_of(SUBSCRIBERS_OUT))

    tickets, rejected_tickets = clean_tickets(subscribers)
    tickets.to_csv("data/clean/tickets.csv", index=False)
    usage, rejected_usage = clean_usage(subscribers)
    usage.to_csv("data/clean/monthly_usage.csv", index=False)

    pd.concat([rejected_subs, rejected_tickets, rejected_usage]).to_csv("outputs/rejected_rows.csv", index=False)

    log.update({
        "subscribers_out": len(subscribers),
        "tickets_out": len(tickets),
        "usage_rows_out": len(usage),
        "rejected_tickets": len(rejected_tickets),
        "rejected_usage_rows": len(rejected_usage),
        "sha256_run1": hashes[0],
        "sha256_run2": hashes[1],
    })
    with open("outputs/clean_log.json", "w") as f:
        json.dump(log, f, indent=2)

    # Task 4 (second half): validation report, raw and clean stages
    validation_report(raw, subscribers).to_csv("outputs/validation_report.csv", index=False)

    # Task 6: cost of the imputation choice
    experiment = imputation_experiment(subscribers)
    experiment.to_csv("outputs/imputation_experiment.csv", index=False)

    for key, value in log.items():
        print(f"{key:32} {value}")
    print("hashes equal:", hashes[0] == hashes[1])
    print(experiment.to_string(index=False))


SUBSCRIBERS_OUT = "data/clean/subscribers.csv"


if __name__ == "__main__":
    main()
