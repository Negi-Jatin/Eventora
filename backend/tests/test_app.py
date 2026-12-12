from fastapi.testclient import TestClient

from app.main import create_app


def test_api_exposes_openapi_schema() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/openapi.json")

    assert response.status_code == 200
    assert response.json()["info"]["title"] == "Event Ticket Booking API"


def preflight(client, origin, method="POST", headers="authorization,content-type"):
    return client.options("/api/events", headers={
        "Origin": origin,
        "Access-Control-Request-Method": method,
        "Access-Control-Request-Headers": headers,
    })


def test_local_cors_preflight_and_authentication(monkeypatch):
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    with TestClient(create_app()) as client:
        for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
            for method in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                response = preflight(client, origin, method)
                assert response.status_code == 200
                assert response.headers["access-control-allow-origin"] == origin
                assert method in response.headers["access-control-allow-methods"]
            protected = client.get("/api/events", headers={"Origin": origin})
            assert protected.status_code == 401
            assert protected.headers["access-control-allow-origin"] == origin
        assert preflight(client, origin, "TRACE").status_code == 400
        assert preflight(client, origin, headers="x-unlisted").status_code == 400


def test_configured_origins_replace_local_defaults(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://tickets.example.com, https://admin.example.com")
    with TestClient(create_app()) as client:
        for origin in ("https://tickets.example.com", "https://admin.example.com"):
            response = client.get("/openapi.json", headers={"Origin": origin})
            assert response.headers["access-control-allow-origin"] == origin
        for origin in ("http://localhost:5173", "https://unknown.example.com"):
            denied = preflight(client, origin)
            assert denied.status_code == 400
            assert "access-control-allow-origin" not in denied.headers
            response = client.get("/openapi.json", headers={"Origin": origin})
            assert "access-control-allow-origin" not in response.headers
