import inspect

import pytest
from pathlib import Path
from streamlit.testing.v1 import AppTest

import database.db as db
from database.auth import (
    authenticate_user,
    hash_password,
    register_user,
    verify_password,
)


@pytest.fixture
def isolated_database(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "auth.sqlite")
    db.initialize_database()


def test_customer_registration_and_login_keep_existing_interface(
    isolated_database,
):
    success, message = register_user(
        "Test Customer",
        "customer@example.test",
        "PowerGuard@123",
    )

    assert success is True
    assert "created" in message.lower()
    user = authenticate_user(
        "CUSTOMER@example.test",
        "PowerGuard@123",
    )
    assert user is not None
    assert user["full_name"] == "Test Customer"
    assert user["role"] == "customer"


def test_registration_cannot_grant_officer_or_admin_privileges(
    isolated_database,
):
    assert "role" not in inspect.signature(register_user).parameters
    with pytest.raises(TypeError):
        register_user(
            "Privileged Customer",
            "privileged@example.test",
            "PowerGuard@123",
            "admin",
        )

    success, _ = register_user(
        "Ordinary Customer",
        "ordinary@example.test",
        "PowerGuard@123",
    )
    assert success is True

    connection = db.get_connection()
    try:
        role = connection.execute(
            "SELECT role FROM users WHERE email = ?",
            ("ordinary@example.test",),
        ).fetchone()["role"]
    finally:
        connection.close()

    assert role == "customer"


def test_password_hashing_invalid_login_and_unauthorized_access(
    isolated_database,
):
    stored_hash = hash_password("PowerGuard@123")
    assert stored_hash != "PowerGuard@123"
    assert verify_password("PowerGuard@123", stored_hash) is True
    assert verify_password("WrongPassword123", stored_hash) is False

    success, _ = register_user(
        "Test Customer",
        "customer@example.test",
        "PowerGuard@123",
    )
    assert success is True
    assert authenticate_user(
        "customer@example.test",
        "WrongPassword123",
    ) is None
    assert authenticate_user(
        "missing@example.test",
        "PowerGuard@123",
    ) is None
    assert register_user(
        "Invalid",
        "not-an-email",
        "PowerGuard@123",
    )[0] is False


def test_dashboard_stops_before_protected_content_for_anonymous_user():
    project_root = Path(__file__).resolve().parent.parent
    app = AppTest.from_file(
        str(project_root / "dashboard" / "app.py"),
        default_timeout=10,
    )
    app.run()

    assert not app.exception
    assert app.session_state["user"] is None
    assert any(
        button.label == "Login to PowerGuard AI"
        for button in app.button
    )
    assert not app.radio
