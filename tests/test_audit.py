import logging
import json

from datetime import datetime

from orderflow.audit import (
    make_event,
    record_operation,
    redact_sensitive,
    summarize_events,
)


def test_redact_sensitive_fields():
    data = {
        "username": "user1",
        "password": "secret",
        "api_key": "12345",
        "email": "user@example.com",
    }

    result = redact_sensitive(data)

    assert result["username"] == "user1"
    assert result["password"] == "[REDACTED]"
    assert result["api_key"] == "[REDACTED]"
    assert result["email"] == "[REDACTED]"


def test_redact_sensitive_nested_data():
    data = {
        "user": {
            "access_token": "token123",
            "profile": {
                "phone": "123456789",
            },
        },
        "items": [
            {"secret": "hidden"},
            {"name": "product"},
        ],
    }

    result = redact_sensitive(data)

    assert result["user"]["access_token"] == "[REDACTED]"
    assert result["user"]["profile"]["phone"] == "[REDACTED]"
    assert result["items"][0]["secret"] == "[REDACTED]"
    assert result["items"][1]["name"] == "product"


def test_redact_sensitive_list_and_tuple():
    data = [
        {"password": "123"},
        ({"token": "abc"}, {"name": "test"}),
    ]

    result = redact_sensitive(data)

    assert result[0]["password"] == "[REDACTED]"
    assert isinstance(result[1], list)
    assert result[1][0]["token"] == "[REDACTED]"
    assert result[1][1]["name"] == "test"


def test_redact_sensitive_normalizes_field_names():
    data = {
        "access-token": "abc",
        "refresh token": "def",
        "CARD_NUMBER": "123456",
    }

    result = redact_sensitive(data)

    assert result["access-token"] == "[REDACTED]"
    assert result["refresh token"] == "[REDACTED]"
    assert result["CARD_NUMBER"] == "[REDACTED]"


def test_redact_sensitive_preserves_regular_values():
    assert redact_sensitive("hello") == "hello"
    assert redact_sensitive(123) == 123
    assert redact_sensitive(None) is None


def test_make_event():
    event = make_event(
        "admin",
        "user_created",
        {"username": "test"},
    )

    assert event["actor"] == "admin"
    assert event["action"] == "user_created"
    assert event["attributes"] == {"username": "test"}
    assert datetime.fromisoformat(event["timestamp"])


def test_record_operation_logs_sanitized_event(caplog):
    caplog.set_level(logging.INFO, logger="orderflow.audit")

    attributes = {
        "username": "admin",
        "password": "secret123",
    }

    event = record_operation(
        "admin",
        "login",
        attributes,
    )

    assert event["actor"] == "admin"
    assert event["action"] == "login"

    log_message = caplog.text

    assert "AUDIT_EVENT" in log_message
    assert "admin" in log_message
    assert "[REDACTED]" in log_message
    assert "secret123" not in log_message


def test_record_operation_serializes_unicode(caplog):
    caplog.set_level(logging.INFO, logger="orderflow.audit")

    record_operation(
        "Администратор",
        "Создание пользователя",
        {"name": "Иван"},
    )

    assert "Администратор" in caplog.text
    assert "Иван" in caplog.text


def test_summarize_events():
    events = [
        {"action": "create"},
        {"action": "update"},
        {"action": "create"},
        {"action": "delete"},
        {"action": "create"},
    ]

    result = summarize_events(events)

    assert result == {
        "create": 3,
        "update": 1,
        "delete": 1,
    }


def test_summarize_empty_events():
    assert summarize_events([]) == {}
