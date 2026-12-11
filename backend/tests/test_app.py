from fastapi.testclient import TestClient

from app.main import create_app


def test_api_exposes_openapi_schema() -> None:
    with TestClient(create_app()) as client:
        response = client.get("/openapi.json")

    assert response.status_code == 200
    assert response.json()["info"]["title"] == "Event Ticket Booking API"
