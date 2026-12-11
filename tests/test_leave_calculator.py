"""
Phase 5 Verification Tests: Leave Calculator (Working Days, Weekends, Holidays, Half-Days).
"""

import pytest
from datetime import date
from database.schema import setup_database
from database.connection import execute_query
from services.leave_calculator import calculate_leave_duration, get_public_holidays
from config import db_config


@pytest.fixture(autouse=True)
def setup_calc_test_db(tmp_path):
    """Isolate database for leave calculation tests."""
    test_db = tmp_path / "test_calc.db"
    setup_database(test_db)
    orig_path = db_config.DB_PATH
    object.__setattr__(db_config, "DB_PATH", test_db)
    yield
    object.__setattr__(db_config, "DB_PATH", orig_path)


def test_standard_workweek_calculation():
    """Monday to Friday: 5 working days."""
    # 2026-06-01 is Monday, 2026-06-05 is Friday
    start = date(2026, 6, 1)
    end = date(2026, 6, 5)
    days, breakdown, msg = calculate_leave_duration(start, end)
    assert days == 5.0
    assert len(breakdown) == 5
    assert all(b["effective_days"] == 1.0 for b in breakdown)


def test_single_day_full_leave_calculation():
    """Single full-day leave where start_date == end_date on a weekday yields exactly 1.0 day."""
    start = date(2026, 6, 2)  # Tuesday
    end = date(2026, 6, 2)
    days, breakdown, msg = calculate_leave_duration(start, end, is_half_day=False)
    assert days == 1.0
    assert len(breakdown) == 1
    assert breakdown[0]["date"] == "2026-06-02"
    assert breakdown[0]["day"] == "Tuesday"
    assert breakdown[0]["effective_days"] == 1.0
    assert "Total 1.0 working day(s)" in msg


def test_weekend_exclusion():
    """Friday to Monday spanning weekend: only 2 working days."""
    # 2026-06-05 (Friday) to 2026-06-08 (Monday)
    start = date(2026, 6, 5)
    end = date(2026, 6, 8)
    days, breakdown, msg = calculate_leave_duration(start, end)
    assert days == 2.0
    assert len(breakdown) == 4
    # Saturday and Sunday must have effective_days = 0.0
    weekend_days = [b for b in breakdown if "Weekend" in b["status"]]
    assert len(weekend_days) == 2
    assert all(w["effective_days"] == 0.0 for w in weekend_days)


def test_public_holiday_exclusion():
    """Configured public holiday falling on a weekday must be excluded."""
    # Add a public holiday on Wednesday, 2026-06-03
    execute_query(
        "INSERT INTO holidays (name, holiday_date, financial_year) VALUES ('Test Midweek Holiday', '2026-06-03', 2026);",
        commit=True
    )
    
    start = date(2026, 6, 1) # Monday
    end = date(2026, 6, 5)   # Friday
    days, breakdown, msg = calculate_leave_duration(start, end)
    # 5 calendar days - 1 public holiday = 4 working days
    assert days == 4.0
    holiday_entries = [b for b in breakdown if "Public Holiday" in b["status"]]
    assert len(holiday_entries) == 1
    assert holiday_entries[0]["date"] == "2026-06-03"
    assert holiday_entries[0]["effective_days"] == 0.0


def test_half_day_calculation():
    """Half-day leave on a working day returns 0.5."""
    start = date(2026, 6, 1) # Monday
    days, breakdown, msg = calculate_leave_duration(start, start, is_half_day=True, half_day_period="First Half")
    assert days == 0.5
    assert len(breakdown) == 1
    assert breakdown[0]["effective_days"] == 0.5
    assert "Half Day" in breakdown[0]["status"]


def test_half_day_on_weekend_rejected():
    """Half-day on a Saturday/Sunday returns 0.0 with an explanation."""
    start = date(2026, 6, 6) # Saturday
    days, breakdown, msg = calculate_leave_duration(start, start, is_half_day=True)
    assert days == 0.0
    assert "weekend" in msg.lower()


def test_invalid_date_range():
    """Start date after end date returns 0.0."""
    start = date(2026, 6, 10)
    end = date(2026, 6, 5)
    days, breakdown, msg = calculate_leave_duration(start, end)
    assert days == 0.0
    assert "cannot be after" in msg.lower()
