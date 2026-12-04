"""Track recurring expenses and record payments by scheduled due date."""

from calendar import monthrange
from datetime import date, timedelta
from pathlib import Path

from common import ValidationError, create_service, database, format_cents, money_cents
from common import request_body, required_text

SCHEMA = """
CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    billing_frequency TEXT NOT NULL CHECK (billing_frequency IN ('weekly', 'monthly', 'yearly')),
    next_due_date TEXT NOT NULL,
    billing_day INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS payments (
    expense_id INTEGER NOT NULL REFERENCES expenses(id),
    due_date TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (expense_id, due_date)
);
"""


def read_date(body, field):
    value = required_text(body, field)
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValidationError(f"{field} must be a real date in YYYY-MM-DD format.") from None
    if parsed.isoformat() != value:
        raise ValidationError(f"{field} must be in YYYY-MM-DD format.")
    return parsed


def next_due_date(due_date, frequency, billing_day):
    if frequency == "weekly":
        return due_date + timedelta(weeks=1)

    year = due_date.year
    month = due_date.month
    if frequency == "yearly":
        year += 1
    elif month == 12:
        year += 1
        month = 1
    else:
        month += 1

    return date(year, month, min(billing_day, monthrange(year, month)[1]))


def expense_details(row):
    expense = dict(row)
    expense.pop("billing_day")
    expense["amount"] = format_cents(expense.pop("amount_cents"))
    return expense


def create_app(database_path=Path(__file__).with_name("expenses.sqlite3")):
    app = create_service(__name__, database_path, SCHEMA)

    @app.post("/expenses")
    def add_expense():
        body = request_body()
        name = required_text(body, "name")
        amount = money_cents(body, "amount", minimum=1)
        frequency = required_text(body, "billing_frequency").lower()
        if frequency not in ("weekly", "monthly", "yearly"):
            raise ValidationError("billing_frequency must be weekly, monthly, or yearly.")
        due_date = read_date(body, "next_due_date")
        with database(database_path, write=True) as connection:
            cursor = connection.execute(
                """INSERT INTO expenses (name, amount_cents, billing_frequency, next_due_date, billing_day)
                   VALUES (?, ?, ?, ?, ?)""",
                (name, amount, frequency, due_date.isoformat(), due_date.day),
            )
            row = connection.execute("SELECT * FROM expenses WHERE id = ?", (cursor.lastrowid,)).fetchone()
        return expense_details(row), 201

    @app.get("/expenses")
    def list_expenses():
        with database(database_path) as connection:
            rows = connection.execute("SELECT * FROM expenses ORDER BY next_due_date, id").fetchall()
        return [expense_details(row) for row in rows]

    @app.post("/expenses/<int:expense_id>/payments")
    def record_payment(expense_id):
        due_date = read_date(request_body(), "due_date")
        occurrence = due_date.isoformat()
        with database(database_path, write=True) as connection:
            expense = connection.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
            if expense is None:
                return {"error": "Expense not found"}, 404

            payment = connection.execute(
                "SELECT 1 FROM payments WHERE expense_id = ? AND due_date = ?",
                (expense_id, occurrence),
            ).fetchone()
            if payment:
                return {"status": "already_paid", "expense": expense_details(expense)}

            if occurrence != expense["next_due_date"]:
                return {"error": "due_date must match the next scheduled occurrence."}, 409

            try:
                upcoming = next_due_date(due_date, expense["billing_frequency"], expense["billing_day"])
            except (ValueError, OverflowError):
                raise ValidationError("The next due date is outside the supported date range.") from None

            connection.execute(
                "INSERT INTO payments (expense_id, due_date, amount_cents) VALUES (?, ?, ?)",
                (expense_id, occurrence, expense["amount_cents"]),
            )
            connection.execute(
                "UPDATE expenses SET next_due_date = ? WHERE id = ?", (upcoming.isoformat(), expense_id)
            )
            updated = connection.execute("SELECT * FROM expenses WHERE id = ?", (expense_id,)).fetchone()
        return {"status": "paid", "paid_due_date": occurrence, "expense": expense_details(updated)}, 201

    return app


if __name__ == "__main__":
    create_app().run(port=5009)
