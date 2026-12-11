"""
Phase 8 Verification Tests: Holiday Management, Weekend/Holiday Exclusions, Excel Integration.
"""

import io
import pytest
import pandas as pd
from datetime import date
from database.schema import setup_database
from database.connection import execute_query
from services.holiday_service import (
    list_holidays,
    get_holiday_by_id,
    add_holiday,
    update_holiday,
    delete_holiday,
    export_holidays_to_excel,
    import_holidays_from_excel,
    seed_standard_holidays
)
from services.leave_calculator import calculate_leave_duration
from config import db_config, policy_config


@pytest.fixture(autouse=True)
def setup_holiday_test_db(tmp_path):
    """Isolate database for holiday tests."""
    test_db = tmp_path / "test_holidays.db"
    setup_database(test_db)
    orig_path = db_config.DB_PATH
    object.__setattr__(db_config, "DB_PATH", test_db)
    yield
    object.__setattr__(db_config, "DB_PATH", orig_path)


@pytest.fixture
def admin_user():
    return {"user_id": 1, "username": "admin", "role": policy_config.ROLE_ADMIN}


def test_add_holiday_success_and_duplicate_prevention(admin_user):
    """Admin adds a holiday and system blocks duplicate date."""
    ok, msg = add_holiday("Founders Day", "2026-08-14", 2026, False, admin_user)
    assert ok is True
    assert "added successfully" in msg
    
    # Verify in list
    hols = list_holidays(2026)
    f_day = next(h for h in hols if h["holiday_date"] == "2026-08-14")
    assert f_day["name"] == "Founders Day"
    assert f_day["day_of_week"] == "Friday"
    
    # Duplicate on same date must be rejected
    ok_dup, msg_dup = add_holiday("Another Event", "2026-08-14", 2026, True, admin_user)
    assert ok_dup is False
    assert "already exists" in msg_dup


def test_update_and_delete_holiday(admin_user):
    """Verify holiday modification and deletion."""
    _, _ = add_holiday("Temp Holiday", "2026-09-15", 2026, False, admin_user)
    h_rec = execute_query("SELECT id FROM holidays WHERE holiday_date = '2026-09-15';", fetch_one=True)
    
    # Update
    ok_upd, _ = update_holiday(h_rec["id"], "Renamed Holiday", "2026-09-15", 2026, True, admin_user)
    assert ok_upd is True
    updated = get_holiday_by_id(h_rec["id"])
    assert updated["name"] == "Renamed Holiday"
    assert updated["is_optional"] == 1
    
    # Delete
    ok_del, msg_del = delete_holiday(h_rec["id"], admin_user)
    assert ok_del is True
    assert "has been deleted" in msg_del
    assert get_holiday_by_id(h_rec["id"]) is None


def test_seed_standard_holidays(admin_user):
    """Standard corporate holiday templates seed 12 holidays."""
    added_count, logs = seed_standard_holidays(2026, admin_user)
    assert added_count == 12
    
    hols = list_holidays(2026)
    assert len(hols) == 12
    hol_names = [h["name"] for h in hols]
    assert "New Year's Day" in hol_names
    assert "Thanksgiving Day" in hol_names
    assert "Christmas Day" in hol_names


def test_excel_export_and_import_holidays(admin_user):
    """Verify Excel holiday export and subsequent bulk import."""
    # Seed
    seed_standard_holidays(2026, admin_user)
    
    # Export
    excel_bytes = export_holidays_to_excel(2026)
    assert len(excel_bytes) > 0
    df = pd.read_excel(io.BytesIO(excel_bytes), sheet_name="Holidays")
    assert "Holiday Name" in df.columns
    assert "Date (YYYY-MM-DD)" in df.columns
    assert len(df) == 12
    
    # Test Import with a new holiday
    import_df = pd.DataFrame([{
        "Holiday Name": "Company Anniversary",
        "Date (YYYY-MM-DD)": "2026-10-20",
        "Optional / Floater": "No"
    }])
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        import_df.to_excel(writer, index=False, sheet_name="Holidays")
        
    imp_count, errors = import_holidays_from_excel(buffer.getvalue(), admin_user)
    assert imp_count == 1
    assert len(errors) == 0
    
    imported = execute_query("SELECT * FROM holidays WHERE holiday_date = '2026-10-20';", fetch_one=True)
    assert imported is not None
    assert imported["name"] == "Company Anniversary"


def test_holiday_live_exclusion_in_leave_calculator(admin_user):
    """Adding a holiday immediately reduces leave calculation duration."""
    start = date(2026, 6, 8)  # Monday
    end = date(2026, 6, 12)   # Friday
    
    # Initially: 5 working days
    days_before, _, _ = calculate_leave_duration(start, end)
    assert days_before == 5.0
    
    # Add public holiday on Wednesday, 2026-06-10
    add_holiday("Midweek Festival", "2026-06-10", 2026, False, admin_user)
    
    # After holiday added: 4 working days
    days_after, breakdown, msg = calculate_leave_duration(start, end)
    assert days_after == 4.0
    assert any("Public Holiday (Midweek Festival)" in b["status"] for b in breakdown)
    
    # Delete the holiday: returns back to 5 working days
    h_id = execute_query("SELECT id FROM holidays WHERE holiday_date = '2026-06-10';", fetch_one=True)["id"]
    delete_holiday(h_id, admin_user)
    days_restored, _, _ = calculate_leave_duration(start, end)
    assert days_restored == 5.0
