"""
Diaas Leave Management - Holiday Management Service
Provides CRUD operations, Excel import/export, and calendar integration
for corporate weekly off days and public holidays.
"""

import io
from datetime import datetime, date
from typing import List, Dict, Any, Optional, Tuple
import pandas as pd
import openpyxl
from database.connection import get_db_connection, execute_query
from services.auth_service import is_admin, log_audit_event
from config import logger


def list_holidays(financial_year: Optional[int] = None) -> List[Dict[str, Any]]:
    """
    Retrieve configured public holidays, optionally filtered by year.
    Ordered chronologically.
    """
    query = """
        SELECT id, name, holiday_date, financial_year, is_optional, created_at
        FROM holidays
    """
    params = []
    if financial_year:
        query += " WHERE financial_year = ? OR strftime('%Y', holiday_date) = ?"
        params.extend([financial_year, str(financial_year)])
        
    query += " ORDER BY holiday_date ASC;"
    rows = execute_query(query, tuple(params), fetch_all=True)

    # Attach day of week for convenience
    for r in rows:
        try:
            d = datetime.strptime(r["holiday_date"], "%Y-%m-%d").date()
            r["day_of_week"] = d.strftime("%A")
        except Exception:
            r["day_of_week"] = ""

    return rows


def get_holiday_by_id(holiday_id: int) -> Optional[Dict[str, Any]]:
    """Retrieve details of a single holiday."""
    return execute_query("SELECT * FROM holidays WHERE id = ?;", (holiday_id,), fetch_one=True)


def add_holiday(
    name: str,
    holiday_date: str,
    financial_year: int,
    is_optional: bool,
    admin_user: Dict[str, Any]
) -> Tuple[bool, str]:
    """
    Add a new public holiday.
    """
    if not is_admin(admin_user):
        return False, "Unauthorized: Only Administrators can configure public holidays."

    name_clean = name.strip()
    if not name_clean:
        return False, "Holiday name cannot be blank."

    try:
        date_obj = datetime.strptime(holiday_date, "%Y-%m-%d").date()
    except Exception:
        return False, "Invalid date format. Expected YYYY-MM-DD."

    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        # Check duplicate date
        cursor.execute("SELECT id, name FROM holidays WHERE holiday_date = ?;", (holiday_date,))
        existing = cursor.fetchone()
        if existing:
            return False, f"A holiday on {holiday_date} already exists ('{existing['name']}')."

        cursor.execute(
            """INSERT INTO holidays (name, holiday_date, financial_year, is_optional)
               VALUES (?, ?, ?, ?);""",
            (name_clean, holiday_date, financial_year, 1 if is_optional else 0)
        )
        h_id = cursor.lastrowid

        log_audit_event(
            admin_user.get("user_id"), admin_user.get("username", "admin"),
            "HOLIDAY_CREATE", "Holiday", str(h_id),
            new_state=f"{name_clean} ({holiday_date})", conn=conn
        )
        return True, f"Public holiday '{name_clean}' ({holiday_date}) added successfully."


def update_holiday(
    holiday_id: int,
    name: str,
    holiday_date: str,
    financial_year: int,
    is_optional: bool,
    admin_user: Dict[str, Any]
) -> Tuple[bool, str]:
    """
    Update an existing public holiday.
    """
    if not is_admin(admin_user):
        return False, "Unauthorized: Only Administrators can update public holidays."

    name_clean = name.strip()
    if not name_clean:
        return False, "Holiday name cannot be blank."

    try:
        date_obj = datetime.strptime(holiday_date, "%Y-%m-%d").date()
    except Exception:
        return False, "Invalid date format. Expected YYYY-MM-DD."

    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM holidays WHERE id = ?;", (holiday_id,))
        old = cursor.fetchone()
        if not old:
            return False, "Holiday record not found."

        # Check date uniqueness excluding self
        cursor.execute("SELECT id, name FROM holidays WHERE holiday_date = ? AND id != ?;", (holiday_date, holiday_id))
        if cursor.fetchone():
            return False, f"Another holiday is already registered on {holiday_date}."

        cursor.execute(
            """UPDATE holidays 
               SET name = ?, holiday_date = ?, financial_year = ?, is_optional = ?
               WHERE id = ?;""",
            (name_clean, holiday_date, financial_year, 1 if is_optional else 0, holiday_id)
        )

        log_audit_event(
            admin_user.get("user_id"), admin_user.get("username", "admin"),
            "HOLIDAY_UPDATE", "Holiday", str(holiday_id),
            previous_state=f"{old['name']} ({old['holiday_date']})",
            new_state=f"{name_clean} ({holiday_date})", conn=conn
        )
        return True, f"Holiday updated to '{name_clean}' ({holiday_date})."


def delete_holiday(holiday_id: int, admin_user: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Delete a public holiday.
    """
    if not is_admin(admin_user):
        return False, "Unauthorized: Only Administrators can delete holidays."

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM holidays WHERE id = ?;", (holiday_id,))
        h = cursor.fetchone()
        if not h:
            return False, "Holiday record not found."

        cursor.execute("DELETE FROM holidays WHERE id = ?;", (holiday_id,))
        
        log_audit_event(
            admin_user.get("user_id"), admin_user.get("username", "admin"),
            "HOLIDAY_DELETE", "Holiday", str(holiday_id),
            previous_state=f"{h['name']} ({h['holiday_date']})", conn=conn
        )
        return True, f"Holiday '{h['name']}' ({h['holiday_date']}) has been deleted."


def seed_standard_holidays(financial_year: int, admin_user: Dict[str, Any]) -> Tuple[int, List[str]]:
    """
    Seed standard corporate holidays for the given financial/calendar year.
    """
    standard_list = [
        ("New Year's Day", f"{financial_year}-01-01", False),
        ("Martin Luther King Jr. Day", f"{financial_year}-01-19", False),
        ("Presidents' Day", f"{financial_year}-02-16", False),
        ("Memorial Day", f"{financial_year}-05-25", False),
        ("Juneteenth", f"{financial_year}-06-19", False),
        ("Independence Day", f"{financial_year}-07-04", False),
        ("Labor Day", f"{financial_year}-09-07", False),
        ("Thanksgiving Day", f"{financial_year}-11-26", False),
        ("Day After Thanksgiving", f"{financial_year}-11-27", True),
        ("Christmas Eve", f"{financial_year}-12-24", True),
        ("Christmas Day", f"{financial_year}-12-25", False),
        ("New Year's Eve", f"{financial_year}-12-31", True),
    ]

    added_count = 0
    logs = []
    for name, h_date, is_opt in standard_list:
        ok, msg = add_holiday(name, h_date, financial_year, is_opt, admin_user)
        if ok:
            added_count += 1
            logs.append(f"Added {name} on {h_date}")
        else:
            logs.append(f"Skipped {name} ({h_date}): {msg}")

    return added_count, logs


def export_holidays_to_excel(financial_year: Optional[int] = None) -> bytes:
    """
    Export holidays to styled Excel spreadsheet.
    """
    holidays = list_holidays(financial_year)
    rows = []
    for h in holidays:
        rows.append({
            "Holiday Name": h["name"],
            "Date (YYYY-MM-DD)": h["holiday_date"],
            "Day of Week": h["day_of_week"],
            "Financial Year": h["financial_year"],
            "Optional / Floater": "Yes" if h["is_optional"] else "No"
        })
    df = pd.DataFrame(rows)

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Holidays")
        ws = writer.sheets["Holidays"]
        for col in ws.columns:
            max_len = max(len(str(cell.value or "")) for cell in col)
            col_letter = openpyxl.utils.get_column_letter(col[0].column)
            ws.column_dimensions[col_letter].width = max(max_len + 4, 14)
            
    return output.getvalue()


def import_holidays_from_excel(file_bytes: bytes, admin_user: Dict[str, Any]) -> Tuple[int, List[str]]:
    """
    Import holidays from an uploaded Excel workbook with pre-validation.
    """
    if not is_admin(admin_user):
        return 0, ["Unauthorized: Only Administrators can import holidays."]

    from services.backup_service import create_database_backup
    create_database_backup(reason="pre_holiday_import", current_user=admin_user)

    try:
        df = pd.read_excel(io.BytesIO(file_bytes))
    except Exception as e:
        return 0, [f"Failed to read Excel workbook: {str(e)}"]

    # Normalize column names
    col_map = {str(c).strip().lower(): c for c in df.columns}
    name_col = col_map.get("holiday name") or col_map.get("name")
    date_col = col_map.get("date (yyyy-mm-dd)") or col_map.get("date") or col_map.get("holiday date")

    if not name_col or not date_col:
        return 0, ["Excel sheet must contain at least 'Holiday Name' and 'Date' columns."]

    imported_count = 0
    errors = []

    for idx, row in df.iterrows():
        row_num = idx + 2
        name = str(row[name_col]).strip()
        raw_date = row[date_col]

        if not name or pd.isna(name) or pd.isna(raw_date):
            errors.append(f"Row {row_num}: Holiday name and date are required.")
            continue

        if isinstance(raw_date, (datetime, date)):
            date_str = raw_date.strftime("%Y-%m-%d")
        else:
            try:
                date_str = pd.to_datetime(raw_date).strftime("%Y-%m-%d")
            except Exception:
                errors.append(f"Row {row_num}: Invalid date format for '{raw_date}'.")
                continue

        year = int(date_str[:4])
        is_opt = False
        opt_col = col_map.get("optional / floater") or col_map.get("optional")
        if opt_col and pd.notna(row.get(opt_col)):
            val = str(row[opt_col]).strip().lower()
            is_opt = val in ("yes", "true", "1", "y")

        ok, msg = add_holiday(name, date_str, year, is_opt, admin_user)
        if ok:
            imported_count += 1
        else:
            errors.append(f"Row {row_num} ({date_str}): {msg}")

    return imported_count, errors
