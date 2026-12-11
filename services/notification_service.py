"""
Diaas Leave Management - Notification Service
Provides transactional in-app notifications, unread tracking, and automated
event dispatchers for leave applications, approvals, rejections, cancellations, and security events.
"""

from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple
from database.connection import get_db_connection, execute_query
from config import logger


def create_notification(
    recipient_user_id: int,
    title: str,
    message: str,
    link: Optional[str] = None,
    conn=None
) -> Tuple[bool, Optional[int], str]:
    """
    Create a new in-app notification for a user.
    Supports connection reuse to safely join active parent transactions.
    """
    query = """
        INSERT INTO notifications (recipient_user_id, title, message, link, is_read, created_at)
        VALUES (?, ?, ?, ?, 0, CURRENT_TIMESTAMP);
    """
    params = (recipient_user_id, title, message, link)

    try:
        if conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            notif_id = cursor.lastrowid
            return True, notif_id, "Notification created successfully."
        else:
            with get_db_connection() as local_conn:
                cursor = local_conn.cursor()
                cursor.execute(query, params)
                local_conn.commit()
                notif_id = cursor.lastrowid
                return True, notif_id, "Notification created successfully."
    except Exception as e:
        err_msg = f"Failed to create notification: {str(e)}"
        logger.error(err_msg, exc_info=True)
        return False, None, err_msg


def get_user_notifications(
    user_id: int,
    unread_only: bool = False,
    limit: int = 50
) -> List[Dict[str, Any]]:
    """Retrieve in-app notifications for a user, sorted descending by created_at."""
    where_clause = "WHERE recipient_user_id = ?"
    params = [user_id]

    if unread_only:
        where_clause += " AND is_read = 0"

    query = f"""
        SELECT id, recipient_user_id, title, message, link, is_read, created_at
        FROM notifications
        {where_clause}
        ORDER BY created_at DESC, id DESC
        LIMIT ?;
    """
    params.append(limit)
    return execute_query(query, tuple(params), fetch_all=True)


def get_unread_notification_count(user_id: int) -> int:
    """Return the total number of unread notifications for a user."""
    query = "SELECT COUNT(*) AS c FROM notifications WHERE recipient_user_id = ? AND is_read = 0;"
    row = execute_query(query, (user_id,), fetch_one=True)
    return row["c"] if row else 0


def mark_notification_as_read(notification_id: int, user_id: int) -> bool:
    """Mark a specific notification as read for the authenticated user."""
    query = "UPDATE notifications SET is_read = 1 WHERE id = ? AND recipient_user_id = ?;"
    execute_query(query, (notification_id, user_id), commit=True)
    return True


def mark_all_notifications_as_read(user_id: int) -> int:
    """Mark all unread notifications as read for the given user."""
    query = "UPDATE notifications SET is_read = 1 WHERE recipient_user_id = ? AND is_read = 0;"
    execute_query(query, (user_id,), commit=True)
    return True


def delete_notification(notification_id: int, user_id: int) -> bool:
    """Delete a notification belonging to the given user."""
    query = "DELETE FROM notifications WHERE id = ? AND recipient_user_id = ?;"
    execute_query(query, (notification_id, user_id), commit=True)
    return True


# =============================================================================
# Automated Event Dispatchers
# =============================================================================

def notify_leave_submitted(
    application_no: str,
    employee_id: int,
    approver_emp_id: Optional[int],
    total_days: float,
    leave_type_name: str,
    conn=None
):
    """
    Requirement 1: Notify reporting manager, HR team, and Administrators
    when a new leave application is submitted.
    Deduplicates recipients so each user receives at most one in-app notification.
    """
    # Fetch applicant name
    emp_row = execute_query(
        "SELECT first_name, last_name, employee_id FROM employees WHERE id = ?;",
        (employee_id,), fetch_one=True
    )
    emp_name = f"{emp_row['first_name']} {emp_row['last_name']} ({emp_row['employee_id']})" if emp_row else "An employee"

    title = f"New Leave Application: {application_no}"
    message = f"{emp_name} has applied for {total_days:.1f} day(s) of {leave_type_name}. Pending review."

    notified_user_ids = set()

    # 1. Reporting Manager
    if approver_emp_id:
        mgr_user = execute_query(
            "SELECT id FROM users WHERE employee_id = ? AND is_active = 1;",
            (approver_emp_id,), fetch_one=True
        )
        if mgr_user:
            create_notification(mgr_user["id"], title, message, link="Pending Approvals", conn=conn)
            notified_user_ids.add(mgr_user["id"])

    # 2. HR Users (Users linked to employees in Department 'Human Resources')
    hr_users = execute_query(
        """SELECT u.id 
           FROM users u
           JOIN employees e ON u.employee_id = e.id
           JOIN departments d ON e.department_id = d.id
           WHERE LOWER(d.name) IN ('human resources', 'hr') AND u.is_active = 1;""",
        fetch_all=True
    )
    for hr_u in hr_users:
        if hr_u["id"] not in notified_user_ids:
            create_notification(hr_u["id"], title, message, link="Approvals & Overrides", conn=conn)
            notified_user_ids.add(hr_u["id"])

    # 3. System Administrators
    admins = execute_query("SELECT id FROM users WHERE role = 'Admin' AND is_active = 1;", fetch_all=True)
    for adm in admins:
        if adm["id"] not in notified_user_ids:
            create_notification(adm["id"], title, message, link="Approvals & Overrides", conn=conn)
            notified_user_ids.add(adm["id"])


def notify_leave_decided(
    application_no: str,
    employee_id: int,
    action: str,  # 'Approved' or 'Rejected'
    approver_name: str,
    comments: str = "",
    conn=None
):
    """Notify the applicant when their leave request is Approved or Rejected."""
    emp_user = execute_query(
        "SELECT id FROM users WHERE employee_id = ?;",
        (employee_id,), fetch_one=True
    )
    if not emp_user:
        return

    title = f"Leave Application {action}: {application_no}"
    msg = f"Your leave request {application_no} has been {action.lower()} by {approver_name}."
    if comments and comments.strip():
        msg += f" Remarks: {comments.strip()}"

    create_notification(emp_user["id"], title, msg, link="My Applications", conn=conn)


def notify_cancellation_requested(
    application_no: str,
    employee_id: int,
    manager_emp_id: Optional[int],
    reason: str = "",
    conn=None
):
    """Notify manager or admin that an employee requested cancellation of approved leave."""
    emp_row = execute_query(
        "SELECT first_name, last_name FROM employees WHERE id = ?;",
        (employee_id,), fetch_one=True
    )
    emp_name = f"{emp_row['first_name']} {emp_row['last_name']}" if emp_row else "An employee"

    title = f"Cancellation Requested: {application_no}"
    msg = f"{emp_name} has requested cancellation of approved leave {application_no}. Reason: {reason or 'Not specified'}"

    if manager_emp_id:
        mgr_user = execute_query("SELECT id FROM users WHERE employee_id = ?;", (manager_emp_id,), fetch_one=True)
        if mgr_user:
            create_notification(mgr_user["id"], title, msg, link="Pending Approvals", conn=conn)
            return

    admins = execute_query("SELECT id FROM users WHERE role = 'Admin' AND is_active = 1;", fetch_all=True)
    for adm in admins:
        create_notification(adm["id"], title, msg, link="Approvals & Overrides", conn=conn)


def notify_cancellation_decided(
    application_no: str,
    employee_id: int,
    action: str,  # 'Cancelled' or 'Rejected'
    approver_name: str,
    conn=None
):
    """Notify employee when their cancellation request has been processed."""
    emp_user = execute_query("SELECT id FROM users WHERE employee_id = ?;", (employee_id,), fetch_one=True)
    if not emp_user:
        return

    if action == "Cancelled":
        title = f"Leave Cancelled: {application_no}"
        msg = f"Your cancellation request for {application_no} was approved by {approver_name}. Your balance has been restored."
    else:
        title = f"Cancellation Rejected: {application_no}"
        msg = f"Your cancellation request for {application_no} was rejected by {approver_name}."

    create_notification(emp_user["id"], title, msg, link="My Applications", conn=conn)


def notify_admin_override(
    application_no: str,
    employee_id: int,
    new_status: str,
    admin_name: str,
    reason: str,
    conn=None
):
    """Notify employee and manager when an administrator overrides an application status."""
    emp_user = execute_query("SELECT id, reporting_manager_id FROM employees WHERE id = ?;", (employee_id,), fetch_one=True)
    
    title = f"Admin Override: {application_no}"
    msg = f"Application {application_no} status was administratively changed to '{new_status}' by {admin_name}. Reason: {reason}"

    # Notify applicant
    applicant_user = execute_query("SELECT id FROM users WHERE employee_id = ?;", (employee_id,), fetch_one=True)
    if applicant_user:
        create_notification(applicant_user["id"], title, msg, link="My Applications", conn=conn)

    # Notify manager if present
    if emp_user and emp_user["reporting_manager_id"]:
        mgr_user = execute_query("SELECT id FROM users WHERE employee_id = ?;", (emp_user["reporting_manager_id"],), fetch_one=True)
        if mgr_user:
            create_notification(mgr_user["id"], title, msg, link="Pending Approvals", conn=conn)
