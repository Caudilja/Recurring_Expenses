"""Validation and SQLite setup shared by the three services."""

import sqlite3
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation

from flask import Flask, request
from flask.json.provider import DefaultJSONProvider
from werkzeug.exceptions import HTTPException


class DecimalJSONProvider(DefaultJSONProvider):
    def loads(self, value, **kwargs):
        return super().loads(value, parse_float=Decimal, **kwargs)


class ValidationError(ValueError):
    pass


def create_service(module_name, database_path, schema):
    app = Flask(module_name)
    app.json = DecimalJSONProvider(app)
    with database(database_path) as connection:
        connection.executescript(schema)

    @app.errorhandler(ValidationError)
    def invalid_input(error):
        return {"error": str(error)}, 400

    @app.errorhandler(HTTPException)
    def http_error(error):
        return {"error": error.description}, error.code

    return app


@contextmanager
def database(path, *, write=False):
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            if write:
                connection.execute("BEGIN IMMEDIATE")
            yield connection
    finally:
        connection.close()


def request_body():
    body = request.get_json()
    if not isinstance(body, dict):
        raise ValidationError("Request body must be a JSON object.")
    return body


def required_text(body, field):
    value = body.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field} must be a nonempty string.")
    return value.strip()


def money_cents(body, field, *, minimum=0):
    message = f"{field} must be a monetary amount with cents and at least {format_cents(minimum)}."
    value = body.get(field)
    if type(value) not in (int, str, Decimal):
        raise ValidationError(message)
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ValidationError(message) from None
    if not amount.is_finite() or not 0 <= amount <= Decimal("92233720368547758.07"):
        raise ValidationError(message)
    rounded = amount.quantize(Decimal("0.01"))
    if amount != rounded:
        raise ValidationError(message)
    cents = int(rounded * 100)
    if cents < minimum:
        raise ValidationError(message)
    return cents


def format_cents(cents):
    return f"{cents // 100}.{cents % 100:02d}"
