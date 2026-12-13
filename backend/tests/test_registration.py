import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated

import jwt
import pytest
from alembic import command
from alembic.config import Config
from fastapi import Depends
from fastapi.testclient import TestClient

from app import create_admin
from app.auth.tokens import require_admin
from app.main import create_app
from app.models import User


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
    assert response.json()["role"] == "user"


def test_login_rejects_client_supplied_role(registration_client):
    client, _ = registration_client
    credentials = {"email": "sam@example.com", "password": "a-long-test-password"}
    assert client.post("/api/auth/register", json=credentials).status_code == 201
    response = client.post("/api/auth/login", json={**credentials, "role": "admin"})
    assert response.status_code == 422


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


def test_admin_access_checks_token_and_account_role(registration_client, monkeypatch) -> None:
    client, _ = registration_client
    password = "a-long-test-password"

    @client.app.get("/admin-test")
    def admin_only(admin: Annotated[User, Depends(require_admin)]) -> dict[str, str]:
        return {"email": admin.email}

    user = {"email": "sam@example.com", "password": password}
    assert client.post("/api/auth/register", json=user).status_code == 201
    monkeypatch.setattr("sys.argv", ["create_admin", "admin@example.com"])
    monkeypatch.setattr(create_admin, "getpass", lambda prompt: password)
    create_admin.main()

    user_token = client.post("/api/auth/login", json=user).json()["access_token"]
    admin_login = client.post(
        "/api/auth/login", json={"email": "admin@example.com", "password": password}
    ).json()
    assert admin_login["role"] == "admin"
    admin_token = admin_login["access_token"]
    secret = client.app.state.jwt_secret
    claims = jwt.decode(admin_token, secret, algorithms=["HS256"])
    assert set(claims) == {"sub", "exp"}
    expired_token = jwt.encode(
        {**claims, "exp": datetime.now(timezone.utc) - timedelta(seconds=1)},
        secret,
        algorithm="HS256",
    )
    wrong_signature = jwt.encode(claims, "x" * 32, algorithm="HS256")
    missing_account = jwt.encode({**claims, "sub": "999"}, secret, algorithm="HS256")

    assert client.get("/admin-test").status_code == 401
    for token in (expired_token, wrong_signature, missing_account):
        response = client.get("/admin-test", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"
    assert client.get(
        "/admin-test", headers={"Authorization": f"Bearer {user_token}"}
    ).status_code == 403
    response = client.get("/admin-test", headers={"Authorization": f"Bearer {admin_token}"})
    assert response.status_code == 200
    assert response.json() == {"email": "admin@example.com"}
