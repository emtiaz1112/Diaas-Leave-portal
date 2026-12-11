"""
Phase 12 Verification Tests: Security Penetration Testing, Access Control Boundaries,
SQL Injection Resistance, Brute-Force Defense, and Secret Sanitization.
"""

import pytest
from datetime import datetime, timedelta
from database.schema import setup_database
from database.connection import execute_query
from services.auth_service import (
    authenticate_user,
    change_password,
    admin_reset_password,
    is_admin,
    is_manager,
    is_employee,
    can_approve_application,
    can_view_employee
)
from services.employee_service import create_employee, list_employees
from services.leave_service import submit_leave_application, get_leave_application_details
from services.approval_service import approve_leave_application, admin_override_application_status
from services.balance_service import adjust_leave_balance
from services.settings_service import update_setting
from config import db_config, security_config, policy_config


@pytest.fixture(autouse=True)
def setup_security_test_db(tmp_path):
    """Isolate database for security tests."""
    test_db = tmp_path / "test_security.db"
    setup_database(test_db)
    orig_path = db_config.DB_PATH
    object.__setattr__(db_config, "DB_PATH", test_db)
    yield
    object.__setattr__(db_config, "DB_PATH", orig_path)


@pytest.fixture
def admin_user():
    return {"user_id": 1, "username": "admin", "role": policy_config.ROLE_ADMIN}


@pytest.fixture
def security_hierarchy(admin_user):
    """Create a manager and two employees across different teams."""
    dept_eng = execute_query("SELECT id FROM departments WHERE name = 'Engineering';", fetch_one=True)["id"]
    dept_hr = execute_query("SELECT id FROM departments WHERE name = 'Human Resources';", fetch_one=True)["id"]

    # 1. Manager Alpha (Engineering)
    _, mgr_a_id, _ = create_employee({
        "employee_id": "MGR_SEC_A",
        "first_name": "Tony",
        "last_name": "Stark",
        "email": "tony@diaas.com",
        "department_id": dept_eng,
        "designation": "Lead Engineer",
        "joining_date": "2026-01-01",
        "role": policy_config.ROLE_MANAGER
    }, admin_user)

    # 2. Employee Alpha (Reports to Tony)
    _, emp_a_id, _ = create_employee({
        "employee_id": "EMP_SEC_A",
        "first_name": "Peter",
        "last_name": "Parker",
        "email": "peter@diaas.com",
        "department_id": dept_eng,
        "designation": "Junior Developer",
        "joining_date": "2026-01-01",
        "reporting_manager_id": mgr_a_id,
        "role": policy_config.ROLE_EMPLOYEE
    }, admin_user)

    # 3. Employee Beta (In HR, does NOT report to Tony)
    _, emp_b_id, _ = create_employee({
        "employee_id": "EMP_SEC_B",
        "first_name": "Pepper",
        "last_name": "Potts",
        "email": "pepper@diaas.com",
        "department_id": dept_hr,
        "designation": "HR Specialist",
        "joining_date": "2026-01-01",
        "reporting_manager_id": None,
        "role": policy_config.ROLE_EMPLOYEE
    }, admin_user)

    u_mgr = execute_query("SELECT id FROM users WHERE employee_id = ?;", (mgr_a_id,), fetch_one=True)
    u_emp_a = execute_query("SELECT id FROM users WHERE employee_id = ?;", (emp_a_id,), fetch_one=True)
    u_emp_b = execute_query("SELECT id FROM users WHERE employee_id = ?;", (emp_b_id,), fetch_one=True)

    return {
        "mgr_a": {"user_id": u_mgr["id"], "employee_id": mgr_a_id, "username": "tony_stark", "role": policy_config.ROLE_MANAGER},
        "emp_a": {"user_id": u_emp_a["id"], "employee_id": emp_a_id, "username": "peter_parker", "role": policy_config.ROLE_EMPLOYEE},
        "emp_b": {"user_id": u_emp_b["id"], "employee_id": emp_b_id, "username": "pepper_potts", "role": policy_config.ROLE_EMPLOYEE},
        "emp_a_id": emp_a_id,
        "emp_b_id": emp_b_id,
        "mgr_a_id": mgr_a_id
    }


# =============================================================================
# 1. SQL Injection Resistance Tests
# =============================================================================

def test_sql_injection_in_authentication():
    """Verify classic SQL injection attempts in login fields are treated strictly as literals."""
    payloads = [
        ("admin' OR '1'='1", "Admin@123"),
        ("admin", "' OR '1'='1"),
        ("' UNION SELECT * FROM users --", "anypass"),
        ("admin' --", "Admin@123"),
        ("admin' /*", "Admin@123")
    ]
    for user_payload, pass_payload in payloads:
        success, user, msg = authenticate_user(user_payload, pass_payload)
        assert success is False
        assert user is None
        assert "Invalid username/email or password" in msg or "locked" in msg


def test_sql_injection_in_employee_search(security_hierarchy):
    """Verify SQL injection in employee search bar cannot drop tables or bypass query conditions."""
    injection_term = "'; DROP TABLE employees; --"
    results = list_employees(search_term=injection_term)
    assert len(results) == 0

    # Ensure table was not dropped
    table_check = execute_query("SELECT COUNT(*) AS c FROM employees;", fetch_one=True)
    assert table_check["c"] >= 3


def test_sql_injection_in_leave_application_reason(security_hierarchy):
    """Verify malicious payloads in leave application text are stored safely as literal strings."""
    emp = security_hierarchy["emp_a"]
    cl_id = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]
    malicious_reason = "Vacation'); DROP TABLE leave_balances; SELECT ('hacked"

    ok, app_no, msg = submit_leave_application({
        "employee_id": security_hierarchy["emp_a_id"],
        "leave_type_id": cl_id,
        "start_date": "2026-11-02",
        "end_date": "2026-11-03",
        "is_half_day": False,
        "reason": malicious_reason
    }, emp)
    assert ok is True

    # Confirm reason is literally stored
    app = execute_query("SELECT reason FROM leave_applications WHERE application_no = ?;", (app_no,), fetch_one=True)
    assert app["reason"] == malicious_reason

    # Ensure balances table was not damaged
    bal_check = execute_query("SELECT COUNT(*) AS c FROM leave_balances;", fetch_one=True)
    assert bal_check["c"] >= 3


# =============================================================================
# 2. Brute-Force & Lockout Enforcement Tests
# =============================================================================

def test_brute_force_lockout_and_admin_reset():
    """Verify 5 consecutive failed logins lock account, blocking even valid credentials until reset."""
    username = "admin"
    correct_pwd = "Admin@123"
    wrong_pwd = "WrongPassword999"

    # 1. Perform 4 failed attempts -> still unlocked
    for i in range(4):
        ok, user, msg = authenticate_user(username, wrong_pwd)
        assert ok is False
        assert "Invalid" in msg

    # 2. 5th failed attempt -> triggers lockout
    ok_5, user_5, msg_5 = authenticate_user(username, wrong_pwd)
    assert ok_5 is False
    assert "locked" in msg_5.lower()

    # 3. 6th attempt with CORRECT password -> blocked due to active lockout
    ok_6, user_6, msg_6 = authenticate_user(username, correct_pwd)
    assert ok_6 is False
    assert "locked" in msg_6.lower()

    # 4. Admin resets password -> clears lockout and resets counter
    admin_ctx = {"user_id": 1, "username": "admin", "role": policy_config.ROLE_ADMIN}
    ok_reset, msg_reset = admin_reset_password(admin_ctx, 1, "Admin@456")
    assert ok_reset is True

    # 5. Login with new password succeeds immediately
    ok_new, user_new, _ = authenticate_user(username, "Admin@456")
    assert ok_new is True
    assert user_new["username"] == "admin"


# =============================================================================
# 3. Backend RBAC Boundary Enforcement Tests
# =============================================================================

def test_employee_cannot_perform_admin_or_manager_operations(security_hierarchy):
    """
    Verify backend service logic rejects unauthorized calls from Employees
    (ensuring access control is enforced at the service layer, not just by hiding UI buttons).
    """
    emp = security_hierarchy["emp_a"]
    emp_id = security_hierarchy["emp_a_id"]

    # A. Employee cannot create employee
    ok_emp, _, msg_emp = create_employee({"employee_id": "HACK01"}, emp)
    assert ok_emp is False
    assert "Unauthorized" in msg_emp

    # B. Employee cannot adjust leave balances
    ok_adj, msg_adj = adjust_leave_balance(emp_id, 1, 2026, 5.0, "Self bonus", emp)
    assert ok_adj is False
    assert "Unauthorized" in msg_adj

    # C. Employee cannot override leave decisions
    ok_ovr, msg_ovr = admin_override_application_status(1, emp, "Approved", "Self approval")
    assert ok_ovr is False
    assert "Unauthorized" in msg_ovr

    # D. Employee cannot modify system settings
    ok_set, msg_set = update_setting("organization_name", "Hacked Org", emp)
    assert ok_set is False
    assert "Unauthorized" in msg_set


def test_manager_cannot_approve_unrelated_team_member(security_hierarchy):
    """
    Verify Manager cannot approve applications for employees who do NOT report to them.
    """
    mgr = security_hierarchy["mgr_a"]
    emp_b = security_hierarchy["emp_b"]
    emp_b_id = security_hierarchy["emp_b_id"]

    cl_id = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]

    # Pepper (HR) submits leave
    ok, app_no, _ = submit_leave_application({
        "employee_id": emp_b_id,
        "leave_type_id": cl_id,
        "start_date": "2026-12-01",
        "end_date": "2026-12-02",
        "is_half_day": False,
        "reason": "HR Conference"
    }, emp_b)
    assert ok is True

    app_row = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app_no,), fetch_one=True)

    # Tony (Engineering Manager) attempts to approve Pepper's leave -> REJECTED
    ok_appr, msg_appr = approve_leave_application(app_row["id"], mgr, comments="Unauthorized approval attempt")
    assert ok_appr is False
    assert "Unauthorized" in msg_appr


def test_employee_cannot_view_another_employees_private_pending_application(security_hierarchy):
    """
    Verify that an employee cannot access another employee's private pending leave application.
    """
    emp_a = security_hierarchy["emp_a"]
    emp_b = security_hierarchy["emp_b"]
    emp_b_id = security_hierarchy["emp_b_id"]

    cl_id = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]

    from datetime import date, timedelta
    today = date.today()
    days_until_monday = (7 - today.weekday()) % 7 or 7
    future_start = today + timedelta(days=days_until_monday + 14)
    future_end = future_start + timedelta(days=1)

    # Pepper submits a private pending leave
    ok, app_no, _ = submit_leave_application({
        "employee_id": emp_b_id,
        "leave_type_id": cl_id,
        "start_date": future_start.isoformat(),
        "end_date": future_end.isoformat(),
        "is_half_day": False,
        "reason": "Personal private matter"
    }, emp_b)
    assert ok is True
    app_row = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app_no,), fetch_one=True)

    # Peter (unrelated employee) attempts to view Pepper's pending application -> BLOCKED (returns None)
    details = get_leave_application_details(app_row["id"], emp_a)
    assert details is None

    # Pepper herself CAN view her own application
    own_details = get_leave_application_details(app_row["id"], emp_b)
    assert own_details is not None
    assert own_details["application_no"] == app_no


# =============================================================================
# 4. Credential & Secret Leakage Prevention Tests
# =============================================================================

def test_user_session_and_directory_never_exposes_password_hash(security_hierarchy):
    """
    Verify that user dictionaries and directory queries NEVER contain password hashes.
    """
    # 1. Authenticate user
    ok, user, _ = authenticate_user("admin", "Admin@123")
    assert ok is True
    assert "password_hash" not in user
    assert "password" not in user

    # 2. Employee directory query
    employees = list_employees()
    for emp in employees:
        assert "password_hash" not in emp
        assert "password" not in emp
