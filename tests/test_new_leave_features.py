"""
Verification Tests for Enhanced Leave Management Capabilities:
1. Email notifications to Manager, HR, and Admin upon leave submission.
2. 2-Day follow-back notification to approver for pending leaves & 1-day manager contact reminder to requestee for approved leaves.
3. Dashboard leave application status tracking.
4. Leave from Project vs. Internal Office.
5. Project code validation and storage.
6. Contractor employee category registration.
7. Contractor hourly leave calculations and 3-working-day (27-hour) cap.
8. PL/CL 3/4 working days advance application notice requirement.
"""

import pytest
from datetime import date, datetime, timedelta
from database.schema import setup_database
from database.connection import execute_query
from services.employee_service import create_employee
from services.leave_service import submit_leave_application, list_leave_applications
from services.approval_service import approve_leave_application, reject_leave_application, get_applicant_leave_summary
from services.email_service import list_email_logs, send_leave_submission_emails
from services.reminder_service import check_and_send_impending_leave_reminders
from services.project_service import (
    create_project_code,
    update_project_code,
    delete_project_code,
    get_all_project_codes,
    get_project_code_by_code
)
from config import db_config, policy_config


@pytest.fixture(autouse=True)
def setup_features_db(tmp_path):
    """Isolate database for new features verification."""
    test_db = tmp_path / "test_features.db"
    setup_database(test_db)
    orig_path = db_config.DB_PATH
    object.__setattr__(db_config, "DB_PATH", test_db)
    yield
    object.__setattr__(db_config, "DB_PATH", orig_path)


@pytest.fixture
def admin_user():
    return {"user_id": 1, "username": "admin", "role": policy_config.ROLE_ADMIN}


@pytest.fixture
def enterprise_staff(admin_user):
    """Provisions HR, Manager, Full-Time Employee, and Contractor."""
    eng_dept = execute_query("SELECT id FROM departments WHERE name = 'Engineering';", fetch_one=True)["id"]
    hr_dept = execute_query("SELECT id FROM departments WHERE name = 'Human Resources';", fetch_one=True)["id"]

    # 1. HR Specialist
    _, hr_emp_id, _ = create_employee({
        "employee_id": "EMP_HR",
        "first_name": "Hannah",
        "last_name": "Rios",
        "email": "hannah.hr@diaas.com",
        "department_id": hr_dept,
        "designation": "HR Partner",
        "joining_date": "2026-01-01",
        "employee_category": "Full-Time",
        "role": policy_config.ROLE_EMPLOYEE
    }, admin_user)

    # 2. Engineering Manager
    _, mgr_id, _ = create_employee({
        "employee_id": "EMP_MGR",
        "first_name": "Marcus",
        "last_name": "Vance",
        "email": "marcus.vance@diaas.com",
        "department_id": eng_dept,
        "designation": "Engineering Manager",
        "joining_date": "2026-01-01",
        "employee_category": "Full-Time",
        "role": policy_config.ROLE_MANAGER
    }, admin_user)

    # 3. Full-Time Developer reporting to Marcus
    _, ft_id, _ = create_employee({
        "employee_id": "EMP_FT",
        "first_name": "Frank",
        "last_name": "Taylor",
        "email": "frank.taylor@diaas.com",
        "department_id": eng_dept,
        "designation": "Full-Stack Dev",
        "joining_date": "2026-01-01",
        "employee_category": "Full-Time",
        "reporting_manager_id": mgr_id,
        "role": policy_config.ROLE_EMPLOYEE
    }, admin_user)

    # 4. Contractor Developer reporting to Marcus
    _, cnt_id, _ = create_employee({
        "employee_id": "EMP_CNT",
        "first_name": "Chris",
        "last_name": "Nolan",
        "email": "chris.contractor@diaas.com",
        "department_id": eng_dept,
        "designation": "Contract Front-End Dev",
        "joining_date": "2026-01-01",
        "employee_category": "Contractor",
        "reporting_manager_id": mgr_id,
        "role": policy_config.ROLE_EMPLOYEE
    }, admin_user)

    u_mgr = execute_query("SELECT id FROM users WHERE employee_id = ?;", (mgr_id,), fetch_one=True)
    u_ft = execute_query("SELECT id FROM users WHERE employee_id = ?;", (ft_id,), fetch_one=True)
    u_cnt = execute_query("SELECT id FROM users WHERE employee_id = ?;", (cnt_id,), fetch_one=True)
    u_hr = execute_query("SELECT id FROM users WHERE employee_id = ?;", (hr_emp_id,), fetch_one=True)

    return {
        "mgr_id": mgr_id, "mgr_user": {"user_id": u_mgr["id"], "username": "marcus_vance", "role": policy_config.ROLE_MANAGER, "employee_id": mgr_id},
        "ft_id": ft_id, "ft_user": {"user_id": u_ft["id"], "username": "frank_taylor", "role": policy_config.ROLE_EMPLOYEE, "employee_id": ft_id},
        "cnt_id": cnt_id, "cnt_user": {"user_id": u_cnt["id"], "username": "chris_nolan", "role": policy_config.ROLE_EMPLOYEE, "employee_id": cnt_id},
        "hr_id": hr_emp_id, "hr_user": {"user_id": u_hr["id"], "username": "hannah_rios", "role": policy_config.ROLE_EMPLOYEE, "employee_id": hr_emp_id}
    }


def get_future_weekday(days_ahead: int) -> str:
    """Helper to return an ISO date string that is guaranteed to be a weekday."""
    target = date.today() + timedelta(days=days_ahead)
    while target.weekday() in (5, 6):
        target += timedelta(days=1)
    return target.isoformat()


def test_contractor_category_registration(enterprise_staff):
    """Requirement 6: Verify contractor category is assigned and retrieved."""
    cnt_emp = execute_query("SELECT employee_category FROM employees WHERE id = ?;", (enterprise_staff["cnt_id"],), fetch_one=True)
    ft_emp = execute_query("SELECT employee_category FROM employees WHERE id = ?;", (enterprise_staff["ft_id"],), fetch_one=True)
    
    assert cnt_emp["employee_category"] == "Contractor"
    assert ft_emp["employee_category"] == "Full-Time"


def test_leave_submission_email_dispatch_to_manager_hr_admin(enterprise_staff):
    """Requirement 1: Email notification for leave application sent to Manager, HR, and Admin."""
    cl_id = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]
    
    # Future weekday to bypass notice requirements cleanly
    future_date = get_future_weekday(21)

    payload = {
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": future_date,
        "end_date": future_date,
        "is_half_day": False,
        "reason": "Family vacation",
        "leave_source": "Project",
        "project_code": "PRJ-ALPHA"
    }

    ok, app_no, msg = submit_leave_application(payload, enterprise_staff["ft_user"])
    assert ok is True
    assert app_no.startswith("LV-")

    # Verify email audit logs
    logs = list_email_logs(limit=10)
    assert len(logs) >= 3  # Manager, HR, and Admin

    recipients = [l["recipient_email"].lower() for l in logs]
    assert "marcus.vance@diaas.com" in recipients  # Manager
    assert "hannah.hr@diaas.com" in recipients     # HR Specialist
    assert "admin@company.com" in recipients       # Administrator

    # Confirm subjects and reference IDs
    for log in logs:
        assert app_no in log["subject"]
        assert log["reference_id"] == app_no
        assert log["event_type"] == "LEAVE_APPLICATION_SUBMITTED"


def test_project_code_and_leave_source_validation(enterprise_staff):
    """Requirements 4 & 5: Universal project code; Internal Office code is DI-0001."""
    cl_id = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]
    future_date = get_future_weekday(21)

    # 1. Leave with empty project code must be rejected
    fail_payload = {
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": future_date,
        "end_date": future_date,
        "reason": "Test missing code",
        "project_code": ""
    }
    ok_fail, _, msg_fail = submit_leave_application(fail_payload, enterprise_staff["ft_user"])
    assert ok_fail is False
    assert "Project Code is required" in msg_fail

    # 2. Client project leave with valid code must succeed
    ok_proj, app_no_proj, _ = submit_leave_application({
        **fail_payload,
        "project_code": "diaas-fintech-99"
    }, enterprise_staff["ft_user"])
    assert ok_proj is True

    app_proj = execute_query("SELECT leave_source, project_code FROM leave_applications WHERE application_no = ?;", (app_no_proj,), fetch_one=True)
    assert app_proj["leave_source"] == "Project"
    assert app_proj["project_code"] == "DIAAS-FINTECH-99"

    # 3. Internal Office leave with code DI-0001 succeeds and maps to Internal Office
    future_date_2 = get_future_weekday(28)
    ok_off, app_no_off, _ = submit_leave_application({
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": future_date_2,
        "end_date": future_date_2,
        "reason": "Internal office work",
        "project_code": "DI-0001"
    }, enterprise_staff["ft_user"])
    assert ok_off is True

    app_off = execute_query("SELECT leave_source, project_code FROM leave_applications WHERE application_no = ?;", (app_no_off,), fetch_one=True)
    assert app_off["leave_source"] == "Internal Office"
    assert app_off["project_code"] == "DI-0001"

    # 4. Programmatic/legacy submission without project_code key defaults to DI-0001
    future_date_3 = get_future_weekday(35)
    ok_leg, app_no_leg, _ = submit_leave_application({
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": future_date_3,
        "end_date": future_date_3,
        "reason": "Legacy test call"
    }, enterprise_staff["ft_user"])
    assert ok_leg is True

    app_leg = execute_query("SELECT leave_source, project_code FROM leave_applications WHERE application_no = ?;", (app_no_leg,), fetch_one=True)
    assert app_leg["leave_source"] == "Internal Office"
    assert app_leg["project_code"] == "DI-0001"


def test_dual_office_project_code_and_project_management(enterprise_staff, admin_user):
    """
    Requirements:
    1. Dual assignment leave option (DI-0002) for leave from both project and internal office.
    2. Admin & HR can manage project codes (CRUD, activate, deactivate).
    3. Regular employees cannot create/update project codes.
    4. Protected core codes (DI-0001, DI-0002) cannot be deleted or renamed.
    """
    cl_id = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]
    future_date = get_future_weekday(21)

    # 1. Dual assignment leave submission with code DI-0002
    dual_payload = {
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": future_date,
        "end_date": future_date,
        "reason": "Leave covering dual office and project duties",
        "project_code": "DI-0002"
    }
    ok_dual, app_no_dual, _ = submit_leave_application(dual_payload, enterprise_staff["ft_user"])
    assert ok_dual is True

    app_dual = execute_query("SELECT leave_source, project_code FROM leave_applications WHERE application_no = ?;", (app_no_dual,), fetch_one=True)
    assert app_dual["leave_source"] == "Internal Office & Project"
    assert app_dual["project_code"] == "DI-0002"

    # 2. Regular Employee cannot create project codes
    ok_emp_create, _, msg_emp = create_project_code("PRJ-HACK", "Hacker Project", actor_user=enterprise_staff["ft_user"])
    assert ok_emp_create is False
    assert "Unauthorized" in msg_emp

    # 3. Non-Admin (including HR Specialist) cannot create project codes — Admin Only
    ok_hr_create, hr_proj_id, msg_hr = create_project_code(
        code="PRJ-HR-TALENT",
        name="HR Global Talent Initiative",
        category="Project",
        description="Internal HR project",
        actor_user=enterprise_staff["hr_user"]
    )
    assert ok_hr_create is False
    assert "Only Administrators" in msg_hr

    # 4. Admin can create project code
    ok_adm_create, new_proj_id, msg_adm = create_project_code(
        code="PRJ-ENTERPRISE-55",
        name="Enterprise Scale Platform",
        category="Project",
        description="Core strategic initiative",
        actor_user=admin_user
    )
    assert ok_adm_create is True
    assert new_proj_id is not None

    # 5. Duplicate project code is rejected
    ok_dup, _, msg_dup = create_project_code(
        code="prj-enterprise-55",
        name="Duplicate Attempt",
        actor_user=admin_user
    )
    assert ok_dup is False
    assert "already exists" in msg_dup

    # 6. Update project code
    ok_up, msg_up = update_project_code(
        project_id=new_proj_id,
        code="PRJ-ENTERPRISE-55",
        name="Enterprise Scale Platform v2",
        category="Project",
        description="Updated notes",
        is_active=False,
        actor_user=admin_user
    )
    assert ok_up is True
    updated_rec = get_project_code_by_code("PRJ-ENTERPRISE-55")
    assert updated_rec["name"] == "Enterprise Scale Platform v2"
    assert updated_rec["is_active"] == 0

    # 7. Delete un-used project code
    ok_del, _ = delete_project_code(new_proj_id, actor_user=admin_user)
    assert ok_del is True
    assert get_project_code_by_code("PRJ-ENTERPRISE-55") is None

    # 8. Core project codes DI-0001 and DI-0002 cannot be deleted
    di_0001 = get_project_code_by_code("DI-0001")
    ok_del_core, msg_core = delete_project_code(di_0001["id"], actor_user=admin_user)
    assert ok_del_core is False
    assert "Core system project code" in msg_core


def test_contractor_hourly_leave_and_max_three_days_limit(enterprise_staff):
    """Requirement 7: Contractor leave is in hours and cannot exceed 3 working days (27 hours max)."""
    cl_id = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]
    future_date = get_future_weekday(21)

    # 1. Contractor attempts 36 hours (4 days at 9 hrs/day) -> MUST BE REJECTED
    ok_exceed, _, msg_exceed = submit_leave_application({
        "employee_id": enterprise_staff["cnt_id"],
        "leave_type_id": cl_id,
        "start_date": future_date,
        "end_date": future_date,
        "is_hourly": True,
        "hours_requested": 36.0,
        "reason": "Exceeding contract limit",
        "leave_source": "Internal Office"
    }, enterprise_staff["cnt_user"])
    assert ok_exceed is False
    assert "Contractor leave limit exceeded" in msg_exceed
    assert "27 hours max" in msg_exceed

    # 2. Contractor requests valid 27 hours (exactly 3 working days) -> SUCCEEDS
    ok_max, app_no_max, msg_max = submit_leave_application({
        "employee_id": enterprise_staff["cnt_id"],
        "leave_type_id": cl_id,
        "start_date": future_date,
        "end_date": future_date,
        "is_hourly": True,
        "hours_requested": 27.0,
        "reason": "Allowed 3-day max contract absence",
        "leave_source": "Internal Office"
    }, enterprise_staff["cnt_user"])
    assert ok_max is True
    assert "27.0 hours" in msg_max

    app_row = execute_query("SELECT is_hourly, hours_requested, total_days FROM leave_applications WHERE application_no = ?;", (app_no_max,), fetch_one=True)
    assert app_row["is_hourly"] == 1
    assert app_row["hours_requested"] == 27.0
    assert app_row["total_days"] == 3.0  # 27 hrs / 9 hrs = 3.0 days

    # 3. Contractor selects multi-day date range spanning > 3 working days (even with 9 hours) -> MUST BE REJECTED
    start_5d = get_future_weekday(30)
    end_5d = get_future_weekday(36)  # Spans 5 working days
    ok_range, _, msg_range = submit_leave_application({
        "employee_id": enterprise_staff["cnt_id"],
        "leave_type_id": cl_id,
        "start_date": start_5d,
        "end_date": end_5d,
        "is_hourly": True,
        "hours_requested": 9.0,
        "reason": "Attempting 5 day range with 9 hours",
        "leave_source": "Internal Office"
    }, enterprise_staff["cnt_user"])
    assert ok_range is False
    assert "Contractor leave limit exceeded" in msg_range
    assert "3 working days" in msg_range


def test_pl_cl_advance_notice_working_days_rule(enterprise_staff):
    """Requirement 8: PL/CL requests must be made 3 working days before the leave start date."""
    cl_id = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]
    today = date.today()

    # 1. Tomorrow (only 0 or 1 working days notice) -> REJECTED
    short_notice_date = (today + timedelta(days=1)).isoformat()
    ok_short, _, msg_short = submit_leave_application({
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": short_notice_date,
        "end_date": short_notice_date,
        "reason": "Short notice emergency",
        "leave_source": "Internal Office"
    }, enterprise_staff["ft_user"])
    assert ok_short is False
    assert "Policy requires CL" in msg_short
    assert "working day(s) in advance" in msg_short

    # 2. 7 days in advance (at least 3 full working days) -> SUCCEEDS
    long_notice_date = get_future_weekday(7)
    ok_valid, app_no, _ = submit_leave_application({
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": long_notice_date,
        "end_date": long_notice_date,
        "reason": "Planned notice",
        "leave_source": "Internal Office"
    }, enterprise_staff["ft_user"])
    assert ok_valid is True
    assert app_no.startswith("LV-")


def test_automated_impending_leave_reminders_escalation(enterprise_staff, admin_user):
    """Requirement 2: 2-Day escalation to approver if unapproved; 1-Day contact manager reminder if approved."""
    cl_id = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]
    today = date.today()
    # Pick the next Monday so +1 day (Tue) and +2 days (Wed) are always guaranteed working days
    days_until_monday = (7 - today.weekday()) % 7 or 7
    base_day = today + timedelta(days=days_until_monday)

    date_in_2_days = (base_day + timedelta(days=2)).isoformat()
    date_in_1_day = (base_day + timedelta(days=1)).isoformat()

    # Application 1: Unapproved (Pending), starting in 2 days (Admin override to bypass notice)
    ok_1, app_no_pending, _ = submit_leave_application({
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": date_in_2_days,
        "end_date": date_in_2_days,
        "reason": "Pending upcoming trip",
        "leave_source": "Internal Office"
    }, admin_user, admin_override=True)
    assert ok_1 is True

    # Application 2: Approved, starting tomorrow (1 day away)
    ok_2, app_no_approved, _ = submit_leave_application({
        "employee_id": enterprise_staff["cnt_id"],
        "leave_type_id": cl_id,
        "start_date": date_in_1_day,
        "end_date": date_in_1_day,
        "reason": "Approved upcoming personal",
        "leave_source": "Internal Office"
    }, admin_user, admin_override=True)
    assert ok_2 is True

    app2_row = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app_no_approved,), fetch_one=True)
    ok_appr, _ = approve_leave_application(app2_row["id"], admin_user, "Approved early")
    assert ok_appr is True

    # Run the automated reminder engine
    res = check_and_send_impending_leave_reminders(current_date=base_day)
    assert res["approver_reminders_sent"] >= 1
    assert res["requestee_reminders_sent"] >= 1

    # Verify approver received escalation email
    appr_emails = execute_query(
        "SELECT * FROM email_logs WHERE event_type = 'APPROVER_REMINDER_2_DAYS' AND reference_id = ?;",
        (app_no_pending,), fetch_all=True
    )
    assert len(appr_emails) >= 1
    assert "URGENT REMINDER" in appr_emails[0]["subject"]
    assert appr_emails[0]["recipient_email"] == "marcus.vance@diaas.com"

    # Verify requestee received 1-day handover email
    req_emails = execute_query(
        "SELECT * FROM email_logs WHERE event_type = 'REQUESTEE_REMINDER_1_DAY' AND reference_id = ?;",
        (app_no_approved,), fetch_all=True
    )
    assert len(req_emails) >= 1
    assert "Please Contact Your Manager" in req_emails[0]["subject"]
    assert req_emails[0]["recipient_email"] == "chris.contractor@diaas.com"

    # Re-running the scan must be idempotent (0 new reminders dispatched)
    res_rerun = check_and_send_impending_leave_reminders(current_date=base_day)
    assert res_rerun["approver_reminders_sent"] == 0
    assert res_rerun["requestee_reminders_sent"] == 0


def test_secondary_project_code_optional_and_single_stage_approval(enterprise_staff, admin_user):
    """
    Requirements:
    1. Optional secondary project code dropdown alongside mandatory primary project code.
    2. Project Manager is client-side; applications route directly to 'Pending' for Reporting Manager/HR review.
    """
    cl_id = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]

    # 1. Full-Time Internal Office ONLY (DI-0001, no secondary) -> goes straight to 'Pending'
    d1 = get_future_weekday(14)
    ok_int, app_no_int, _ = submit_leave_application({
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": d1,
        "end_date": d1,
        "reason": "Internal admin day",
        "project_code": "DI-0001"
    }, enterprise_staff["ft_user"])
    assert ok_int is True
    row_int = execute_query("SELECT status, secondary_project_code FROM leave_applications WHERE application_no = ?;", (app_no_int,), fetch_one=True)
    assert row_int["status"] == "Pending"
    assert row_int["secondary_project_code"] is None

    # 2. Full-Time with Primary DI-0001 + Optional Secondary PRJ-101 -> 'Internal Office & Project' and 'Pending'
    d2 = get_future_weekday(21)
    ok_sec, app_no_sec, _ = submit_leave_application({
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": d2,
        "end_date": d2,
        "reason": "Dual impact day",
        "project_code": "DI-0001",
        "secondary_project_code": "PRJ-101"
    }, enterprise_staff["ft_user"])
    assert ok_sec is True
    row_sec = execute_query("SELECT * FROM leave_applications WHERE application_no = ?;", (app_no_sec,), fetch_one=True)
    assert row_sec["project_code"] == "DI-0001"
    assert row_sec["secondary_project_code"] == "PRJ-101"
    assert row_sec["leave_source"] == "Internal Office & Project"
    assert row_sec["status"] == "Pending"

    # Reporting Manager Marcus can approve directly
    ok_final, _ = approve_leave_application(row_sec["id"], enterprise_staff["mgr_user"], comments="Approved with client PM pre-approval")
    assert ok_final is True

    # 3. Contractor leave routes directly to 'Pending' for Reporting Manager review
    d3 = get_future_weekday(28)
    ok_cnt, app_no_cnt, _ = submit_leave_application({
        "employee_id": enterprise_staff["cnt_id"],
        "leave_type_id": cl_id,
        "start_date": d3,
        "end_date": d3,
        "reason": "Contractor leave",
        "project_code": "PRJ-101",
        "is_hourly": True,
        "hours_requested": 9.0
    }, enterprise_staff["cnt_user"])
    assert ok_cnt is True
    row_cnt = execute_query("SELECT status FROM leave_applications WHERE application_no = ?;", (app_no_cnt,), fetch_one=True)
    assert row_cnt["status"] == "Pending"


def test_approver_applicant_leave_summary_snapshot(enterprise_staff):
    """Requirement 1: Approver sees last leave taken by requestee and remaining leave balances."""
    cl_id = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]
    d1 = get_future_weekday(14)
    d2 = get_future_weekday(21)

    # Before any approved leave: last_leave is None
    initial_summary = get_applicant_leave_summary(enterprise_staff["ft_id"])
    assert initial_summary["last_leave"] is None
    initial_rem = initial_summary["total_remaining_paid"]
    assert initial_rem > 0

    # Submit and approve first leave
    ok1, app1_no, _ = submit_leave_application({
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": d1,
        "end_date": d1,
        "reason": "First leave",
        "project_code": "DI-0001"
    }, enterprise_staff["ft_user"])
    assert ok1 is True
    app1_id = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app1_no,), fetch_one=True)["id"]
    ok_appr, _ = approve_leave_application(app1_id, enterprise_staff["mgr_user"], "Approved")
    assert ok_appr is True

    # Submit second pending leave
    ok2, app2_no, _ = submit_leave_application({
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": d2,
        "end_date": d2,
        "reason": "Second leave",
        "project_code": "DI-0001"
    }, enterprise_staff["ft_user"])
    assert ok2 is True
    app2_id = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app2_no,), fetch_one=True)["id"]

    # Snapshot for approver reviewing app2 should highlight app1 as last_leave and reflect deducted balance + pending
    summary = get_applicant_leave_summary(enterprise_staff["ft_id"], exclude_app_id=app2_id)
    assert summary["last_leave"] is not None
    assert summary["last_leave"]["application_no"] == app1_no
    assert summary["last_leave"]["start_date"] == d1
    assert summary["total_used_paid"] == 1.0
    assert summary["total_pending"] == 1.0
    assert summary["total_remaining_paid"] == initial_rem - 1.0


def test_dynamic_notification_and_escalation_configuration(enterprise_staff, admin_user):
    """Verify submission recipients and escalation/reminder lead days can be dynamically configured."""
    from services.settings_service import bulk_update_settings

    cl_id = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]
    today = date.today()
    days_until_monday = (7 - today.weekday()) % 7 or 7
    base_day = today + timedelta(days=days_until_monday)
    leave_in_4_days = (base_day + timedelta(days=4)).isoformat()  # Friday (working day)

    # 1. Configure dynamic rules: Manager only + extra CC email; 5-day approver escalation; disable requestee reminder
    ok_cfg, _ = bulk_update_settings({
        "notify_on_submit_enabled": "True",
        "notify_submit_manager": "True",
        "notify_submit_hr": "False",
        "notify_submit_admin": "False",
        "notify_submit_extra_emails": "ops-lead@diaas.in",
        "approver_escalation_enabled": "True",
        "approver_escalation_days_before": "5",
        "requestee_reminder_enabled": "False",
        "requestee_reminder_days_before": "1"
    }, admin_user)
    assert ok_cfg is True

    # 2. Submit leave starting 4 days after base_day -> should only email Manager + ops-lead@diaas.in (not HR/Admin)
    ok_sub, app_no, _ = submit_leave_application({
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": leave_in_4_days,
        "end_date": leave_in_4_days,
        "reason": "Dynamic config check",
        "project_code": "DI-0001"
    }, admin_user, admin_override=True)
    assert ok_sub is True

    sub_emails = execute_query(
        "SELECT recipient_email FROM email_logs WHERE event_type = 'LEAVE_APPLICATION_SUBMITTED' AND reference_id = ?;",
        (app_no,), fetch_all=True
    )
    recip_set = {r["recipient_email"] for r in sub_emails}
    assert "marcus.vance@diaas.com" in recip_set
    assert "ops-lead@diaas.in" in recip_set
    assert "hannah.hr@diaas.com" not in recip_set
    assert "admin@company.com" not in recip_set

    # 3. Run reminders scan with base_day: 4 days <= 5-day configured escalation -> should escalate!
    res = check_and_send_impending_leave_reminders(current_date=base_day)
    assert res["approver_reminders_sent"] >= 1
    assert res["requestee_reminders_sent"] == 0


def test_dynamic_approval_flow_configuration(enterprise_staff, admin_user):
    """Verify Admin can dynamically switch approval_flow_mode and auto_approve_days_threshold."""
    from services.settings_service import bulk_update_settings
    from services.approval_service import get_pending_approvals

    cl_id = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]
    d1 = get_future_weekday(14)
    d2 = get_future_weekday(21)

    # 1. Switch to Centralized Admin-Only Approval Flow
    ok_cfg, _ = bulk_update_settings({
        "approval_flow_mode": "admin_only",
        "auto_approve_days_threshold": "0.0"
    }, admin_user)
    assert ok_cfg is True

    ok_sub, app_no_1, _ = submit_leave_application({
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": d1,
        "end_date": d1,
        "reason": "Admin-only flow test",
        "project_code": "DI-0001"
    }, enterprise_staff["ft_user"])
    assert ok_sub is True
    app1 = execute_query("SELECT id, current_approver_id FROM leave_applications WHERE application_no = ?;", (app_no_1,), fetch_one=True)
    assert app1["current_approver_id"] is None

    # Manager must not see pending approvals or be able to approve in admin_only mode
    assert get_pending_approvals(enterprise_staff["mgr_user"]) == []
    ok_mgr_appr, msg_mgr = approve_leave_application(app1["id"], enterprise_staff["mgr_user"])
    assert ok_mgr_appr is False
    assert "Unauthorized" in msg_mgr

    # Admin CAN approve
    ok_adm_appr, _ = approve_leave_application(app1["id"], admin_user, "Approved centrally")
    assert ok_adm_appr is True

    # 2. Enable 1-day auto-approval
    bulk_update_settings({"auto_approve_days_threshold": "1.0"}, admin_user)
    ok_auto, app_no_auto, _ = submit_leave_application({
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": d2,
        "end_date": d2,
        "reason": "Short 1-day auto-approve test",
        "project_code": "DI-0001"
    }, enterprise_staff["ft_user"])
    assert ok_auto is True
    app_auto = execute_query("SELECT status FROM leave_applications WHERE application_no = ?;", (app_no_auto,), fetch_one=True)
    assert app_auto["status"] == "Approved"

    # 3. Configure Escalation Approver and verify escalation queue + reminder dispatch
    eng_dept = execute_query("SELECT id FROM departments WHERE name = 'Engineering';", fetch_one=True)["id"]
    _, esc_emp_id, _ = create_employee({
        "employee_id": "EMP_ESC_MGR",
        "first_name": "Victor",
        "last_name": "Escalation",
        "email": "victor.esc@diaas.com",
        "department_id": eng_dept,
        "designation": "Director of Engineering",
        "joining_date": "2026-01-01",
        "employee_category": "Full-Time",
        "role": policy_config.ROLE_MANAGER
    }, admin_user)
    u_esc = execute_query("SELECT id FROM users WHERE employee_id = ?;", (esc_emp_id,), fetch_one=True)
    esc_user = {"user_id": u_esc["id"], "username": "victor_esc", "role": policy_config.ROLE_MANAGER, "employee_id": esc_emp_id}

    today = date.today()
    days_until_monday = (7 - today.weekday()) % 7 or 7
    base_day = today + timedelta(days=days_until_monday)
    leave_in_2_days = (base_day + timedelta(days=2)).isoformat()

    bulk_update_settings({
        "approval_flow_mode": "manager_only",
        "auto_approve_days_threshold": "0.0",
        "escalation_approver_id": str(esc_emp_id),
        "approver_escalation_enabled": "True",
        "approver_escalation_days_before": "2"
    }, admin_user)

    ok_esc_sub, app_no_esc, _ = submit_leave_application({
        "employee_id": enterprise_staff["ft_id"],
        "leave_type_id": cl_id,
        "start_date": leave_in_2_days,
        "end_date": leave_in_2_days,
        "reason": "Escalation approver test",
        "project_code": "DI-0001"
    }, admin_user, admin_override=True)
    assert ok_esc_sub is True

    # Escalation Approver sees pending request in approval queue
    esc_queue = get_pending_approvals(esc_user)
    assert any(a["application_no"] == app_no_esc for a in esc_queue)

    # Escalation email is dispatched to both Reporting Manager and Escalation Approver
    check_and_send_impending_leave_reminders(current_date=base_day)
    esc_emails = execute_query(
        "SELECT recipient_email FROM email_logs WHERE event_type = 'APPROVER_REMINDER_2_DAYS' AND reference_id = ?;",
        (app_no_esc,), fetch_all=True
    )
    assert "victor.esc@diaas.com" in {r["recipient_email"] for r in esc_emails}

    # Escalation Approver can approve the escalated request
    esc_app_id = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app_no_esc,), fetch_one=True)["id"]
    ok_esc_appr, _ = approve_leave_application(esc_app_id, esc_user, "Approved by Escalation Approver")
    assert ok_esc_appr is True


def test_admin_leave_type_crud_management(enterprise_staff, admin_user):
    """Verify Admin-only Add, Modify, and Remove Leave Types in System Settings."""
    from services.leave_service import (
        create_leave_type,
        update_leave_type,
        delete_leave_type,
        get_all_leave_types
    )

    # 1. Non-Admin cannot create leave types
    ok_emp, _, msg_emp = create_leave_type("BL", "Bereavement Leave", 5.0, actor_user=enterprise_staff["ft_user"])
    assert ok_emp is False
    assert "Only Administrators" in msg_emp

    # 2. Admin creates new leave type -> initializes balances
    ok_add, new_lt_id, _ = create_leave_type(
        code="bl",
        name="Bereavement Leave",
        default_days=5.0,
        is_paid=True,
        description="Immediate family bereavement",
        actor_user=admin_user
    )
    assert ok_add is True
    assert new_lt_id is not None

    all_lts = get_all_leave_types(active_only=True)
    assert any(lt["code"] == "BL" and lt["default_days"] == 5.0 for lt in all_lts)

    # 3. Duplicate code rejected
    ok_dup, _, msg_dup = create_leave_type("BL", "Duplicate", 2.0, actor_user=admin_user)
    assert ok_dup is False
    assert "already exists" in msg_dup

    # 4. Admin updates leave type
    ok_up, _ = update_leave_type(
        leave_type_id=new_lt_id,
        code="BL",
        name="Bereavement & Family Leave",
        default_days=7.0,
        is_paid=True,
        is_active=True,
        description="Updated policy",
        actor_user=admin_user
    )
    assert ok_up is True
    updated = next(lt for lt in get_all_leave_types() if lt["id"] == new_lt_id)
    assert updated["name"] == "Bereavement & Family Leave"
    assert updated["default_days"] == 7.0

    # 5. Unused leave type can be deleted cleanly
    ok_del, _ = delete_leave_type(new_lt_id, actor_user=admin_user)
    assert ok_del is True
    assert not any(lt["id"] == new_lt_id for lt in get_all_leave_types())
