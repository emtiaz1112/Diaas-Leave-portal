"""
Diaas Leave Management - Approval Workflow Service
Handles multi-tier approvals, manager reviews, admin overrides,
atomic balance deductions/restorations, and immutable approval histories.
"""

from datetime import datetime, date
from typing import List, Dict, Any, Optional, Tuple
from database.connection import get_db_connection, execute_query
from services.auth_service import is_admin, is_manager, is_hr, can_approve_application, log_audit_event
from config import policy_config, logger


def get_pending_approvals(current_user: Dict[str, Any]) -> List[Dict[str, Any]]:
    """
    Retrieve leave applications requiring approval by the current user.
    - Admin: sees all pending requests across the organization.
    - Manager: sees pending requests from direct reports.
    - Employee: empty list.
    """
    if not current_user:
        return []

    query = """
        SELECT 
            la.id,
            la.application_no,
            la.employee_id,
            e.employee_id AS emp_code,
            e.first_name,
            e.last_name,
            e.email AS employee_email,
            e.employee_category,
            d.name AS department_name,
            e.designation,
            la.leave_type_id,
            lt.name AS leave_type_name,
            lt.code AS leave_type_code,
            lt.is_paid,
            la.start_date,
            la.end_date,
            la.is_half_day,
            la.half_day_period,
            la.total_days,
            la.reason,
            la.status,
            la.applied_at,
            la.leave_source,
            la.project_code,
            la.secondary_project_code,
            la.is_hourly,
            la.hours_requested,
            (m.first_name || ' ' || m.last_name) AS manager_name
        FROM leave_applications la
        JOIN employees e ON la.employee_id = e.id
        LEFT JOIN departments d ON e.department_id = d.id
        JOIN leave_types lt ON la.leave_type_id = lt.id
        LEFT JOIN employees m ON e.reporting_manager_id = m.id
        WHERE la.status IN ('Pending', 'Cancellation Requested')
        ORDER BY la.applied_at ASC;
    """
    rows = execute_query(query, fetch_all=True)
    if is_admin(current_user):
        return rows
    return [
        r for r in rows
        if can_approve_application(current_user, r["employee_id"], leave_type_id=r["leave_type_id"])
    ]


def approve_leave_application(
    application_id: int,
    approver_user: Dict[str, Any],
    comments: str = ""
) -> Tuple[bool, str]:
    """
    Approve a pending leave application.
    Atomically transitions status to 'Approved', deducts paid leave balances,
    records approval history, and notifies the applicant.
    """
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        # 1. Fetch application details
        cursor.execute(
            """SELECT la.*, lt.is_paid, lt.name AS leave_type_name, e.first_name, e.last_name, e.email AS employee_email
               FROM leave_applications la
               JOIN leave_types lt ON la.leave_type_id = lt.id
               JOIN employees e ON la.employee_id = e.id
               WHERE la.id = ?;""",
            (application_id,)
        )
        app = cursor.fetchone()
        if not app:
            return False, "Leave application not found."

        if app["status"] != "Pending":
            return False, f"Cannot approve: Application is currently in '{app['status']}' status."

        # 2. Authorization check
        if not is_admin(approver_user):
            if not can_approve_application(approver_user, app["employee_id"], leave_type_id=app["leave_type_id"]):
                return False, "Unauthorized: You are not authorized to approve leave for this employee."

        action_label = "Approved" if not is_admin(approver_user) else "Approved (Admin)"
        now = datetime.now().isoformat()
        app_year = datetime.strptime(app["start_date"], "%Y-%m-%d").year

        # 3. Update application status
        cursor.execute(
            "UPDATE leave_applications SET status = 'Approved', updated_at = ? WHERE id = ?;",
            (now, application_id)
        )

        # 4. Deduct balance if leave type is paid
        if app["is_paid"]:
            cursor.execute(
                """UPDATE leave_balances 
                   SET used_paid_days = used_paid_days + ?, updated_at = ?
                   WHERE employee_id = ? AND leave_type_id = ? AND financial_year = ?;""",
                (app["total_days"], now, app["employee_id"], app["leave_type_id"], app_year)
            )

        # 5. Insert approval history
        cursor.execute(
            """INSERT INTO approval_history 
               (application_id, approver_user_id, action, previous_status, new_status, comments)
               VALUES (?, ?, ?, 'Pending', 'Approved', ?);""",
            (application_id, approver_user["user_id"], action_label, comments or "Approved.")
        )

        # 6. In-app notification to applicant
        cursor.execute("SELECT id FROM users WHERE employee_id = ?;", (app["employee_id"],))
        applicant = cursor.fetchone()
        if applicant:
            cursor.execute(
                """INSERT INTO notifications (recipient_user_id, title, message)
                   VALUES (?, 'Leave Application Approved', ?);""",
                (applicant["id"], f"Your application {app['application_no']} ({app['total_days']} days) has been approved.")
            )

        # 7. Audit log
        log_audit_event(
            approver_user.get("user_id"), approver_user.get("username", "approver"),
            "LEAVE_APPLICATION_APPROVE", "LeaveApplication", str(application_id),
            previous_state="Pending", new_state="Approved", conn=conn
        )

    try:
        from services.email_service import send_leave_decision_email
        approver_name = f"{approver_user.get('first_name', '')} {approver_user.get('last_name', '')}".strip() or approver_user.get("username", "Approver")
        send_leave_decision_email(
            application_no=app["application_no"],
            employee_email=app["employee_email"],
            employee_name=f"{app['first_name']} {app['last_name']}",
            leave_type_name=app["leave_type_name"],
            start_date=app["start_date"],
            end_date=app["end_date"],
            total_days=app["total_days"],
            approver_name=approver_name,
            decision="Approved",
            comments=comments or "Approved.",
        )
    except Exception:
        pass

    return True, f"Application '{app['application_no']}' for {app['first_name']} {app['last_name']} approved successfully."


def reject_leave_application(
    application_id: int,
    approver_user: Dict[str, Any],
    rejection_reason: str
) -> Tuple[bool, str]:
    """
    Reject a pending leave application.
    Requires mandatory rejection remarks and notifies the applicant.
    """
    req_row = execute_query("SELECT value FROM system_settings WHERE key = 'require_rejection_reason';", fetch_one=True)
    require_reason = (req_row["value"].lower() in ("true", "1", "yes")) if req_row and req_row.get("value") else True

    reason = rejection_reason.strip()
    if require_reason and not reason:
        return False, "A rejection reason must be provided."
    if not reason:
        reason = "Rejected."

    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        cursor.execute(
            """SELECT la.*, lt.name AS leave_type_name, e.first_name, e.last_name, e.email AS employee_email
               FROM leave_applications la
               JOIN leave_types lt ON la.leave_type_id = lt.id
               JOIN employees e ON la.employee_id = e.id
               WHERE la.id = ?;""",
            (application_id,)
        )
        app = cursor.fetchone()
        if not app:
            return False, "Leave application not found."

        if app["status"] != "Pending":
            return False, f"Cannot reject: Application is currently in '{app['status']}' status."

        if not is_admin(approver_user):
            if not can_approve_application(approver_user, app["employee_id"], leave_type_id=app["leave_type_id"]):
                return False, "Unauthorized: You are not authorized to reject leave for this employee."

        action_label = "Rejected" if not is_admin(approver_user) else "Rejected (Admin)"
        now = datetime.now().isoformat()

        cursor.execute(
            "UPDATE leave_applications SET status = 'Rejected', rejection_reason = ?, updated_at = ? WHERE id = ?;",
            (reason, now, application_id)
        )

        cursor.execute(
            """INSERT INTO approval_history 
               (application_id, approver_user_id, action, previous_status, new_status, comments)
               VALUES (?, ?, ?, 'Pending', 'Rejected', ?);""",
            (application_id, approver_user["user_id"], action_label, reason)
        )

        cursor.execute("SELECT id FROM users WHERE employee_id = ?;", (app["employee_id"],))
        applicant = cursor.fetchone()
        if applicant:
            cursor.execute(
                """INSERT INTO notifications (recipient_user_id, title, message)
                   VALUES (?, 'Leave Application Rejected', ?);""",
                (applicant["id"], f"Your application {app['application_no']} was rejected. Reason: {reason}")
            )

        log_audit_event(
            approver_user.get("user_id"), approver_user.get("username", "approver"),
            "LEAVE_APPLICATION_REJECT", "LeaveApplication", str(application_id),
            previous_state="Pending", new_state=f"Rejected: {reason}", conn=conn
        )

    try:
        from services.email_service import send_leave_decision_email
        approver_name = f"{approver_user.get('first_name', '')} {approver_user.get('last_name', '')}".strip() or approver_user.get("username", "Approver")
        send_leave_decision_email(
            application_no=app["application_no"],
            employee_email=app["employee_email"],
            employee_name=f"{app['first_name']} {app['last_name']}",
            leave_type_name=app["leave_type_name"],
            start_date=app["start_date"],
            end_date=app["end_date"],
            total_days=app["total_days"],
            approver_name=approver_name,
            decision="Rejected",
            comments=reason,
        )
    except Exception:
        pass

    return True, f"Application '{app['application_no']}' has been rejected."


def process_cancellation_request(
    application_id: int,
    approver_user: Dict[str, Any],
    approve_cancellation: bool,
    comments: str = ""
) -> Tuple[bool, str]:
    """
    Review and resolve an employee's cancellation request for an approved leave.
    If approved: restores deducted leave balance and sets status to 'Cancelled'.
    If rejected: reverts status to 'Approved'.
    """
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        cursor.execute(
            """SELECT la.*, lt.is_paid, e.first_name, e.last_name
               FROM leave_applications la
               JOIN leave_types lt ON la.leave_type_id = lt.id
               JOIN employees e ON la.employee_id = e.id
               WHERE la.id = ?;""",
            (application_id,)
        )
        app = cursor.fetchone()
        if not app:
            return False, "Leave application not found."

        if app["status"] != "Cancellation Requested":
            return False, f"Application status is '{app['status']}', expected 'Cancellation Requested'."

        if not is_admin(approver_user):
            if not can_approve_application(approver_user, app["employee_id"]):
                return False, "Unauthorized: You are not authorized to process cancellation for this employee."

        now = datetime.now().isoformat()
        app_year = datetime.strptime(app["start_date"], "%Y-%m-%d").year

        if approve_cancellation:
            # Set to Cancelled
            cursor.execute(
                "UPDATE leave_applications SET status = 'Cancelled', updated_at = ? WHERE id = ?;",
                (now, application_id)
            )

            # Restore balance if it was paid leave
            if app["is_paid"]:
                cursor.execute(
                    """UPDATE leave_balances 
                       SET used_paid_days = MAX(0.0, used_paid_days - ?), updated_at = ?
                       WHERE employee_id = ? AND leave_type_id = ? AND financial_year = ?;""",
                    (app["total_days"], now, app["employee_id"], app["leave_type_id"], app_year)
                )

            cursor.execute(
                """INSERT INTO approval_history 
                   (application_id, approver_user_id, action, previous_status, new_status, comments)
                   VALUES (?, ?, 'Cancellation Approved', 'Cancellation Requested', 'Cancelled', ?);""",
                (application_id, approver_user["user_id"], comments or "Cancellation request approved; balance restored.")
            )

            cursor.execute("SELECT id FROM users WHERE employee_id = ?;", (app["employee_id"],))
            applicant = cursor.fetchone()
            if applicant:
                cursor.execute(
                    """INSERT INTO notifications (recipient_user_id, title, message)
                       VALUES (?, 'Leave Cancellation Approved', ?);""",
                    (applicant["id"], f"Your cancellation request for {app['application_no']} was approved. Leave balance restored.")
                )

            log_audit_event(
                approver_user.get("user_id"), approver_user.get("username", "approver"),
                "LEAVE_CANCELLATION_APPROVE", "LeaveApplication", str(application_id),
                previous_state="Cancellation Requested", new_state="Cancelled (Restored)", conn=conn
            )
            return True, f"Cancellation approved for '{app['application_no']}'. Leave quota restored."

        else:
            # Decline cancellation: Revert to Approved
            cursor.execute(
                "UPDATE leave_applications SET status = 'Approved', updated_at = ? WHERE id = ?;",
                (now, application_id)
            )

            cursor.execute(
                """INSERT INTO approval_history 
                   (application_id, approver_user_id, action, previous_status, new_status, comments)
                   VALUES (?, ?, 'Cancellation Rejected', 'Cancellation Requested', 'Approved', ?);""",
                (application_id, approver_user["user_id"], comments or "Cancellation request declined.")
            )

            cursor.execute("SELECT id FROM users WHERE employee_id = ?;", (app["employee_id"],))
            applicant = cursor.fetchone()
            if applicant:
                cursor.execute(
                    """INSERT INTO notifications (recipient_user_id, title, message)
                       VALUES (?, 'Leave Cancellation Declined', ?);""",
                    (applicant["id"], f"Your cancellation request for {app['application_no']} was declined. Leave remains Approved.")
                )

            log_audit_event(
                approver_user.get("user_id"), approver_user.get("username", "approver"),
                "LEAVE_CANCELLATION_DECLINE", "LeaveApplication", str(application_id),
                previous_state="Cancellation Requested", new_state="Approved (Retained)", conn=conn
            )
            return True, f"Cancellation request declined for '{app['application_no']}'. Status remains Approved."


def admin_override_application_status(
    application_id: int,
    admin_user: Dict[str, Any],
    new_status: str,
    override_reason: str
) -> Tuple[bool, str]:
    """
    Allow Administrator to override a leave decision with mandatory audit trail.
    Properly adjusts paid leave balances if moving into or out of 'Approved' status.
    """
    if not is_admin(admin_user):
        return False, "Unauthorized: Only Administrators can perform managerial overrides."

    ovr_row = execute_query("SELECT value FROM system_settings WHERE key = 'allow_admin_override';", fetch_one=True)
    if ovr_row and str(ovr_row.get("value", "True")).lower() in ("false", "0", "no"):
        return False, "Administrative overrides are currently disabled in System Settings."

    valid_statuses = [
        policy_config.STATUS_PENDING,
        policy_config.STATUS_APPROVED,
        policy_config.STATUS_REJECTED,
        policy_config.STATUS_CANCELLED
    ]
    if new_status not in valid_statuses:
        return False, f"Invalid target status '{new_status}'."

    reason = override_reason.strip()
    if not reason:
        return False, "An administrative override reason is mandatory."

    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        cursor.execute(
            """SELECT la.*, lt.is_paid, e.first_name, e.last_name
               FROM leave_applications la
               JOIN leave_types lt ON la.leave_type_id = lt.id
               JOIN employees e ON la.employee_id = e.id
               WHERE la.id = ?;""",
            (application_id,)
        )
        app = cursor.fetchone()
        if not app:
            return False, "Leave application not found."

        prev_status = app["status"]
        if prev_status == new_status:
            return False, f"Application is already in '{new_status}' status."

        now = datetime.now().isoformat()
        app_year = datetime.strptime(app["start_date"], "%Y-%m-%d").year

        # Update application
        cursor.execute(
            "UPDATE leave_applications SET status = ?, updated_at = ? WHERE id = ?;",
            (new_status, now, application_id)
        )

        # Handle Balance Adjustments
        # Case A: Moving TO Approved from a non-approved status -> Deduct balance
        if new_status == "Approved" and prev_status != "Approved" and app["is_paid"]:
            cursor.execute(
                """UPDATE leave_balances 
                   SET used_paid_days = used_paid_days + ?, updated_at = ?
                   WHERE employee_id = ? AND leave_type_id = ? AND financial_year = ?;""",
                (app["total_days"], now, app["employee_id"], app["leave_type_id"], app_year)
            )

        # Case B: Moving FROM Approved to a non-approved status -> Restore balance
        elif prev_status == "Approved" and new_status != "Approved" and app["is_paid"]:
            cursor.execute(
                """UPDATE leave_balances 
                   SET used_paid_days = MAX(0.0, used_paid_days - ?), updated_at = ?
                   WHERE employee_id = ? AND leave_type_id = ? AND financial_year = ?;""",
                (app["total_days"], now, app["employee_id"], app["leave_type_id"], app_year)
            )

        # Record in approval history
        cursor.execute(
            """INSERT INTO approval_history 
               (application_id, approver_user_id, action, previous_status, new_status, comments)
               VALUES (?, ?, 'Overridden', ?, ?, ?);""",
            (application_id, admin_user["user_id"], prev_status, new_status, f"Admin Override: {reason}")
        )

        log_audit_event(
            admin_user.get("user_id"), admin_user.get("username", "admin"),
            "ADMIN_LEAVE_OVERRIDE", "LeaveApplication", str(application_id),
            previous_state=prev_status, new_state=f"{new_status} (Reason: {reason})", conn=conn
        )

        return True, f"Application '{app['application_no']}' status overridden from '{prev_status}' to '{new_status}'."


def get_applicant_leave_summary(
    employee_id: int,
    exclude_app_id: Optional[int] = None,
    financial_year: Optional[int] = None
) -> Dict[str, Any]:
    """
    Fetch an applicant's leave context for approver decision support:
    1. Last approved leave taken (dates, duration, leave type).
    2. Remaining leave balances and used/pending days for the given year.
    """
    year = financial_year or date.today().year

    # 1. Last approved leave taken
    last_query = """
        SELECT la.id, la.application_no, la.start_date, la.end_date, la.total_days,
               la.is_hourly, la.hours_requested, lt.name AS leave_type_name, lt.code AS leave_type_code
        FROM leave_applications la
        JOIN leave_types lt ON la.leave_type_id = lt.id
        WHERE la.employee_id = ?
          AND la.status = 'Approved'
    """
    params: List[Any] = [employee_id]
    if exclude_app_id is not None:
        last_query += " AND la.id != ?"
        params.append(exclude_app_id)
    last_query += " ORDER BY la.end_date DESC, la.id DESC LIMIT 1;"
    last_leave = execute_query(last_query, tuple(params), fetch_one=True)

    # 2. Current leave balances
    from services.leave_service import get_employee_leave_balances
    balances = get_employee_leave_balances(employee_id, year)
    paid_balances = [b for b in balances if b.get("is_paid")]
    total_remaining_paid = round(sum(max(0.0, b.get("remaining_balance", 0.0)) for b in paid_balances), 2)
    total_used_paid = round(sum(b.get("used_paid_days", 0.0) for b in paid_balances), 2)
    total_pending = round(sum(b.get("pending_days", 0.0) for b in balances), 2)

    return {
        "financial_year": year,
        "last_leave": last_leave,
        "balances": balances,
        "paid_balances": paid_balances,
        "total_remaining_paid": total_remaining_paid,
        "total_used_paid": total_used_paid,
        "total_pending": total_pending
    }
