"""
Phase 11 Verification Tests: Notifications, System Audit Logging & System Settings.
Tests in-app notifications lifecycle, automated event dispatchers,
audit log queries, and administrative settings configuration.
"""

import pytest
from datetime import date, timedelta
from database.schema import setup_database
from database.connection import execute_query
from services.employee_service import create_employee
from services.leave_service import submit_leave_application
from services.approval_service import approve_leave_application, reject_leave_application
from services.notification_service import (
    create_notification,
    get_user_notifications,
    get_unread_notification_count,
    mark_notification_as_read,
    mark_all_notifications_as_read,
    delete_notification
)
from services.settings_service import (
    get_all_settings,
    get_setting_value,
    update_setting,
    bulk_update_settings
)
from services.auth_service import log_audit_event
from config import db_config, policy_config


@pytest.fixture(autouse=True)
def setup_notif_test_db(tmp_path):
    """Isolate database for notification and audit log tests."""
    test_db = tmp_path / "test_notif_audit.db"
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
    """Create manager and employee for testing notification triggers."""
    dept_id = execute_query("SELECT id FROM departments LIMIT 1;", fetch_one=True)["id"]

    # 1. Create Manager
    _, mgr_id, _ = create_employee({
        "employee_id": "MGR_NOTIF",
        "first_name": "Oliver",
        "last_name": "Queen",
        "email": "oliver@diaas.com",
        "department_id": dept_id,
        "designation": "Director of Ops",
        "joining_date": "2026-01-01",
        "role": policy_config.ROLE_MANAGER
    }, admin_user)

    # 2. Create Employee reporting to Manager
    _, emp_id, _ = create_employee({
        "employee_id": "EMP_NOTIF",
        "first_name": "Felicity",
        "last_name": "Smoak",
        "email": "felicity@diaas.com",
        "department_id": dept_id,
        "designation": "Systems Architect",
        "joining_date": "2026-01-01",
        "reporting_manager_id": mgr_id,
        "role": policy_config.ROLE_EMPLOYEE
    }, admin_user)

    u_emp = execute_query("SELECT id FROM users WHERE employee_id = ?;", (emp_id,), fetch_one=True)
    u_mgr = execute_query("SELECT id FROM users WHERE employee_id = ?;", (mgr_id,), fetch_one=True)

    return {
        "mgr_id": mgr_id,
        "mgr_user": {"user_id": u_mgr["id"], "employee_id": mgr_id, "username": "oliver_queen", "role": policy_config.ROLE_MANAGER},
        "emp_id": emp_id,
        "emp_user": {"user_id": u_emp["id"], "employee_id": emp_id, "username": "felicity_smoak", "role": policy_config.ROLE_EMPLOYEE}
    }


def test_notification_crud_and_read_tracking(admin_user):
    """Test manual notification creation, unread count tracking, and read state changes."""
    user_id = admin_user["user_id"]
    assert get_unread_notification_count(user_id) == 0

    # 1. Create two notifications
    ok1, n1_id, _ = create_notification(user_id, "First Alert", "System maintenance scheduled for Sunday.")
    ok2, n2_id, _ = create_notification(user_id, "Second Alert", "New policy update available.")
    assert ok1 is True
    assert ok2 is True
    assert get_unread_notification_count(user_id) == 2

    # 2. List notifications
    all_notifs = get_user_notifications(user_id)
    assert len(all_notifs) == 2
    assert all_notifs[0]["title"] == "Second Alert"  # Newest first

    # 3. Mark one as read
    mark_notification_as_read(n1_id, user_id)
    assert get_unread_notification_count(user_id) == 1

    unread_only = get_user_notifications(user_id, unread_only=True)
    assert len(unread_only) == 1
    assert unread_only[0]["id"] == n2_id

    # 4. Mark all as read
    mark_all_notifications_as_read(user_id)
    assert get_unread_notification_count(user_id) == 0

    # 5. Delete notification
    delete_notification(n2_id, user_id)
    assert len(get_user_notifications(user_id)) == 1


def test_automated_notifications_on_leave_submission_and_approval(seeded_staff):
    """Verify that submitting and approving leave generates in-app notifications for respective actors."""
    emp_user = seeded_staff["emp_user"]
    mgr_user = seeded_staff["mgr_user"]
    emp_id = seeded_staff["emp_id"]

    cl_type = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]

    # 1. Employee submits leave
    ok, app_no, _ = submit_leave_application({
        "employee_id": emp_id,
        "leave_type_id": cl_type,
        "start_date": "2026-10-05",
        "end_date": "2026-10-06",
        "is_half_day": False,
        "reason": "Conference attendance"
    }, emp_user)
    assert ok is True

    # Reporting manager must receive pending notification
    mgr_notifs = get_user_notifications(mgr_user["user_id"])
    assert len(mgr_notifs) >= 1
    assert any("Pending" in n["title"] or "New Leave" in n["title"] for n in mgr_notifs)

    # Employee also receives confirmation notification
    emp_notifs = get_user_notifications(emp_user["user_id"])
    assert len(emp_notifs) >= 1
    assert any("Submitted" in n["title"] for n in emp_notifs)

    # 2. Manager approves leave
    app_row = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app_no,), fetch_one=True)
    ok_appr, _ = approve_leave_application(app_row["id"], mgr_user, comments="Approved for conference")
    assert ok_appr is True

    # Employee must now receive an Approval notification
    emp_notifs_after = get_user_notifications(emp_user["user_id"])
    approval_notif = next((n for n in emp_notifs_after if "Approved" in n["title"]), None)
    assert approval_notif is not None
    assert app_no in approval_notif["message"]


def test_audit_logging_and_filtering(admin_user):
    """Verify immutable audit log recording and multi-parameter query filtering."""
    # 1. Log a few distinct audit events
    log_audit_event(
        admin_user["user_id"], admin_user["username"],
        "USER_LOGIN", "User", str(admin_user["user_id"]),
        ip_address="192.168.1.100"
    )
    log_audit_event(
        admin_user["user_id"], admin_user["username"],
        "SETTINGS_UPDATE", "SystemSetting", "advance_application_days",
        previous_state="0", new_state="3"
    )
    log_audit_event(
        admin_user["user_id"], admin_user["username"],
        "DATABASE_BACKUP", "Database", "backup_manual.db",
        new_state="Manual snapshot created"
    )

    # 2. Query all logs for today (accounting for SQLite UTC / local timezone)
    today_str = date.today().isoformat()
    logs_all = execute_query(
        "SELECT * FROM audit_logs WHERE date(created_at, 'localtime') = ? ORDER BY id DESC;",
        (today_str,),
        fetch_all=True
    )
    assert len(logs_all) >= 3

    # 3. Filter by Action: SETTINGS_UPDATE
    settings_logs = execute_query(
        "SELECT * FROM audit_logs WHERE action = 'SETTINGS_UPDATE';",
        fetch_all=True
    )
    assert len(settings_logs) == 1
    assert settings_logs[0]["previous_state"] == "0"
    assert settings_logs[0]["new_state"] == "3"

    # 4. Filter by Entity: Database
    db_logs = execute_query(
        "SELECT * FROM audit_logs WHERE entity_type = 'Database';",
        fetch_all=True
    )
    assert len(db_logs) == 1
    assert db_logs[0]["action"] == "DATABASE_BACKUP"


def test_system_settings_read_and_atomic_update(admin_user):
    """Verify system settings retrieval, individual update, and bulk atomic updates."""
    # 1. Check default seeded settings
    all_settings = get_all_settings()
    assert len(all_settings) >= 5
    keys = [s["key"] for s in all_settings]
    assert "organization_name" in keys
    assert "weekly_holidays" in keys
    assert "allow_negative_balance" in keys

    # 2. Read specific setting
    org_name = get_setting_value("organization_name")
    assert org_name == "Diaas"

    # 3. Update single setting
    ok, msg = update_setting("organization_name", "Diaas Tech Corp", admin_user)
    assert ok is True
    assert get_setting_value("organization_name") == "Diaas Tech Corp"

    # Verify audit log was created
    audit = execute_query(
        "SELECT * FROM audit_logs WHERE entity_type = 'SystemSetting' AND entity_id = 'organization_name' ORDER BY id DESC LIMIT 1;",
        fetch_one=True
    )
    assert audit is not None
    assert audit["previous_state"] == "Diaas"
    assert audit["new_state"] == "Diaas Tech Corp"

    # 4. Bulk update multiple settings atomically
    updates = {
        "advance_application_days": "2",
        "allow_negative_balance": "True",
        "weekly_holidays": "Saturday,Sunday"
    }
    ok_bulk, msg_bulk = bulk_update_settings(updates, admin_user)
    assert ok_bulk is True
    assert get_setting_value("advance_application_days") == "2"
    assert get_setting_value("allow_negative_balance") == "True"


def test_smtp_send_test_email():
    """Verify SMTP sample test email generation and database logging."""
    from services.email_service import send_test_email, list_email_logs

    # Test invalid recipient validation
    ok_inv, msg_inv = send_test_email(to_email="invalid_email_format")
    assert ok_inv is False
    assert "Invalid recipient" in msg_inv

    # Test sending sample test email in mock mode
    ok, msg = send_test_email(to_email="admin@testcompany.com", recipient_name="Administrator", force_live=False)
    assert ok is True

    # Verify log entry in email_logs table
    logs = list_email_logs(limit=10, event_type="SMTP_TEST_EMAIL")
    assert len(logs) >= 1
    latest = logs[0]
    assert latest["recipient_email"] == "admin@testcompany.com"
    assert "SMTP Mail Server Test" in latest["subject"]
    assert latest["reference_id"] == "TEST-SMTP"

