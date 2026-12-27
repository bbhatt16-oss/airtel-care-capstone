"""Part A, Task 2: fetch every ticket from the mock API with paging, retries and backoff."""
import json
import os
import time

import requests

from mock_api import MockTicketAPI

MAX_FAILURES = 5


def get_page(api, page, per_page, headers, sleep, stats):
    """Fetch ONE page, retrying on 429/timeout. Returns the list of rows."""
    failures = 0                      # consecutive failures on THIS page
    while True:
        stats["api_calls"] += 1       # count every attempt, including the ones that fail
        try:
            resp = api.get(page=page, per_page=per_page, headers=headers)
        except requests.exceptions.Timeout:
            # The server never answered. A timeout is temporary, so retry the same page.
            stats["timeouts"] += 1                # record it for ingest_report.json
            failures += 1                         # one more failure in a row on this page
            wait = 2 ** (failures - 1)            # exponential backoff: 1, 2, 4, 8 ... seconds
            sleep(wait)                           # injected sleep: the batch run passes a no-op
            stats["simulated_wait_seconds"] += wait   # running total of every wait
            if failures >= MAX_FAILURES:          # 5 failures in a row: stop rather than loop forever
                raise RuntimeError(f"Page {page}: {failures} consecutive failures, giving up")
            continue                              # back to the top of the loop: same page again

        if resp.status_code in (400, 401):
            # 400 = bad request (e.g. per_page > 100), 401 = missing or wrong token.
            # The request itself is wrong, so retrying would give the same answer: stop at once.
            raise RuntimeError(f"Status Code is: {resp.status_code}")   # code kept in the message for check_auth_failure()

        if resp.status_code == 429:
            # Track the number of API requests rejected due to rate limiting.
            stats["rate_limited_429"] += 1
            failures += 1

            # Stop retrying once the maximum allowed consecutive failures is reached.
            if failures >= MAX_FAILURES:
                raise RuntimeError(
                    f"Page {page}: {failures} consecutive failures, giving up"
                )

            # Read the server-recommended retry delay from the Retry-After response header.
            retry_after = resp.headers.get("Retry-After")

            # Honor the server's retry delay; otherwise, use exponential backoff.
            wait = int(retry_after) if retry_after else 2 ** (failures - 1)

            # Pause before retrying to avoid sending another request too soon.
            sleep(wait)

            # Maintain the cumulative time spent waiting due to API rate limits.
            stats["simulated_wait_seconds"] += wait

            # Retry the current page without moving to the next page.
            continue

        return resp.json()            # success: the counter resets on the next page


def fetch_all(api, per_page=50, sleep=time.sleep):
    token = os.environ.get("CARE_API_TOKEN", "demo-key")   # never print this
    headers = {"Authorization": "Bearer " + token}
    stats = {"api_calls": 0, "pages_with_data": 0, "rate_limited_429": 0,
             "timeouts": 0, "simulated_wait_seconds": 0}
    rows = []
    page = 1
    while True:
        # TODO: data = get_page(...)
        data = get_page(api,page,per_page,headers,sleep,stats)
        # TODO: if data is empty, break   (the empty page is already counted in api_calls)
        if not data:
            break
        rows += data
        stats["pages_with_data"] += 1
        page += 1
    return rows, stats


def check_auth_failure():
    """Call a fresh API once WITHOUT the header, through the same error handling."""
    stats = {"api_calls": 0, "rate_limited_429": 0, "timeouts": 0, "simulated_wait_seconds": 0}
    try:
        get_page(MockTicketAPI(), 1, 50, headers={}, sleep=lambda s: None, stats=stats)
    except RuntimeError as e:
        # TODO: get the status (401) from your error message
        status = int(str(e).split(":")[-1])
        # TODO: retried = stats["api_calls"] > 1   -> should be False
        retried = stats["api_calls"] > 1
    return status, retried


def main():
    rows, stats = fetch_all(MockTicketAPI(), sleep=lambda s: None)

    os.makedirs("outputs", exist_ok=True)
    # TODO: json.dump(report, f, indent=2) into outputs/ingest_report.json
    seen = set()                       # IDs already kept
    unique = []                        # the rows without duplicates
    for r in rows:
        if r["ticket_id"] not in seen: # first time we meet this ID
            seen.add(r["ticket_id"])   # remember it
            unique.append(r)           # keep this row

    status, retried = check_auth_failure()
    report = {
        "raw_rows_fetched": len(rows),
        "unique_tickets": len(unique),
        "duplicates_removed": len(rows) - len(unique),
        "api_calls": stats["api_calls"],
        "pages_with_data": stats["pages_with_data"],
        "rate_limited_429": stats["rate_limited_429"],
        "timeouts": stats["timeouts"],
        "simulated_wait_seconds": stats["simulated_wait_seconds"],
        "auth_failure_status": status,
        "auth_failure_retried": retried,
    }
    with open("outputs/ingest_report.json", "w") as f:
        json.dump(report, f, indent=2)

    
if __name__ == "__main__":
    main()