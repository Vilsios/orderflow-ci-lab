
import http.client
import json
import threading

from contextlib import nullcontext
from http.server import HTTPServer
from types import SimpleNamespace

import pytest

import orderflow.web as web


@pytest.fixture
def api_server():
    server = HTTPServer(("127.0.0.1", 0), web.Handler)

    thread = threading.Thread(
        target=server.serve_forever,
        daemon=True,
    )
    thread.start()

    host, port = server.server_address

    yield host, port

    server.shutdown()
    server.server_close()
    thread.join()


def make_request(api_server, method, path, body=None):
    host, port = api_server

    connection = http.client.HTTPConnection(host, port)

    headers = {}

    if body is not None:
        body = json.dumps(body)
        headers["Content-Type"] = "application/json"

    connection.request(
        method,
        path,
        body=body,
        headers=headers,
    )

    response = connection.getresponse()
    response_body = response.read()

    result = (
        response.status,
        response.getheader("Content-Type"),
        json.loads(response_body.decode("utf-8")),
    )

    connection.close()

    return result


def test_health_endpoint(api_server):
    status, content_type, data = make_request(
        api_server,
        "GET",
        "/health",
    )

    assert status == 200
    assert "application/json" in content_type
    assert data == {"status": "ok"}


def test_products_endpoint(api_server, monkeypatch):
    monkeypatch.setattr(
        web,
        "search_products",
        lambda query, category, sort: [
            SimpleNamespace(
                id=1,
                title="Test product",
            )
        ],
    )

    status, _, data = make_request(
        api_server,
        "GET",
        "/api/products?q=test&category=books&sort=title",
    )

    assert status == 200
    assert data == [
        {
            "id": 1,
            "title": "Test product",
        }
    ]


def test_inventory_endpoint(api_server, monkeypatch):
    monkeypatch.setattr(
        web,
        "inventory_summary",
        lambda: {
            "count": 10,
            "token": "hidden-value",
        },
    )

    status, _, data = make_request(
        api_server,
        "GET",
        "/api/inventory",
    )

    assert status == 200
    assert data["count"] == 10
    assert data["token"] == "[REDACTED]"


def test_export_endpoint(api_server, monkeypatch):
    monkeypatch.setattr(
        web,
        "build_catalog_csv",
        lambda category: "id,title\n1,Product",
    )

    status, _, data = make_request(
        api_server,
        "GET",
        "/api/export?category=books",
    )

    assert status == 200
    assert data["csv"] == "id,title\n1,Product"


def test_orders_search_success(api_server, monkeypatch):
    monkeypatch.setattr(
        web,
        "connect_database",
        lambda: nullcontext(object()),
    )

    monkeypatch.setattr(
        web,
        "find_orders_by_email",
        lambda connection, email: [
            {"id": 1, "email": email}
        ],
    )

    status, _, data = make_request(
        api_server,
        "GET",
        "/api/orders/search?email=user@example.com",
    )

    assert status == 200
    assert data["orders"][0]["id"] == 1
    assert data["orders"][0]["email"] == "[REDACTED]"


def test_orders_search_database_error(api_server, monkeypatch):
    def raise_database_error(connection, email):
        raise web.sqlite3.DatabaseError("Database error")

    monkeypatch.setattr(
        web,
        "connect_database",
        lambda: nullcontext(object()),
    )

    monkeypatch.setattr(
        web,
        "find_orders_by_email",
        raise_database_error,
    )

    status, _, data = make_request(
        api_server,
        "GET",
        "/api/orders/search?email=user@example.com",
    )

    assert status == 400
    assert data == {"error": "Invalid search"}


def test_unknown_get_resource(api_server):
    status, _, data = make_request(
        api_server,
        "GET",
        "/unknown",
    )

    assert status == 404
    assert data == {"error": "Unknown resource"}


def test_quote_endpoint_success(api_server, monkeypatch):
    monkeypatch.setattr(
        web,
        "calculate_total",
        lambda items, coupon, loyalty, express, region: 150.0,
    )

    status, _, data = make_request(
        api_server,
        "POST",
        "/api/quote",
        {
            "items": [{"product_id": 1, "quantity": 2}],
            "coupon": "SALE",
            "loyalty": True,
            "express": False,
            "region": "local",
        },
    )

    assert status == 200
    assert data == {"total": 150.0}


def test_quote_endpoint_with_default_values(api_server, monkeypatch):
    def check_defaults(items, coupon, loyalty, express, region):
        assert coupon == ""
        assert loyalty is False
        assert express is False
        assert region == "local"
        return 100.0

    monkeypatch.setattr(
        web,
        "calculate_total",
        check_defaults,
    )

    status, _, data = make_request(
        api_server,
        "POST",
        "/api/quote",
        {"items": [{"product_id": 1}]},
    )

    assert status == 200
    assert data == {"total": 100.0}


def test_quote_endpoint_invalid_json(api_server):
    host, port = api_server

    connection = http.client.HTTPConnection(host, port)

    connection.request(
        "POST",
        "/api/quote",
        body="{invalid json",
        headers={"Content-Length": "13"},
    )

    response = connection.getresponse()
    data = json.loads(response.read().decode("utf-8"))

    assert response.status == 400
    assert data == {"error": "Invalid input"}

    connection.close()


def test_quote_endpoint_missing_items(api_server):
    status, _, data = make_request(
        api_server,
        "POST",
        "/api/quote",
        {"coupon": "SALE"},
    )

    assert status == 400
    assert data == {"error": "Invalid input"}


def test_unknown_post_resource(api_server):
    status, _, data = make_request(
        api_server,
        "POST",
        "/unknown",
        {},
    )

    assert status == 404
    assert data == {"error": "Unknown resource"}
