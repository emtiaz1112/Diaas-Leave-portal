"""
Diaas Leave Management - Leave Balance Engine
Handles entitlement calculations, manual balance adjustments with immutable audit trail,
custom allocations, year-end carry-forward operations, and utilization tracking.
"""

from datetime import datetime, date
from typing import List, Dict, Any, Optional, Tuple
from database.connection import get_db_connection, execute_query
from services.auth_service import is_admin, log_audit_event
from config import policy_config, logger


PRORATED_MONTHLY_LEAVE_CODES = {"PL", "CL"}


def calculate_prorated_allocation(
    leave_code: str,
    default_days: float,
    joining_date_str: Optional[str],
    target_year: int,
) -> float:
    """
    Calculate annual leave allocation for an employee in `target_year`.
    For PL and CL (1 day per month, 12/year), employees joining during `target_year`
    receive 1 day per remaining month from their joining month through December inclusive
    (e.g., joining in April -> 12 - 4 + 1 = 9 days).
    """
    code = (leave_code or "").strip().upper()
    base_days = float(default_days or 0.0)
    if code not in PRORATED_MONTHLY_LEAVE_CODES or not joining_date_str:
        return base_days

    try:
        join_dt = datetime.strptime(str(joining_date_str).strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return base_days

    if join_dt.year > target_year:
        return 0.0
    if join_dt.year < target_year:
        return 12.0 if base_days <= 0 else base_days

    months_remaining = 12 - join_dt.month + 1
    monthly_rate = (base_days / 12.0) if base_days > 0 else 1.0
    return round(monthly_rate * months_remaining, 2)


def get_detailed_employee_balances(employee_id: int, financial_year: int) -> List[Dict[str, Any]]:
    """
    Retrieve comprehensive balance ledger for an employee for a specific year.
    Formula:
    Remaining = Opening + Allocation + Adjustments + Carry Forward - Used Paid Days
    """
    query = """
        SELECT 
            lt.id AS leave_type_id,
            lt.code AS leave_code,
            lt.name AS leave_name,
            lt.is_paid,
            lt.is_carry_forward,
            lt.max_carry_forward_days,
            COALESCE(lb.id, 0) AS balance_id,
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

    # Compute pending days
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
        # Utilization rate
        total_entitlement = b["opening_balance"] + b["annual_allocation"] + b["adjustments"] + b["carried_forward"]
        if total_entitlement > 0:
            b["utilization_pct"] = round((b["used_paid_days"] / total_entitlement) * 100, 1)
        else:
            b["utilization_pct"] = 0.0

    return balances


def get_organization_balances_summary(
    financial_year: int,
    department_id: Optional[int] = None
) -> List[Dict[str, Any]]:
    """
    Retrieve balances across all employees for organizational reporting and matrices.
    """
    query = """
        SELECT 
            e.id AS employee_id,
            e.employee_id AS emp_code,
            e.first_name,
            e.last_name,
            d.name AS department_name,
            e.designation,
            lt.code AS leave_code,
            lt.name AS leave_name,
            COALESCE(lb.annual_allocation, lt.default_days) AS allocation,
            COALESCE(lb.adjustments, 0.0) AS adjustments,
            COALESCE(lb.carried_forward, 0.0) AS carried_forward,
            COALESCE(lb.used_paid_days, 0.0) AS used_days,
            (
                COALESCE(lb.opening_balance, 0.0) + 
                COALESCE(lb.annual_allocation, lt.default_days) + 
                COALESCE(lb.adjustments, 0.0) + 
                COALESCE(lb.carried_forward, 0.0) - 
                COALESCE(lb.used_paid_days, 0.0)
            ) AS remaining
        FROM employees e
        LEFT JOIN departments d ON e.department_id = d.id
        CROSS JOIN leave_types lt
        LEFT JOIN leave_balances lb 
            ON e.id = lb.employee_id 
            AND lt.id = lb.leave_type_id 
            AND lb.financial_year = ?
        WHERE e.employment_status = 'Active' AND lt.is_active = 1
    """
    params = [financial_year]
    if department_id:
        query += " AND e.department_id = ?"
        params.append(department_id)

    query += " ORDER BY e.employee_id ASC, lt.id ASC;"
    return execute_query(query, tuple(params), fetch_all=True)


def adjust_leave_balance(
    employee_id: int,
    leave_type_id: int,
    financial_year: int,
    adjustment_days: float,
    reason: str,
    admin_user: Dict[str, Any]
) -> Tuple[bool, str]:
    """
    Adjust an employee's leave balance (+ credit or - debit) with an immutable audit record.
    Never overwrites balance directly without recording the adjustment transaction.
    """
    if not is_admin(admin_user):
        return False, "Unauthorized: Only Administrators can adjust employee leave balances."

    reason_clean = reason.strip()
    if not reason_clean:
        return False, "A clear adjustment justification/reason is required."

    if adjustment_days == 0.0:
        return False, "Adjustment days cannot be zero."

    with get_db_connection() as conn:
        cursor = conn.cursor()

        # 1. Fetch employee and leave type
        cursor.execute("SELECT id, first_name, last_name FROM employees WHERE id = ?;", (employee_id,))
        emp = cursor.fetchone()
        if not emp:
            return False, "Employee not found."

        cursor.execute("SELECT id, name, default_days FROM leave_types WHERE id = ?;", (leave_type_id,))
        lt = cursor.fetchone()
        if not lt:
            return False, "Leave type not found."

        # 2. Ensure leave_balances record exists for this year
        cursor.execute(
            """SELECT * FROM leave_balances 
               WHERE employee_id = ? AND leave_type_id = ? AND financial_year = ?;""",
            (employee_id, leave_type_id, financial_year)
        )
        bal = cursor.fetchone()
        if not bal:
            cursor.execute(
                """INSERT INTO leave_balances 
                   (employee_id, leave_type_id, financial_year, opening_balance, annual_allocation, adjustments, carried_forward, used_paid_days)
                   VALUES (?, ?, ?, 0.0, ?, 0.0, 0.0, 0.0);""",
                (employee_id, leave_type_id, financial_year, lt["default_days"])
            )
            bal_id = cursor.lastrowid
            current_adj = 0.0
            opening = 0.0
            alloc = lt["default_days"]
            carried = 0.0
            used = 0.0
        else:
            bal_id = bal["id"]
            current_adj = bal["adjustments"]
            opening = bal["opening_balance"]
            alloc = bal["annual_allocation"]
            carried = bal["carried_forward"]
            used = bal["used_paid_days"]

        # Check negative balance restriction
        new_adj = current_adj + adjustment_days
        new_remaining = opening + alloc + new_adj + carried - used
        if new_remaining < 0:
            cursor.execute("SELECT value FROM system_settings WHERE key = 'allow_negative_balance';")
            setting = cursor.fetchone()
            if not (setting and setting["value"].lower() == "true"):
                return False, f"Adjustment rejected: Resulting balance would be negative ({new_remaining:.1f} days), which violates policy."

        now = datetime.now().isoformat()

        # 3. Insert into leave_adjustments (Ledger)
        cursor.execute(
            """INSERT INTO leave_adjustments 
               (employee_id, leave_type_id, financial_year, adjustment_days, reason, adjusted_by_user_id)
               VALUES (?, ?, ?, ?, ?, ?);""",
            (employee_id, leave_type_id, financial_year, adjustment_days, reason_clean, admin_user["user_id"])
        )

        # 4. Update leave_balances
        cursor.execute(
            "UPDATE leave_balances SET adjustments = adjustments + ?, updated_at = ? WHERE id = ?;",
            (adjustment_days, now, bal_id)
        )

        # 5. In-app notification to employee
        cursor.execute("SELECT id FROM users WHERE employee_id = ?;", (employee_id,))
        user_rec = cursor.fetchone()
        if user_rec:
            sign = "+" if adjustment_days > 0 else ""
            cursor.execute(
                "INSERT INTO notifications (recipient_user_id, title, message) VALUES (?, 'Leave Balance Adjusted', ?);",
                (user_rec["id"], f"Your {lt['name']} balance was adjusted by {sign}{adjustment_days} day(s). Reason: {reason_clean}")
            )

        log_audit_event(
            admin_user.get("user_id"), admin_user.get("username", "admin"),
            "LEAVE_BALANCE_ADJUST", "LeaveBalance", str(bal_id),
            previous_state=f"Adjustments: {current_adj:.1f}",
            new_state=f"Adjustments: {new_adj:.1f} ({adjustment_days:+g} days; Reason: {reason_clean})",
            conn=conn
        )

        return True, f"Balance adjusted by {adjustment_days:+g} day(s) for {emp['first_name']} {emp['last_name']} ({lt['name']})."


def update_annual_allocation(
    employee_id: int,
    leave_type_id: int,
    financial_year: int,
    new_allocation: float,
    admin_user: Dict[str, Any],
    reason: str = ""
) -> Tuple[bool, str]:
    """
    Configure a custom annual leave allocation for a specific employee.
    """
    if not is_admin(admin_user):
        return False, "Unauthorized: Only Administrators can update annual allocations."

    if new_allocation < 0:
        return False, "Annual allocation cannot be negative."

    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        cursor.execute("SELECT first_name, last_name FROM employees WHERE id = ?;", (employee_id,))
        emp = cursor.fetchone()
        cursor.execute("SELECT name, default_days FROM leave_types WHERE id = ?;", (leave_type_id,))
        lt = cursor.fetchone()
        if not emp or not lt:
            return False, "Employee or Leave Type not found."

        cursor.execute(
            "SELECT id, annual_allocation FROM leave_balances WHERE employee_id = ? AND leave_type_id = ? AND financial_year = ?;",
            (employee_id, leave_type_id, financial_year)
        )
        bal = cursor.fetchone()
        now = datetime.now().isoformat()
        
        if not bal:
            cursor.execute(
                """INSERT INTO leave_balances 
                   (employee_id, leave_type_id, financial_year, opening_balance, annual_allocation, adjustments, carried_forward, used_paid_days)
                   VALUES (?, ?, ?, 0.0, ?, 0.0, 0.0, 0.0);""",
                (employee_id, leave_type_id, financial_year, new_allocation)
            )
            old_alloc = lt["default_days"]
        else:
            old_alloc = bal["annual_allocation"]
            cursor.execute(
                "UPDATE leave_balances SET annual_allocation = ?, updated_at = ? WHERE id = ?;",
                (new_allocation, now, bal["id"])
            )

        log_audit_event(
            admin_user.get("user_id"), admin_user.get("username", "admin"),
            "ALLOCATION_UPDATE", "LeaveBalance", f"Emp:{employee_id}_LT:{leave_type_id}",
            previous_state=f"Allocation: {old_alloc}",
            new_state=f"Allocation: {new_allocation} (Reason: {reason or 'Custom tier'})",
            conn=conn
        )
        return True, f"Annual allocation updated to {new_allocation} days for {emp['first_name']} {emp['last_name']} ({lt['name']})."


def execute_year_end_carry_forward(
    source_year: int,
    target_year: int,
    admin_user: Dict[str, Any]
) -> Tuple[int, List[str]]:
    """
    Execute year-end carry-forward calculation.
    Carries forward unused balances for carry-forward enabled leave types (e.g. Earned Leave),
    capped at max_carry_forward_days.
    """
    if not is_admin(admin_user):
        return 0, ["Unauthorized: Only Administrators can execute year-end carry forward."]

    if source_year >= target_year:
        return 0, ["Target year must be greater than source year."]

    logs = []
    processed_count = 0

    with get_db_connection() as conn:
        cursor = conn.cursor()

        # Query all active employees
        cursor.execute("SELECT id, employee_id, first_name, last_name FROM employees WHERE employment_status = 'Active';")
        employees = cursor.fetchall()

        # Query carry-forward enabled leave types
        cursor.execute("SELECT * FROM leave_types WHERE is_carry_forward = 1 AND is_active = 1;")
        cf_leave_types = cursor.fetchall()

        if not cf_leave_types:
            return 0, ["No leave types have carry-forward enabled."]

        now = datetime.now().isoformat()

        for emp in employees:
            for lt in cf_leave_types:
                # 1. Calculate remaining balance in source year
                cursor.execute(
                    """SELECT 
                        (COALESCE(opening_balance, 0.0) + 
                         COALESCE(annual_allocation, ?) + 
                         COALESCE(adjustments, 0.0) + 
                         COALESCE(carried_forward, 0.0) - 
                         COALESCE(used_paid_days, 0.0)) AS unused_balance
                       FROM leave_balances 
                       WHERE employee_id = ? AND leave_type_id = ? AND financial_year = ?;""",
                    (lt["default_days"], emp["id"], lt["id"], source_year)
                )
                row = cursor.fetchone()
                unused = max(0.0, row["unused_balance"] if row else 0.0)

                # 2. Apply max cap
                max_cap = lt["max_carry_forward_days"] or 0.0
                carried_amount = min(unused, max_cap)

                # 3. Initialize or update balance for target year
                cursor.execute(
                    """SELECT id FROM leave_balances 
                       WHERE employee_id = ? AND leave_type_id = ? AND financial_year = ?;""",
                    (emp["id"], lt["id"], target_year)
                )
                target_bal = cursor.fetchone()

                if target_bal:
                    cursor.execute(
                        "UPDATE leave_balances SET carried_forward = ?, updated_at = ? WHERE id = ?;",
                        (carried_amount, now, target_bal["id"])
                    )
                else:
                    cursor.execute(
                        """INSERT INTO leave_balances 
                           (employee_id, leave_type_id, financial_year, opening_balance, annual_allocation, adjustments, carried_forward, used_paid_days)
                           VALUES (?, ?, ?, 0.0, ?, 0.0, ?, 0.0);""",
                        (emp["id"], lt["id"], target_year, lt["default_days"], carried_amount)
                    )

                processed_count += 1
                logs.append(
                    f"{emp['employee_id']} ({emp['first_name']} {emp['last_name']}) - {lt['code']}: "
                    f"{unused:.1f} unused -> {carried_amount:.1f} carried forward (Cap: {max_cap:.1f})"
                )

        log_audit_event(
            admin_user.get("user_id"), admin_user.get("username", "admin"),
            "YEAR_END_CARRY_FORWARD", "System", f"{source_year}->{target_year}",
            new_state=f"Processed {processed_count} records from {source_year} to {target_year}",
            conn=conn
        )

    return processed_count, logs


def get_adjustment_history(
    employee_id: Optional[int] = None,
    financial_year: Optional[int] = None
) -> List[Dict[str, Any]]:
    """Retrieve immutable log of all balance adjustments."""
    query = """
        SELECT 
            la.id,
            la.employee_id,
            e.employee_id AS emp_code,
            e.first_name,
            e.last_name,
            lt.name AS leave_type_name,
            lt.code AS leave_type_code,
            la.financial_year,
            la.adjustment_days,
            la.reason,
            u.username AS adjusted_by_user,
            la.created_at
        FROM leave_adjustments la
        JOIN employees e ON la.employee_id = e.id
        JOIN leave_types lt ON la.leave_type_id = lt.id
        JOIN users u ON la.adjusted_by_user_id = u.id
        WHERE 1=1
    """
    params = []
    if employee_id:
        query += " AND la.employee_id = ?"
        params.append(employee_id)
    if financial_year:
        query += " AND la.financial_year = ?"
        params.append(financial_year)

    query += " ORDER BY la.created_at DESC, la.id DESC;"
    return execute_query(query, tuple(params), fetch_all=True)
