import builtins
from pathlib import Path

from streamlit.testing.v1 import AppTest

import database.db as db


def test_login_and_registration_views_render_without_starting_monitor():
    project_root = Path(__file__).resolve().parents[1]
    app_path = project_root / "dashboard" / "app.py"

    app = AppTest.from_file(str(app_path), default_timeout=15).run()

    assert not app.exception
    assert "Email Address" in [widget.label for widget in app.text_input]
    assert any("Password" in widget.label for widget in app.text_input)
    assert [tab.label for tab in app.tabs] == ["Login", "Create account"]
    assert any(
        button.label == "Login to PowerGuard AI"
        for button in app.form_submit_button
    )
    assert any(
        button.label == "Create Account"
        for button in app.form_submit_button
    )


def test_authenticated_navigation_renders_all_pages_with_isolated_database(
    monkeypatch,
    tmp_path,
):
    project_root = Path(__file__).resolve().parents[1]
    app_path = project_root / "dashboard" / "app.py"
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "dashboard.sqlite")
    db.initialize_database()

    connection = db.get_connection()
    try:
        connection.execute(
            """
            INSERT INTO users (full_name, email, password_hash, role)
            VALUES (?, ?, ?, ?)
            """,
            ("Dashboard Test Customer", "dashboard-test@example.test", "unused", "customer"),
        )
        connection.commit()
        user_id = connection.execute(
            "SELECT user_id FROM users WHERE email = ?",
            ("dashboard-test@example.test",),
        ).fetchone()["user_id"]
    finally:
        connection.close()

    class ProcessStub:
        @staticmethod
        def poll():
            return None

    monkeypatch.setattr("subprocess.Popen", lambda *args, **kwargs: ProcessStub())

    original_open = builtins.open
    source_log = (project_root / "data" / "monitor.log").resolve()
    test_log = tmp_path / "monitor.log"

    def safe_open(file, *args, **kwargs):
        try:
            is_source_log = Path(file).resolve() == source_log
        except (TypeError, OSError):
            is_source_log = False
        if is_source_log:
            return original_open(test_log, *args, **kwargs)
        return original_open(file, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", safe_open)

    app = AppTest.from_file(str(app_path), default_timeout=20)
    app.session_state["user"] = {
        "user_id": user_id,
        "full_name": "Dashboard Test Customer",
        "email": "dashboard-test@example.test",
        "role": "customer",
    }
    app.run()
    assert not app.exception

    pages = (
        "Overview",
        "Electrical Monitoring",
        "Early Warning Center",
        "AI Investigation Reports",
        "Level 2 Remediation & Approval Center",
        "Alert Center",
        "Data Explorer",
    )
    for page in pages:
        app.radio(key="navigation").set_value(page).run()
        assert not app.exception, f"Dashboard page failed to render: {page}"
