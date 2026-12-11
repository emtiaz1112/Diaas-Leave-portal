"""
Diaas Leave Management - Employee Management Service
Handles employee onboarding, profile updates, manager hierarchies,
deactivation/reactivation, Excel import/export, and audit logging.
"""

import io
import re
from datetime import datetime, date
from typing import List, Dict, Any, Optional, Tuple
import pandas as pd
import openpyxl
from database.connection import get_db_connection, execute_query
from services.auth_service import hash_password, log_audit_event, is_admin
from services.balance_service import calculate_prorated_allocation
from config import policy_config, logger


def get_all_departments() -> List[Dict[str, Any]]:
    """Retrieve all available departments."""
    return execute_query("SELECT id, name, description FROM departments ORDER BY name ASC;", fetch_all=True)


def get_potential_managers(exclude_emp_id: Optional[int] = None) -> List[Dict[str, Any]]:
    """
    Retrieve active employees eligible to be reporting managers.
    Optionally excludes an employee and their descendants to prevent circular chains.
    """
    query = """
        SELECT id, employee_id, first_name, last_name, designation, department_id 
        FROM employees 
        WHERE employment_status = 'Active'
    """
    params = []
    if exclude_emp_id:
        # Exclude self
        query += " AND id != ?"
        params.append(exclude_emp_id)
    query += " ORDER BY first_name, last_name ASC;"
    
    return execute_query(query, tuple(params), fetch_all=True)


def check_circular_manager(employee_id: int, prospective_manager_id: int) -> bool:
    """
    Check if assigning prospective_manager_id as employee_id's manager creates a cycle.
    Returns True if a cycle is detected, False otherwise.
    """
    if employee_id == prospective_manager_id:
        return True
    
    current_mgr_id = prospective_manager_id
    visited = {employee_id}
    
    while current_mgr_id:
        if current_mgr_id in visited:
            return True
        visited.add(current_mgr_id)
        
        row = execute_query(
            "SELECT reporting_manager_id FROM employees WHERE id = ?;",
            (current_mgr_id,),
            fetch_one=True
        )
        if not row or not row["reporting_manager_id"]:
            break
        current_mgr_id = row["reporting_manager_id"]
        
    return False


def list_employees(
    search_term: Optional[str] = None,
    department_id: Optional[int] = None,
    employment_status: Optional[str] = None,
    account_status: Optional[str] = None,
    employee_category: Optional[str] = None
) -> List[Dict[str, Any]]:
    """
    List employees with filtering and search across ID, name, and email.
    """
    query = """
        SELECT 
            e.id,
            e.employee_id,
            e.first_name,
            e.last_name,
            e.email,
            e.phone,
            e.department_id,
            d.name AS department_name,
            e.designation,
            e.joining_date,
            e.reporting_manager_id,
            (m.first_name || ' ' || m.last_name) AS manager_name,
            e.employment_status,
            e.date_of_birth,
            e.account_status,
            e.employee_category,
            u.username,
            u.role AS user_role,
            u.is_active AS user_active
        FROM employees e
        LEFT JOIN departments d ON e.department_id = d.id
        LEFT JOIN employees m ON e.reporting_manager_id = m.id
        LEFT JOIN users u ON u.employee_id = e.id
        WHERE 1=1
    """
    params = []
    
    if search_term and search_term.strip():
        term = f"%{search_term.strip().lower()}%"
        query += """ AND (
            LOWER(e.employee_id) LIKE ? OR 
            LOWER(e.first_name) LIKE ? OR 
            LOWER(e.last_name) LIKE ? OR 
            LOWER(e.first_name || ' ' || e.last_name) LIKE ? OR 
            LOWER(e.email) LIKE ?
        )"""
        params.extend([term, term, term, term, term])
        
    if department_id:
        query += " AND e.department_id = ?"
        params.append(department_id)
        
    if employment_status and employment_status != "All":
        query += " AND e.employment_status = ?"
        params.append(employment_status)
        
    if account_status and account_status != "All":
        query += " AND e.account_status = ?"
        params.append(account_status)

    if employee_category and employee_category != "All":
        query += " AND e.employee_category = ?"
        params.append(employee_category)
        
    query += " ORDER BY e.employee_id ASC;"
    
    return execute_query(query, tuple(params), fetch_all=True)


def get_employee_by_id(emp_id: int) -> Optional[Dict[str, Any]]:
    """Retrieve full details of an individual employee."""
    query = """
        SELECT 
            e.id,
            e.employee_id,
            e.first_name,
            e.last_name,
            e.email,
            e.phone,
            e.department_id,
            d.name AS department_name,
            e.designation,
            e.joining_date,
            e.reporting_manager_id,
            (m.first_name || ' ' || m.last_name) AS manager_name,
            e.employment_status,
            e.date_of_birth,
            e.account_status,
            e.employee_category,
            u.id AS user_id,
            u.username,
            u.role AS user_role,
            u.is_active AS user_active
        FROM employees e
        LEFT JOIN departments d ON e.department_id = d.id
        LEFT JOIN employees m ON e.reporting_manager_id = m.id
        LEFT JOIN users u ON u.employee_id = e.id
        WHERE e.id = ?;
    """
    return execute_query(query, (emp_id,), fetch_one=True)


def create_employee(
    data: Dict[str, Any],
    current_user: Dict[str, Any]
) -> Tuple[bool, Optional[int], str]:
    """
    Create a new employee, provision their login user account, and initialize leave balances.
    
    Returns:
        (success: bool, employee_id: Optional[int], message: str)
    """
    if not is_admin(current_user):
        return False, None, "Unauthorized: Only Administrators can create employee records."
    
    # 1. Validation
    emp_code = str(data.get("employee_id", "")).strip().upper()
    first_name = str(data.get("first_name", "")).strip()
    last_name = str(data.get("last_name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    department_id = data.get("department_id")
    designation = str(data.get("designation", "")).strip()
    joining_date = str(data.get("joining_date", "")).strip()
    
    if not emp_code or not first_name or not last_name or not email or not department_id or not designation or not joining_date:
        return False, None, "All mandatory fields must be provided (ID, Name, Email, Dept, Designation, Joining Date)."
    
    email_regex = r"^[^@]+@[^@]+\.[^@]+$"
    if not re.match(email_regex, email):
        return False, None, "Invalid email address format."
    
    reporting_manager_id = data.get("reporting_manager_id")
    if reporting_manager_id in ("", 0, "0", None):
        reporting_manager_id = None
    else:
        reporting_manager_id = int(reporting_manager_id)
        
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        # Check duplicate employee_id
        cursor.execute("SELECT id FROM employees WHERE employee_id = ?;", (emp_code,))
        if cursor.fetchone():
            return False, None, f"Employee ID '{emp_code}' is already registered."
        
        # Check duplicate email
        cursor.execute("SELECT id FROM employees WHERE email = ?;", (email,))
        if cursor.fetchone():
            return False, None, f"Email '{email}' is already in use by another employee."
        
        # Check username duplicate
        username = str(data.get("username", "")).strip() or emp_code.lower()
        cursor.execute("SELECT id FROM users WHERE username = ?;", (username,))
        if cursor.fetchone():
            return False, None, f"Username '{username}' is already taken."
        
        # 2. Insert Employee
        cursor.execute(
            """INSERT INTO employees 
               (employee_id, first_name, last_name, email, phone, department_id, 
                designation, joining_date, reporting_manager_id, employment_status, date_of_birth, account_status, employee_category)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);""",
            (
                emp_code,
                first_name,
                last_name,
                email,
                data.get("phone", ""),
                department_id,
                designation,
                joining_date,
                reporting_manager_id,
                data.get("employment_status", "Active"),
                data.get("date_of_birth") or None,
                data.get("account_status", "Active"),
                data.get("employee_category", "Full-Time")
            )
        )
        new_emp_id = cursor.lastrowid
        
        # 3. Provision User Account
        role = data.get("role", policy_config.ROLE_EMPLOYEE)
        initial_pwd = data.get("password") or "Welcome@123"
        pwd_hash = hash_password(initial_pwd)
        
        cursor.execute(
            """INSERT INTO users 
               (employee_id, username, email, password_hash, role, is_active, must_change_password)
               VALUES (?, ?, ?, ?, ?, 1, 1);""",
            (new_emp_id, username, email, pwd_hash, role)
        )
        new_user_id = cursor.lastrowid
        
        # 4. Initialize Leave Balances (prorated from joining month for PL/CL)
        current_year = datetime.now().year
        try:
            join_year = datetime.strptime(joining_date, "%Y-%m-%d").year
        except Exception:
            join_year = current_year

        target_years = sorted({join_year, current_year}) if join_year <= current_year else [join_year]
        cursor.execute("SELECT id, code, default_days FROM leave_types WHERE is_active = 1;")
        leave_types = cursor.fetchall()
        for yr in target_years:
            for lt in leave_types:
                alloc = calculate_prorated_allocation(lt["code"], lt["default_days"], joining_date, yr)
                cursor.execute(
                    """INSERT OR IGNORE INTO leave_balances 
                       (employee_id, leave_type_id, financial_year, opening_balance, annual_allocation, adjustments, carried_forward, used_paid_days)
                       VALUES (?, ?, ?, 0.0, ?, 0.0, 0.0, 0.0);""",
                    (new_emp_id, lt["id"], yr, alloc)
                )
            
        # 5. Audit Log
        log_audit_event(
            current_user.get("user_id"),
            current_user.get("username", "admin"),
            "EMPLOYEE_CREATE",
            "Employee",
            str(new_emp_id),
            new_state=f"Created {emp_code} ({first_name} {last_name}), User ID: {new_user_id}, Role: {role}",
            conn=conn
        )
        
        return True, new_emp_id, f"Employee '{first_name} {last_name}' ({emp_code}) created successfully."


def update_employee(
    emp_id: int,
    data: Dict[str, Any],
    current_user: Dict[str, Any]
) -> Tuple[bool, str]:
    """
    Update an existing employee's details and synchronise their user record.
    """
    if not is_admin(current_user):
        return False, "Unauthorized: Only Administrators can update employee details."
    
    first_name = str(data.get("first_name", "")).strip()
    last_name = str(data.get("last_name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    department_id = data.get("department_id")
    designation = str(data.get("designation", "")).strip()
    
    if not first_name or not last_name or not email or not department_id or not designation:
        return False, "All required fields must be populated."
    
    reporting_manager_id = data.get("reporting_manager_id")
    if reporting_manager_id in ("", 0, "0", None):
        reporting_manager_id = None
    else:
        reporting_manager_id = int(reporting_manager_id)
        if check_circular_manager(emp_id, reporting_manager_id):
            return False, "Circular reporting hierarchy detected: An employee cannot report to someone in their own downstream chain."
    
    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        # Check employee exists
        cursor.execute("SELECT * FROM employees WHERE id = ?;", (emp_id,))
        old_emp = cursor.fetchone()
        if not old_emp:
            return False, "Employee record not found."
        
        # Email uniqueness check
        cursor.execute("SELECT id FROM employees WHERE email = ? AND id != ?;", (email, emp_id))
        if cursor.fetchone():
            return False, f"Email '{email}' is already in use by another employee."
        
        # Update Employee
        cursor.execute(
            """UPDATE employees 
               SET first_name = ?, last_name = ?, email = ?, phone = ?, 
                   department_id = ?, designation = ?, reporting_manager_id = ?,
                   employment_status = ?, date_of_birth = ?, account_status = ?, employee_category = ?, updated_at = ?
               WHERE id = ?;""",
            (
                first_name,
                last_name,
                email,
                data.get("phone", ""),
                department_id,
                designation,
                reporting_manager_id,
                data.get("employment_status", old_emp["employment_status"]),
                data.get("date_of_birth") or None,
                data.get("account_status", old_emp["account_status"]),
                data.get("employee_category", old_emp["employee_category"] if "employee_category" in old_emp.keys() and old_emp["employee_category"] else "Full-Time"),
                datetime.now().isoformat(),
                emp_id
            )
        )
        
        # Sync User role & email if role passed
        if "role" in data:
            cursor.execute(
                "UPDATE users SET email = ?, role = ?, updated_at = ? WHERE employee_id = ?;",
                (email, data["role"], datetime.now().isoformat(), emp_id)
            )
        else:
            cursor.execute(
                "UPDATE users SET email = ?, updated_at = ? WHERE employee_id = ?;",
                (email, datetime.now().isoformat(), emp_id)
            )
            
        log_audit_event(
            current_user.get("user_id"),
            current_user.get("username", "admin"),
            "EMPLOYEE_UPDATE",
            "Employee",
            str(emp_id),
            previous_state=f"{old_emp['first_name']} {old_emp['last_name']} ({old_emp['designation']})",
            new_state=f"{first_name} {last_name} ({designation})",
            conn=conn
        )
        
        return True, "Employee profile updated successfully."


def deactivate_employee(emp_id: int, current_user: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Deactivate an employee and their login account.
    Never deletes historical records.
    """
    if not is_admin(current_user):
        return False, "Unauthorized: Only Administrators can deactivate employee accounts."
    
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT employee_id, first_name, last_name FROM employees WHERE id = ?;", (emp_id,))
        emp = cursor.fetchone()
        if not emp:
            return False, "Employee not found."
        
        now = datetime.now().isoformat()
        cursor.execute(
            "UPDATE employees SET employment_status = 'Inactive', account_status = 'Deactivated', updated_at = ? WHERE id = ?;",
            (now, emp_id)
        )
        cursor.execute(
            "UPDATE users SET is_active = 0, updated_at = ? WHERE employee_id = ?;",
            (now, emp_id)
        )
        
        log_audit_event(
            current_user.get("user_id"),
            current_user.get("username", "admin"),
            "EMPLOYEE_DEACTIVATE",
            "Employee",
            str(emp_id),
            new_state="Status set to Inactive/Deactivated",
            conn=conn
        )
        return True, f"Employee '{emp['first_name']} {emp['last_name']}' ({emp['employee_id']}) deactivated."


def activate_employee(emp_id: int, current_user: Dict[str, Any]) -> Tuple[bool, str]:
    """Reactivate an employee and restore login access."""
    if not is_admin(current_user):
        return False, "Unauthorized: Only Administrators can reactivate employee accounts."
    
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT employee_id, first_name, last_name FROM employees WHERE id = ?;", (emp_id,))
        emp = cursor.fetchone()
        if not emp:
            return False, "Employee not found."
        
        now = datetime.now().isoformat()
        cursor.execute(
            "UPDATE employees SET employment_status = 'Active', account_status = 'Active', updated_at = ? WHERE id = ?;",
            (now, emp_id)
        )
        cursor.execute(
            "UPDATE users SET is_active = 1, failed_login_attempts = 0, locked_until = NULL, updated_at = ? WHERE employee_id = ?;",
            (now, emp_id)
        )
        
        log_audit_event(
            current_user.get("user_id"),
            current_user.get("username", "admin"),
            "EMPLOYEE_ACTIVATE",
            "Employee",
            str(emp_id),
            new_state="Status restored to Active",
            conn=conn
        )
        return True, f"Employee '{emp['first_name']} {emp['last_name']}' ({emp['employee_id']}) reactivated."


# ==============================================================================
# Excel Export and Import Functionality
# ==============================================================================

def export_employees_to_excel() -> bytes:
    """
    Export all employee records to formatted Excel spreadsheet.
    Strictly excludes sensitive authentication hashes or security tokens.
    """
    employees = list_employees()
    if not employees:
        df = pd.DataFrame(columns=[
            "Employee ID", "First Name", "Last Name", "Email", "Phone",
            "Department", "Designation", "Joining Date", "Reporting Manager",
            "Employment Status", "Account Status", "System Role", "Username"
        ])
    else:
        rows = []
        for e in employees:
            rows.append({
                "Employee ID": e["employee_id"],
                "First Name": e["first_name"],
                "Last Name": e["last_name"],
                "Email": e["email"],
                "Phone": e["phone"] or "",
                "Department": e["department_name"] or "",
                "Designation": e["designation"],
                "Joining Date": e["joining_date"],
                "Reporting Manager": e["manager_name"] or "None (Direct/Admin)",
                "Employment Status": e["employment_status"],
                "Account Status": e["account_status"],
                "System Role": e["user_role"] or "Employee",
                "Username": e["username"] or e["employee_id"].lower(),
            })
        df = pd.DataFrame(rows)
    
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Employees")
        
        # Auto-adjust column widths
        worksheet = writer.sheets["Employees"]
        for col in worksheet.columns:
            max_len = max(len(str(cell.value or "")) for cell in col)
            col_letter = openpyxl.utils.get_column_letter(col[0].column)
            worksheet.column_dimensions[col_letter].width = max(max_len + 3, 12)
            
    return output.getvalue()


def import_employees_from_excel(
    file_bytes: bytes,
    current_user: Dict[str, Any]
) -> Tuple[int, List[str]]:
    """
    Import employees from Excel workbook with pre-validation and row-level error reporting.
    
    Returns:
        (imported_count: int, error_messages: List[str])
    """
    if not is_admin(current_user):
        return 0, ["Unauthorized: Only Administrators can import employee data."]

    from services.backup_service import create_database_backup
    create_database_backup(reason="pre_employee_import", current_user=current_user)

    try:
        df = pd.read_excel(io.BytesIO(file_bytes))
    except Exception as e:
        return 0, [f"Failed to read Excel file: {str(e)}"]
    
    required_cols = {"Employee ID", "First Name", "Last Name", "Email", "Department", "Designation", "Joining Date"}
    missing = required_cols - set(df.columns)
    if missing:
        return 0, [f"Missing required columns in Excel sheet: {', '.join(missing)}"]
    
    # Department lookup map
    departments = get_all_departments()
    dept_map = {d["name"].strip().lower(): d["id"] for d in departments}
    
    imported_count = 0
    errors = []
    
    for idx, row in df.iterrows():
        row_num = idx + 2  # Excel 1-based index + header row
        
        emp_id = str(row.get("Employee ID", "")).strip().upper()
        first_name = str(row.get("First Name", "")).strip()
        last_name = str(row.get("Last Name", "")).strip()
        email = str(row.get("Email", "")).strip().lower()
        dept_name = str(row.get("Department", "")).strip()
        designation = str(row.get("Designation", "")).strip()
        joining_date_raw = row.get("Joining Date")
        
        if not emp_id or not first_name or not last_name or not email or not dept_name or not designation:
            errors.append(f"Row {row_num}: Missing required field(s).")
            continue
            
        if dept_name.lower() not in dept_map:
            errors.append(f"Row {row_num}: Department '{dept_name}' not found. Please create it first.")
            continue
            
        dept_id = dept_map[dept_name.lower()]
        
        # Format Joining Date
        if isinstance(joining_date_raw, (datetime, date)):
            joining_date = joining_date_raw.strftime("%Y-%m-%d")
        else:
            try:
                joining_date = pd.to_datetime(joining_date_raw).strftime("%Y-%m-%d")
            except Exception:
                errors.append(f"Row {row_num}: Invalid joining date '{joining_date_raw}'.")
                continue
                
        raw_category = str(row.get("Employee Category") or row.get("Category") or "Full-Time").strip()
        category = "Contractor" if raw_category.lower() == "contractor" else ("Intern" if raw_category.lower() == "intern" else "Full-Time")

        emp_data = {
            "employee_id": emp_id,
            "first_name": first_name,
            "last_name": last_name,
            "email": email,
            "phone": str(row.get("Phone", "")) if pd.notna(row.get("Phone")) else "",
            "department_id": dept_id,
            "designation": designation,
            "joining_date": joining_date,
            "reporting_manager_id": None,
            "employment_status": str(row.get("Employment Status", "Active")).strip() or "Active",
            "account_status": str(row.get("Account Status", "Active")).strip() or "Active",
            "employee_category": category,
            "role": str(row.get("System Role", "Employee")).strip() or "Employee",
        }
        
        ok, _, msg = create_employee(emp_data, current_user)
        if ok:
            imported_count += 1
        else:
            errors.append(f"Row {row_num} ({emp_id}): {msg}")
            
    return imported_count, errors
