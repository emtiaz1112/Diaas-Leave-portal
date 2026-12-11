"""
Diaas Leave Management - Leave Calendar Module
Provides an interactive monthly calendar and timeline Gantt view
displaying approved and pending leaves with multi-parameter filtering.
"""

import streamlit as st
import calendar
from datetime import datetime, date, timedelta
import pandas as pd
import plotly.express as px
from database.connection import execute_query
from services.employee_service import get_all_departments, list_employees
from services.holiday_service import list_holidays
from services.auth_service import is_admin, is_manager, is_employee
from services.ui_components import render_page_banner
from config import app_config, policy_config


def render_leave_calendar():
    """Main view for the interactive Leave Calendar."""
    user = st.session_state.get("user")
    if not user:
        st.warning("Please log in to view the Leave Calendar.")
        return

    render_page_banner(
        "Company Leave Calendar",
        "Interactive monthly schedule of approved absences, pending requests, and public holidays.",
        icon=""
    )

    current_date = date.today()
    current_year = current_date.year
    current_month = current_date.month

    # 1. Filters & Navigation Bar
    f_col1, f_col2, f_col3, f_col4, f_col5 = st.columns([1.5, 1.5, 2, 1.8, 1.5])
    
    with f_col1:
        sel_year = st.selectbox("Year", [current_year - 1, current_year, current_year + 1], index=1)
    with f_col2:
        month_names = list(calendar.month_name)[1:]
        sel_month_name = st.selectbox("Month", month_names, index=current_month - 1)
        sel_month = month_names.index(sel_month_name) + 1

    departments = get_all_departments()
    with f_col3:
        dept_options = ["All Departments"] + [d["name"] for d in departments]
        sel_dept = st.selectbox("Department", dept_options)

    leave_types = execute_query("SELECT id, code, name FROM leave_types;", fetch_all=True)
    with f_col4:
        lt_options = [{"id": None, "name": "All Leave Types"}] + leave_types
        sel_lt = st.selectbox("Leave Type", lt_options, format_func=lambda x: x["name"])

    with f_col5:
        sel_status = st.selectbox("Status", ["All", "Approved", "Pending"])

    # 2. Query Calendar Absences with Role-Based Scoping
    first_day_of_month = f"{sel_year}-{sel_month:02d}-01"
    _, last_day_num = calendar.monthrange(sel_year, sel_month)
    last_day_of_month = f"{sel_year}-{sel_month:02d}-{last_day_num:02d}"

    query = """
        SELECT 
            la.id,
            la.application_no,
            la.employee_id,
            e.employee_id AS emp_code,
            e.first_name,
            e.last_name,
            (e.first_name || ' ' || e.last_name) AS employee_name,
            d.name AS department_name,
            lt.name AS leave_type_name,
            lt.code AS leave_type_code,
            la.start_date,
            la.end_date,
            la.total_days,
            la.status,
            la.reason,
            la.leave_source,
            la.project_code,
            la.is_hourly,
            la.hours_requested,
            e.employee_category
        FROM leave_applications la
        JOIN employees e ON la.employee_id = e.id
        LEFT JOIN departments d ON e.department_id = d.id
        JOIN leave_types lt ON la.leave_type_id = lt.id
        WHERE la.status IN ('Approved', 'Pending')
          AND la.start_date <= ? AND la.end_date >= ?
    """
    params = [last_day_of_month, first_day_of_month]

    # Scoping rules
    if not is_admin(user):
        my_emp_id = user.get("employee_id")
        if is_manager(user):
            # Manager sees team members' leaves and their own
            query += " AND (la.status = 'Approved' OR e.reporting_manager_id = ? OR la.employee_id = ?)"
            params.extend([my_emp_id, my_emp_id])
        else:
            # Employee sees Approved leaves (for coverage visibility) and their OWN Pending leaves
            query += " AND (la.status = 'Approved' OR la.employee_id = ?)"
            params.append(my_emp_id)

    # Apply filters
    if sel_dept != "All Departments":
        query += " AND d.name = ?"
        params.append(sel_dept)

    if sel_lt["id"] is not None:
        query += " AND la.leave_type_id = ?"
        params.append(sel_lt["id"])

    if sel_status != "All":
        query += " AND la.status = ?"
        params.append(sel_status)

    query += " ORDER BY la.start_date ASC;"
    leave_records = execute_query(query, tuple(params), fetch_all=True)

    # Holidays in this month
    holidays_month = execute_query("""
        SELECT name, holiday_date, is_optional 
        FROM holidays 
        WHERE holiday_date BETWEEN ? AND ?
        ORDER BY holiday_date ASC;
    """, (first_day_of_month, last_day_of_month), fetch_all=True)

    # 3. Monthly Metrics Summary
    m_col1, m_col2, m_col3, m_col4 = st.columns(4)
    with m_col1:
        st.metric("Total Scheduled Absences", len(leave_records), delta=f"{sel_month_name} {sel_year}")
    with m_col2:
        approved_count = len([l for l in leave_records if l["status"] == "Approved"])
        st.metric("Approved Absences", approved_count, delta="Confirmed")
    with m_col3:
        pending_count = len([l for l in leave_records if l["status"] == "Pending"])
        st.metric("Pending Requests", pending_count, delta="Unconfirmed", delta_color="off")
    with m_col4:
        st.metric("Public Holidays", len(holidays_month), delta="Office Closed")

    st.divider()

    # View Tabs: Timeline Gantt, Daily Calendar Table, Master List
    tab_gantt, tab_daily, tab_table = st.tabs([
        "Monthly Timeline (Gantt)",
        "Daily Absence Ledger",
        "Schedule Table"
    ])

    # View 1: Timeline Gantt
    with tab_gantt:
        st.subheader(f"Absence Timeline: {sel_month_name} {sel_year}")
        if not leave_records:
            st.info(f"No scheduled leaves recorded for {sel_month_name} {sel_year} with current filters.")
        else:
            gantt_rows = []
            for r in leave_records:
                # Clamp start and end to current month view
                g_start = max(r["start_date"], first_day_of_month)
                g_end = min(r["end_date"], last_day_of_month)
                
                # Plotly timeline requires datetime objects or YYYY-MM-DD
                # To include end date fully, add 1 day to end date in timeline display
                end_dt = datetime.strptime(g_end, "%Y-%m-%d") + timedelta(days=1)
                
                gantt_rows.append({
                    "Employee": f"{r['employee_name']} ({r['emp_code']})",
                    "Department": r["department_name"],
                    "Start": g_start,
                    "End": end_dt.strftime("%Y-%m-%d"),
                    "Status": r["status"],
                    "Leave Type": r["leave_type_name"],
                    "Days": r["total_days"],
                    "App No": r["application_no"]
                })

            df_gantt = pd.DataFrame(gantt_rows)
            fig_gantt = px.timeline(
                df_gantt,
                x_start="Start",
                x_end="End",
                y="Employee",
                color="Status",
                color_discrete_map={
                    "Approved": "#2E7D32",   # Deep green
                    "Pending": "#F57C00",    # Amber / Orange
                },
                hover_data=["Department", "Leave Type", "Days", "App No"]
            )
            fig_gantt.update_yaxes(autorange="reversed")
            fig_gantt.update_layout(
                xaxis_title="Date",
                yaxis_title="",
                height=max(360, len(df_gantt["Employee"].unique()) * 36),
                margin=dict(l=20, r=20, t=20, b=20)
            )
            st.plotly_chart(fig_gantt, use_container_width=True)

        # Highlight Public Holidays in current month
        if holidays_month:
            st.markdown("##### Public Holidays in this Month")
            h_tags = [f"**{h['name']}** ({h['holiday_date']})" for h in holidays_month]
            st.info(" • ".join(h_tags))

    # View 2: Daily Absence Ledger
    with tab_daily:
        st.subheader(f"Day-by-Day Absence Ledger ({sel_month_name} {sel_year})")
        
        # Build Day-by-Day schedule
        daily_schedule = []
        for d in range(1, last_day_num + 1):
            day_date = date(sel_year, sel_month, d)
            date_str = day_date.strftime("%Y-%m-%d")
            day_name = day_date.strftime("%A")
            is_weekend = day_date.weekday() in (5, 6)
            
            # Check public holiday
            h_match = next((h for h in holidays_month if h["holiday_date"] == date_str), None)
            holiday_label = h_match['name'] if h_match else ("Weekend" if is_weekend else "")

            # Employees on leave today
            active_leaves = []
            for r in leave_records:
                if r["start_date"] <= date_str <= r["end_date"]:
                    status_lbl = r["status"]
                    active_leaves.append(f"{r['first_name']} {r['last_name']} ({r['leave_type_code']}) [{status_lbl}]")

            if active_leaves or h_match:
                daily_schedule.append({
                    "Date": date_str,
                    "Day": day_name,
                    "Holiday / Off": holiday_label,
                    "Employees on Leave": ", ".join(active_leaves) if active_leaves else "—",
                    "Total Out": len(active_leaves)
                })

        if daily_schedule:
            st.dataframe(pd.DataFrame(daily_schedule), use_container_width=True)
        else:
            st.info("No recorded absences or holidays for this month.")

    # View 3: Master Schedule Table
    with tab_table:
        st.subheader("Absence Records Table")
        if not leave_records:
            st.info("No records to display.")
        else:
            display_rows = []
            for r in leave_records:
                dur_str = f"{r['hours_requested']:.1f} hrs ({r['total_days']:.1f} d)" if r.get("is_hourly") and r.get("hours_requested") else f"{r['total_days']} day(s)"
                display_rows.append({
                    "App No": r["application_no"],
                    "Employee": r["employee_name"],
                    "Category": r.get("employee_category", "Full-Time"),
                    "Department": r["department_name"],
                    "Leave Type": r["leave_type_name"],
                    "Start Date": r["start_date"],
                    "End Date": r["end_date"],
                    "Duration": dur_str,
                    "Status": r["status"],
                    "Reason": r["reason"]
                })
            st.dataframe(pd.DataFrame(display_rows), use_container_width=True)
