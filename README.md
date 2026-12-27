# Airtel Care Capstone

An AI/ML capstone project for Airtel customer care.

> **Status:** Part A (ingest, validate, clean) is complete. Parts B to E are added as the project progresses (see [Progress Log](#progress-log)).
>
> All data is synthetic, produced by `generate_data.py`. No real Airtel subscriber, ticket, plan or policy is used.

---

## How to run

Run every command from the repository root, in this order, on a clean clone. Everything runs offline.

```powershell
# 1. Create the environment and install the pinned packages
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2. Generate the raw data (prints: 2450 3582 8 30 16 40 14)
.\.venv\Scripts\python.exe generate_data.py

# 3. Part A: ingest the tickets -> outputs/ingest_report.json
.\.venv\Scripts\python.exe part_a_ingest.py

# 4. Part A: audit, validate and clean -> data/clean/*.csv and
#    outputs/audit_report.csv, validation_report.csv, rejected_rows.csv,
#    clean_log.json, imputation_experiment.csv
.\.venv\Scripts\python.exe part_a_clean.py
```

On macOS or Linux, use `python3 -m venv .venv` and `.venv/bin/python` instead.

---

## Part A answers

### A-1. Audit findings that would distort a churn model most

One of the most important Audit finding is Duplicates. Proof - audit_report.csv has  exact_duplicate_rows 30, key_duplicate_rows_after_exact 20. Problems faced due to it is that some subscribers would count twice, and the 20 outdated rows carry old charges

Another important audit finding is Missing or impossible tenure. Audit_report.csv has missing_tenure_months 90, tenure_out_of_range 6
Customers who have been with the company for a long time are less likely to leave. So, if their tenure is missing or incorrect, we might miss an important factor that helps us understand why customers leave.

Third important finding is Missing or negative charges. Audit_report.csv has missing_monthly_charges_inr 60, monthly_charges_not_positive 8. Charges are one of the most important factors for a customer's leaving or not leaving. So if charges are missing or negative, the model loses the relationship between price and churn.

### A-2. Trade-off: imputation of monthly_charges_inr

The imputation used for monthly_charges_inr is the plan median, with its MAE of INR 50.25. Using the overall global median would have increased the error by around INR 136.90 per subscriber, while using the overall mean would have increased it by approximately INR 144.13 per subscriber. Plan median is worse for a plan with very few subscribers.

---

## Table of Contents

1. [Project Overview](#project-overview)
2. [Environment](#environment)
3. [Setup](#setup)
4. [Verify the Environment](#verify-the-environment)
5. [Key Libraries](#key-libraries)
6. [Project Structure](#project-structure)
7. [What Goes in Git](#what-goes-in-git)
8. [Managing Dependencies](#managing-dependencies)
9. [Data](#data)
10. [Modelling](#modelling)
11. [Running the App](#running-the-app)
12. [Testing](#testing)
13. [Results](#results)
14. [Progress Log](#progress-log)

---

## Project Overview

- **Problem statement:** A telecom care and retention desk holds subscriber records, six months of data usage and three months of support tickets (all ending 31 October 2026) as raw, messy exports. Every number the team quotes is typed in by hand, nobody can trace how a figure was produced, and no design choice has a recorded cost.
- **Objective:** Build one reproducible, offline pipeline that answers four questions in order:
  1. Can the data be trusted, and how does it get in? (Part A)
  2. Is the care service keeping its promise, and what does the evidence say? (Parts B and C)
  3. Who is about to leave, and whom should the team call? (Part D)
  4. Can an assistant answer from policy, refuse safely, and help the team prioritise? (Part E)
- **Success metrics:**
  - Every script runs top to bottom on a clean clone, offline.
  - Every reported number is written by committed code into a committed file under `outputs/`, and matches the brief's reference values or bands.
  - Every Part compares at least two alternatives on measured numbers, states the choice and its cost, and records it in the trade-off ledger.

---

## Environment

| Component | Version |
|---|---|
| Python | 3.14.11 |
| pip | 26.3.1 |
| SQLite (bundled with Python) | 3.50.4 |
| OS used for development | Windows 11 |
| Shell | PowerShell |
| Virtual environment | `.venv` (project root) |

All exact package versions are pinned in [requirements.txt](requirements.txt).

---

## Setup

Run all commands from the **project root** (the folder that contains this README).

### 1. Clone the repository

```powershell
git clone <repo-url>
cd airtel-care-capstone
```

### 2. Create the virtual environment

Make sure Python 3.14 is installed (`py -0` lists installed versions).

```powershell
py -3.14 -m venv .venv
```

### 3. Point to the venv's Python

```powershell
$py = ".\.venv\Scripts\python.exe"
```

> `$py` lasts only for the current PowerShell window. Set it again in a new window, or activate the venv instead:
> ```powershell
> .\.venv\Scripts\Activate.ps1
> ```
> After activation, use plain `python` instead of `& $py`.

### 4. Install dependencies

```powershell
& $py -m pip install --upgrade pip
& $py -m pip install -r requirements.txt
```

---

## Verify the Environment

```powershell
# 1. Confirm pip belongs to the project venv (path should end in airtel-care-capstone\.venv\...)
& $py -m pip --version

# 2. Check for broken or conflicting dependencies
& $py -m pip check
# Expected: No broken requirements found.

# 3. Confirm all key libraries import
& $py -c "import sys, sqlite3, pandas, numpy, scipy, sklearn, imblearn, duckdb, matplotlib, seaborn, streamlit, requests, pytest; print(sys.executable); print('SQLite', sqlite3.sqlite_version); print('Imports OK')"
# Expected: venv python path, SQLite 3.50.4, Imports OK
```

---

## Key Libraries

| Purpose | Library | Version |
|---|---|---|
| Data handling | pandas | 3.1.2 |
| Numerical computing | numpy | 2.5.5 |
| Scientific / statistics | scipy | 1.18.1 |
| Machine learning | scikit-learn | 1.10.0 |
| Imbalanced data (SMOTE, etc.) | imbalanced-learn | 0.14.2 |
| SQL analytics on files | duckdb | 2.0.1 |
| Local database | sqlite3 (standard library) | 3.50.4 |
| Plotting | matplotlib | 3.11.2 |
| Statistical plots | seaborn | 0.13.2 |
| Web app / dashboard | streamlit | 1.68.0 |
| HTTP requests | requests | 2.34.2 |
| Testing | pytest | 9.2.0 |

The full list, including indirect dependencies, is in [requirements.txt](requirements.txt).

---

## Project Structure

```
airtel-care-capstone/
├── .venv/              # Virtual environment (NOT committed)
├── data/               # Datasets (raw data NOT committed; see "What Goes in Git")
├── outputs/            # Generated charts, reports, model files (NOT committed)
├── tests/              # pytest test files
├── .gitignore          # Files and folders git should not track
├── pytest.ini          # pytest config (pythonpath = . so tests can import project code)
├── requirements.txt    # Pinned package versions
└── README.md           # This file
```

Folders to be added as the project grows:

```
├── notebooks/          # Jupyter notebooks for EDA and experiments
├── src/                # Reusable Python code (data prep, features, models)
├── app/                # Streamlit app
└── models/             # Trained model artefacts (NOT committed)
```

---

## What Goes in Git

### Committed

| Item | Why |
|---|---|
| Source code (`src/`, `app/`, `*.py`) | The project itself |
| Notebooks (`notebooks/*.ipynb`), with outputs cleared where practical | Analysis and experiments |
| Tests (`tests/`) | Show the code works |
| `requirements.txt` | Lets anyone rebuild the same environment |
| `README.md` and other docs | Setup and project explanation |
| `.gitignore` | Keeps unwanted files out |
| Small sample or synthetic data, if needed | Lets others run the code |
| `.gitkeep` files in empty folders | Git does not track empty folders |

### Not committed

| Item | Why |
|---|---|
| `.venv/` | Large, machine-specific; rebuild from `requirements.txt` |
| Raw and large datasets (`data/raw/`, `*.csv`, `*.parquet`, `*.db`, `*.duckdb`) | Size, and may contain customer data |
| Trained models (`models/`, `*.pkl`, `*.joblib`) | Large binaries; regenerate from code |
| Generated outputs (`outputs/`) | Regenerated by running the code |
| `__pycache__/`, `.pytest_cache/`, `.ipynb_checkpoints/` | Auto-generated caches |
| Secrets (`.env`, API keys, credentials, `.streamlit/secrets.toml`) | Security |
| IDE settings (`.vscode/`, `.idea/`) | Personal to each developer |

> **Data privacy:** Never commit real customer data such as names, phone numbers or account IDs. Use anonymised or synthetic samples.

---

## Managing Dependencies

After installing or upgrading any package, update `requirements.txt` and commit it:

```powershell
& $py -m pip install <package-name>
& $py -m pip check
& $py -m pip freeze | Set-Content -Encoding ascii requirements.txt
git add requirements.txt
git commit -m "Add <package-name>"
```

---

## Data

_To be added: source, description, size, column dictionary, and how to obtain it._

---

## Modelling

_To be added: approach, features, algorithms, handling of class imbalance, and evaluation method._

---

## Running the App

_To be added._

```powershell
# Example (once the app exists)
& $py -m streamlit run app/app.py
```

---

## Testing

```powershell
& $py -m pytest
```

_Tests to be added._

---

## Results

_To be added: key metrics, charts and findings._

---

## Progress Log

| Date | Milestone |
|---|---|
| 2026-12-13 | Created project folders (`data/`, `outputs/`, `tests/`), set up the Python 3.14.11 virtual environment, installed and verified dependencies, and generated `requirements.txt`. |
| 2026-12-27 | Part A complete: ticket ingest with retries and backoff, raw-data audit, schema validator, ten-step cleaning pipeline, and imputation experiment. All Part A outputs match the brief's reference values. |
