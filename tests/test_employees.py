"""
Phase 4 Verification Tests: Employee Management, CRUD, Circular Hierarchies, Excel Integration.
"""

import io
import pytest
import pandas as pd
from database.schema import setup_database
from database.connection import execute_query, get_db_connection
from services.employee_service import (
    create_employee,
    update_employee,
    deactivate_employee,
    activate_employee,
    list_employees,
    get_employee_by_id,
    check_circular_manager,
    export_employees_to_excel,
    import_employees_from_excel,
    get_all_departments
)
from config import db_config, policy_config


@pytest.fixture(autouse=True)
def init_db(tmp_path):
    """Ensure an isolated database exists for each test run."""
    test_db = tmp_path / "test_employees.db"
    setup_database(test_db)
    orig_path = db_config.DB_PATH
    object.__setattr__(db_config, "DB_PATH", test_db)
    yield
    object.__setattr__(db_config, "DB_PATH", orig_path)


@pytest.fixture
def admin_user():
    """Admin user context for authorized actions."""
    return {"user_id": 1, "username": "admin", "role": policy_config.ROLE_ADMIN}


@pytest.fixture
def sample_dept_id():
    """Returns an existing department ID."""
    depts = get_all_departments()
    return depts[0]["id"]


def test_create_employee_success(admin_user, sample_dept_id):
    """Verify complete employee onboarding flow."""
    emp_data = {
        "employee_id": "TEST_EMP_01",
        "first_name": "Sarah",
        "last_name": "Connor",
        "email": "sarah.connor@diaas.com",
        "phone": "+1 555-0101",
        "department_id": sample_dept_id,
        "designation": "Systems Architect",
        "joining_date": "2026-01-15",
        "role": policy_config.ROLE_EMPLOYEE
    }
    
    ok, emp_id, msg = create_employee(emp_data, admin_user)
    assert ok is True
    assert emp_id is not None
    assert "created successfully" in msg
    
    # 1. Verify employee table entry
    emp = get_employee_by_id(emp_id)
    assert emp is not None
    assert emp["employee_id"] == "TEST_EMP_01"
    assert emp["first_name"] == "Sarah"
    assert emp["employment_status"] == "Active"
    
    # 2. Verify auto-provisioned user login
    user_row = execute_query("SELECT * FROM users WHERE employee_id = ?;", (emp_id,), fetch_one=True)
    assert user_row is not None
    assert user_row["email"] == "sarah.connor@diaas.com"
    assert user_row["role"] == policy_config.ROLE_EMPLOYEE
    assert user_row["is_active"] == 1
    
    # 3. Verify auto-initialized leave balances
    balances = execute_query(
        "SELECT lb.*, lt.code FROM leave_balances lb JOIN leave_types lt ON lb.leave_type_id = lt.id WHERE employee_id = ?;",
        (emp_id,),
        fetch_all=True
    )
    assert len(balances) >= 4
    balance_codes = {b["code"]: b["annual_allocation"] for b in balances}
    assert "CL" in balance_codes and balance_codes["CL"] == 12.0
    assert "SL" in balance_codes and balance_codes["SL"] == 10.0


def test_create_employee_duplicate_validation(admin_user, sample_dept_id):
    """Verify rejection of duplicate employee ID and duplicate email."""
    emp_data_1 = {
        "employee_id": "TEST_DUP_01",
        "first_name": "John",
        "last_name": "Doe",
        "email": "john.dup@diaas.com",
        "department_id": sample_dept_id,
        "designation": "Developer",
        "joining_date": "2026-01-01"
    }
    ok1, _, _ = create_employee(emp_data_1, admin_user)
    assert ok1 is True
    
    # Duplicate ID
    emp_data_2 = {
        "employee_id": "TEST_DUP_01",
        "first_name": "Another",
        "last_name": "User",
        "email": "another@diaas.com",
        "department_id": sample_dept_id,
        "designation": "Developer",
        "joining_date": "2026-01-01"
    }
    ok2, _, msg2 = create_employee(emp_data_2, admin_user)
    assert ok2 is False
    assert "already registered" in msg2
    
    # Duplicate Email
    emp_data_3 = {
        "employee_id": "TEST_DUP_02",
        "first_name": "Another",
        "last_name": "User",
        "email": "john.dup@diaas.com",
        "department_id": sample_dept_id,
        "designation": "Developer",
        "joining_date": "2026-01-01"
    }
    ok3, _, msg3 = create_employee(emp_data_3, admin_user)
    assert ok3 is False
    assert "already in use" in msg3


def test_circular_manager_prevention(admin_user, sample_dept_id):
    """Verify prevention of circular reporting relationships."""
    # Create Manager A
    ok_a, emp_a_id, _ = create_employee({
        "employee_id": "MGR_A",
        "first_name": "Manager",
        "last_name": "Alpha",
        "email": "alpha@diaas.com",
        "department_id": sample_dept_id,
        "designation": "Team Lead",
        "joining_date": "2026-01-01",
        "role": policy_config.ROLE_MANAGER
    }, admin_user)
    
    # Create Employee B reporting to Manager A
    ok_b, emp_b_id, _ = create_employee({
        "employee_id": "EMP_B",
        "first_name": "Worker",
        "last_name": "Beta",
        "email": "beta@diaas.com",
        "department_id": sample_dept_id,
        "designation": "Engineer",
        "joining_date": "2026-01-01",
        "reporting_manager_id": emp_a_id
    }, admin_user)
    
    assert ok_a and ok_b
    
    # Attempt to set Manager A to report to Employee B (Cycle: A -> B -> A)
    is_circular = check_circular_manager(emp_a_id, emp_b_id)
    assert is_circular is True
    
    # Attempt update via service function
    ok_update, msg = update_employee(emp_a_id, {
        "first_name": "Manager",
        "last_name": "Alpha",
        "email": "alpha@diaas.com",
        "department_id": sample_dept_id,
        "designation": "Team Lead",
        "reporting_manager_id": emp_b_id
    }, admin_user)
    assert ok_update is False
    assert "circular reporting hierarchy" in msg.lower()


def test_deactivate_and_reactivate_employee(admin_user, sample_dept_id):
    """Verify deactivation disables user account without deleting records."""
    ok, emp_id, _ = create_employee({
        "employee_id": "DEACT_01",
        "first_name": "Temp",
        "last_name": "Employee",
        "email": "temp.emp@diaas.com",
        "department_id": sample_dept_id,
        "designation": "Intern",
        "joining_date": "2026-01-01"
    }, admin_user)
    
    # Deactivate
    ok_deact, msg_deact = deactivate_employee(emp_id, admin_user)
    assert ok_deact is True
    
    emp = get_employee_by_id(emp_id)
    assert emp["employment_status"] == "Inactive"
    assert emp["account_status"] == "Deactivated"
    assert emp["user_active"] == 0
    
    # Reactivate
    ok_act, msg_act = activate_employee(emp_id, admin_user)
    assert ok_act is True
    
    emp_react = get_employee_by_id(emp_id)
    assert emp_react["employment_status"] == "Active"
    assert emp_react["account_status"] == "Active"
    assert emp_react["user_active"] == 1


def test_excel_export_and_import(admin_user, sample_dept_id):
    """Verify Excel export and subsequent import functionality."""
    # 1. Export
    excel_bytes = export_employees_to_excel()
    assert len(excel_bytes) > 0
    
    # Read with pandas to verify valid workbook
    df = pd.read_excel(io.BytesIO(excel_bytes), sheet_name="Employees")
    assert "Employee ID" in df.columns
    assert "Email" in df.columns
    assert "Department" in df.columns
    # Ensure sensitive authentication fields are NOT present
    assert "Password" not in df.columns
    assert "password_hash" not in df.columns
    
    # 2. Test Import with a fresh record
    import_df = pd.DataFrame([{
        "Employee ID": "IMPORT_01",
        "First Name": "Imported",
        "Last Name": "Person",
        "Email": "imported.person@diaas.com",
        "Phone": "+1 555-0999",
        "Department": "Engineering",
        "Designation": "Security Specialist",
        "Joining Date": "2026-03-01",
        "Employment Status": "Active",
        "Account Status": "Active",
        "System Role": "Employee"
    }])
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        import_df.to_excel(writer, index=False, sheet_name="Employees")
    
    imported_count, errors = import_employees_from_excel(buffer.getvalue(), admin_user)
    assert imported_count == 1
    assert len(errors) == 0
    
    # Verify imported record exists in database
    imported_emp = execute_query("SELECT * FROM employees WHERE employee_id = 'IMPORT_01';", fetch_one=True)
    assert imported_emp is not None
    assert imported_emp["email"] == "imported.person@diaas.com"
