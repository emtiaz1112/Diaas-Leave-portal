"""
Phase 1 Verification Tests: Environment, Directory Structure, Config & Dependencies.
"""

import os
import sqlite3
import pytest
from pathlib import Path
from config import BASE_DIR, app_config, security_config, db_config, policy_config, logger


def test_directory_structure():
    """Verify that all core project directories exist."""
    required_dirs = [
        BASE_DIR / "data",
        BASE_DIR / "exports",
        BASE_DIR / "backups",
        BASE_DIR / "assets",
        BASE_DIR / "logs",
        BASE_DIR / "database",
        BASE_DIR / "database" / "migrations",
        BASE_DIR / "modules",
        BASE_DIR / "services",
        BASE_DIR / "tests",
    ]
    for directory in required_dirs:
        assert directory.exists(), f"Directory missing: {directory}"
        assert directory.is_dir(), f"Not a directory: {directory}"


def test_config_values():
    """Verify default configuration values."""
    assert app_config.APP_NAME == "Diaas Leave Management"
    assert app_config.PAGE_TITLE == "Diaas Leave Management"
    assert "Admin" in policy_config.ALL_ROLES
    assert "Manager" in policy_config.ALL_ROLES
    assert "Employee" in policy_config.ALL_ROLES
    assert ("Saturday", "Sunday") == policy_config.DEFAULT_WEEKLY_HOLIDAYS
    assert len(policy_config.DEFAULT_LEAVE_TYPES) >= 4
    leave_codes = [lt[0] for lt in policy_config.DEFAULT_LEAVE_TYPES]
    assert "CL" in leave_codes
    assert "SL" in leave_codes
    assert "EL" in leave_codes
    assert "LWP" in leave_codes


def test_sqlite_wal_mode_capability(tmp_path):
    """Verify SQLite WAL mode configuration and concurrent read capability."""
    test_db = tmp_path / "test_wal.db"
    conn = sqlite3.connect(test_db, timeout=10)
    cursor = conn.cursor()
    cursor.execute("PRAGMA journal_mode=WAL;")
    mode = cursor.fetchone()[0]
    assert mode.lower() == "wal", f"Expected WAL mode, got {mode}"
    cursor.execute("PRAGMA busy_timeout=5000;")
    cursor.execute("CREATE TABLE test_table (id INTEGER PRIMARY KEY, val TEXT);")
    cursor.execute("INSERT INTO test_table (val) VALUES ('test_val');")
    conn.commit()

    # Second connection concurrent read test
    conn2 = sqlite3.connect(test_db, timeout=10)
    cursor2 = conn2.cursor()
    cursor2.execute("SELECT val FROM test_table WHERE id = 1;")
    row = cursor2.fetchone()
    assert row[0] == "test_val"

    conn2.close()
    conn.close()


def test_logging_system():
    """Verify application logger functionality and log file persistence."""
    test_msg = "Phase 1 Initialization Verification Log Message"
    logger.info(test_msg)
    log_file = BASE_DIR / "logs" / "app.log"
    assert log_file.exists(), "Log file was not created"
    content = log_file.read_text(encoding="utf-8")
    assert test_msg in content, "Log message not found in app.log"


def test_dependency_imports():
    """Verify critical external dependencies can be imported successfully."""
    import streamlit
    import pandas
    import openpyxl
    import plotly
    import bcrypt

    assert streamlit.__version__ is not None
    assert pandas.__version__ is not None
    assert openpyxl.__version__ is not None
    assert plotly.__version__ is not None
    assert bcrypt.__version__ is not None
