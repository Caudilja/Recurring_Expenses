# Recurring Expenses

Stores recurring expenses, lists upcoming payments by due date, and records payments.

## Run locally

From this project folder, install Flask and start the service.

```bash
python -m pip install -r requirements.txt
python recurring_expenses.py
```

The service listens at `http://127.0.0.1:5009` and creates `expenses.sqlite3` beside
the script on first launch. Keep `common.py` in the same folder as the script.

## Communication contract

Send request bodies as JSON with `Content-Type: application/json`. Responses
are JSON. Use the ID returned by the create request for later writes.

| Method | Path | JSON request body | Successful response |
|---|---|---|---|
| POST | /expenses | `{"name":"Rent","amount":"900.00","billing_frequency":"monthly","next_due_date":"2026-01-31"}` | 201 and saved record with unique ID |
| GET | /expenses | — | 200 and an array of records, or `[]` when empty |
| POST | /expenses/{id}/payments | `{"due_date":"2026-01-31"}` | 201 and payment result, or 200 on retry |

Invalid fields return HTTP 400 with an `error` field identifying the problem.
Amounts must be positive and are returned as strings with two decimal places. Supported frequencies are weekly, monthly, and yearly. Dates use YYYY-MM-DD.

A successful payment returns `status: "paid"`, `paid_due_date`, and the updated `expense`. Retry with the same expense ID and occurrence date to receive `status: "already_paid"` and the current expense. Unknown IDs return 404. A date that is neither the next scheduled occurrence nor an already recorded occurrence returns 409. Monthly schedules retain the original billing day and use the last day of shorter months.

## Request and receive data from Python

With the service running, this example creates a record and reads it back
from the list. Run it in a separate terminal or from your Main Program.

```python
import json
from urllib.request import Request, urlopen

url = "http://127.0.0.1:5009/expenses"
request = Request(
    url,
    data=json.dumps({'name': 'Rent', 'amount': '900.00', 'billing_frequency': 'monthly', 'next_due_date': '2026-01-31'}).encode("utf-8"),
    headers={"Content-Type": "application/json"},
    method="POST",
)
with urlopen(request, timeout=5) as response:
    created = json.load(response)

with urlopen(url, timeout=5) as response:
    records = json.load(response)

record = next(item for item in records if item["id"] == created["id"])
print(record)
```

## Request sequence

```mermaid
sequenceDiagram
    participant Client as Main Program
    participant API as Flask service
    participant DB as SQLite
    Client->>API: POST /expenses with JSON
    API->>API: Validate fields
    alt Valid fields
        API->>DB: Insert record and commit
        DB-->>API: Saved record ID
        API-->>Client: 201 with saved record
    else Invalid fields
        API-->>Client: 400 with error
    end
    Client->>API: GET /expenses
    API->>DB: Query saved records
    DB-->>API: Record list
    API-->>Client: 200 with JSON array
```
