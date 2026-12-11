"""
Phase 6 Verification Tests: Leave Approval Workflow, Manager Actions, Admin Overrides,
Balance Deductions & Balance Restorations.
"""

import pytest
from datetime import date
from database.schema import setup_database
from database.connection import execute_query
from services.employee_service import create_employee
from services.leave_service import (
    submit_leave_application,
    request_approved_leave_cancellation,
    get_employee_leave_balances
)
from services.approval_service import (
    get_pending_approvals,
    approve_leave_application,
    reject_leave_application,
    process_cancellation_request,
    admin_override_application_status
)
from config import db_config, policy_config


@pytest.fixture(autouse=True)
def setup_approval_test_db(tmp_path):
    """Isolate database for approval workflow tests."""
    test_db = tmp_path / "test_approvals.db"
    setup_database(test_db)
    orig_path = db_config.DB_PATH
    object.__setattr__(db_config, "DB_PATH", test_db)
    yield
    object.__setattr__(db_config, "DB_PATH", orig_path)


@pytest.fixture
def test_setup():
    """Create department, managers, and employees for testing approval hierarchy."""
    admin_user = {"user_id": 1, "username": "admin", "role": policy_config.ROLE_ADMIN}
    dept_id = execute_query("SELECT id FROM departments LIMIT 1;", fetch_one=True)["id"]

    # Manager Alpha
    _, mgr_a_id, _ = create_employee({
        "employee_id": "MGR_APPR_A",
        "first_name": "Marcus",
        "last_name": "Lead",
        "email": "marcus.lead@diaas.com",
        "department_id": dept_id,
        "designation": "Team Lead",
        "joining_date": "2026-01-01",
        "role": policy_config.ROLE_MANAGER
    }, admin_user)

    # Manager Beta (Unrelated)
    _, mgr_b_id, _ = create_employee({
        "employee_id": "MGR_APPR_B",
        "first_name": "David",
        "last_name": "Other",
        "email": "david.other@diaas.com",
        "department_id": dept_id,
        "designation": "Other Lead",
        "joining_date": "2026-01-01",
        "role": policy_config.ROLE_MANAGER
    }, admin_user)

    # Employee reporting to Manager Alpha
    _, emp_id, _ = create_employee({
        "employee_id": "EMP_APPR",
        "first_name": "Amina",
        "last_name": "Worker",
        "email": "amina.worker@diaas.com",
        "department_id": dept_id,
        "designation": "Developer",
        "joining_date": "2026-01-01",
        "role": policy_config.ROLE_EMPLOYEE,
        "reporting_manager_id": mgr_a_id
    }, admin_user)

    u_mgr_a = execute_query("SELECT id FROM users WHERE employee_id = ?;", (mgr_a_id,), fetch_one=True)
    u_mgr_b = execute_query("SELECT id FROM users WHERE employee_id = ?;", (mgr_b_id,), fetch_one=True)
    u_emp = execute_query("SELECT id FROM users WHERE employee_id = ?;", (emp_id,), fetch_one=True)

    return {
        "admin": admin_user,
        "mgr_a": {"user_id": u_mgr_a["id"], "username": "marcus_lead", "role": policy_config.ROLE_MANAGER, "employee_id": mgr_a_id},
        "mgr_b": {"user_id": u_mgr_b["id"], "username": "david_other", "role": policy_config.ROLE_MANAGER, "employee_id": mgr_b_id},
        "emp": {"user_id": u_emp["id"], "username": "amina_worker", "role": policy_config.ROLE_EMPLOYEE, "employee_id": emp_id},
        "emp_id": emp_id,
        "mgr_a_id": mgr_a_id
    }


def test_manager_approval_and_balance_deduction(test_setup):
    """Manager approves 3 days CL -> balance deducted by 3 days."""
    cl = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)
    
    # Check initial balance (12 days allocation)
    bals_initial = get_employee_leave_balances(test_setup["emp_id"], 2026)
    cl_bal_init = next(b for b in bals_initial if b["leave_code"] == "CL")
    assert cl_bal_init["remaining_balance"] == 12.0
    assert cl_bal_init["used_paid_days"] == 0.0

    # Employee applies for 3 working days (Mon-Wed: 2026-08-03 to 2026-08-05)
    ok, app_no, _ = submit_leave_application({
        "employee_id": test_setup["emp_id"],
        "leave_type_id": cl["id"],
        "start_date": "2026-08-03",
        "end_date": "2026-08-05",
        "reason": "Personal vacation"
    }, test_setup["emp"])
    assert ok is True

    app_row = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app_no,), fetch_one=True)

    # Manager Alpha approves
    ok_appr, msg_appr = approve_leave_application(app_row["id"], test_setup["mgr_a"], comments="Have a great break!")
    assert ok_appr is True
    assert "approved successfully" in msg_appr

    # Verify status is Approved
    updated_app = execute_query("SELECT status FROM leave_applications WHERE id = ?;", (app_row["id"],), fetch_one=True)
    assert updated_app["status"] == "Approved"

    # Verify balance was deducted: used_paid_days = 3.0, remaining = 9.0
    bals_after = get_employee_leave_balances(test_setup["emp_id"], 2026)
    cl_bal_after = next(b for b in bals_after if b["leave_code"] == "CL")
    assert cl_bal_after["used_paid_days"] == 3.0
    assert cl_bal_after["remaining_balance"] == 9.0

    # Verify approval history
    history = execute_query("SELECT * FROM approval_history WHERE application_id = ? ORDER BY id ASC;", (app_row["id"],), fetch_all=True)
    assert len(history) == 2
    assert history[1]["action"] == "Approved"
    assert history[1]["new_status"] == "Approved"
    assert history[1]["comments"] == "Have a great break!"


def test_unauthorized_approver_rejection(test_setup):
    """Manager Beta cannot approve an application from Manager Alpha's team."""
    cl = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)
    
    _, app_no, _ = submit_leave_application({
        "employee_id": test_setup["emp_id"],
        "leave_type_id": cl["id"],
        "start_date": "2026-08-10",
        "end_date": "2026-08-11",
        "reason": "Trip"
    }, test_setup["emp"])
    
    app_id = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app_no,), fetch_one=True)["id"]

    # Manager Beta (wrong team) tries to approve
    ok_b, msg_b = approve_leave_application(app_id, test_setup["mgr_b"])
    assert ok_b is False
    assert "Unauthorized" in msg_b


def test_manager_rejection_no_balance_deducted(test_setup):
    """Manager rejects application with reason -> balance remains untouched."""
    sl = execute_query("SELECT id FROM leave_types WHERE code = 'SL';", fetch_one=True)
    
    _, app_no, _ = submit_leave_application({
        "employee_id": test_setup["emp_id"],
        "leave_type_id": sl["id"],
        "start_date": "2026-09-01",
        "end_date": "2026-09-02",
        "reason": "Minor ache"
    }, test_setup["emp"])
    
    app_id = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app_no,), fetch_one=True)["id"]

    # Manager Alpha rejects
    ok_rej, msg_rej = reject_leave_application(app_id, test_setup["mgr_a"], rejection_reason="Release freeze week")
    assert ok_rej is True

    # Balance is NOT deducted
    sl_bal = next(b for b in get_employee_leave_balances(test_setup["emp_id"], 2026) if b["leave_code"] == "SL")
    assert sl_bal["used_paid_days"] == 0.0
    assert sl_bal["remaining_balance"] == 10.0


def test_cancellation_approved_restores_balance(test_setup):
    """Approved cancellation restores previously deducted paid leave balance."""
    cl = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)
    
    # 1. Apply for 2 days
    _, app_no, _ = submit_leave_application({
        "employee_id": test_setup["emp_id"],
        "leave_type_id": cl["id"],
        "start_date": "2026-10-05",
        "end_date": "2026-10-06",
        "reason": "Family visit"
    }, test_setup["emp"])
    app_id = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app_no,), fetch_one=True)["id"]

    # 2. Manager approves -> 2 days deducted
    approve_leave_application(app_id, test_setup["mgr_a"])
    bal_after_appr = next(b for b in get_employee_leave_balances(test_setup["emp_id"], 2026) if b["leave_code"] == "CL")
    assert bal_after_appr["used_paid_days"] == 2.0

    # 3. Employee requests cancellation
    ok_req, _ = request_approved_leave_cancellation(app_id, test_setup["emp"], reason="Visit postponed")
    assert ok_req is True

    # 4. Manager approves cancellation
    ok_canc, msg_canc = process_cancellation_request(app_id, test_setup["mgr_a"], approve_cancellation=True, comments="Cancellation confirmed")
    assert ok_canc is True
    assert "Leave quota restored" in msg_canc

    # 5. Verify balance is restored: used_paid_days is back to 0.0, remaining is back to 12.0
    bal_after_canc = next(b for b in get_employee_leave_balances(test_setup["emp_id"], 2026) if b["leave_code"] == "CL")
    assert bal_after_canc["used_paid_days"] == 0.0
    assert bal_after_canc["remaining_balance"] == 12.0


def test_admin_override_workflow(test_setup):
    """Admin can override a manager's Rejected decision to Approved, deducting quota."""
    cl = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)
    
    # Apply and manager rejects
    _, app_no, _ = submit_leave_application({
        "employee_id": test_setup["emp_id"],
        "leave_type_id": cl["id"],
        "start_date": "2026-11-02",
        "end_date": "2026-11-03",
        "reason": "Conference"
    }, test_setup["emp"])
    app_id = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app_no,), fetch_one=True)["id"]
    reject_leave_application(app_id, test_setup["mgr_a"], rejection_reason="Manager initial denial")

    # Admin overrides to Approved
    ok_ovr, msg_ovr = admin_override_application_status(
        app_id, test_setup["admin"], new_status="Approved", override_reason="Company sponsored conference attendance"
    )
    assert ok_ovr is True
    assert "status overridden" in msg_ovr

    # Balance deducted on override to Approved
    cl_bal = next(b for b in get_employee_leave_balances(test_setup["emp_id"], 2026) if b["leave_code"] == "CL")
    assert cl_bal["used_paid_days"] == 2.0
