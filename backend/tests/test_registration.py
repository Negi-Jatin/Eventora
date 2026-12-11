import sqlite3
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture
def registration_client(tmp_path, monkeypatch):
    database_file = tmp_path / "test.sqlite3"
    monkeypatch.setenv("BOOKING_DATABASE_URL", f"sqlite:///{database_file}")

    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")

    with TestClient(create_app()) as client:
        yield client, database_file


def test_registers_user_with_a_hashed_password(registration_client) -> None:
    client, database_file = registration_client
    password = "a-long-test-password"

    response = client.post(
        "/api/auth/register", json={"email": "Sam@EXAMPLE.com", "password": password}
    )

    assert response.status_code == 201
    user = response.json()
    assert isinstance(user["id"], int)
    assert user == {"id": user["id"], "email": "sam@example.com", "role": "user"}
    with sqlite3.connect(database_file) as connection:
        email, password_hash, role = connection.execute(
            "SELECT email, password_hash, role FROM users WHERE id = ?", (user["id"],)
        ).fetchone()

    assert email == "sam@example.com"
    assert password_hash.startswith("$argon2id$")
    assert password_hash != password
    assert role == "user"


def test_rejects_duplicate_email_regardless_of_case(registration_client) -> None:
    client, _ = registration_client
    first = client.post(
        "/api/auth/register",
        json={"email": "sam@example.com", "password": "a-long-test-password"},
    )

    duplicate = client.post(
        "/api/auth/register",
        json={"email": "SAM@example.com", "password": "a-different-password"},
    )

    assert first.status_code == 201
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "An account with this email already exists."}


def test_rejects_role_in_public_signup(registration_client) -> None:
    client, _ = registration_client

    response = client.post(
        "/api/auth/register",
        json={
            "email": "sam@example.com",
            "password": "a-long-test-password",
            "role": "admin",
        },
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "role"]


def test_validation_errors_do_not_echo_password(registration_client) -> None:
    client, _ = registration_client
    password = "tiny123"

    response = client.post(
        "/api/auth/register", json={"email": "sam@example.com", "password": password}
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "password"]
    assert password not in response.text


def test_login_returns_bearer_token_for_registered_user(registration_client) -> None:
    client, _ = registration_client
    password = "a-long-test-password"
    registration = client.post(
        "/api/auth/register", json={"email": "sam@example.com", "password": password}
    )
    assert registration.status_code == 201

    response = client.post(
        "/api/auth/login", json={"email": "SAM@example.com", "password": password}
    )

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    assert response.json()["access_token"]


def test_login_uses_same_error_for_unknown_email_and_wrong_password(registration_client) -> None:
    client, _ = registration_client
    assert client.post(
        "/api/auth/register",
        json={"email": "sam@example.com", "password": "a-long-test-password"},
    ).status_code == 201

    for email in ("sam@example.com", "unknown@example.com"):
        response = client.post(
            "/api/auth/login", json={"email": email, "password": "wrong-password"}
        )
        assert response.status_code == 401
        assert response.json() == {"detail": "Invalid email or password."}
