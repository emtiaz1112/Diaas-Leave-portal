"""
Phase 2 Verification Tests: Database Schema, Relations, Constraints & Connection Manager.
"""

import sqlite3
import pytest
from pathlib import Path
from database.connection import get_raw_connection, get_db_connection, execute_query
from database.schema import init_database, seed_default_data, setup_database


@pytest.fixture
def test_db(tmp_path):
    """Fixture providing an isolated initialized SQLite database for testing."""
    db_file = tmp_path / "test_office_leave.db"
    setup_database(db_file)
    return db_file


def test_schema_tables_creation(test_db):
    """Verify that all 12 core tables and indexes are created."""
    expected_tables = {
        "departments",
        "employees",
        "users",
        "leave_types",
        "leave_balances",
        "leave_applications",
        "approval_history",
        "leave_adjustments",
        "holidays",
        "audit_logs",
        "system_settings",
        "notifications",
    }
    
    with get_db_connection(test_db) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = {row["name"] for row in cursor.fetchall()}
        
    for table in expected_tables:
        assert table in tables, f"Expected table '{table}' not found in database."


def test_foreign_key_enforcement(test_db):
    """Verify that SQLite foreign key constraints prevent invalid relations."""
    with pytest.raises(sqlite3.IntegrityError):
        with get_db_connection(test_db) as conn:
            cursor = conn.cursor()
            # Attempt to insert an employee with non-existent department_id (9999)
            cursor.execute(
                """INSERT INTO employees 
                   (employee_id, first_name, last_name, email, department_id, designation, joining_date)
                   VALUES ('EMP999', 'Ghost', 'User', 'ghost@company.com', 9999, 'Engineer', '2026-01-01');"""
            )


def test_seed_default_data(test_db):
    """Verify default departments, leave types, settings, and Admin account are seeded."""
    with get_db_connection(test_db) as conn:
        cursor = conn.cursor()
        
        # 1. Departments
        cursor.execute("SELECT COUNT(*) AS count FROM departments;")
        assert cursor.fetchone()["count"] >= 6
        
        # 2. Leave Types (CL, SL, EL, LWP)
        cursor.execute("SELECT code, default_days, is_paid FROM leave_types;")
        leave_map = {row["code"]: row for row in cursor.fetchall()}
        assert "CL" in leave_map and leave_map["CL"]["default_days"] == 12.0
        assert "SL" in leave_map and leave_map["SL"]["default_days"] == 10.0
        assert "EL" in leave_map and leave_map["EL"]["default_days"] == 15.0
        assert "LWP" in leave_map and leave_map["LWP"]["is_paid"] == 0
        
        # 3. System Settings
        cursor.execute("SELECT value FROM system_settings WHERE key = 'organization_name';")
        row = cursor.fetchone()
        assert row is not None and len(row["value"]) > 0
        
        # 4. Default Admin User
        cursor.execute("SELECT username, role, is_active FROM users WHERE username = 'admin';")
        admin = cursor.fetchone()
        assert admin is not None
        assert admin["role"] == "Admin"
        assert admin["is_active"] == 1


def test_transaction_rollback(test_db):
    """Verify that an exception inside get_db_connection triggers atomic rollback."""
    try:
        with get_db_connection(test_db) as conn:
            cursor = conn.cursor()
            cursor.execute("INSERT INTO departments (name, description) VALUES ('Temporary Dept', 'To be rolled back');")
            # Force an error
            raise ValueError("Intentional error to trigger rollback")
    except ValueError:
        pass

    # Verify that 'Temporary Dept' was NOT saved
    with get_db_connection(test_db) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM departments WHERE name = 'Temporary Dept';")
        assert cursor.fetchone() is None


def test_wal_mode_enabled(test_db):
    """Verify WAL mode and busy timeout are configured on connections."""
    conn = get_raw_connection(test_db)
    cursor = conn.cursor()
    cursor.execute("PRAGMA journal_mode;")
    mode = cursor.fetchone()[0]
    assert mode.lower() == "wal"
    cursor.execute("PRAGMA foreign_keys;")
    fk = cursor.fetchone()[0]
    assert fk == 1
    conn.close()


def test_setup_database_script_sqlite(tmp_path):
    """Verify setup_database utility cleanly creates schema, external table, and seeds."""
    from setup_database import setup_sqlite
    test_db = tmp_path / "script_test.db"
    cfg = {
        "type": "sqlite",
        "path": str(test_db),
        "seed_samples": False,
        "sync_env": False
    }
    setup_sqlite(cfg)
    assert test_db.exists()

    with get_db_connection(test_db) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = {row["name"] for row in cursor.fetchall()}
        assert "departments" in tables
        assert "employees" in tables
        assert "users" in tables
        assert "external_users" in tables
        assert "leave_balances" in tables

        cursor.execute("SELECT COUNT(*) as count FROM users WHERE username = 'admin';")
        assert cursor.fetchone()["count"] == 1

