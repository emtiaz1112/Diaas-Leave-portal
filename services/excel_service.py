"""
Diaas Leave Management - Excel Service & Workbook Generator
Generates the comprehensive 9-sheet master workbook 'Office_Leave_Management.xlsx'
and specialized filterable reports using Pandas and OpenPyXL with corporate styling.
Enforces strict security guarantees (never exposing password hashes or credentials).
"""

import io
from datetime import datetime, date
from typing import Optional, Dict, Any, List
import pandas as pd
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from database.connection import execute_query
from services.balance_service import get_detailed_employee_balances
from config import app_config, logger


# Corporate Brand Styling Constants
HEADER_FILL = PatternFill(start_color="1A365D", end_color="1A365D", fill_type="solid")
HEADER_FONT = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
TITLE_FONT = Font(name="Segoe UI", size=14, bold=True, color="1A365D")
SUBTITLE_FONT = Font(name="Segoe UI", size=9, italic=True, color="718096")
DATA_FONT = Font(name="Segoe UI", size=10, color="2D3748")
ZEBRA_FILL = PatternFill(start_color="F7FAFC", end_color="F7FAFC", fill_type="solid")
WHITE_FILL = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")

THIN_BORDER = Border(
    left=Side(style="thin", color="E2E8F0"),
    right=Side(style="thin", color="E2E8F0"),
    top=Side(style="thin", color="E2E8F0"),
    bottom=Side(style="thin", color="E2E8F0")
)


def _style_worksheet(ws, sheet_title: str):
    """
    Apply professional corporate styling, column width auto-sizing,
    and zebra striping to an OpenPyXL worksheet.
    """
    ws.views.sheetView[0].showGridLines = True

    # Style Header Row (Row 1)
    for col_idx in range(1, ws.max_column + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=False)
        cell.border = THIN_BORDER

    ws.row_dimensions[1].height = 26

    # Style Data Rows
    for row_idx in range(2, ws.max_row + 1):
        is_even = (row_idx % 2 == 0)
        fill = ZEBRA_FILL if is_even else WHITE_FILL
        ws.row_dimensions[row_idx].height = 20

        for col_idx in range(1, ws.max_column + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = DATA_FONT
            cell.border = THIN_BORDER
            if cell.fill.fill_type is None:
                cell.fill = fill

            # Format numbers or dates if detected
            if isinstance(cell.value, float):
                cell.alignment = Alignment(horizontal="right", vertical="center")
                cell.number_format = "#,##0.0"
            elif isinstance(cell.value, int):
                cell.alignment = Alignment(horizontal="right", vertical="center")
                cell.number_format = "#,##0"
            else:
                cell.alignment = Alignment(horizontal="left", vertical="center")

    # Auto-adjust column widths with safety margins
    for col in ws.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            val = str(cell.value or "")
            if len(val) > max_len:
                max_len = len(val)
        ws.column_dimensions[col_letter].width = max(max_len + 4, 12)


def generate_master_workbook() -> bytes:
    """
    Compile the complete, live 9-sheet master workbook 'Office_Leave_Management.xlsx'.
    
    Worksheets:
    1. Employees
    2. Leave_Applications
    3. Leave_Balances
    4. Holidays
    5. Departments
    6. Approval_History
    7. Leave_Adjustments
    8. Users (SECURITY: strictly excludes password hashes and secrets)
    9. Settings
    
    Returns:
        Raw bytes of the populated and formatted .xlsx workbook.
    """
    logger.info("Compiling 9-sheet master Excel workbook 'Office_Leave_Management.xlsx'...")

    # 1. Sheet: Employees
    raw_employees = execute_query("""
        SELECT 
            e.id AS "ID",
            e.employee_id AS "Employee_ID",
            e.first_name AS "First_Name",
            e.last_name AS "Last_Name",
            e.email AS "Email_Address",
            e.phone AS "Phone_Number",
            d.name AS "Department",
            e.designation AS "Designation",
            e.joining_date AS "Joining_Date",
            (m.first_name || ' ' || m.last_name) AS "Reporting_Manager",
            e.employment_status AS "Employment_Status",
            e.date_of_birth AS "Date_of_Birth",
            e.account_status AS "Account_Status",
            e.employee_category AS "Employee_Category",
            e.created_at AS "Created_At"
        FROM employees e
        LEFT JOIN departments d ON e.department_id = d.id
        LEFT JOIN employees m ON e.reporting_manager_id = m.id
        ORDER BY e.employee_id ASC;
    """, fetch_all=True)
    df_employees = pd.DataFrame(raw_employees) if raw_employees else pd.DataFrame(columns=[
        "ID", "Employee_ID", "First_Name", "Last_Name", "Email_Address", "Phone_Number",
        "Department", "Designation", "Joining_Date", "Reporting_Manager", "Employment_Status",
        "Date_of_Birth", "Account_Status", "Created_At"
    ])

    # 2. Sheet: Leave_Applications
    raw_applications = execute_query("""
        SELECT 
            la.id AS "ID",
            la.application_no AS "Application_No",
            e.employee_id AS "Employee_ID",
            (e.first_name || ' ' || e.last_name) AS "Employee_Name",
            d.name AS "Department",
            lt.name AS "Leave_Type",
            la.leave_source AS "Leave_Source",
            la.project_code AS "Project_Code",
            la.is_hourly AS "Is_Hourly",
            la.hours_requested AS "Hours_Requested",
            la.start_date AS "Start_Date",
            la.end_date AS "End_Date",
            CASE WHEN la.is_half_day = 1 THEN 'Half Day (' || COALESCE(la.half_day_period, '') || ')' ELSE 'Full Day' END AS "Duration_Type",
            la.total_days AS "Total_Days",
            la.reason AS "Reason",
            la.status AS "Status",
            la.applied_at AS "Applied_At",
            (appr.first_name || ' ' || appr.last_name) AS "Current_Approver"
        FROM leave_applications la
        JOIN employees e ON la.employee_id = e.id
        LEFT JOIN departments d ON e.department_id = d.id
        JOIN leave_types lt ON la.leave_type_id = lt.id
        LEFT JOIN employees appr ON la.current_approver_id = appr.id
        ORDER BY la.created_at DESC;
    """, fetch_all=True)
    df_applications = pd.DataFrame(raw_applications) if raw_applications else pd.DataFrame(columns=[
        "ID", "Application_No", "Employee_ID", "Employee_Name", "Department", "Leave_Type",
        "Start_Date", "End_Date", "Duration_Type", "Total_Days", "Reason", "Status", "Applied_At", "Current_Approver"
    ])

    # 3. Sheet: Leave_Balances
    raw_balances = execute_query("""
        SELECT 
            lb.id AS "ID",
            e.employee_id AS "Employee_ID",
            (e.first_name || ' ' || e.last_name) AS "Employee_Name",
            d.name AS "Department",
            lt.name AS "Leave_Type",
            lb.financial_year AS "Financial_Year",
            lb.opening_balance AS "Opening_Balance",
            lb.annual_allocation AS "Annual_Allocation",
            lb.adjustments AS "Adjustments",
            lb.carried_forward AS "Carried_Forward",
            lb.used_paid_days AS "Used_Paid_Days",
            ROUND(lb.opening_balance + lb.annual_allocation + lb.adjustments + lb.carried_forward - lb.used_paid_days, 1) AS "Remaining_Balance",
            lb.updated_at AS "Last_Updated"
        FROM leave_balances lb
        JOIN employees e ON lb.employee_id = e.id
        LEFT JOIN departments d ON e.department_id = d.id
        JOIN leave_types lt ON lb.leave_type_id = lt.id
        ORDER BY e.employee_id ASC, lb.financial_year DESC, lt.code ASC;
    """, fetch_all=True)
    df_balances = pd.DataFrame(raw_balances) if raw_balances else pd.DataFrame(columns=[
        "ID", "Employee_ID", "Employee_Name", "Department", "Leave_Type", "Financial_Year",
        "Opening_Balance", "Annual_Allocation", "Adjustments", "Carried_Forward", "Used_Paid_Days", "Remaining_Balance", "Last_Updated"
    ])

    # 4. Sheet: Holidays
    raw_holidays = execute_query("""
        SELECT 
            id AS "ID",
            name AS "Holiday_Name",
            holiday_date AS "Holiday_Date",
            financial_year AS "Financial_Year",
            CASE WHEN is_optional = 1 THEN 'Optional' ELSE 'Mandatory' END AS "Type",
            created_at AS "Created_At"
        FROM holidays
        ORDER BY holiday_date ASC;
    """, fetch_all=True)
    df_holidays = pd.DataFrame(raw_holidays) if raw_holidays else pd.DataFrame(columns=[
        "ID", "Holiday_Name", "Holiday_Date", "Financial_Year", "Type", "Created_At"
    ])

    # 5. Sheet: Departments
    raw_departments = execute_query("""
        SELECT 
            id AS "ID",
            name AS "Department_Name",
            description AS "Description",
            created_at AS "Created_At"
        FROM departments
        ORDER BY id ASC;
    """, fetch_all=True)
    df_departments = pd.DataFrame(raw_departments) if raw_departments else pd.DataFrame(columns=[
        "ID", "Department_Name", "Description", "Created_At"
    ])

    # 6. Sheet: Approval_History
    raw_history = execute_query("""
        SELECT 
            ah.id AS "ID",
            la.application_no AS "Application_No",
            (e.first_name || ' ' || e.last_name) AS "Employee_Name",
            u.username AS "Approver_Username",
            ah.action AS "Action",
            ah.previous_status AS "Previous_Status",
            ah.new_status AS "New_Status",
            ah.comments AS "Comments",
            ah.created_at AS "Action_Timestamp"
        FROM approval_history ah
        JOIN leave_applications la ON ah.application_id = la.id
        JOIN employees e ON la.employee_id = e.id
        JOIN users u ON ah.approver_user_id = u.id
        ORDER BY ah.id DESC;
    """, fetch_all=True)
    df_history = pd.DataFrame(raw_history) if raw_history else pd.DataFrame(columns=[
        "ID", "Application_No", "Employee_Name", "Approver_Username", "Action",
        "Previous_Status", "New_Status", "Comments", "Action_Timestamp"
    ])

    # 7. Sheet: Leave_Adjustments
    raw_adjustments = execute_query("""
        SELECT 
            la.id AS "ID",
            e.employee_id AS "Employee_ID",
            (e.first_name || ' ' || e.last_name) AS "Employee_Name",
            lt.name AS "Leave_Type",
            la.financial_year AS "Financial_Year",
            la.adjustment_days AS "Adjustment_Days",
            la.reason AS "Reason",
            u.username AS "Adjusted_By",
            la.created_at AS "Created_At"
        FROM leave_adjustments la
        JOIN employees e ON la.employee_id = e.id
        JOIN leave_types lt ON la.leave_type_id = lt.id
        JOIN users u ON la.adjusted_by_user_id = u.id
        ORDER BY la.id DESC;
    """, fetch_all=True)
    df_adjustments = pd.DataFrame(raw_adjustments) if raw_adjustments else pd.DataFrame(columns=[
        "ID", "Employee_ID", "Employee_Name", "Leave_Type", "Financial_Year",
        "Adjustment_Days", "Reason", "Adjusted_By", "Created_At"
    ])

    # 8. Sheet: Users (CRITICAL SECURITY: Strictly sanitize sensitive auth data)
    raw_users = execute_query("""
        SELECT 
            u.id AS "ID",
            e.employee_id AS "Employee_ID",
            u.username AS "Username",
            u.email AS "Email",
            u.role AS "Role",
            CASE WHEN u.is_active = 1 THEN 'Active' ELSE 'Inactive' END AS "Account_Status",
            u.failed_login_attempts AS "Failed_Attempts",
            u.last_login_at AS "Last_Login",
            u.created_at AS "Created_At"
        FROM users u
        LEFT JOIN employees e ON u.employee_id = e.id
        ORDER BY u.id ASC;
    """, fetch_all=True)
    df_users = pd.DataFrame(raw_users) if raw_users else pd.DataFrame(columns=[
        "ID", "Employee_ID", "Username", "Email", "Role", "Account_Status", "Failed_Attempts", "Last_Login", "Created_At"
    ])

    # 9. Sheet: Settings
    raw_settings = execute_query("""
        SELECT 
            rowid AS "ID",
            key AS "Setting_Key",
            value AS "Setting_Value",
            description AS "Description",
            updated_at AS "Last_Updated"
        FROM system_settings
        ORDER BY key ASC;
    """, fetch_all=True)
    df_settings = pd.DataFrame(raw_settings) if raw_settings else pd.DataFrame(columns=[
        "ID", "Setting_Key", "Setting_Value", "Description", "Last_Updated"
    ])
    df_settings = pd.DataFrame(raw_settings) if raw_settings else pd.DataFrame(columns=[
        "ID", "Setting_Key", "Setting_Value", "Description", "Last_Updated"
    ])

    # Write to Excel with OpenPyXL engine in memory
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df_employees.to_excel(writer, sheet_name="Employees", index=False)
        df_applications.to_excel(writer, sheet_name="Leave_Applications", index=False)
        df_balances.to_excel(writer, sheet_name="Leave_Balances", index=False)
        df_holidays.to_excel(writer, sheet_name="Holidays", index=False)
        df_departments.to_excel(writer, sheet_name="Departments", index=False)
        df_history.to_excel(writer, sheet_name="Approval_History", index=False)
        df_adjustments.to_excel(writer, sheet_name="Leave_Adjustments", index=False)
        df_users.to_excel(writer, sheet_name="Users", index=False)
        df_settings.to_excel(writer, sheet_name="Settings", index=False)

    # Re-open workbook from bytes to apply OpenPyXL corporate formatting
    output.seek(0)
    wb = openpyxl.load_workbook(output)

    sheet_names = [
        "Employees", "Leave_Applications", "Leave_Balances", "Holidays",
        "Departments", "Approval_History", "Leave_Adjustments", "Users", "Settings"
    ]
    for sname in sheet_names:
        if sname in wb.sheetnames:
            ws = wb[sname]
            _style_worksheet(ws, sname)

    styled_output = io.BytesIO()
    wb.save(styled_output)
    styled_output.seek(0)
    logger.info("Master 9-sheet workbook generated successfully.")
    return styled_output.getvalue()


def generate_monthly_leave_report(year: int, month: int) -> bytes:
    """Generate Excel report for monthly leave applications with metrics summary."""
    month_start = f"{year}-{month:02d}-01"
    # Find last day of month
    if month == 12:
        next_month = date(year + 1, 1, 1)
    else:
        next_month = date(year, month + 1, 1)
    from datetime import timedelta
    month_end = (next_month - timedelta(days=1)).isoformat()

    records = execute_query("""
        SELECT 
            la.application_no AS "Application_No",
            e.employee_id AS "Employee_ID",
            (e.first_name || ' ' || e.last_name) AS "Employee_Name",
            d.name AS "Department",
            lt.name AS "Leave_Type",
            la.leave_source AS "Leave_Source",
            la.project_code AS "Project_Code",
            la.is_hourly AS "Is_Hourly",
            la.hours_requested AS "Hours_Requested",
            la.start_date AS "Start_Date",
            la.end_date AS "End_Date",
            la.total_days AS "Total_Days",
            la.status AS "Status",
            la.reason AS "Reason",
            la.applied_at AS "Applied_Date"
        FROM leave_applications la
        JOIN employees e ON la.employee_id = e.id
        LEFT JOIN departments d ON e.department_id = d.id
        JOIN leave_types lt ON la.leave_type_id = lt.id
        WHERE la.start_date <= ? AND la.end_date >= ?
        ORDER BY la.start_date ASC;
    """, (month_end, month_start), fetch_all=True)

    df = pd.DataFrame(records) if records else pd.DataFrame(columns=[
        "Application_No", "Employee_ID", "Employee_Name", "Department",
        "Leave_Type", "Start_Date", "End_Date", "Total_Days", "Status", "Reason", "Applied_Date"
    ])

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name=f"Monthly_Report_{year}_{month:02d}", index=False)

    output.seek(0)
    wb = openpyxl.load_workbook(output)
    _style_worksheet(wb.active, f"Monthly Report ({year}-{month:02d})")
    styled_output = io.BytesIO()
    wb.save(styled_output)
    return styled_output.getvalue()


def generate_annual_leave_report(year: int) -> bytes:
    """Generate comprehensive annual report detailing employee leave consumption across types."""
    records = execute_query("""
        SELECT 
            e.employee_id AS "Employee_ID",
            (e.first_name || ' ' || e.last_name) AS "Employee_Name",
            d.name AS "Department",
            lt.name AS "Leave_Type",
            lb.opening_balance AS "Opening_Balance",
            lb.annual_allocation AS "Annual_Allocation",
            lb.adjustments AS "Adjustments",
            lb.carried_forward AS "Carried_Forward",
            lb.used_paid_days AS "Used_Paid_Days",
            ROUND(lb.opening_balance + lb.annual_allocation + lb.adjustments + lb.carried_forward - lb.used_paid_days, 1) AS "Remaining_Balance"
        FROM leave_balances lb
        JOIN employees e ON lb.employee_id = e.id
        LEFT JOIN departments d ON e.department_id = d.id
        JOIN leave_types lt ON lb.leave_type_id = lt.id
        WHERE lb.financial_year = ?
        ORDER BY d.name ASC, e.employee_id ASC, lt.code ASC;
    """, (year,), fetch_all=True)

    df = pd.DataFrame(records) if records else pd.DataFrame(columns=[
        "Employee_ID", "Employee_Name", "Department", "Leave_Type", "Opening_Balance",
        "Annual_Allocation", "Adjustments", "Carried_Forward", "Used_Paid_Days", "Remaining_Balance"
    ])

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name=f"Annual_Utilization_{year}", index=False)

    output.seek(0)
    wb = openpyxl.load_workbook(output)
    _style_worksheet(wb.active, f"Annual Leave Report ({year})")
    styled_output = io.BytesIO()
    wb.save(styled_output)
    return styled_output.getvalue()


def generate_department_leave_report(department_id: Optional[int], year: int) -> bytes:
    """Generate department-wise leave consumption analysis."""
    params = [year]
    dept_clause = ""
    if department_id:
        dept_clause = "AND d.id = ?"
        params.append(department_id)

    query = f"""
        SELECT 
            d.name AS "Department",
            e.employee_id AS "Employee_ID",
            (e.first_name || ' ' || e.last_name) AS "Employee_Name",
            lt.name AS "Leave_Type",
            COALESCE(SUM(la.total_days), 0.0) AS "Total_Leave_Days"
        FROM departments d
        JOIN employees e ON d.id = e.department_id
        LEFT JOIN leave_applications la ON e.id = la.employee_id AND la.status = 'Approved' 
             AND strftime('%Y', la.start_date) = CAST(? AS TEXT)
        LEFT JOIN leave_types lt ON la.leave_type_id = lt.id
        WHERE 1=1 {dept_clause}
        GROUP BY d.name, e.employee_id, lt.name
        ORDER BY d.name ASC, "Total_Leave_Days" DESC;
    """
    records = execute_query(query, tuple(params), fetch_all=True)
    df = pd.DataFrame(records) if records else pd.DataFrame(columns=[
        "Department", "Employee_ID", "Employee_Name", "Leave_Type", "Total_Leave_Days"
    ])

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name=f"Dept_Report_{year}", index=False)

    output.seek(0)
    wb = openpyxl.load_workbook(output)
    _style_worksheet(wb.active, f"Department Report ({year})")
    styled_output = io.BytesIO()
    wb.save(styled_output)
    return styled_output.getvalue()


def generate_employee_leave_history(employee_id: int, year: Optional[int] = None) -> bytes:
    """Generate full leave history for an individual employee."""
    params = [employee_id]
    year_filter = ""
    if year:
        year_filter = "AND strftime('%Y', la.start_date) = CAST(? AS TEXT)"
        params.append(year)

    query = f"""
        SELECT 
            la.application_no AS "Application_No",
            lt.name AS "Leave_Type",
            la.leave_source AS "Leave_Source",
            la.project_code AS "Project_Code",
            la.is_hourly AS "Is_Hourly",
            la.hours_requested AS "Hours_Requested",
            la.start_date AS "Start_Date",
            la.end_date AS "End_Date",
            la.total_days AS "Total_Days",
            la.status AS "Status",
            la.reason AS "Reason",
            la.applied_at AS "Applied_At",
            (appr.first_name || ' ' || appr.last_name) AS "Approved_By"
        FROM leave_applications la
        JOIN leave_types lt ON la.leave_type_id = lt.id
        LEFT JOIN employees appr ON la.current_approver_id = appr.id
        WHERE la.employee_id = ? {year_filter}
        ORDER BY la.created_at DESC;
    """
    records = execute_query(query, tuple(params), fetch_all=True)
    df = pd.DataFrame(records) if records else pd.DataFrame(columns=[
        "Application_No", "Leave_Type", "Start_Date", "End_Date", "Total_Days",
        "Status", "Reason", "Applied_At", "Approved_By"
    ])

    # Also fetch leave balances for context
    bal_records = execute_query("""
        SELECT 
            lt.name AS "Leave_Type",
            lb.financial_year AS "Year",
            lb.annual_allocation AS "Annual_Allocation",
            lb.adjustments AS "Adjustments",
            lb.carried_forward AS "Carried_Forward",
            lb.used_paid_days AS "Used_Days",
            ROUND(lb.opening_balance + lb.annual_allocation + lb.adjustments + lb.carried_forward - lb.used_paid_days, 1) AS "Remaining"
        FROM leave_balances lb
        JOIN leave_types lt ON lb.leave_type_id = lt.id
        WHERE lb.employee_id = ?
        ORDER BY lb.financial_year DESC, lt.code ASC;
    """, (employee_id,), fetch_all=True)
    df_bal = pd.DataFrame(bal_records) if bal_records else pd.DataFrame(columns=[
        "Leave_Type", "Year", "Annual_Allocation", "Adjustments", "Carried_Forward", "Used_Days", "Remaining"
    ])

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Leave_History", index=False)
        df_bal.to_excel(writer, sheet_name="Balances_Summary", index=False)

    output.seek(0)
    wb = openpyxl.load_workbook(output)
    for s in wb.sheetnames:
        _style_worksheet(wb[s], s)
    styled_output = io.BytesIO()
    wb.save(styled_output)
    return styled_output.getvalue()


def generate_pending_applications_report() -> bytes:
    """Generate an Excel report of all currently pending applications and cancellation requests."""
    records = execute_query("""
        SELECT 
            la.application_no AS "Application_No",
            e.employee_id AS "Employee_ID",
            (e.first_name || ' ' || e.last_name) AS "Employee_Name",
            d.name AS "Department",
            lt.name AS "Leave_Type",
            la.leave_source AS "Leave_Source",
            la.project_code AS "Project_Code",
            la.is_hourly AS "Is_Hourly",
            la.hours_requested AS "Hours_Requested",
            la.start_date AS "Start_Date",
            la.end_date AS "End_Date",
            la.total_days AS "Total_Days",
            la.status AS "Status",
            la.reason AS "Reason",
            la.applied_at AS "Applied_Date",
            (m.first_name || ' ' || m.last_name) AS "Reporting_Manager"
        FROM leave_applications la
        JOIN employees e ON la.employee_id = e.id
        LEFT JOIN departments d ON e.department_id = d.id
        JOIN leave_types lt ON la.leave_type_id = lt.id
        LEFT JOIN employees m ON e.reporting_manager_id = m.id
        WHERE la.status IN ('Pending', 'Cancellation Requested')
        ORDER BY la.created_at ASC;
    """, fetch_all=True)

    df = pd.DataFrame(records) if records else pd.DataFrame(columns=[
        "Application_No", "Employee_ID", "Employee_Name", "Department",
        "Leave_Type", "Start_Date", "End_Date", "Total_Days", "Status", "Reason", "Applied_Date", "Reporting_Manager"
    ])

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Pending_Requests", index=False)

    output.seek(0)
    wb = openpyxl.load_workbook(output)
    _style_worksheet(wb.active, "Pending Requests")
    styled_output = io.BytesIO()
    wb.save(styled_output)
    return styled_output.getvalue()


def generate_leave_balances_report(year: int, department_id: Optional[int] = None) -> bytes:
    """Generate detailed leave balances summary for all employees."""
    params = [year]
    dept_clause = ""
    if department_id:
        dept_clause = "AND d.id = ?"
        params.append(department_id)

    query = f"""
        SELECT 
            e.employee_id AS "Employee_ID",
            (e.first_name || ' ' || e.last_name) AS "Employee_Name",
            d.name AS "Department",
            lt.name AS "Leave_Type",
            lb.opening_balance AS "Opening_Balance",
            lb.annual_allocation AS "Annual_Allocation",
            lb.adjustments AS "Adjustments",
            lb.carried_forward AS "Carried_Forward",
            lb.used_paid_days AS "Used_Paid_Days",
            ROUND(lb.opening_balance + lb.annual_allocation + lb.adjustments + lb.carried_forward - lb.used_paid_days, 1) AS "Remaining_Balance"
        FROM leave_balances lb
        JOIN employees e ON lb.employee_id = e.id
        LEFT JOIN departments d ON e.department_id = d.id
        JOIN leave_types lt ON lb.leave_type_id = lt.id
        WHERE lb.financial_year = ? {dept_clause}
        ORDER BY d.name ASC, e.employee_id ASC, lt.code ASC;
    """
    records = execute_query(query, tuple(params), fetch_all=True)
    df = pd.DataFrame(records) if records else pd.DataFrame(columns=[
        "Employee_ID", "Employee_Name", "Department", "Leave_Type", "Opening_Balance",
        "Annual_Allocation", "Adjustments", "Carried_Forward", "Used_Paid_Days", "Remaining_Balance"
    ])

    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name=f"Balances_{year}", index=False)

    output.seek(0)
    wb = openpyxl.load_workbook(output)
    _style_worksheet(wb.active, f"Leave Balances ({year})")
    styled_output = io.BytesIO()
    wb.save(styled_output)
    return styled_output.getvalue()
