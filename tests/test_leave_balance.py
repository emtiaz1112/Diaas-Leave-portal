"""
Phase 7 Verification Tests: Leave Calculation and Balance Engine.
Tests balance formulas, manual adjustments, carry-forward caps, custom allocations, and ledgers.
"""

import pytest
from database.schema import setup_database
from database.connection import execute_query
from services.employee_service import create_employee
from services.balance_service import (
    get_detailed_employee_balances,
    adjust_leave_balance,
    update_annual_allocation,
    execute_year_end_carry_forward,
    get_adjustment_history
)
from config import db_config, policy_config


@pytest.fixture(autouse=True)
def setup_balance_test_db(tmp_path):
    """Isolate database for leave balance tests."""
    test_db = tmp_path / "test_balances.db"
    setup_database(test_db)
    orig_path = db_config.DB_PATH
    object.__setattr__(db_config, "DB_PATH", test_db)
    yield
    object.__setattr__(db_config, "DB_PATH", orig_path)


@pytest.fixture
def test_employee():
    """Create test employee with default balances."""
    admin_user = {"user_id": 1, "username": "admin", "role": policy_config.ROLE_ADMIN}
    dept_id = execute_query("SELECT id FROM departments LIMIT 1;", fetch_one=True)["id"]
    
    ok, emp_id, _ = create_employee({
        "employee_id": "EMP_BAL_01",
        "first_name": "Elena",
        "last_name": "Rostova",
        "email": "elena.rostova@diaas.com",
        "department_id": dept_id,
        "designation": "Data Engineer",
        "joining_date": "2026-01-01"
    }, admin_user)
    
    return {"admin": admin_user, "emp_id": emp_id}


def test_balance_formula_calculation(test_employee):
    """Verify standard formula: Remaining = Opening + Allocation + Adjustments + Carry - Used."""
    emp_id = test_employee["emp_id"]
    balances = get_detailed_employee_balances(emp_id, 2026)
    
    # Casual Leave (CL): 12 default allocation
    cl = next(b for b in balances if b["leave_code"] == "CL")
    assert cl["opening_balance"] == 0.0
    assert cl["annual_allocation"] == 12.0
    assert cl["adjustments"] == 0.0
    assert cl["carried_forward"] == 0.0
    assert cl["used_paid_days"] == 0.0
    assert cl["remaining_balance"] == 12.0


def test_manual_balance_adjustment_credit_and_debit(test_employee):
    """Admin applies +3 days credit, then -1 day debit with mandatory justifications."""
    emp_id = test_employee["emp_id"]
    admin = test_employee["admin"]
    cl_type = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)
    
    # 1. Credit +3.0 days
    ok_credit, msg_credit = adjust_leave_balance(
        emp_id, cl_type["id"], 2026, 3.0, "Overtime weekend comp-off", admin
    )
    assert ok_credit is True
    assert "+3" in msg_credit
    
    # Verify balance is 12 + 3 = 15.0
    bals_after_credit = get_detailed_employee_balances(emp_id, 2026)
    cl_bal_1 = next(b for b in bals_after_credit if b["leave_code"] == "CL")
    assert cl_bal_1["adjustments"] == 3.0
    assert cl_bal_1["remaining_balance"] == 15.0

    # 2. Debit -1.0 days
    ok_debit, msg_debit = adjust_leave_balance(
        emp_id, cl_type["id"], 2026, -1.0, "Correction of duplicate record", admin
    )
    assert ok_debit is True
    assert "-1" in msg_debit

    # Verify balance is 15 - 1 = 14.0
    bals_after_debit = get_detailed_employee_balances(emp_id, 2026)
    cl_bal_2 = next(b for b in bals_after_debit if b["leave_code"] == "CL")
    assert cl_bal_2["adjustments"] == 2.0
    assert cl_bal_2["remaining_balance"] == 14.0

    # 3. Check adjustments ledger
    history = get_adjustment_history(employee_id=emp_id, financial_year=2026)
    assert len(history) == 2
    assert history[0]["adjustment_days"] == -1.0 # Most recent first
    assert history[1]["adjustment_days"] == 3.0


def test_negative_balance_guard(test_employee):
    """Excessive debit causing negative balance is rejected when policy disallows it."""
    emp_id = test_employee["emp_id"]
    admin = test_employee["admin"]
    sl_type = execute_query("SELECT id FROM leave_types WHERE code = 'SL';", fetch_one=True) # 10 days
    
    # Attempt to deduct -20 days
    ok, msg = adjust_leave_balance(
        emp_id, sl_type["id"], 2026, -20.0, "Severe deduction", admin
    )
    assert ok is False
    assert "would be negative" in msg


def test_custom_annual_allocation(test_employee):
    """Admin assigns custom quota (e.g. 20 days instead of 12) for specific employee."""
    emp_id = test_employee["emp_id"]
    admin = test_employee["admin"]
    cl_type = execute_query("SELECT id FROM leave_types WHERE code = 'CL';", fetch_one=True)
    
    ok, msg = update_annual_allocation(emp_id, cl_type["id"], 2026, 20.0, admin, reason="Senior tier entitlement")
    assert ok is True
    
    bals = get_detailed_employee_balances(emp_id, 2026)
    cl_bal = next(b for b in bals if b["leave_code"] == "CL")
    assert cl_bal["annual_allocation"] == 20.0
    assert cl_bal["remaining_balance"] == 20.0


def test_year_end_carry_forward_with_max_cap(test_employee):
    """
    Earned Leave (EL, 15 days) has carry forward enabled with max cap of 10 days.
    If unused is 15 days, only 10 days should carry forward to target year.
    Casual Leave (CL, 12 days) has carry forward disabled -> 0 days carry forward.
    """
    admin = test_employee["admin"]
    
    # Run carry forward from 2026 to 2027
    count, logs = execute_year_end_carry_forward(2026, 2027, admin)
    assert count >= 1
    
    bals_2027 = get_detailed_employee_balances(test_employee["emp_id"], 2027)
    
    # EL should carry forward 10 days (capped)
    el_2027 = next(b for b in bals_2027 if b["leave_code"] == "EL")
    assert el_2027["carried_forward"] == 10.0
    assert el_2027["remaining_balance"] == 10.0 + el_2027["annual_allocation"]
    
    # CL has is_carry_forward = 0, so carried_forward = 0
    cl_2027 = next(b for b in bals_2027 if b["leave_code"] == "CL")
    assert cl_2027["carried_forward"] == 0.0


def test_prorated_allocation_on_joining_date():
    from services.balance_service import calculate_prorated_allocation

    # Joining in April -> 9 months remaining (Apr..Dec) => 9 PL and 9 CL
    assert calculate_prorated_allocation("PL", 12.0, "2026-04-13", 2026) == 9.0
    assert calculate_prorated_allocation("CL", 12.0, "2026-04-13", 2026) == 9.0

    # Joining in January -> 12; December -> 1; prior year -> 12; future year -> 0
    assert calculate_prorated_allocation("PL", 12.0, "2026-01-05", 2026) == 12.0
    assert calculate_prorated_allocation("CL", 12.0, "2026-12-01", 2026) == 1.0
    assert calculate_prorated_allocation("PL", 12.0, "2023-02-01", 2026) == 12.0
    assert calculate_prorated_allocation("CL", 12.0, "2027-01-01", 2026) == 0.0

    # Non-monthly leave types keep default_days
    assert calculate_prorated_allocation("EL", 14.0, "2026-04-13", 2026) == 14.0
