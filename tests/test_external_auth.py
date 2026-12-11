"""
Verification Tests for External Database Authentication Integration.
Tests salted SHA-256 / SHA-512 verification, embedded salt formats,
dual-authentication fallback, and automated employee profile synchronization.
"""

import sqlite3
import pytest
from database.schema import setup_database
from database.connection import execute_query
from services.external_auth_service import (
    compute_salted_hash,
    verify_salted_hash,
    authenticate_external_user,
    sync_external_user_to_diaas,
    sync_all_external_users,
    test_external_db_connection as check_ext_db_conn
)
from services.auth_service import authenticate_user
from config import db_config, policy_config


@pytest.fixture(autouse=True)
def setup_ext_auth_test_db(tmp_path):
    """Isolate Diaas database for external authentication tests."""
    test_db = tmp_path / "test_diaas_main.db"
    setup_database(test_db)
    orig_path = db_config.DB_PATH
    object.__setattr__(db_config, "DB_PATH", test_db)
    yield
    object.__setattr__(db_config, "DB_PATH", orig_path)


@pytest.fixture
def mock_external_db(tmp_path):
    """
    Simulate an external company database containing user records
    with salted SHA-256 and SHA-512 password hashes.
    """
    ext_db_path = str(tmp_path / "external_company.db")
    conn = sqlite3.connect(ext_db_path)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE external_users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            emp_code TEXT UNIQUE,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            first_name TEXT,
            last_name TEXT,
            department TEXT,
            phone TEXT,
            designation TEXT,
            joining_date TEXT,
            reporting_manager TEXT,
            status TEXT,
            date_of_birth TEXT,
            role TEXT,
            password_hash TEXT NOT NULL,
            salt TEXT
        );
    """)

    # User 1: Natasha Romanoff (Manager) - SHA-256 Prefix Salt (salt + password)
    # Password: "SecretPassword123"
    salt_1 = "salt_xyz_789"
    hash_1 = compute_salted_hash("SecretPassword123", salt=salt_1, algo="sha256", salt_position="prefix")
    cursor.execute(
        """INSERT INTO external_users 
           (emp_code, username, email, first_name, last_name, department, phone, designation, joining_date, reporting_manager, status, date_of_birth, role, password_hash, salt)
           VALUES ('EXT_EMP_01', 'natasha', 'natasha@externalcorp.com', 'Natasha', 'Romanoff', 'Security', '555-0101', 'Security Lead', '2024-05-01', NULL, 'Active', '1984-11-22', 'Manager', ?, ?);""",
        (hash_1, salt_1)
    )

    # User 2: Clint Barton (Employee reporting to Natasha) - SHA-512 Suffix Salt
    # Password: "ArrowPassword456"
    salt_2 = "salt_archery_999"
    hash_2 = compute_salted_hash("ArrowPassword456", salt=salt_2, algo="sha512", salt_position="suffix")
    cursor.execute(
        """INSERT INTO external_users 
           (emp_code, username, email, first_name, last_name, department, phone, designation, joining_date, reporting_manager, status, date_of_birth, role, password_hash, salt)
           VALUES ('EXT_EMP_02', 'clint', 'clint@externalcorp.com', 'Clint', 'Barton', 'Security', '555-0102', 'Field Specialist', '2024-06-01', 'EXT_EMP_01', 'Active', '1982-01-07', 'Employee', ?, ?);""",
        (hash_2, salt_2)
    )

    # User 3: Bruce Banner (Employee) - Embedded salt format "salt$hash"
    salt_3 = "gamma_salt"
    hash_raw_3 = compute_salted_hash("SmashPassword789", salt=salt_3, algo="sha256", salt_position="prefix")
    embedded_hash_3 = f"{salt_3}${hash_raw_3}"
    cursor.execute(
        """INSERT INTO external_users 
           (emp_code, username, email, first_name, last_name, department, phone, designation, joining_date, reporting_manager, status, date_of_birth, role, password_hash, salt)
           VALUES ('EXT_EMP_03', 'bruce', 'bruce@externalcorp.com', 'Bruce', 'Banner', 'R&D', '555-0103', 'Lead Scientist', '2024-07-01', NULL, 'Active', '1979-12-18', 'Employee', ?, NULL);""",
        (embedded_hash_3,)
    )

    conn.commit()
    conn.close()

    return {
        "db_path": ext_db_path,
        "table": "external_users"
    }


# =============================================================================
# 1. Salted Hash Algorithm Tests
# =============================================================================

def test_salted_hash_sha256_and_sha512_verification():
    """Verify prefix, suffix, and embedded salt algorithms for SHA-256 and SHA-512."""
    pwd = "MyCorporatePassword!2026"
    salt = "random_salt_abc"

    # SHA-256 Prefix
    hash_sha256_pre = compute_salted_hash(pwd, salt=salt, algo="sha256", salt_position="prefix")
    assert verify_salted_hash(pwd, hash_sha256_pre, salt=salt, algo="sha256", salt_position="prefix") is True
    assert verify_salted_hash("WrongPassword", hash_sha256_pre, salt=salt, algo="sha256") is False

    # SHA-256 Suffix
    hash_sha256_suf = compute_salted_hash(pwd, salt=salt, algo="sha256", salt_position="suffix")
    assert verify_salted_hash(pwd, hash_sha256_suf, salt=salt, algo="sha256", salt_position="suffix") is True

    # SHA-512 Prefix and Suffix
    hash_sha512 = compute_salted_hash(pwd, salt=salt, algo="sha512", salt_position="prefix")
    assert verify_salted_hash(pwd, hash_sha512, salt=salt, algo="sha512", salt_position="prefix") is True

    # Embedded format: salt$hash
    embedded = f"{salt}${hash_sha256_pre}"
    assert verify_salted_hash(pwd, embedded, salt=None, algo="sha256") is True


# =============================================================================
# 2. External DB Connectivity & Querying Tests
# =============================================================================

def test_external_db_connection_test_helper(mock_external_db):
    """Verify test_external_db_connection helper reports connection status."""
    cfg = {
        "db_type": "sqlite",
        "db_name": mock_external_db["db_path"],
        "table": mock_external_db["table"]
    }
    ok, msg = check_ext_db_conn(cfg)
    assert ok is True
    assert "verified table" in msg

    # Non-existent table should report error
    cfg_bad = dict(cfg, table="non_existent_table_xyz")
    ok_bad, msg_bad = check_ext_db_conn(cfg_bad)
    assert ok_bad is False


def test_authenticate_external_user_success_and_failure(mock_external_db):
    """Verify authenticating user directly against external database."""
    cfg = {
        "db_type": "sqlite",
        "db_name": mock_external_db["db_path"],
        "table": "external_users",
        "user_col": "username",
        "email_col": "email",
        "pass_col": "password_hash",
        "salt_col": "salt",
        "role_col": "role",
        "emp_col": "emp_code",
        "first_name_col": "first_name",
        "last_name_col": "last_name",
        "dept_col": "department",
        "algo": "sha256",
        "salt_pos": "prefix"
    }

    # 1. Success with username
    ok1, user1, msg1 = authenticate_external_user("natasha", "SecretPassword123", cfg)
    assert ok1 is True
    assert user1["username"] == "natasha"
    assert user1["role"] == policy_config.ROLE_MANAGER
    assert user1["first_name"] == "Natasha"

    # 2. Success with email
    ok2, user2, _ = authenticate_external_user("natasha@externalcorp.com", "SecretPassword123", cfg)
    assert ok2 is True
    assert user2["username"] == "natasha"

    # 3. Wrong password
    ok_wrong, user_wrong, msg_wrong = authenticate_external_user("natasha", "WrongPassword", cfg)
    assert ok_wrong is False
    assert user_wrong is None
    assert "Invalid password" in msg_wrong

    # 4. User not found
    ok_none, _, msg_none = authenticate_external_user("nonexistent_user", "AnyPassword", cfg)
    assert ok_none is False
    assert "User not found" in msg_none


# =============================================================================
# 3. Profile Auto-Sync into Diaas SQLite
# =============================================================================

def test_sync_external_user_to_diaas(mock_external_db):
    """Verify that an external user is automatically provisioned into Diaas on first login."""
    ext_payload = {
        "username": "natasha",
        "email": "natasha@externalcorp.com",
        "role": policy_config.ROLE_MANAGER,
        "employee_id": "EXT_EMP_01",
        "first_name": "Natasha",
        "last_name": "Romanoff",
        "department": "Security"
    }

    synced_user = sync_external_user_to_diaas(ext_payload)

    # Verify user record created
    assert synced_user["username"] == "natasha"
    assert synced_user["role"] == policy_config.ROLE_MANAGER
    assert synced_user["first_name"] == "Natasha"
    assert synced_user["department_name"] == "Security"

    # Verify employee record created in Diaas
    emp_row = execute_query("SELECT * FROM employees WHERE employee_id = 'EXT_EMP_01';", fetch_one=True)
    assert emp_row is not None
    assert emp_row["first_name"] == "Natasha"

    # Verify leave balances initialized for Natasha for the current year
    balances = execute_query(
        "SELECT * FROM leave_balances WHERE employee_id = ?;",
        (synced_user["employee_id"],),
        fetch_all=True
    )
    assert len(balances) >= 3  # CL, SL, EL initialized


# =============================================================================
# 4. Dual Authentication Fallback Tests
# =============================================================================

def test_dual_authentication_flow(mock_external_db):
    """
    Verify Dual Authentication:
    - User in external DB authenticates via external DB.
    - Local user ('admin') authenticates via local DB fallback.
    """
    from services.settings_service import update_setting
    admin_ctx = {"user_id": 1, "username": "admin", "role": policy_config.ROLE_ADMIN}

    # Enable external auth in system_settings with SQLite mock config
    update_setting("external_auth_enabled", "True", admin_ctx)
    update_setting("external_auth_db_type", "sqlite", admin_ctx)
    update_setting("external_auth_db_name", mock_external_db["db_path"], admin_ctx)
    update_setting("external_auth_table", "external_users", admin_ctx)
    update_setting("external_auth_user_col", "username", admin_ctx)
    update_setting("external_auth_email_col", "email", admin_ctx)
    update_setting("external_auth_pass_col", "password_hash", admin_ctx)
    update_setting("external_auth_salt_col", "salt", admin_ctx)
    update_setting("external_auth_role_col", "role", admin_ctx)
    update_setting("external_auth_emp_id_col", "emp_code", admin_ctx)
    update_setting("external_auth_first_name_col", "first_name", admin_ctx)
    update_setting("external_auth_last_name_col", "last_name", admin_ctx)
    update_setting("external_auth_dept_col", "department", admin_ctx)

    # 1. External User Login: Natasha logs in with external password
    ok_ext, user_ext, msg_ext = authenticate_user("natasha", "SecretPassword123")
    assert ok_ext is True
    assert user_ext["username"] == "natasha"
    assert "External DB" in msg_ext

    # 2. Local Fallback Login: Local 'admin' logs in with local bcrypt password
    ok_loc, user_loc, msg_loc = authenticate_user("admin", "Admin@123")
    assert ok_loc is True
    assert user_loc["username"] == "admin"
    assert "External DB" not in msg_loc


def test_sync_all_external_users_bulk(mock_external_db):
    """
    Verify full directory sync:
    - Pulls all records from external DB in a single operation.
    - Synchronizes extended attributes (phone, designation, joining date, status, DOB).
    - Resolves reporting manager hierarchy correctly.
    - Demonstrates clean idempotency when executed repeatedly.
    """
    admin_ctx = {"user_id": 1, "username": "admin", "role": policy_config.ROLE_ADMIN}
    cfg = {
        "db_type": "sqlite",
        "db_name": mock_external_db["db_path"],
        "table": "external_users",
        "user_col": "username",
        "email_col": "email",
        "pass_col": "password_hash",
        "salt_col": "salt",
        "role_col": "role",
        "emp_col": "emp_code",
        "first_name_col": "first_name",
        "last_name_col": "last_name",
        "dept_col": "department",
        "phone_col": "phone",
        "designation_col": "designation",
        "joining_date_col": "joining_date",
        "status_col": "status",
        "dob_col": "date_of_birth",
        "manager_col": "reporting_manager",
        "algo": "sha256",
        "salt_pos": "prefix"
    }

    # First run: All 3 users must be created
    created, updated, errors = sync_all_external_users(cfg, admin_ctx)
    assert created == 3
    assert updated == 0
    assert len(errors) == 0

    # Verify extended attributes for Clint Barton
    clint = execute_query("SELECT * FROM employees WHERE employee_id = 'EXT_EMP_02';", fetch_one=True)
    assert clint is not None
    assert clint["first_name"] == "Clint"
    assert clint["phone"] == "555-0102"
    assert clint["designation"] == "Field Specialist"
    assert clint["joining_date"] == "2024-06-01"
    assert clint["employment_status"] == "Active"
    assert clint["date_of_birth"] == "1982-01-07"

    # Verify Manager linking: Clint's manager must be Natasha
    natasha = execute_query("SELECT id FROM employees WHERE employee_id = 'EXT_EMP_01';", fetch_one=True)
    assert clint["reporting_manager_id"] == natasha["id"]

    # Second run: Idempotent - 0 created, 3 updated
    created_2, updated_2, errors_2 = sync_all_external_users(cfg, admin_ctx)
    assert created_2 == 0
    assert updated_2 == 3
    assert len(errors_2) == 0

