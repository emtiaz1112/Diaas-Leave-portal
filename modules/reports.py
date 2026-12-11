"""
Diaas Leave Management - Reports & Excel Integration Module
Provides UI for generating the 9-sheet master workbook (Office_Leave_Management.xlsx),
specialized analytical Excel reports, and administrative database snapshot management.
"""

import streamlit as st
import calendar
from datetime import datetime, date
import pandas as pd
import plotly.express as px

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
    get_backup_file_bytes
)
from services.employee_service import get_all_departments, list_employees
from services.auth_service import is_admin, is_manager, is_employee
from services.ui_components import render_page_banner, render_kpi_card
from database.connection import execute_query
from config import app_config, policy_config


def render_reports_management():
    """Main view for Reports & Excel integration module."""
    user = st.session_state.get("user")
    if not user:
        st.warning("Please log in to access the Reports module.")
        return

    render_page_banner(
        "Reports & Excel Integration",
        "Generate enterprise-grade Excel reports, 9-sheet master workbooks, and manage database snapshots.",
        icon=""
    )

    # Define visible tabs based on role
    if is_admin(user):
        tab_master, tab_reports, tab_backups = st.tabs([
            "Master Workbook (9 Sheets)",
            "Specialized Reports",
            "Database Snapshots & Backups"
        ])
    elif is_manager(user):
        tab_reports, = st.tabs(["Team & Department Reports"])
        tab_master = None
        tab_backups = None
    else:
        tab_reports, = st.tabs(["My Leave Reports"])
        tab_master = None
        tab_backups = None

    # =========================================================================
    # TAB 1: MASTER WORKBOOK EXPORT (Admin Only)
    # =========================================================================
    if tab_master is not None:
        with tab_master:
            st.subheader("Office_Leave_Management.xlsx - Master Excel Workbook")
            st.markdown("""
                Generate a unified multi-sheet workbook containing live snapshots of all 9 core operational tables.
                Data is exported directly from the SQLite database with professional formatting and column sizing.
            """)

            # Pre-export live entity metrics
            c1, c2, c3, c4 = st.columns(4)
            with c1:
                st.metric("Employees", execute_query("SELECT COUNT(*) AS c FROM employees;", fetch_one=True)["c"])
                st.metric("Leave Balances", execute_query("SELECT COUNT(*) AS c FROM leave_balances;", fetch_one=True)["c"])
            with c2:
                st.metric("Applications", execute_query("SELECT COUNT(*) AS c FROM leave_applications;", fetch_one=True)["c"])
                st.metric("Approval History", execute_query("SELECT COUNT(*) AS c FROM approval_history;", fetch_one=True)["c"])
            with c3:
                st.metric("Holidays", execute_query("SELECT COUNT(*) AS c FROM holidays;", fetch_one=True)["c"])
                st.metric("Adjustments", execute_query("SELECT COUNT(*) AS c FROM leave_adjustments;", fetch_one=True)["c"])
            with c4:
                st.metric("Departments", execute_query("SELECT COUNT(*) AS c FROM departments;", fetch_one=True)["c"])
                st.metric("Users", execute_query("SELECT COUNT(*) AS c FROM users;", fetch_one=True)["c"])

            st.info("Security Assurance: The `Users` worksheet contains account metadata only; passwords, password hashes, and session tokens are strictly excluded.")

            st.divider()

            col_btn, col_info = st.columns([1.5, 3])
            with col_btn:
                if st.button("Compile Master Workbook", type="primary", use_container_width=True):
                    with st.spinner("Compiling and styling 9-sheet master workbook..."):
                        excel_bytes = generate_master_workbook()
                        st.session_state["master_excel_bytes"] = excel_bytes
                        st.success("Master workbook compiled successfully!")

                if "master_excel_bytes" in st.session_state:
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    st.download_button(
                        label="Download Office_Leave_Management.xlsx",
                        data=st.session_state["master_excel_bytes"],
                        file_name=f"Office_Leave_Management_{timestamp}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        use_container_width=True
                    )
            with col_info:
                st.markdown("""
                    **Included Worksheets (Exact Specification):**
                    1. `Employees` — Full employee directory & reporting managers
                    2. `Leave_Applications` — All applications with status & dates
                    3. `Leave_Balances` — Entitlements, used, and remaining balances
                    4. `Holidays` — Configured mandatory and optional public holidays
                    5. `Departments` — Organizational business units
                    6. `Approval_History` — Complete action audit log with remarks
                    7. `Leave_Adjustments` — Administrative manual quota adjustments
                    8. `Users` — Login accounts (sanitized, zero secrets)
                    9. `Settings` — Core system configuration keys
                """)

    # =========================================================================
    # TAB 2: SPECIALIZED ANALYTICAL REPORTS
    # =========================================================================
    with tab_reports:
        st.subheader("Filterable Analytical Reports")
        
        curr_year = date.today().year
        curr_month = date.today().month

        # Determine report options by role
        if is_admin(user):
            report_options = [
                "Monthly Leave Report",
                "Annual Leave Utilization",
                "Department-wise Leave Analysis",
                "Employee-wise Leave History",
                "Pending Applications & Approvals Queue",
                "Leave Balances Summary"
            ]
        elif is_manager(user):
            report_options = [
                "Monthly Leave Report",
                "Department-wise Leave Analysis",
                "Pending Applications & Approvals Queue",
                "Leave Balances Summary"
            ]
        else:
            report_options = ["Employee-wise Leave History"]

        sel_report = st.selectbox("Select Report Type", report_options)
        st.divider()

        # 1. Monthly Leave Report
        if sel_report == "Monthly Leave Report":
            rc1, rc2, rc3 = st.columns([1.5, 1.5, 2])
            with rc1:
                r_year = st.selectbox("Year", [curr_year - 1, curr_year, curr_year + 1], index=1, key="m_rep_yr")
            with rc2:
                month_names = list(calendar.month_name)[1:]
                r_month_name = st.selectbox("Month", month_names, index=curr_month - 1, key="m_rep_mo")
                r_month = month_names.index(r_month_name) + 1

            # Preview Data
            month_start = f"{r_year}-{r_month:02d}-01"
            _, last_d = calendar.monthrange(r_year, r_month)
            month_end = f"{r_year}-{r_month:02d}-{last_d:02d}"

            preview_records = execute_query("""
                SELECT 
                    la.application_no AS "App No",
                    (e.first_name || ' ' || e.last_name) AS "Employee",
                    d.name AS "Department",
                    lt.name AS "Leave Type",
                    la.leave_source AS "Source",
                    la.project_code AS "Project Code",
                    la.start_date AS "Start",
                    la.end_date AS "End",
                    la.total_days AS "Days",
                    la.status AS "Status"
                FROM leave_applications la
                JOIN employees e ON la.employee_id = e.id
                LEFT JOIN departments d ON e.department_id = d.id
                JOIN leave_types lt ON la.leave_type_id = lt.id
                WHERE la.start_date <= ? AND la.end_date >= ?
                ORDER BY la.start_date ASC;
            """, (month_end, month_start), fetch_all=True)

            st.write(f"**Found {len(preview_records)} application(s) for {r_month_name} {r_year}:**")
            if preview_records:
                st.dataframe(pd.DataFrame(preview_records), use_container_width=True)
            else:
                st.info(f"No leave applications recorded for {r_month_name} {r_year}.")

            report_bytes = generate_monthly_leave_report(r_year, r_month)
            st.download_button(
                label=f"Download Monthly Report ({r_month_name} {r_year})",
                data=report_bytes,
                file_name=f"Monthly_Leave_Report_{r_year}_{r_month:02d}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

        # 2. Annual Leave Utilization
        elif sel_report == "Annual Leave Utilization":
            r_year = st.selectbox("Financial Year", [curr_year - 1, curr_year, curr_year + 1], index=1, key="a_rep_yr")
            
            preview_bals = execute_query("""
                SELECT 
                    e.employee_id AS "Emp Code",
                    (e.first_name || ' ' || e.last_name) AS "Employee",
                    d.name AS "Department",
                    lt.code AS "Leave",
                    lb.annual_allocation AS "Allocated",
                    lb.used_paid_days AS "Used",
                    ROUND(lb.opening_balance + lb.annual_allocation + lb.adjustments + lb.carried_forward - lb.used_paid_days, 1) AS "Remaining"
                FROM leave_balances lb
                JOIN employees e ON lb.employee_id = e.id
                LEFT JOIN departments d ON e.department_id = d.id
                JOIN leave_types lt ON lb.leave_type_id = lt.id
                WHERE lb.financial_year = ?
                ORDER BY d.name ASC, e.employee_id ASC;
            """, (r_year,), fetch_all=True)

            if preview_bals:
                df_b = pd.DataFrame(preview_bals)
                st.dataframe(df_b, use_container_width=True)
            else:
                st.info(f"No balance allocations recorded for year {r_year}.")

            report_bytes = generate_annual_leave_report(r_year)
            st.download_button(
                label=f"Download Annual Utilization Report ({r_year})",
                data=report_bytes,
                file_name=f"Annual_Leave_Report_{r_year}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

        # 3. Department-wise Leave Analysis
        elif sel_report == "Department-wise Leave Analysis":
            dc1, dc2 = st.columns(2)
            with dc1:
                r_year = st.selectbox("Financial Year", [curr_year - 1, curr_year, curr_year + 1], index=1, key="d_rep_yr")
            with dc2:
                depts = get_all_departments()
                dept_options = [{"id": None, "name": "All Departments"}] + depts
                sel_dept = st.selectbox("Department", dept_options, format_func=lambda x: x["name"])

            dept_summary = execute_query("""
                SELECT d.name AS "Department", COUNT(DISTINCT e.id) AS "Total Staff",
                       COALESCE(SUM(la.total_days), 0.0) AS "Total Leave Days"
                FROM departments d
                LEFT JOIN employees e ON d.id = e.department_id
                LEFT JOIN leave_applications la ON e.id = la.employee_id AND la.status = 'Approved'
                     AND strftime('%Y', la.start_date) = CAST(? AS TEXT)
                GROUP BY d.name
                ORDER BY "Total Leave Days" DESC;
            """, (r_year,), fetch_all=True)

            if dept_summary:
                st.dataframe(pd.DataFrame(dept_summary), use_container_width=True)

            report_bytes = generate_department_leave_report(sel_dept["id"], r_year)
            st.download_button(
                label=f"Download Department Report ({r_year})",
                data=report_bytes,
                file_name=f"Department_Leave_Report_{r_year}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

        # 4. Employee-wise Leave History
        elif sel_report == "Employee-wise Leave History":
            if is_admin(user):
                employees = list_employees()
                sel_emp = st.selectbox(
                    "Select Employee",
                    employees,
                    format_func=lambda x: f"{x['employee_id']} - {x['first_name']} {x['last_name']} ({x['department_name'] or 'No Dept'})"
                )
                target_emp_id = sel_emp["id"] if sel_emp else None
                emp_name = f"{sel_emp['first_name']} {sel_emp['last_name']}" if sel_emp else ""
            else:
                target_emp_id = user.get("employee_id")
                emp_name = user.get("username")

            if target_emp_id:
                history_records = execute_query("""
                    SELECT 
                        la.application_no AS "App No",
                        lt.name AS "Leave Type",
                        la.start_date AS "Start",
                        la.end_date AS "End",
                        la.total_days AS "Days",
                        la.status AS "Status",
                        la.reason AS "Reason",
                        la.applied_at AS "Applied Date"
                    FROM leave_applications la
                    JOIN leave_types lt ON la.leave_type_id = lt.id
                    WHERE la.employee_id = ?
                    ORDER BY la.created_at DESC;
                """, (target_emp_id,), fetch_all=True)

                st.write(f"**Leave History for {emp_name}:**")
                if history_records:
                    st.dataframe(pd.DataFrame(history_records), use_container_width=True)
                else:
                    st.info("No leave records found for this employee.")

                report_bytes = generate_employee_leave_history(target_emp_id)
                st.download_button(
                    label=f"Download Leave History ({emp_name})",
                    data=report_bytes,
                    file_name=f"Employee_Leave_History_{target_emp_id}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )

        # 5. Pending Applications & Approvals Queue
        elif sel_report == "Pending Applications & Approvals Queue":
            pending_records = execute_query("""
                SELECT 
                    la.application_no AS "App No",
                    (e.first_name || ' ' || e.last_name) AS "Employee",
                    d.name AS "Department",
                    lt.name AS "Leave Type",
                    la.start_date AS "Start Date",
                    la.end_date AS "End Date",
                    la.total_days AS "Days",
                    la.status AS "Status",
                    la.reason AS "Reason",
                    la.applied_at AS "Applied At"
                FROM leave_applications la
                JOIN employees e ON la.employee_id = e.id
                LEFT JOIN departments d ON e.department_id = d.id
                JOIN leave_types lt ON la.leave_type_id = lt.id
                WHERE la.status IN ('Pending', 'Cancellation Requested')
                ORDER BY la.created_at ASC;
            """, fetch_all=True)

            st.write(f"**Pending Queue ({len(pending_records)} request(s)):**")
            if pending_records:
                st.dataframe(pd.DataFrame(pending_records), use_container_width=True)
            else:
                st.success("No pending applications currently awaiting review.")

            report_bytes = generate_pending_applications_report()
            st.download_button(
                label="Download Pending Applications Report",
                data=report_bytes,
                file_name="Pending_Leave_Applications.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

        # 6. Leave Balances Summary
        elif sel_report == "Leave Balances Summary":
            r_year = st.selectbox("Financial Year", [curr_year - 1, curr_year, curr_year + 1], index=1, key="bal_rep_yr")
            depts = get_all_departments()
            dept_opts = [{"id": None, "name": "All Departments"}] + depts
            sel_dept = st.selectbox("Department Filter", dept_opts, format_func=lambda x: x["name"], key="bal_rep_dept")

            bal_records = execute_query("""
                SELECT 
                    e.employee_id AS "Code",
                    (e.first_name || ' ' || e.last_name) AS "Employee",
                    d.name AS "Department",
                    lt.code AS "Leave",
                    lb.annual_allocation AS "Allocated",
                    lb.adjustments AS "Adjustments",
                    lb.used_paid_days AS "Used",
                    ROUND(lb.opening_balance + lb.annual_allocation + lb.adjustments + lb.carried_forward - lb.used_paid_days, 1) AS "Remaining"
                FROM leave_balances lb
                JOIN employees e ON lb.employee_id = e.id
                LEFT JOIN departments d ON e.department_id = d.id
                JOIN leave_types lt ON lb.leave_type_id = lt.id
                WHERE lb.financial_year = ?
                ORDER BY d.name ASC, e.employee_id ASC, lt.code ASC;
            """, (r_year,), fetch_all=True)

            if bal_records:
                st.dataframe(pd.DataFrame(bal_records), use_container_width=True)

            report_bytes = generate_leave_balances_report(r_year, sel_dept["id"])
            st.download_button(
                label=f"Download Leave Balances Summary ({r_year})",
                data=report_bytes,
                file_name=f"Leave_Balances_Report_{r_year}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

    # =========================================================================
    # TAB 3: DATABASE SNAPSHOTS & BACKUPS (Admin Only)
    # =========================================================================
    if tab_backups is not None:
        with tab_backups:
            st.subheader("Database Snapshots & Disaster Recovery")
            st.markdown("""
                Create manual point-in-time snapshots of the SQLite database.
                Backups are non-blocking and safe to execute while users are actively interacting with the system.
            """)

            with st.form("manual_backup_form"):
                bk_col1, bk_col2 = st.columns([3, 1])
                with bk_col1:
                    backup_reason = st.text_input("Snapshot Label / Reason", placeholder="e.g. pre_migration, fiscal_year_end, routine_backup")
                with bk_col2:
                    st.write("")
                    st.write("")
                    submit_backup = st.form_submit_button("Create Backup Now", type="primary", use_container_width=True)

                if submit_backup:
                    reason = backup_reason.strip() or "manual_snapshot"
                    ok, path, msg = create_database_backup(reason=reason, current_user=user)
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)

            st.divider()

            st.subheader("Existing Database Snapshots")
            backups = list_backups()
            if not backups:
                st.info("No database snapshots found in `backups/` directory.")
            else:
                for bk in backups:
                    b_col1, b_col2, b_col3, b_col4 = st.columns([3, 1.5, 1.5, 1.5])
                    with b_col1:
                        st.markdown(f"**`{bk['filename']}`**")
                    with b_col2:
                        st.caption(f"Size: {bk['size_display']}")
                    with b_col3:
                        st.caption(f"Created: {bk['created_at']}")
                    with b_col4:
                        file_bytes = get_backup_file_bytes(bk["filename"])
                        if file_bytes:
                            st.download_button(
                                label="Download .db",
                                data=file_bytes,
                                file_name=bk["filename"],
                                mime="application/x-sqlite3",
                                key=f"dl_bk_{bk['filename']}"
                            )
