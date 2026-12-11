"""
Diaas Leave Management - Impending Leave Reminder Service
Scans pending and approved leave applications to send automated 2-day escalations
to approvers and 1-day manager contact reminders to employees.
"""

from datetime import date, datetime, timedelta
from typing import Optional, Dict, Any, List
from database.connection import execute_query
from services.email_service import send_approver_reminder_email, send_requestee_reminder_email
from services.notification_service import create_notification
from services.settings_service import get_setting_value
from config import logger


def check_and_send_impending_leave_reminders(current_date: Optional[date] = None) -> Dict[str, Any]:
    """
    Requirement 2:
    - Follow-back notification to approver N days prior to leave start date if unapproved (default: 2 days).
    - Reminder email to requestee M days prior to leave start date if approved (default: 1 day), advising them to contact their manager.
    Tracks timestamps to ensure idempotency and prevent duplicate reminders.
    """
    today = current_date or date.today()
    approver_count = 0
    requestee_count = 0
    logs = []

    # Dynamic configuration from system_settings
    approver_esc_enabled = get_setting_value("approver_escalation_enabled", "True").lower() in ("true", "1", "yes")
    raw_esc_days = get_setting_value("approver_escalation_days_before", "2")
    approver_esc_days = int(raw_esc_days) if str(raw_esc_days).isdigit() else 2

    requestee_rem_enabled = get_setting_value("requestee_reminder_enabled", "True").lower() in ("true", "1", "yes")
    raw_rem_days = get_setting_value("requestee_reminder_days_before", "1")
    requestee_rem_days = int(raw_rem_days) if str(raw_rem_days).isdigit() else 1

    # =========================================================================
    # 1. Approver Escalation Reminder for Pending Requests
    # =========================================================================
    pending_apps = execute_query("""
        SELECT la.id, la.application_no, la.start_date, la.end_date, la.total_days, la.reason,
               la.employee_id, la.current_approver_id,
               e.first_name, e.last_name, e.employee_id AS emp_code, e.reporting_manager_id,
               lt.name AS leave_type_name
        FROM leave_applications la
        JOIN employees e ON la.employee_id = e.id
        JOIN leave_types lt ON la.leave_type_id = lt.id
        WHERE la.status = 'Pending'
          AND la.approver_reminder_sent_at IS NULL;
    """, fetch_all=True) if approver_esc_enabled else []

    for app in pending_apps:
        try:
            start_dt = datetime.strptime(app["start_date"], "%Y-%m-%d").date()
        except Exception:
            continue

        days_until_leave = (start_dt - today).days

        # Trigger if leave starts within configured escalation window
        if 0 <= days_until_leave <= approver_esc_days:
            applicant_name = f"{app['first_name']} {app['last_name']}"
            applicant_code = app["emp_code"]
            app_no = app["application_no"]

            # Determine Approver Email & Name
            approver_emp_id = app["current_approver_id"] or app["reporting_manager_id"]
            approvers_to_notify = []

            if approver_emp_id:
                mgr = execute_query(
                    "SELECT e.first_name, e.last_name, e.email, u.id AS user_id FROM employees e LEFT JOIN users u ON e.id = u.employee_id WHERE e.id = ?;",
                    (approver_emp_id,), fetch_one=True
                )
                if mgr and mgr.get("email"):
                    approvers_to_notify.append({
                        "name": f"{mgr['first_name']} {mgr['last_name']}",
                        "email": mgr["email"],
                        "user_id": mgr.get("user_id")
                    })

            # Also include configured Escalation Approver (if set in Approval Flow settings)
            raw_esc_appr = get_setting_value("escalation_approver_id", "")
            if str(raw_esc_appr).isdigit():
                esc_emp = execute_query(
                    "SELECT e.first_name, e.last_name, e.email, u.id AS user_id FROM employees e LEFT JOIN users u ON e.id = u.employee_id WHERE e.id = ?;",
                    (int(raw_esc_appr),), fetch_one=True
                )
                if esc_emp and esc_emp.get("email"):
                    existing_emails = {a["email"].strip().lower() for a in approvers_to_notify if a.get("email")}
                    if esc_emp["email"].strip().lower() not in existing_emails:
                        approvers_to_notify.append({
                            "name": f"{esc_emp['first_name']} {esc_emp['last_name']} (Escalation Approver)",
                            "email": esc_emp["email"],
                            "user_id": esc_emp.get("user_id")
                        })

            # If no manager and no escalation approver, notify system administrators
            if not approvers_to_notify:
                admins = execute_query("SELECT id AS user_id, username, email FROM users WHERE role = 'Admin' AND is_active = 1;", fetch_all=True)
                for adm in admins:
                    if adm.get("email"):
                        approvers_to_notify.append({
                            "name": adm["username"].capitalize(),
                            "email": adm["email"],
                            "user_id": adm["user_id"]
                        })

            # Dispatch Reminders
            for appr in approvers_to_notify:
                send_approver_reminder_email(
                    application_no=app_no,
                    approver_email=appr["email"],
                    approver_name=appr["name"],
                    applicant_name=applicant_name,
                    applicant_code=applicant_code,
                    leave_type_name=app["leave_type_name"],
                    start_date=app["start_date"],
                    end_date=app["end_date"],
                    total_days=app["total_days"],
                    reason=app["reason"]
                )

                if appr.get("user_id"):
                    create_notification(
                        recipient_user_id=appr["user_id"],
                        title=f"Urgent Approver Reminder: {app_no}",
                        message=f"Leave application {app_no} for {applicant_name} starts in {days_until_leave} day(s) ({app['start_date']}) and is still Pending your approval.",
                        link="Pending Approvals"
                    )

            # Mark reminder sent
            execute_query(
                "UPDATE leave_applications SET approver_reminder_sent_at = CURRENT_TIMESTAMP WHERE id = ?;",
                (app["id"],), commit=True
            )
            approver_count += 1
            logs.append(f"Approver reminder dispatched for {app_no} (starts in {days_until_leave} days)")

    # =========================================================================
    # 2. Requestee Reminder for Approved Requests
    # =========================================================================
    approved_apps = execute_query("""
        SELECT la.id, la.application_no, la.start_date, la.employee_id,
               e.first_name, e.last_name, e.email AS employee_email, e.reporting_manager_id,
               u.id AS user_id
        FROM leave_applications la
        JOIN employees e ON la.employee_id = e.id
        LEFT JOIN users u ON e.id = u.employee_id
        WHERE la.status = 'Approved'
          AND la.requestee_reminder_sent_at IS NULL;
    """, fetch_all=True) if requestee_rem_enabled else []

    for app in approved_apps:
        try:
            start_dt = datetime.strptime(app["start_date"], "%Y-%m-%d").date()
        except Exception:
            continue

        days_until_leave = (start_dt - today).days

        # Trigger if leave starts within configured handover reminder window
        if 0 <= days_until_leave <= requestee_rem_days:
            emp_name = f"{app['first_name']} {app['last_name']}"
            app_no = app["application_no"]
            emp_email = app.get("employee_email")

            # Determine Manager Name
            mgr_name = "your Reporting Manager / HR"
            if app["reporting_manager_id"]:
                mgr_row = execute_query(
                    "SELECT first_name, last_name FROM employees WHERE id = ?;",
                    (app["reporting_manager_id"],), fetch_one=True
                )
                if mgr_row:
                    mgr_name = f"{mgr_row['first_name']} {mgr_row['last_name']}"

            if emp_email:
                send_requestee_reminder_email(
                    application_no=app_no,
                    employee_email=emp_email,
                    employee_name=emp_name,
                    start_date=app["start_date"],
                    manager_name=mgr_name
                )

            if app.get("user_id"):
                create_notification(
                    recipient_user_id=app["user_id"],
                    title=f"Leave Reminder: {app_no}",
                    message=f"Your approved leave begins {app['start_date']}. Please contact {mgr_name} prior to starting your leave to ensure handover.",
                    link="My Applications"
                )

            execute_query(
                "UPDATE leave_applications SET requestee_reminder_sent_at = CURRENT_TIMESTAMP WHERE id = ?;",
                (app["id"],), commit=True
            )
            requestee_count += 1
            logs.append(f"Requestee handover reminder dispatched for {app_no} (starts in {days_until_leave} days)")

    return {
        "approver_reminders_sent": approver_count,
        "requestee_reminders_sent": requestee_count,
        "logs": logs
    }
