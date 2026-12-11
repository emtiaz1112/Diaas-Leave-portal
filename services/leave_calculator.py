"""
Diaas Leave Management - Leave Calculation Engine
Calculates working days excluding weekends (Saturdays and Sundays) and configured public holidays.
Handles full-day and half-day duration computations.
"""

from datetime import datetime, date, timedelta
from typing import Tuple, List, Dict, Any, Optional
from database.connection import execute_query
from config import policy_config, logger


def get_public_holidays(year: int) -> Dict[str, str]:
    """
    Retrieve configured public holidays for a given year as a dictionary:
    { "YYYY-MM-DD": "Holiday Name" }
    """
    rows = execute_query(
        "SELECT holiday_date, name FROM holidays WHERE financial_year = ? OR strftime('%Y', holiday_date) = ?;",
        (year, str(year)),
        fetch_all=True
    )
    return {row["holiday_date"]: row["name"] for row in rows}


def calculate_leave_duration(
    start_date: date,
    end_date: date,
    is_half_day: bool = False,
    half_day_period: Optional[str] = None
) -> Tuple[float, List[Dict[str, Any]], str]:
    """
    Calculate effective working leave duration between start_date and end_date.
    
    Excludes:
    - Saturdays and Sundays (default corporate weekly off)
    - Configured public holidays from database
    
    Returns:
        (total_days: float, day_breakdown: List[Dict], summary_message: str)
    """
    if start_date > end_date:
        return 0.0, [], "Start date cannot be after end date."

    # Handle Half-Day
    if is_half_day:
        if start_date != end_date:
            return 0.0, [], "Half-day leave must start and end on the same single date."
        
        # Check if the single date is Saturday or Sunday
        # weekday(): Monday is 0, Sunday is 6
        if start_date.weekday() in (5, 6):
            day_name = start_date.strftime("%A")
            return 0.0, [], f"Selected date ({start_date.isoformat()}) is a weekend ({day_name})."
        
        # Check if the single date is a public holiday
        holidays = get_public_holidays(start_date.year)
        date_str = start_date.isoformat()
        if date_str in holidays:
            return 0.0, [], f"Selected date ({date_str}) is a public holiday: {holidays[date_str]}."
        
        period_label = half_day_period or "First Half"
        breakdown = [{
            "date": date_str,
            "day": start_date.strftime("%A"),
            "status": f"Half Day ({period_label})",
            "effective_days": 0.5
        }]
        return 0.5, breakdown, f"Half-day application ({period_label}) - 0.5 Day."

    # Full-Day calculation across date range
    total_effective_days = 0.0
    breakdown = []
    
    # Query public holidays for all covered years
    years_covered = {start_date.year, end_date.year}
    holidays = {}
    for y in years_covered:
        holidays.update(get_public_holidays(y))
        
    curr = start_date
    weekend_count = 0
    holiday_count = 0
    
    while curr <= end_date:
        curr_str = curr.isoformat()
        curr_day_name = curr.strftime("%A")
        
        # Check Weekend (Saturday=5, Sunday=6)
        if curr.weekday() in (5, 6):
            breakdown.append({
                "date": curr_str,
                "day": curr_day_name,
                "status": "Weekly Off (Weekend)",
                "effective_days": 0.0
            })
            weekend_count += 1
        # Check Public Holiday
        elif curr_str in holidays:
            breakdown.append({
                "date": curr_str,
                "day": curr_day_name,
                "status": f"Public Holiday ({holidays[curr_str]})",
                "effective_days": 0.0
            })
            holiday_count += 1
        # Working Day
        else:
            breakdown.append({
                "date": curr_str,
                "day": curr_day_name,
                "status": "Working Day (Deducted)",
                "effective_days": 1.0
            })
            total_effective_days += 1.0
            
        curr += timedelta(days=1)
        
    total_calendar_days = (end_date - start_date).days + 1
    
    if total_effective_days == 0.0:
        summary = (
            f"All {total_calendar_days} selected calendar day(s) fall on weekends ({weekend_count}) "
            f"or public holidays ({holiday_count}). Working leave duration is 0 days."
        )
    else:
        summary = (
            f"Total {total_effective_days} working day(s) "
            f"(Excluded: {weekend_count} weekend days, {holiday_count} public holidays)."
        )
        
    return total_effective_days, breakdown, summary
