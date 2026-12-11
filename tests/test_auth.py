"""
Phase 3 Verification Tests: Authentication, Password Hashing, Lockout & RBAC.
"""

import pytest
from database.connection import get_db_connection, execute_query
from database.schema import setup_database
from services.auth_service import (
    hash_password,
    verify_password,
    authenticate_user,
    change_password,
    admin_reset_password,
    has_role,
    is_admin,
    is_manager,
    is_employee,
    can_view_employee,
    can_approve_application,
    create_session_token,
    verify_session_token,
    get_user_by_id,
)
from config import db_config


@pytest.fixture(autouse=True)
def init_main_test_db(tmp_path):
    """Ensure an isolated database exists for each auth test."""
    test_db = tmp_path / "test_auth.db"
    setup_database(test_db)
    orig_path = db_config.DB_PATH
    object.__setattr__(db_config, "DB_PATH", test_db)
    yield
    object.__setattr__(db_config, "DB_PATH", orig_path)


def test_password_hashing():
    """Verify bcrypt password hashing and verification."""
    password = "SecurePassword@2026"
    hashed = hash_password(password)
    assert hashed != password
    assert verify_password(password, hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_admin_successful_login():
    """Verify default Admin can log in with username or email."""
    # Test login by username
    success, user, msg = authenticate_user("admin", "Admin@123")
    assert success is True
    assert user is not None
    assert user["username"] == "admin"
    assert user["role"] == "Admin"
    assert "password_hash" not in user

    # Test login by email
    success_email, user_email, _ = authenticate_user("admin@company.com", "Admin@123")
    assert success_email is True
    assert user_email["username"] == "admin"


def test_invalid_password_and_lockout():
    """Verify failed attempts tracking and account lockout after 5 failed attempts."""
    # Create a test employee user
    pwd_hash = hash_password("TestEmp@123")
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM users WHERE username = 'lockout_test_user';")
        cursor.execute(
            """INSERT INTO users (username, email, password_hash, role, is_active)
               VALUES ('lockout_test_user', 'lockout@company.com', ?, 'Employee', 1);""",
            (pwd_hash,)
        )

    # 4 invalid attempts: should fail but not lock
    for attempt in range(1, 5):
        success, user, msg = authenticate_user("lockout_test_user", "WrongPassword")
        assert success is False
        assert user is None
        assert f"{5 - attempt} attempt(s) remaining" in msg

    # 5th invalid attempt: should trigger lockout
    success, user, msg = authenticate_user("lockout_test_user", "WrongPassword")
    assert success is False
    assert "Account locked" in msg

    # Subsequent attempt within lockout window should be blocked immediately
    success, user, msg = authenticate_user("lockout_test_user", "TestEmp@123")
    assert success is False
    assert "Account is locked" in msg


def test_deactivated_account_login():
    """Verify deactivated accounts cannot log in."""
    pwd_hash = hash_password("Inactive@123")
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM users WHERE username = 'deactivated_user';")
        cursor.execute(
            """INSERT INTO users (username, email, password_hash, role, is_active)
               VALUES ('deactivated_user', 'deactivated@company.com', ?, 'Employee', 0);""",
            (pwd_hash,)
        )

    success, user, msg = authenticate_user("deactivated_user", "Inactive@123")
    assert success is False
    assert "deactivated" in msg.lower()


def test_password_change():
    """Verify user password change flow."""
    pwd_hash = hash_password("OldPassword@123")
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM users WHERE username = 'pwd_change_user';")
        cursor.execute(
            """INSERT INTO users (username, email, password_hash, role, is_active)
               VALUES ('pwd_change_user', 'pwd@company.com', ?, 'Employee', 1);""",
            (pwd_hash,)
        )
        user_id = cursor.lastrowid

    # Fail: Wrong current password
    ok, msg = change_password(user_id, "WrongOld@123", "NewPassword@123")
    assert ok is False

    # Fail: Password too short (<8 chars)
    ok, msg = change_password(user_id, "OldPassword@123", "Short")
    assert ok is False

    # Fail: Same password
    ok, msg = change_password(user_id, "OldPassword@123", "OldPassword@123")
    assert ok is False

    # Success: Valid change
    ok, msg = change_password(user_id, "OldPassword@123", "BrandNewPassword@456")
    assert ok is True

    # Verify old password no longer works, new password does
    success_old, _, _ = authenticate_user("pwd_change_user", "OldPassword@123")
    assert success_old is False
    success_new, _, _ = authenticate_user("pwd_change_user", "BrandNewPassword@456")
    assert success_new is True


def test_rbac_permissions():
    """Verify RBAC role checks and hierarchy."""
    admin_user = {"user_id": 1, "username": "admin", "role": "Admin", "employee_id": None}
    manager_user = {"user_id": 2, "username": "manager", "role": "Manager", "employee_id": 10}
    emp_user = {"user_id": 3, "username": "emp", "role": "Employee", "employee_id": 20}

    # Role helpers
    assert is_admin(admin_user) is True
    assert is_admin(manager_user) is False
    assert is_manager(manager_user) is True
    assert is_employee(emp_user) is True

    # Admin can view any employee
    assert can_view_employee(admin_user, 10) is True
    assert can_view_employee(admin_user, 20) is True

    # Employee can only view self
    assert can_view_employee(emp_user, 20) is True
    assert can_view_employee(emp_user, 10) is False


def test_persistent_session_token_workflow():
    """Verify cryptographically signed session token generation, validation, and user profile restoration."""
    # 1. Create token for existing admin user
    token = create_session_token(user_id=1, expiry_hours=8)
    assert token is not None
    assert "." in token

    # 2. Verify token
    uid = verify_session_token(token)
    assert uid == 1

    # 3. Restore user profile
    user = get_user_by_id(uid)
    assert user is not None
    assert user["user_id"] == 1
    assert user["username"] == "admin"
    assert user["role"] == "Admin"
    assert "password_hash" not in user

    # 4. Tampered token must fail
    tampered = token[:-4] + "abcd"
    assert verify_session_token(tampered) is None

    # 5. Expired token must fail
    expired_token = create_session_token(user_id=1, expiry_hours=-1)
    assert verify_session_token(expired_token) is None

    # 6. Malformed tokens
    assert verify_session_token("invalid.token.here") is None
    assert verify_session_token("") is None
    assert verify_session_token(None) is None

