"""
Phase 9 Verification Tests: Dashboards & Interactive Leave Calendar.
Tests role-specific dashboard metrics, Plotly aggregation logic,
calendar date-range queries, and role-based calendar scoping.
"""

import pytest
from datetime import date, timedelta
from database.schema import setup_database
from database.connection import execute_query
from services.employee_service import create_employee
from services.leave_service import submit_leave_application
from services.approval_service import approve_leave_application
from services.holiday_service import add_holiday
from services.balance_service import get_detailed_employee_balances
from config import db_config, policy_config


@pytest.fixture(autouse=True)
def setup_dashboard_test_db(tmp_path):
    """Isolate database for dashboard and calendar tests."""
    test_db = tmp_path / "test_dash_cal.db"
    setup_database(test_db)
    orig_path = db_config.DB_PATH
    object.__setattr__(db_config, "DB_PATH", test_db)
    yield
    object.__setattr__(db_config, "DB_PATH", orig_path)


@pytest.fixture
def admin_user():
    return {"user_id": 1, "username": "admin", "role": policy_config.ROLE_ADMIN}


@pytest.fixture
def setup_org(admin_user):
    """Set up departments, manager, employees, and leaves for dashboard tests."""
    dept_id = execute_query("SELECT id FROM departments LIMIT 1;", fetch_one=True)["id"]

    # 1. Create Manager Employee
    mgr_data = {
        "employee_id": "MGR001",
        "first_name": "Sarah",
        "last_name": "Connor",
        "email": "sarah@company.com",
        "phone": "555-0101",
        "department_id": dept_id,
        "designation": "Engineering Manager",
        "joining_date": "2026-01-01",
        "reporting_manager_id": None,
        "date_of_birth": "1985-05-15",
        "username": "sarah_mgr",
        "role": policy_config.ROLE_MANAGER
    }
    ok, mgr_id, msg = create_employee(mgr_data, admin_user)
    assert ok is True

    # Get Manager's user_id
    mgr_user_row = execute_query("SELECT id FROM users WHERE employee_id = ?;", (mgr_id,), fetch_one=True)
    mgr_user = {
        "user_id": mgr_user_row["id"],
        "employee_id": mgr_id,
        "username": "sarah_mgr",
        "role": policy_config.ROLE_MANAGER
    }

    # 2. Create Employee 1 reporting to Sarah
    emp1_data = {
        "employee_id": "EMP101",
        "first_name": "John",
        "last_name": "Reese",
        "email": "john@company.com",
        "phone": "555-0102",
        "department_id": dept_id,
        "designation": "DevOps Engineer",
        "joining_date": "2026-01-01",
        "reporting_manager_id": mgr_id,
        "date_of_birth": "1990-06-20",
        "username": "john_reese",
        "role": policy_config.ROLE_EMPLOYEE
    }
    ok, emp1_id, msg = create_employee(emp1_data, admin_user)
    assert ok is True

    emp1_user_row = execute_query("SELECT id FROM users WHERE employee_id = ?;", (emp1_id,), fetch_one=True)
    emp1_user = {
        "user_id": emp1_user_row["id"],
        "employee_id": emp1_id,
        "username": "john_reese",
        "role": policy_config.ROLE_EMPLOYEE
    }

    # 3. Create Employee 2 in Marketing (reporting to none)
    dept_mkt = execute_query("SELECT id FROM departments WHERE name = 'Marketing';", fetch_one=True)
    mkt_dept_id = dept_mkt["id"] if dept_mkt else dept_id

    emp2_data = {
        "employee_id": "EMP201",
        "first_name": "Elena",
        "last_name": "Fisher",
        "email": "elena@company.com",
        "phone": "555-0103",
        "department_id": mkt_dept_id,
        "designation": "Content Specialist",
        "joining_date": "2026-01-01",
        "reporting_manager_id": None,
        "date_of_birth": "1992-08-11",
        "username": "elena_f",
        "role": policy_config.ROLE_EMPLOYEE
    }
    ok, emp2_id, msg = create_employee(emp2_data, admin_user)
    assert ok is True

    emp2_user_row = execute_query("SELECT id FROM users WHERE employee_id = ?;", (emp2_id,), fetch_one=True)
    emp2_user = {
        "user_id": emp2_user_row["id"],
        "employee_id": emp2_id,
        "username": "elena_f",
        "role": policy_config.ROLE_EMPLOYEE
    }

    # 4. Add a holiday for the test period
    add_holiday("Mid-Year Festival", "2026-06-15", 2026, False, admin_user)

    return {
        "mgr_id": mgr_id,
        "mgr_user": mgr_user,
        "emp1_id": emp1_id,
        "emp1_user": emp1_user,
        "emp2_id": emp2_id,
        "emp2_user": emp2_user,
        "dept_id": dept_id
    }


def test_admin_dashboard_metrics_aggregation(admin_user, setup_org):
    """Verify administrator dashboard metrics: employee counts, leave applications, statuses."""
    org = setup_org
    emp1_id = org["emp1_id"]
    emp1_user = org["emp1_user"]
    emp2_id = org["emp2_id"]
    emp2_user = org["emp2_user"]

    # Total employees in system (3 created)
    total_emps = execute_query("SELECT COUNT(*) AS c FROM employees;", fetch_one=True)["c"]
    assert total_emps == 3

    # Submit leave for EMP1 (Casual Leave, 2 days: 2026-06-01 to 2026-06-02)
    cl_type = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]
    ok, app1_no, msg = submit_leave_application({
        "employee_id": emp1_id,
        "leave_type_id": cl_type,
        "start_date": "2026-06-01",
        "end_date": "2026-06-02",
        "is_half_day": False,
        "reason": "Family vacation"
    }, emp1_user)
    assert ok is True

    app1_row = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app1_no,), fetch_one=True)

    # Approve app1
    ok_app, msg_app = approve_leave_application(app1_row["id"], org["mgr_user"], comments="Approved by manager")
    assert ok_app is True

    # Submit leave for EMP2 (Sick Leave, 1 day: 2026-06-10 to 2026-06-10) - leave it Pending
    sl_type = execute_query("SELECT id FROM leave_types WHERE code = 'SL';", fetch_one=True)["id"]
    ok2, app2_no, msg2 = submit_leave_application({
        "employee_id": emp2_id,
        "leave_type_id": sl_type,
        "start_date": "2026-06-10",
        "end_date": "2026-06-10",
        "is_half_day": False,
        "reason": "Doctor appointment"
    }, emp2_user)
    assert ok2 is True

    # Verify counts
    pending_apps = execute_query("SELECT COUNT(*) AS c FROM leave_applications WHERE status = 'Pending';", fetch_one=True)["c"]
    approved_apps = execute_query("SELECT COUNT(*) AS c FROM leave_applications WHERE status = 'Approved';", fetch_one=True)["c"]
    assert pending_apps == 1
    assert approved_apps == 1

    # Verify department-wise breakdown
    dept_stats = execute_query("""
        SELECT d.name AS department, COALESCE(SUM(la.total_days), 0.0) AS total_days
        FROM departments d
        LEFT JOIN employees e ON d.id = e.department_id
        LEFT JOIN leave_applications la ON e.id = la.employee_id AND la.status = 'Approved'
        GROUP BY d.name
        ORDER BY total_days DESC;
    """, fetch_all=True)
    eng_stat = next(d for d in dept_stats if d["department"] == "Engineering")
    assert eng_stat["total_days"] == 2.0


def test_manager_dashboard_metrics(setup_org):
    """Verify manager dashboard metrics: direct reports, pending approvals for their team."""
    org = setup_org
    mgr_id = org["mgr_id"]
    mgr_user = org["mgr_user"]
    emp1_id = org["emp1_id"]
    emp1_user = org["emp1_user"]
    emp2_id = org["emp2_id"]
    emp2_user = org["emp2_user"]

    # Manager has 1 direct report (EMP1)
    team_count = execute_query(
        "SELECT COUNT(*) AS c FROM employees WHERE reporting_manager_id = ? AND employment_status = 'Active';",
        (mgr_id,),
        fetch_one=True
    )["c"]
    assert team_count == 1

    # EMP1 submits a request (Mon-Tue 2026-07-06 to 2026-07-07)
    cl_type = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]
    ok, app1_no, msg = submit_leave_application({
        "employee_id": emp1_id,
        "leave_type_id": cl_type,
        "start_date": "2026-07-06",
        "end_date": "2026-07-07",
        "is_half_day": False,
        "reason": "Personal work"
    }, emp1_user)
    assert ok is True

    # Pending approvals for Manager's team
    pending_approvals = execute_query("""
        SELECT COUNT(*) AS c
        FROM leave_applications la
        JOIN employees e ON la.employee_id = e.id
        WHERE la.status = 'Pending' AND e.reporting_manager_id = ?;
    """, (mgr_id,), fetch_one=True)["c"]
    assert pending_approvals == 1

    # EMP2 (in Marketing, not reporting to Sarah) submits a request
    ok2, app2_no, msg2 = submit_leave_application({
        "employee_id": emp2_id,
        "leave_type_id": cl_type,
        "start_date": "2026-07-08",
        "end_date": "2026-07-09",
        "is_half_day": False,
        "reason": "Travel"
    }, emp2_user)
    assert ok2 is True

    # Manager's pending count must still be 1 (EMP2 is not on Sarah's team)
    pending_approvals_after = execute_query("""
        SELECT COUNT(*) AS c
        FROM leave_applications la
        JOIN employees e ON la.employee_id = e.id
        WHERE la.status = 'Pending' AND e.reporting_manager_id = ?;
    """, (mgr_id,), fetch_one=True)["c"]
    assert pending_approvals_after == 1


def test_employee_dashboard_personal_metrics(setup_org):
    """Verify employee dashboard metrics: remaining quota, used days, pending days, and recent history."""
    org = setup_org
    emp1_id = org["emp1_id"]
    emp1_user = org["emp1_user"]

    # Check initial balances
    balances = get_detailed_employee_balances(emp1_id, 2026)
    total_remaining_initial = sum(b["remaining_balance"] for b in balances if b["is_paid"])
    # By default in seeds: CL=12, SL=10, EL=15 => 37 total paid days
    assert total_remaining_initial == 37.0

    # Submit 3 days of Earned Leave (2026-08-03 to 2026-08-05: Mon, Tue, Wed)
    el_type = execute_query("SELECT id FROM leave_types WHERE code = 'EL';", fetch_one=True)["id"]
    ok, app_no, msg = submit_leave_application({
        "employee_id": emp1_id,
        "leave_type_id": el_type,
        "start_date": "2026-08-03",
        "end_date": "2026-08-05",
        "is_half_day": False,
        "reason": "Annual trip"
    }, emp1_user)
    assert ok is True

    # While pending: pending_days=3, used_paid_days=0, remaining_balance=37
    balances_pending = get_detailed_employee_balances(emp1_id, 2026)
    total_pending = sum(b["pending_days"] for b in balances_pending)
    total_used = sum(b["used_paid_days"] for b in balances_pending if b["is_paid"])
    assert total_pending == 3.0
    assert total_used == 0.0

    # Approve the leave
    app_row = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app_no,), fetch_one=True)
    approve_leave_application(app_row["id"], org["mgr_user"], comments="Approved")

    # After approval: pending_days=0, used_paid_days=3, remaining_balance=34
    balances_approved = get_detailed_employee_balances(emp1_id, 2026)
    total_pending_after = sum(b["pending_days"] for b in balances_approved)
    total_used_after = sum(b["used_paid_days"] for b in balances_approved if b["is_paid"])
    total_remaining_after = sum(b["remaining_balance"] for b in balances_approved if b["is_paid"])

    assert total_pending_after == 0.0
    assert total_used_after == 3.0
    assert total_remaining_after == 34.0


def test_leave_calendar_query_and_scoping(admin_user, setup_org):
    """Verify calendar queries, month boundaries, and role-based scoping."""
    org = setup_org
    emp1_id = org["emp1_id"]
    emp1_user = org["emp1_user"]
    emp2_id = org["emp2_id"]
    emp2_user = org["emp2_user"]
    mgr_user = org["mgr_user"]

    cl_type = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)["id"]

    # 1. EMP1 submits leave for June 2026 (2026-06-01 to 2026-06-03, Approved)
    ok1, app1_no, _ = submit_leave_application({
        "employee_id": emp1_id,
        "leave_type_id": cl_type,
        "start_date": "2026-06-01",
        "end_date": "2026-06-03",
        "is_half_day": False,
        "reason": "Rest"
    }, emp1_user)
    assert ok1 is True
    app1_row = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app1_no,), fetch_one=True)
    approve_leave_application(app1_row["id"], mgr_user, comments="Approved")

    # 2. EMP2 submits leave for June 2026 (2026-06-22 to 2026-06-23, Pending)
    ok2, app2_no, _ = submit_leave_application({
        "employee_id": emp2_id,
        "leave_type_id": cl_type,
        "start_date": "2026-06-22",
        "end_date": "2026-06-23",
        "is_half_day": False,
        "reason": "Family"
    }, emp2_user)
    assert ok2 is True
    app2_row = execute_query("SELECT id FROM leave_applications WHERE application_no = ?;", (app2_no,), fetch_one=True)

    # Base query for June 2026 (2026-06-01 to 2026-06-30)
    month_start = "2026-06-01"
    month_end = "2026-06-30"

    base_sql = """
        SELECT la.id, la.status, la.employee_id
        FROM leave_applications la
        JOIN employees e ON la.employee_id = e.id
        WHERE la.status IN ('Approved', 'Pending')
          AND la.start_date <= ? AND la.end_date >= ?
    """

    # A. Administrator sees BOTH leaves (Approved + Pending from all departments)
    admin_records = execute_query(base_sql, (month_end, month_start), fetch_all=True)
    assert len(admin_records) == 2

    # B. Manager (Sarah) sees EMP1's Approved leave and EMP1's pending (if any).
    # But for EMP2 (who does NOT report to Sarah), Sarah sees only Approved leaves, NOT EMP2's Pending leave!
    mgr_sql = base_sql + " AND (la.status = 'Approved' OR e.reporting_manager_id = ? OR la.employee_id = ?)"
    mgr_records = execute_query(mgr_sql, (month_end, month_start, org["mgr_id"], org["mgr_id"]), fetch_all=True)
    # Manager should see EMP1's Approved leave, but EMP2's Pending leave is NOT visible
    assert len(mgr_records) == 1
    assert mgr_records[0]["id"] == app1_row["id"]

    # C. Employee 1 (EMP1) sees EMP1's own leaves (Approved or Pending) plus all other Approved leaves.
    # EMP1 must NOT see EMP2's Pending leave!
    emp1_sql = base_sql + " AND (la.status = 'Approved' OR la.employee_id = ?)"
    emp1_records = execute_query(emp1_sql, (month_end, month_start, emp1_id), fetch_all=True)
    assert len(emp1_records) == 1
    assert emp1_records[0]["id"] == app1_row["id"]

    # D. Employee 2 (EMP2) sees EMP1's Approved leave AND EMP2's own Pending leave!
    emp2_records = execute_query(emp1_sql, (month_end, month_start, emp2_id), fetch_all=True)
    assert len(emp2_records) == 2


def test_leave_calendar_holiday_inclusion(admin_user, setup_org):
    """Verify that public holidays falling within the selected month are retrieved correctly."""
    # Query holidays for June 2026
    holidays_june = execute_query("""
        SELECT name, holiday_date 
        FROM holidays 
        WHERE holiday_date BETWEEN '2026-06-01' AND '2026-06-30'
        ORDER BY holiday_date ASC;
    """, fetch_all=True)
    assert len(holidays_june) == 1
    assert holidays_june[0]["name"] == "Mid-Year Festival"
    assert holidays_june[0]["holiday_date"] == "2026-06-15"
