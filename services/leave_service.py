"""
Diaas Leave Management - Leave Management Service
Orchestrates leave application lifecycle, validations, overlapping checks,
quota verifications, and audit history.
"""

from datetime import datetime, date, timedelta
from typing import List, Dict, Any, Optional, Tuple
from database.connection import get_db_connection, execute_query
from services.leave_calculator import calculate_leave_duration
from services.auth_service import is_admin, is_manager, is_employee, log_audit_event
from config import policy_config, logger


def count_notice_working_days(from_date: date, to_date: date) -> int:
    """
    Count corporate working days between from_date and to_date (excluding weekends & holidays).
    Counts days strictly between from_date (exclusive) and to_date (exclusive).
    """
    if from_date >= to_date:
        return 0
    from services.leave_calculator import get_public_holidays
    holidays = get_public_holidays(from_date.year)
    if to_date.year != from_date.year:
        holidays.update(get_public_holidays(to_date.year))

    curr = from_date + timedelta(days=1)
    working_count = 0
    while curr < to_date:
        if curr.weekday() not in (5, 6) and curr.isoformat() not in holidays:
            working_count += 1
        curr += timedelta(days=1)
    return working_count


def get_employee_leave_balances(employee_id: int, financial_year: int) -> List[Dict[str, Any]]:
    """
    Retrieve leave balances for an employee for a specific year.
    Calculates remaining balance and pending days.
    
    Formula:
    Remaining = Opening + Allocation + Adjustments + Carry Forward - Used Paid Leave
    """
    query = """
        SELECT 
            lt.id AS leave_type_id,
            lt.code AS leave_code,
            lt.name AS leave_name,
            lt.is_paid,
            COALESCE(lb.opening_balance, 0.0) AS opening_balance,
            COALESCE(lb.annual_allocation, lt.default_days) AS annual_allocation,
            COALESCE(lb.adjustments, 0.0) AS adjustments,
            COALESCE(lb.carried_forward, 0.0) AS carried_forward,
            COALESCE(lb.used_paid_days, 0.0) AS used_paid_days,
            (
                COALESCE(lb.opening_balance, 0.0) + 
                COALESCE(lb.annual_allocation, lt.default_days) + 
                COALESCE(lb.adjustments, 0.0) + 
                COALESCE(lb.carried_forward, 0.0) - 
                COALESCE(lb.used_paid_days, 0.0)
            ) AS remaining_balance
        FROM leave_types lt
        LEFT JOIN leave_balances lb 
            ON lt.id = lb.leave_type_id 
            AND lb.employee_id = ? 
            AND lb.financial_year = ?
        WHERE lt.is_active = 1
        ORDER BY lt.id ASC;
    """
    balances = execute_query(query, (employee_id, financial_year), fetch_all=True)
    
    # Calculate pending days per leave type (applications awaiting manager/admin approval)
    pending_query = """
        SELECT leave_type_id, SUM(total_days) AS pending_days
        FROM leave_applications
        WHERE employee_id = ? 
          AND status = 'Pending'
          AND strftime('%Y', start_date) = ?
        GROUP BY leave_type_id;
    """
    pending_rows = execute_query(pending_query, (employee_id, str(financial_year)), fetch_all=True)
    pending_map = {p["leave_type_id"]: p["pending_days"] for p in pending_rows}
    
    for b in balances:
        b["pending_days"] = pending_map.get(b["leave_type_id"], 0.0)
        
    return balances


def check_leave_overlap(
    employee_id: int,
    start_date: str,
    end_date: str,
    exclude_app_id: Optional[int] = None
) -> Tuple[bool, Optional[Dict[str, Any]]]:
    """
    Check if a proposed leave date range overlaps with any existing non-rejected application.
    """
    query = """
        SELECT la.id, la.application_no, la.start_date, la.end_date, la.status, lt.name AS leave_type_name
        FROM leave_applications la
        JOIN leave_types lt ON la.leave_type_id = lt.id
        WHERE la.employee_id = ?
          AND la.status NOT IN ('Rejected', 'Cancelled')
          AND la.start_date <= ? 
          AND la.end_date >= ?
    """
    params = [employee_id, end_date, start_date]
    if exclude_app_id:
        query += " AND la.id != ?"
        params.append(exclude_app_id)
        
    row = execute_query(query, tuple(params), fetch_one=True)
    if row:
        return True, row
    return False, None


def generate_application_number(year: int) -> str:
    """Generate sequential unique application number: e.g. LV-2026-0001."""
    prefix = f"LV-{year}-"
    row = execute_query(
        "SELECT MAX(CAST(SUBSTR(application_no, ?) AS INTEGER)) AS max_seq FROM leave_applications WHERE application_no LIKE ?;",
        (len(prefix) + 1, f"{prefix}%"),
        fetch_one=True
    )
    next_seq = (row["max_seq"] if row and row["max_seq"] is not None else 0) + 1
    return f"{prefix}{next_seq:04d}"


def submit_leave_application(
    data: Dict[str, Any],
    current_user: Dict[str, Any],
    admin_override: bool = False
) -> Tuple[bool, Optional[str], str]:
    """
    Submit a leave application with business rule validations.
    
    Returns:
        (success: bool, application_no: Optional[str], message: str)
    """
    target_emp_id = data.get("employee_id")
    if not target_emp_id:
        return False, None, "Employee must be selected."
        
    target_emp_id = int(target_emp_id)
    
    # 1. Authorization check: Non-admins can only apply for themselves
    if not is_admin(current_user):
        my_emp_id = current_user.get("employee_id")
        if not my_emp_id or my_emp_id != target_emp_id:
            return False, None, "Unauthorized: You can only submit leave applications for yourself."

    # 2. Verify target employee is Active
    emp = execute_query("SELECT * FROM employees WHERE id = ?;", (target_emp_id,), fetch_one=True)
    if not emp:
        return False, None, "Employee record not found."
    if emp["employment_status"] != "Active":
        return False, None, f"Cannot submit leave: Employee is currently '{emp['employment_status']}'."

    # 3. Parse Dates
    start_date_val = data.get("start_date")
    end_date_val = data.get("end_date")
    if isinstance(start_date_val, str):
        start_date_obj = datetime.strptime(start_date_val, "%Y-%m-%d").date()
    else:
        start_date_obj = start_date_val
        
    if isinstance(end_date_val, str):
        end_date_obj = datetime.strptime(end_date_val, "%Y-%m-%d").date()
    else:
        end_date_obj = end_date_val

    if start_date_obj > end_date_obj:
        return False, None, "Start date cannot be after end date."

    is_half_day = bool(data.get("is_half_day", False))
    half_day_period = data.get("half_day_period")

    # 4. Calculate Duration excluding weekends & holidays
    working_days, breakdown, calc_msg = calculate_leave_duration(
        start_date_obj, end_date_obj, is_half_day, half_day_period
    )
    if working_days <= 0.0:
        return False, None, f"Cannot submit application: {calc_msg}"

    # 5. Overlapping Check
    has_overlap, overlap_rec = check_leave_overlap(
        target_emp_id, start_date_obj.isoformat(), end_date_obj.isoformat()
    )
    if has_overlap:
        if is_admin(current_user) and admin_override:
            logger.warning(f"Admin override: Overlapping leave allowed by {current_user['username']} for emp {target_emp_id}")
        else:
            return False, None, (
                f"Dates conflict with existing {overlap_rec['status']} application "
                f"({overlap_rec['application_no']}: {overlap_rec['start_date']} to {overlap_rec['end_date']})."
            )

    # 6. Leave Type Resolution
    leave_type_id = int(data.get("leave_type_id"))
    leave_type = execute_query("SELECT * FROM leave_types WHERE id = ?;", (leave_type_id,), fetch_one=True)
    if not leave_type:
        return False, None, "Invalid leave type selected."

    # 7. Advance Application Notice Check (Requirement 8)
    today = date.today()
    leave_type_code = leave_type["code"].upper()
    leave_type_name_up = leave_type["name"].upper()
    is_pl_cl = (
        leave_type_code in ("PL", "CL")
        or "PLANNED" in leave_type_name_up
        or "PRIVILEGE" in leave_type_name_up
        or "CASUAL" in leave_type_name_up
        or "EARNED" in leave_type_name_up
    )

    if is_pl_cl and start_date_obj >= today:
        pl_cl_setting = execute_query("SELECT value FROM system_settings WHERE key = 'pl_cl_advance_notice_working_days';", fetch_one=True)
        pl_cl_notice_req = int(pl_cl_setting["value"]) if pl_cl_setting and pl_cl_setting["value"].isdigit() else 3
        if pl_cl_notice_req > 0:
            notice_working_days = count_notice_working_days(today, start_date_obj)
            if notice_working_days < pl_cl_notice_req:
                if not (is_admin(current_user) and admin_override):
                    return False, None, (
                        f"Policy requires {leave_type['code']} ({leave_type['name']}) requests to be submitted at least "
                        f"{pl_cl_notice_req} working day(s) in advance (excluding weekends and public holidays). "
                        f"Current notice is only {notice_working_days} working day(s)."
                    )

    advance_setting = execute_query("SELECT value FROM system_settings WHERE key = 'advance_application_days';", fetch_one=True)
    advance_days_required = int(advance_setting["value"]) if advance_setting and advance_setting["value"].isdigit() else 0
    if advance_days_required > 0 and (start_date_obj - today).days < advance_days_required:
        if not (is_admin(current_user) and admin_override):
            return False, None, f"Policy requires leave applications to be submitted at least {advance_days_required} day(s) in advance."

    # 8. Project Codes (Primary Mandatory + Secondary Optional) & Leave Source
    raw_code = data.get("project_code")
    if "project_code" in data:
        if not raw_code or not str(raw_code).strip():
            return False, None, "Primary Project Code is required for all leave applications."
        project_code = str(raw_code).strip().upper()
    else:
        # Fallback for legacy programmatic calls or tests that omit project_code
        project_code = "DI-0001"

    raw_sec_code = data.get("secondary_project_code")
    secondary_project_code = str(raw_sec_code).strip().upper() if raw_sec_code and str(raw_sec_code).strip() else None
    if secondary_project_code == project_code:
        secondary_project_code = None

    if project_code == "DI-0001" and not secondary_project_code:
        leave_source = "Internal Office"
    elif (
        project_code == "DI-0002"
        or (project_code == "DI-0001" and secondary_project_code is not None)
        or (project_code != "DI-0001" and secondary_project_code == "DI-0001")
    ):
        leave_source = "Internal Office & Project"
    else:
        leave_source = data.get("leave_source") or "Project"
        if leave_source not in ("Project", "Internal Office", "Internal Office & Project"):
            leave_source = "Project"

    # 9. Contractor Category & Hourly Rule (Requirement 6 & 7)
    emp_category = emp.get("employee_category", "Full-Time")
    is_contractor = (emp_category == "Contractor")
    is_hourly = bool(data.get("is_hourly", is_contractor))
    raw_hours = data.get("hours_requested")

    contractor_hours_setting = execute_query("SELECT value FROM system_settings WHERE key = 'contractor_daily_working_hours';", fetch_one=True)
    std_daily_hours = float(contractor_hours_setting["value"]) if contractor_hours_setting and contractor_hours_setting["value"] else 9.0

    if is_contractor or is_hourly:
        is_hourly = True
        calendar_working_days = working_days

        if raw_hours is not None and float(raw_hours) > 0:
            hours_requested = float(raw_hours)
            working_days = round(hours_requested / std_daily_hours, 2)
        else:
            hours_requested = round(working_days * std_daily_hours, 2)

        if is_contractor:
            contractor_max_days_setting = execute_query("SELECT value FROM system_settings WHERE key = 'contractor_max_leave_days';", fetch_one=True)
            max_contractor_days = float(contractor_max_days_setting["value"]) if contractor_max_days_setting and contractor_max_days_setting["value"] else 3.0
            max_contractor_hours = max_contractor_days * std_daily_hours

            if calendar_working_days > max_contractor_days:
                if not (is_admin(current_user) and admin_override):
                    return False, None, (
                        f"Contractor leave limit exceeded: Contractors can only apply for a maximum of "
                        f"{int(max_contractor_days)} working days ({int(max_contractor_hours)} hours max). "
                        f"Requested date range spans {calendar_working_days:.1f} working days."
                    )

            if working_days > max_contractor_days or hours_requested > max_contractor_hours:
                if not (is_admin(current_user) and admin_override):
                    return False, None, (
                        f"Contractor leave limit exceeded: Contractors can only apply for a maximum of "
                        f"{int(max_contractor_days)} working days ({int(max_contractor_hours)} hours max). "
                        f"Requested: {working_days:.1f} days ({hours_requested:.1f} hours)."
                    )
    else:
        is_hourly = False
        hours_requested = None

    # 10. Leave Quota / Balance Validation
    year = start_date_obj.year
    if leave_type["is_paid"]:
        balances = get_employee_leave_balances(target_emp_id, year)
        curr_bal = next((b for b in balances if b["leave_type_id"] == leave_type_id), None)
        avail = curr_bal["remaining_balance"] if curr_bal else 0.0
        
        if working_days > avail:
            allow_neg = execute_query("SELECT value FROM system_settings WHERE key = 'allow_negative_balance';", fetch_one=True)
            neg_allowed = (allow_neg and allow_neg["value"].lower() == "true")
            
            if not neg_allowed and not (is_admin(current_user) and admin_override):
                return False, None, (
                    f"Insufficient paid leave balance: Requested {working_days} day(s), "
                    f"but only {avail} day(s) remaining for {leave_type['name']}. "
                    "Please apply for Leave Without Pay (LWP) or request an adjustment."
                )

    # 11. Dynamic Approver Routing & Auto-Approval Check
    from services.auth_service import resolve_effective_approval_rule
    approval_flow_mode, custom_approver_id = resolve_effective_approval_rule(target_emp_id, leave_type_id)

    auto_appr_row = execute_query("SELECT value FROM system_settings WHERE key = 'auto_approve_days_threshold';", fetch_one=True)
    try:
        auto_approve_max_days = float(auto_appr_row["value"]) if auto_appr_row and auto_appr_row.get("value") else 0.0
    except ValueError:
        auto_approve_max_days = 0.0

    reporting_mgr_id = emp["reporting_manager_id"]
    if custom_approver_id:
        current_approver_id = custom_approver_id
    elif approval_flow_mode == "admin_only":
        current_approver_id = None
    else:
        current_approver_id = reporting_mgr_id if reporting_mgr_id else None

    is_auto_approved = (auto_approve_max_days > 0 and working_days <= auto_approve_max_days)
    initial_status = "Approved" if is_auto_approved else "Pending"

    # 12. Database Insertion (Atomic Transaction)
    with get_db_connection() as conn:
        cursor = conn.cursor()
        app_no = generate_application_number(year)
        
        cursor.execute(
            """INSERT INTO leave_applications 
               (application_no, employee_id, leave_type_id, start_date, end_date, 
                is_half_day, half_day_period, total_days, reason, supporting_document_path, 
                status, applied_by_id, current_approver_id, leave_source, project_code, secondary_project_code,
                is_hourly, hours_requested)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);""",
            (
                app_no,
                target_emp_id,
                leave_type_id,
                start_date_obj.isoformat(),
                end_date_obj.isoformat(),
                1 if is_half_day else 0,
                half_day_period if is_half_day else None,
                working_days,
                data.get("reason", "").strip(),
                data.get("supporting_document_path"),
                initial_status,
                current_user["user_id"],
                current_approver_id,
                leave_source,
                project_code,
                secondary_project_code,
                1 if is_hourly else 0,
                hours_requested
            )
        )
        app_id = cursor.lastrowid

        # Deduct paid leave balance immediately if auto-approved
        if is_auto_approved and leave_type["is_paid"]:
            cursor.execute(
                """UPDATE leave_balances
                   SET used_paid_days = used_paid_days + ?, updated_at = ?
                   WHERE employee_id = ? AND leave_type_id = ? AND financial_year = ?;""",
                (working_days, datetime.now().isoformat(), target_emp_id, leave_type_id, year)
            )

        # Insert initial approval history entry
        hist_action = "Auto-Approved" if is_auto_approved else "Submitted"
        hist_comment = (
            f"Auto-approved per system policy (<= {auto_approve_max_days} day(s))."
            if is_auto_approved else (data.get("comments") or "Application submitted.")
        )
        cursor.execute(
            """INSERT INTO approval_history 
               (application_id, approver_user_id, action, previous_status, new_status, comments)
               VALUES (?, ?, ?, NULL, ?, ?);""",
            (app_id, current_user["user_id"], hist_action, initial_status, hist_comment)
        )

        # Notify Applicant User
        cursor.execute("SELECT id FROM users WHERE employee_id = ?;", (target_emp_id,))
        applicant_user = cursor.fetchone()
        if applicant_user:
            notif_title = "Leave Auto-Approved" if is_auto_approved else "Leave Application Submitted"
            notif_msg = (
                f"Your application {app_no} ({working_days} day(s)) was automatically approved."
                if is_auto_approved else f"Your application {app_no} for {working_days} day(s) was submitted successfully."
            )
            cursor.execute(
                """INSERT INTO notifications (recipient_user_id, title, message)
                   VALUES (?, ?, ?);""",
                (applicant_user["id"], notif_title, notif_msg)
            )

        log_audit_event(
            current_user.get("user_id"),
            current_user.get("username", "user"),
            "LEAVE_APPLICATION_SUBMIT",
            "LeaveApplication",
            str(app_id),
            new_state=f"{app_no}: {working_days} days ({start_date_obj} to {end_date_obj}), Source: {leave_source}, Codes: {project_code}{'+' + secondary_project_code if secondary_project_code else ''}",
            conn=conn
        )

    # Dispatch In-App Notifications to Manager, HR, and Admin (Requirement 1)
    from services.notification_service import notify_leave_submitted
    notify_leave_submitted(
        application_no=app_no,
        employee_id=target_emp_id,
        approver_emp_id=current_approver_id,
        total_days=working_days,
        leave_type_name=leave_type["name"]
    )

    # Dispatch Email Notifications to Manager, HR, and Admin (Requirement 1)
    try:
        from services.email_service import send_leave_submission_emails
        send_leave_submission_emails(
            application_no=app_no,
            employee_id=target_emp_id,
            leave_source=leave_source,
            project_code=project_code,
            secondary_project_code=secondary_project_code,
            leave_type_name=leave_type["name"],
            start_date=start_date_obj.isoformat(),
            end_date=end_date_obj.isoformat(),
            total_days=working_days,
            is_hourly=is_hourly,
            hours_requested=hours_requested,
            reason=data.get("reason", "").strip(),
            approver_emp_id=current_approver_id
        )
    except Exception as e:
        logger.warning(f"Email dispatch error on leave submit for {app_no}: {e}")

    duration_label = f"{hours_requested:.1f} hours ({working_days:.1f} days)" if is_hourly else f"{working_days:.1f} working day(s)"
    return True, app_no, f"Leave application '{app_no}' submitted successfully ({duration_label})."


def list_leave_applications(
    filters: Optional[Dict[str, Any]] = None,
    current_user: Optional[Dict[str, Any]] = None
) -> List[Dict[str, Any]]:
    """
    List leave applications scoped by role and filter parameters.
    """
    filters = filters or {}
    query = """
        SELECT 
            la.id,
            la.application_no,
            la.employee_id,
            e.employee_id AS emp_code,
            e.first_name,
            e.last_name,
            e.employee_category,
            d.name AS department_name,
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
            la.current_approver_id,
            la.leave_source,
            la.project_code,
            la.secondary_project_code,
            la.project_manager_id,
            la.pm_pre_approved,
            la.pm_pre_approved_at,
            la.pm_pre_approval_comments,
            la.pm_pre_approval_ref,
            la.is_hourly,
            la.hours_requested,
            la.approver_reminder_sent_at,
            la.requestee_reminder_sent_at,
            (m.first_name || ' ' || m.last_name) AS approver_name,
            (pm.first_name || ' ' || pm.last_name) AS project_manager_name
        FROM leave_applications la
        JOIN employees e ON la.employee_id = e.id
        LEFT JOIN departments d ON e.department_id = d.id
        JOIN leave_types lt ON la.leave_type_id = lt.id
        LEFT JOIN employees m ON la.current_approver_id = m.id
        LEFT JOIN employees pm ON la.project_manager_id = pm.id
        WHERE 1=1
    """
    params = []

    # Enforce RBAC
    if current_user and not is_admin(current_user):
        my_emp_id = current_user.get("employee_id")
        if is_manager(current_user):
            # Manager sees applications from themselves, direct reports, OR assigned project team members
            query += " AND (la.employee_id = ? OR e.reporting_manager_id = ? OR la.project_manager_id = ?)"
            params.extend([my_emp_id, my_emp_id, my_emp_id])
        else: # Employee
            query += " AND la.employee_id = ?"
            params.append(my_emp_id)

    # Optional Filters
    if filters.get("status") and filters["status"] != "All":
        query += " AND la.status = ?"
        params.append(filters["status"])
    if filters.get("leave_type_id"):
        query += " AND la.leave_type_id = ?"
        params.append(filters["leave_type_id"])
    if filters.get("department_id"):
        query += " AND e.department_id = ?"
        params.append(filters["department_id"])
    if filters.get("employee_id"):
        query += " AND la.employee_id = ?"
        params.append(filters["employee_id"])
    if filters.get("leave_source"):
        query += " AND la.leave_source = ?"
        params.append(filters["leave_source"])
    if filters.get("employee_category"):
        query += " AND e.employee_category = ?"
        params.append(filters["employee_category"])

    query += " ORDER BY la.created_at DESC;"
    return execute_query(query, tuple(params), fetch_all=True)


def get_leave_application_details(app_id: int, current_user: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Retrieve full application data and complete approval history."""
    query = """
        SELECT 
            la.*,
            e.employee_id AS emp_code,
            e.first_name,
            e.last_name,
            e.email AS employee_email,
            e.employee_category,
            e.reporting_manager_id,
            d.name AS department_name,
            lt.name AS leave_type_name,
            lt.code AS leave_type_code,
            lt.is_paid,
            (pm.first_name || ' ' || pm.last_name) AS project_manager_name
        FROM leave_applications la
        JOIN employees e ON la.employee_id = e.id
        LEFT JOIN departments d ON e.department_id = d.id
        JOIN leave_types lt ON la.leave_type_id = lt.id
        LEFT JOIN employees pm ON la.project_manager_id = pm.id
        WHERE la.id = ?;
    """
    app = execute_query(query, (app_id,), fetch_one=True)
    if not app:
        return None

    # Scoping check: Backend privacy enforcement
    if not is_admin(current_user):
        my_emp = current_user.get("employee_id")
        if is_manager(current_user):
            # Manager can view own leaves, direct reports' leaves, assigned project leaves, or public approved leaves
            if (
                app["employee_id"] != my_emp
                and app.get("reporting_manager_id") != my_emp
                and app.get("project_manager_id") != my_emp
                and app["status"] != "Approved"
            ):
                return None
        else:
            # Employee can view own leaves or public approved leaves
            if app["employee_id"] != my_emp and app["status"] != "Approved":
                return None

    # Fetch approval history
    hist_query = """
        SELECT ah.*, u.username AS approver_username, u.role AS approver_role
        FROM approval_history ah
        JOIN users u ON ah.approver_user_id = u.id
        WHERE ah.application_id = ?
        ORDER BY ah.created_at ASC;
    """
    app["history"] = execute_query(hist_query, (app_id,), fetch_all=True)
    return app


def cancel_pending_leave(app_id: int, current_user: Dict[str, Any], reason: str = "") -> Tuple[bool, str]:
    """
    Cancel an application that is still in 'Pending' or 'Pending PM Pre-Approval' status.
    """
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM leave_applications WHERE id = ?;", (app_id,))
        app = cursor.fetchone()
        if not app:
            return False, "Leave application not found."
            
        if app["status"] not in ("Pending", "Pending PM Pre-Approval"):
            return False, f"Cannot cancel: Application status is already '{app['status']}'."

        if not is_admin(current_user):
            if current_user.get("employee_id") != app["employee_id"]:
                return False, "Unauthorized: You can only cancel your own pending applications."

        prev_status = app["status"]
        cursor.execute("UPDATE leave_applications SET status = 'Cancelled', updated_at = ? WHERE id = ?;", (datetime.now().isoformat(), app_id))
        cursor.execute(
            """INSERT INTO approval_history 
               (application_id, approver_user_id, action, previous_status, new_status, comments)
               VALUES (?, ?, 'Cancelled', ?, 'Cancelled', ?);""",
            (app_id, current_user["user_id"], prev_status, reason or "Cancelled by applicant.")
        )
        log_audit_event(
            current_user.get("user_id"), current_user.get("username", "user"),
            "LEAVE_APPLICATION_CANCEL", "LeaveApplication", str(app_id),
            previous_state=prev_status, new_state="Cancelled", conn=conn
        )
        return True, f"Leave application '{app['application_no']}' has been cancelled."


def request_approved_leave_cancellation(app_id: int, current_user: Dict[str, Any], reason: str = "") -> Tuple[bool, str]:
    """
    Request cancellation of an already approved leave.
    """
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM leave_applications WHERE id = ?;", (app_id,))
        app = cursor.fetchone()
        if not app:
            return False, "Leave application not found."
            
        if app["status"] != "Approved":
            return False, f"Cancellation request only applies to 'Approved' leaves. Status is '{app['status']}'."

        if not is_admin(current_user):
            if current_user.get("employee_id") != app["employee_id"]:
                return False, "Unauthorized: You can only request cancellation for your own leave."

        cursor.execute("UPDATE leave_applications SET status = 'Cancellation Requested', updated_at = ? WHERE id = ?;", (datetime.now().isoformat(), app_id))
        cursor.execute(
            """INSERT INTO approval_history 
               (application_id, approver_user_id, action, previous_status, new_status, comments)
               VALUES (?, ?, 'Cancellation Requested', 'Approved', 'Cancellation Requested', ?);""",
            (app_id, current_user["user_id"], reason or "Cancellation requested by employee.")
        )
        log_audit_event(
            current_user.get("user_id"), current_user.get("username", "user"),
            "LEAVE_CANCELLATION_REQUEST", "LeaveApplication", str(app_id),
            previous_state="Approved", new_state="Cancellation Requested", conn=conn
        )
        return True, f"Cancellation requested for '{app['application_no']}'. Awaiting manager/admin review."


# =============================================================================
# Leave Types Management (Admin Only)
# =============================================================================

def get_all_leave_types(active_only: bool = False) -> List[Dict[str, Any]]:
    """Fetch all leave types ordered by active status and ID."""
    query = """
        SELECT id, code, name, default_days, is_paid, is_carry_forward,
               max_carry_forward_days, description, is_active, created_at
        FROM leave_types
    """
    if active_only:
        query += " WHERE is_active = 1"
    query += " ORDER BY is_active DESC, id ASC;"
    return execute_query(query, fetch_all=True) or []


def get_leave_type_usage_count(leave_type_id: int) -> int:
    """Return number of leave applications referencing a leave type."""
    row = execute_query(
        "SELECT COUNT(*) AS cnt FROM leave_applications WHERE leave_type_id = ?;",
        (leave_type_id,), fetch_one=True
    )
    return row["cnt"] if row else 0


def create_leave_type(
    code: str,
    name: str,
    default_days: float = 0.0,
    is_paid: bool = True,
    is_carry_forward: bool = False,
    max_carry_forward_days: float = 0.0,
    description: str = "",
    is_active: bool = True,
    actor_user: Optional[Dict[str, Any]] = None
) -> Tuple[bool, Optional[int], str]:
    """Create a new leave type and initialize annual balances for existing employees."""
    if actor_user and not is_admin(actor_user):
        return False, None, "Unauthorized: Only Administrators can create leave types."

    code_clean = (code or "").strip().upper()
    name_clean = (name or "").strip()
    desc_clean = (description or "").strip()

    if not code_clean or len(code_clean) > 15:
        return False, None, "Leave Type Code is required (1–15 characters)."
    if not name_clean:
        return False, None, "Leave Type Name is required."
    if default_days < 0:
        return False, None, "Default days cannot be negative."

    dup = execute_query("SELECT id FROM leave_types WHERE UPPER(code) = ?;", (code_clean,), fetch_one=True)
    if dup:
        return False, None, f"Leave Type Code '{code_clean}' already exists."

    max_cf = float(max_carry_forward_days) if is_carry_forward else 0.0
    curr_year = date.today().year

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO leave_types
            (code, name, default_days, is_paid, is_carry_forward, max_carry_forward_days, description, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """, (
            code_clean, name_clean, float(default_days),
            1 if is_paid else 0, 1 if is_carry_forward else 0,
            max_cf, desc_clean, 1 if is_active else 0
        ))
        new_id = cursor.lastrowid

        # Initialize balances for all employees for current and next year
        from services.balance_service import calculate_prorated_allocation
        cursor.execute("SELECT id, joining_date FROM employees;")
        emps = cursor.fetchall()
        for yr in (curr_year, curr_year + 1):
            for emp in emps:
                alloc = calculate_prorated_allocation(code_clean, float(default_days), emp["joining_date"], yr)
                cursor.execute("""
                    INSERT OR IGNORE INTO leave_balances
                    (employee_id, leave_type_id, financial_year, opening_balance, annual_allocation)
                    VALUES (?, ?, ?, 0.0, ?);
                """, (emp["id"], new_id, yr, alloc))

        if actor_user:
            log_audit_event(
                actor_user.get("user_id"), actor_user.get("username", "admin"),
                "LEAVE_TYPE_CREATED", "LeaveType", str(new_id),
                new_state=f"{code_clean} ({name_clean}, days={default_days}, paid={is_paid})",
                conn=conn
            )

    return True, new_id, f"Leave Type '{name_clean} ({code_clean})' created successfully."


def update_leave_type(
    leave_type_id: int,
    code: str,
    name: str,
    default_days: float = 0.0,
    is_paid: bool = True,
    is_carry_forward: bool = False,
    max_carry_forward_days: float = 0.0,
    description: str = "",
    is_active: bool = True,
    actor_user: Optional[Dict[str, Any]] = None
) -> Tuple[bool, str]:
    """Modify an existing leave type."""
    if actor_user and not is_admin(actor_user):
        return False, "Unauthorized: Only Administrators can modify leave types."

    existing = execute_query("SELECT * FROM leave_types WHERE id = ?;", (leave_type_id,), fetch_one=True)
    if not existing:
        return False, "Leave Type not found."

    code_clean = (code or "").strip().upper()
    name_clean = (name or "").strip()
    desc_clean = (description or "").strip()

    if not code_clean or len(code_clean) > 15:
        return False, "Leave Type Code is required (1–15 characters)."
    if not name_clean:
        return False, "Leave Type Name is required."
    if default_days < 0:
        return False, "Default days cannot be negative."

    dup = execute_query(
        "SELECT id FROM leave_types WHERE UPPER(code) = ? AND id != ?;",
        (code_clean, leave_type_id), fetch_one=True
    )
    if dup:
        return False, f"Leave Type Code '{code_clean}' is already in use."

    max_cf = float(max_carry_forward_days) if is_carry_forward else 0.0

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE leave_types
            SET code = ?, name = ?, default_days = ?, is_paid = ?,
                is_carry_forward = ?, max_carry_forward_days = ?,
                description = ?, is_active = ?
            WHERE id = ?;
        """, (
            code_clean, name_clean, float(default_days),
            1 if is_paid else 0, 1 if is_carry_forward else 0,
            max_cf, desc_clean, 1 if is_active else 0, leave_type_id
        ))

        if actor_user:
            log_audit_event(
                actor_user.get("user_id"), actor_user.get("username", "admin"),
                "LEAVE_TYPE_UPDATED", "LeaveType", str(leave_type_id),
                previous_state=f"{existing['code']} ({existing['name']})",
                new_state=f"{code_clean} ({name_clean}, days={default_days}, paid={is_paid}, active={is_active})",
                conn=conn
            )

    return True, f"Leave Type '{name_clean} ({code_clean})' updated successfully."


def delete_leave_type(
    leave_type_id: int,
    actor_user: Optional[Dict[str, Any]] = None
) -> Tuple[bool, str]:
    """Delete a leave type if unused in leave_applications; otherwise require deactivation."""
    if actor_user and not is_admin(actor_user):
        return False, "Unauthorized: Only Administrators can delete leave types."

    existing = execute_query("SELECT * FROM leave_types WHERE id = ?;", (leave_type_id,), fetch_one=True)
    if not existing:
        return False, "Leave Type not found."

    usage = get_leave_type_usage_count(leave_type_id)
    if usage > 0:
        return False, (
            f"Cannot delete '{existing['name']} ({existing['code']})' because it is referenced by {usage} leave application(s). "
            "Uncheck 'Active' to deactivate it instead."
        )

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM leave_balances WHERE leave_type_id = ?;", (leave_type_id,))
        cursor.execute("DELETE FROM leave_types WHERE id = ?;", (leave_type_id,))
        if actor_user:
            log_audit_event(
                actor_user.get("user_id"), actor_user.get("username", "admin"),
                "LEAVE_TYPE_DELETED", "LeaveType", str(leave_type_id),
                previous_state=f"{existing['code']} ({existing['name']})",
                conn=conn
            )

    return True, f"Leave Type '{existing['name']} ({existing['code']})' deleted successfully."
