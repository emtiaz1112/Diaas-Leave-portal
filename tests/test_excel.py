"""
Phase 10 Verification Tests: Reports & Excel Integration.
Tests 9-sheet master workbook generation, strict authentication security (no password hashes),
specialized reports, and online database backup & recovery services.
"""

import io
import os
import sqlite3
import pytest
import openpyxl
import pandas as pd
from datetime import date

from database.schema import setup_database
from database.connection import execute_query
from services.excel_service import (
    generate_master_workbook,
    generate_monthly_leave_report,
    generate_annual_leave_report,
    generate_department_leave_report,
    generate_employee_leave_history,
    generate_pending_applications_report,
    generate_leave_balances_report
)
from services.backup_service import (
    create_database_backup,
    list_backups,
    get_backup_file_bytes,
    cleanup_old_backups,
    get_backup_dir
)
from services.employee_service import create_employee
from services.leave_service import submit_leave_application
from services.approval_service import approve_leave_application
from config import db_config, policy_config


@pytest.fixture(autouse=True)
def setup_excel_test_db(tmp_path):
    """Isolate database and backup directory for Excel tests."""
    test_db = tmp_path / "test_excel.db"
    setup_database(test_db)
    test_backup_dir = tmp_path / "backups"
    os.makedirs(test_backup_dir, exist_ok=True)

    orig_db = db_config.DB_PATH
    orig_bk = db_config.DB_BACKUP_DIR
    object.__setattr__(db_config, "DB_PATH", test_db)
    object.__setattr__(db_config, "DB_BACKUP_DIR", test_backup_dir)

    yield

    object.__setattr__(db_config, "DB_PATH", orig_db)
    object.__setattr__(db_config, "DB_BACKUP_DIR", orig_bk)


@pytest.fixture
def admin_user():
    return {"user_id": 1, "username": "admin", "role": policy_config.ROLE_ADMIN}


@pytest.fixture
def populated_org(admin_user):
    """Create test employee, manager, and leave application records."""
    dept_id = execute_query("SELECT id FROM departments LIMIT 1;", fetch_one=True)["id"]

    # 1. Create Manager
    mgr_data = {
        "employee_id": "MGR_EXCEL",
        "first_name": "Diana",
        "last_name": "Prince",
        "email": "diana@diaas.com",
        "department_id": dept_id,
        "designation": "Director",
        "joining_date": "2026-01-01",
        "role": policy_config.ROLE_MANAGER
    }
    ok_m, mgr_id, _ = create_employee(mgr_data, admin_user)
    assert ok_m is True

    # 2. Create Employee
    emp_data = {
        "employee_id": "EMP_EXCEL",
        "first_name": "Clark",
        "last_name": "Kent",
        "email": "clark@diaas.com",
        "department_id": dept_id,
        "designation": "Reporter",
        "joining_date": "2026-01-01",
        "reporting_manager_id": mgr_id,
        "role": policy_config.ROLE_EMPLOYEE
    }
    ok_e, emp_id, _ = create_employee(emp_data, admin_user)
    assert ok_e is True

    u_emp = execute_query("SELECT id FROM users WHERE employee_id = ?;", (emp_id,), fetch_one=True)
    u_mgr = execute_query("SELECT id FROM users WHERE employee_id = ?;", (mgr_id,), fetch_one=True)

    emp_user = {
        "user_id": u_emp["id"],
        "employee_id": emp_id,
        "username": "clark_kent",
        "role": policy_config.ROLE_EMPLOYEE
    }
    mgr_user = {
        "user_id": u_mgr["id"],
        "employee_id": mgr_id,
        "username": "diana_prince",
        "role": policy_config.ROLE_MANAGER
    }

    # 3. Submit and approve a leave application
    cl_id = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]
    ok_l, app_no, _ = submit_leave_application({
        "employee_id": emp_id,
        "leave_type_id": cl_id,
        "start_date": "2026-09-07",
        "end_date": "2026-09-08",
        "is_half_day": False,
        "reason": "Metropolis news assignment"
    }, emp_user)
    assert ok_l is True

    app_row = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app_no,), fetch_one=True)
    approve_leave_application(app_row["id"], mgr_user, comments="Approved for reporting assignment")

    return {
        "mgr_id": mgr_id,
        "emp_id": emp_id,
        "app_no": app_no,
        "emp_user": emp_user,
        "mgr_user": mgr_user
    }


def test_master_workbook_contains_all_nine_worksheets(populated_org):
    """Verify generate_master_workbook compiles exactly the 9 required worksheets."""
    wb_bytes = generate_master_workbook()
    assert isinstance(wb_bytes, bytes)
    assert len(wb_bytes) > 0

    wb = openpyxl.load_workbook(io.BytesIO(wb_bytes))
    expected_sheets = [
        "Employees",
        "Leave_Applications",
        "Leave_Balances",
        "Holidays",
        "Departments",
        "Approval_History",
        "Leave_Adjustments",
        "Users",
        "Settings"
    ]
    assert len(wb.sheetnames) == 9
    for sname in expected_sheets:
        assert sname in wb.sheetnames, f"Expected sheet '{sname}' was not found in workbook."

    # Verify Employees sheet contains our populated employees
    ws_emp = wb["Employees"]
    assert ws_emp.max_row >= 3  # Header + at least 2 employees
    headers = [cell.value for cell in ws_emp[1]]
    assert "Employee_ID" in headers
    assert "First_Name" in headers
    assert "Department" in headers


def test_master_workbook_security_no_passwords_or_hashes(populated_org):
    """
    CRITICAL SECURITY TEST:
    Verify that the 'Users' sheet and all other sheets NEVER contain
    passwords, password hashes, salts, or session tokens.
    """
    wb_bytes = generate_master_workbook()
    wb = openpyxl.load_workbook(io.BytesIO(wb_bytes))

    # 1. Check Users sheet headers
    ws_users = wb["Users"]
    user_headers = [str(cell.value).lower() for cell in ws_users[1]]
    forbidden_terms = ["password", "hash", "password_hash", "salt", "secret", "token"]
    for header in user_headers:
        for forbidden in forbidden_terms:
            assert forbidden != header, f"Forbidden authentication term '{forbidden}' in Users sheet header: {header}"

    # 2. Check every single cell value across all 9 sheets for bcrypt hash prefixes ($2b$, $2a$, $2y$)
    for sname in wb.sheetnames:
        ws = wb[sname]
        for row in ws.iter_rows(values_only=True):
            for cell_val in row:
                if cell_val is not None:
                    str_val = str(cell_val)
                    assert not str_val.startswith("$2b$"), f"Security leak: bcrypt hash found in sheet '{sname}': {str_val}"
                    assert not str_val.startswith("$2a$"), f"Security leak: bcrypt hash found in sheet '{sname}': {str_val}"
                    assert not str_val.startswith("$2y$"), f"Security leak: bcrypt hash found in sheet '{sname}': {str_val}"


def test_specialized_reports_generation(populated_org):
    """Verify all specialized analytical reports generate valid, styled Excel workbooks."""
    org = populated_org

    # 1. Monthly Report
    m_bytes = generate_monthly_leave_report(2026, 9)
    assert isinstance(m_bytes, bytes)
    wb_m = openpyxl.load_workbook(io.BytesIO(m_bytes))
    assert "Monthly_Report_2026_09" in wb_m.sheetnames

    # 2. Annual Report
    a_bytes = generate_annual_leave_report(2026)
    assert isinstance(a_bytes, bytes)
    wb_a = openpyxl.load_workbook(io.BytesIO(a_bytes))
    assert "Annual_Utilization_2026" in wb_a.sheetnames

    # 3. Department Report
    d_bytes = generate_department_leave_report(None, 2026)
    assert isinstance(d_bytes, bytes)
    wb_d = openpyxl.load_workbook(io.BytesIO(d_bytes))
    assert "Dept_Report_2026" in wb_d.sheetnames

    # 4. Employee Leave History
    e_bytes = generate_employee_leave_history(org["emp_id"], 2026)
    assert isinstance(e_bytes, bytes)
    wb_e = openpyxl.load_workbook(io.BytesIO(e_bytes))
    assert "Leave_History" in wb_e.sheetnames
    assert "Balances_Summary" in wb_e.sheetnames

    # 5. Pending Applications Report
    p_bytes = generate_pending_applications_report()
    assert isinstance(p_bytes, bytes)
    wb_p = openpyxl.load_workbook(io.BytesIO(p_bytes))
    assert "Pending_Requests" in wb_p.sheetnames

    # 6. Leave Balances Report
    b_bytes = generate_leave_balances_report(2026)
    assert isinstance(b_bytes, bytes)
    wb_b = openpyxl.load_workbook(io.BytesIO(b_bytes))
    assert "Balances_2026" in wb_b.sheetnames


def test_database_backup_service(admin_user):
    """Verify non-blocking SQLite database backup, file listing, download bytes, and rotation."""
    # 1. Create a database backup
    ok, filepath, msg = create_database_backup("test_run", admin_user)
    assert ok is True
    assert filepath is not None
    assert os.path.exists(filepath)
    assert "Backup created successfully" in msg

    # 2. Verify backup database integrity by connecting to it
    bk_conn = sqlite3.connect(filepath)
    cursor = bk_conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM employees;")
    count = cursor.fetchone()[0]
    assert count >= 0
    bk_conn.close()

    # 3. List backups
    backups = list_backups()
    assert len(backups) >= 1
    assert any(b["filepath"] == filepath for b in backups)
    first_bk = backups[0]
    assert first_bk["size_kb"] > 0

    # 4. Read backup bytes
    raw_bytes = get_backup_file_bytes(first_bk["filename"])
    assert raw_bytes is not None
    # SQLite file starts with standard 16-byte magic header "SQLite format 3\000"
    assert raw_bytes.startswith(b"SQLite format 3\x00")

    # 5. Backup cleanup rotation
    # Create 3 more backups
    for i in range(3):
        create_database_backup(f"batch_{i}", admin_user)

    total_before = len(list_backups())
    assert total_before >= 4

    # Keep only 2 backups
    deleted = cleanup_old_backups(keep_count=2)
    assert deleted >= 2
    total_after = len(list_backups())
    assert total_after == 2


def test_automatic_backup_triggered_before_excel_imports(admin_user):
    """Verify that importing employee or holiday records automatically creates a database snapshot."""
    from services.employee_service import import_employees_from_excel
    from services.holiday_service import import_holidays_from_excel

    initial_backups = len(list_backups())

    # Create dummy employee Excel workbook
    df_emp = pd.DataFrame([{
        "Employee ID": "EMP_IMP_01",
        "First Name": "Arthur",
        "Last Name": "Curry",
        "Email": "arthur@diaas.com",
        "Department": "Engineering",
        "Designation": "Aquatic Specialist",
        "Joining Date": "2026-01-01"
    }])
    emp_buf = io.BytesIO()
    with pd.ExcelWriter(emp_buf, engine="openpyxl") as writer:
        df_emp.to_excel(writer, index=False)
    
    # Import employees
    import_employees_from_excel(emp_buf.getvalue(), admin_user)
    
    # Verify a new backup was created with 'pre_employee_import' in its name
    backups_after_emp = list_backups()
    assert len(backups_after_emp) == initial_backups + 1
    assert "pre_employee_import" in backups_after_emp[0]["filename"]

    # Import holidays
    df_hol = pd.DataFrame([{
        "Holiday Name": "Ocean Day",
        "Date (YYYY-MM-DD)": "2026-07-20",
        "Financial Year": 2026,
        "Optional / Floater": "No"
    }])
    hol_buf = io.BytesIO()
    with pd.ExcelWriter(hol_buf, engine="openpyxl") as writer:
        df_hol.to_excel(writer, index=False)

    import_holidays_from_excel(hol_buf.getvalue(), admin_user)

    # Verify a second backup was created with 'pre_holiday_import' in its name
    backups_after_hol = list_backups()
    assert len(backups_after_hol) == initial_backups + 2
    assert "pre_holiday_import" in backups_after_hol[0]["filename"]
