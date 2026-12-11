"""
Phase 5 Verification Tests: Leave Application Submission, Overlap Checks, Quotas & Rules.
"""

import pytest
from datetime import date
from database.schema import setup_database
from database.connection import execute_query
from services.employee_service import create_employee
from services.leave_service import (
    submit_leave_application,
    list_leave_applications,
    get_leave_application_details,
    cancel_pending_leave,
    request_approved_leave_cancellation,
    check_leave_overlap,
    get_employee_leave_balances
)
from config import db_config, policy_config


@pytest.fixture(autouse=True)
def setup_workflow_db(tmp_path):
    """Isolate database for leave application workflow tests."""
    test_db = tmp_path / "test_workflow.db"
    setup_database(test_db)
    orig_path = db_config.DB_PATH
    object.__setattr__(db_config, "DB_PATH", test_db)
    yield
    object.__setattr__(db_config, "DB_PATH", orig_path)


@pytest.fixture
def admin_user():
    return {"user_id": 1, "username": "admin", "role": policy_config.ROLE_ADMIN}


@pytest.fixture
def seeded_staff(admin_user):
    """Provisions a manager and an employee for testing."""
    depts = execute_query("SELECT id FROM departments;", fetch_all=True)
    dept_id = depts[0]["id"]
    
    # Manager
    ok_m, mgr_id, _ = create_employee({
        "employee_id": "MGR_WF",
        "first_name": "Manager",
        "last_name": "One",
        "email": "mgr.one@diaas.com",
        "department_id": dept_id,
        "designation": "Engineering Manager",
        "joining_date": "2026-01-01",
        "role": policy_config.ROLE_MANAGER
    }, admin_user)
    
    # Employee reporting to Manager
    ok_e, emp_id, _ = create_employee({
        "employee_id": "EMP_WF",
        "first_name": "Worker",
        "last_name": "One",
        "email": "worker.one@diaas.com",
        "department_id": dept_id,
        "designation": "Developer",
        "joining_date": "2026-01-01",
        "role": policy_config.ROLE_EMPLOYEE,
        "reporting_manager_id": mgr_id
    }, admin_user)
    
    # Fetch User IDs
    u_emp = execute_query("SELECT id FROM users WHERE employee_id = ?;", (emp_id,), fetch_one=True)
    u_mgr = execute_query("SELECT id FROM users WHERE employee_id = ?;", (mgr_id,), fetch_one=True)
    
    return {
        "mgr_emp_id": mgr_id,
        "mgr_user_id": u_mgr["id"],
        "emp_id": emp_id,
        "emp_user_id": u_emp["id"]
    }


def test_submit_leave_application_self_service(seeded_staff):
    """Employee submits valid Casual Leave (CL)."""
    emp_user = {
        "user_id": seeded_staff["emp_user_id"],
        "username": "emp_wf",
        "role": policy_config.ROLE_EMPLOYEE,
        "employee_id": seeded_staff["emp_id"]
    }
    
    cl_type = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)
    
    # Monday to Tuesday = 2 working days
    payload = {
        "employee_id": seeded_staff["emp_id"],
        "leave_type_id": cl_type["id"],
        "start_date": "2026-07-06", # Monday
        "end_date": "2026-07-07",   # Tuesday
        "is_half_day": False,
        "reason": "Personal errands"
    }
    
    ok, app_no, msg = submit_leave_application(payload, emp_user)
    assert ok is True
    assert app_no.startswith("LV-2026-")
    assert "submitted successfully" in msg
    
    # Verify application recorded in DB
    apps = list_leave_applications({"status": "Pending"}, emp_user)
    assert len(apps) == 1
    assert apps[0]["application_no"] == app_no
    assert apps[0]["total_days"] == 2.0
    assert apps[0]["current_approver_id"] == seeded_staff["mgr_emp_id"]


def test_submit_single_day_leave_application(seeded_staff):
    """Employee submits valid 1-day leave where start_date == end_date."""
    emp_user = {
        "user_id": seeded_staff["emp_user_id"],
        "username": "emp_wf",
        "role": policy_config.ROLE_EMPLOYEE,
        "employee_id": seeded_staff["emp_id"]
    }
    
    cl_type = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)
    
    # Single Day: Wednesday 2026-07-08
    payload = {
        "employee_id": seeded_staff["emp_id"],
        "leave_type_id": cl_type["id"],
        "start_date": "2026-07-08",
        "end_date": "2026-07-08",
        "is_half_day": False,
        "reason": "Single day doctor visit"
    }
    
    ok, app_no, msg = submit_leave_application(payload, emp_user)
    assert ok is True
    assert app_no.startswith("LV-2026-")
    assert "submitted successfully" in msg
    assert "1.0 working day(s)" in msg
    
    # Verify in DB: total_days must be 1.0
    apps = list_leave_applications({"status": "Pending"}, emp_user)
    assert len(apps) == 1
    assert apps[0]["application_no"] == app_no
    assert apps[0]["start_date"] == "2026-07-08"
    assert apps[0]["end_date"] == "2026-07-08"
    assert apps[0]["total_days"] == 1.0


def test_overlapping_leave_detection(seeded_staff):
    """System must detect and block overlapping date ranges."""
    emp_user = {
        "user_id": seeded_staff["emp_user_id"],
        "username": "emp_wf",
        "role": policy_config.ROLE_EMPLOYEE,
        "employee_id": seeded_staff["emp_id"]
    }
    cl_type = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)
    
    # Initial application: 2026-07-06 to 2026-07-10
    submit_leave_application({
        "employee_id": seeded_staff["emp_id"],
        "leave_type_id": cl_type["id"],
        "start_date": "2026-07-06",
        "end_date": "2026-07-10",
        "reason": "First trip"
    }, emp_user)
    
    # Overlapping application: 2026-07-08 to 2026-07-12
    ok_overlap, _, msg_overlap = submit_leave_application({
        "employee_id": seeded_staff["emp_id"],
        "leave_type_id": cl_type["id"],
        "start_date": "2026-07-08",
        "end_date": "2026-07-12",
        "reason": "Second trip"
    }, emp_user)
    
    assert ok_overlap is False
    assert "Dates conflict with existing" in msg_overlap


def test_admin_direct_entry_and_override(admin_user, seeded_staff):
    """Admin can apply directly for employees and override restrictions."""
    cl_type = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)
    
    # Admin applies on behalf of employee
    payload = {
        "employee_id": seeded_staff["emp_id"],
        "leave_type_id": cl_type["id"],
        "start_date": "2026-08-03",
        "end_date": "2026-08-04",
        "reason": "Direct HR medical allocation"
    }
    ok, app_no, msg = submit_leave_application(payload, admin_user)
    assert ok is True
    assert app_no is not None


def test_employee_cancel_pending_application(seeded_staff):
    """Employee can cancel their own application while in Pending status."""
    emp_user = {
        "user_id": seeded_staff["emp_user_id"],
        "username": "emp_wf",
        "role": policy_config.ROLE_EMPLOYEE,
        "employee_id": seeded_staff["emp_id"]
    }
    cl_type = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)
    
    _, app_no, _ = submit_leave_application({
        "employee_id": seeded_staff["emp_id"],
        "leave_type_id": cl_type["id"],
        "start_date": "2026-09-07",
        "end_date": "2026-09-08",
        "reason": "Appointment"
    }, emp_user)
    
    app_rec = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app_no,), fetch_one=True)
    
    # Cancel pending
    ok_cancel, msg_cancel = cancel_pending_leave(app_rec["id"], emp_user, reason="Plans cancelled")
    assert ok_cancel is True
    assert "has been cancelled" in msg_cancel
    
    # Verify status changed
    updated = execute_query("SELECT status FROM leave_applications WHERE id = ?;", (app_rec["id"],), fetch_one=True)
    assert updated["status"] == "Cancelled"


def test_insufficient_quota_rejection(seeded_staff):
    """Paid leave application exceeding balance is rejected."""
    emp_user = {
        "user_id": seeded_staff["emp_user_id"],
        "username": "emp_wf",
        "role": policy_config.ROLE_EMPLOYEE,
        "employee_id": seeded_staff["emp_id"]
    }
    # Sick leave has default 10 days
    sl_type = execute_query("SELECT id FROM leave_types WHERE code = 'SL';", fetch_one=True)
    
    # Request 20 working days
    payload = {
        "employee_id": seeded_staff["emp_id"],
        "leave_type_id": sl_type["id"],
        "start_date": "2026-10-01",
        "end_date": "2026-10-30", # ~22 working days
        "reason": "Prolonged recovery"
    }
    ok, _, msg = submit_leave_application(payload, emp_user)
    assert ok is False
    assert "Insufficient paid leave balance" in msg
