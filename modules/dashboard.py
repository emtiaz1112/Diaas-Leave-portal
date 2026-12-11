"""
Diaas Leave Management - Dashboard Module
Provides role-specific dashboards with interactive Plotly visualizations,
modern KPI metric cards, quick-action navigation, and team availability stats.
"""

import streamlit as st
from datetime import datetime, date, timedelta
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from database.connection import execute_query
from services.balance_service import get_detailed_employee_balances
from services.leave_service import list_leave_applications
from services.auth_service import is_admin, is_manager, is_employee
from services.ui_components import render_kpi_card, render_page_banner
from config import app_config, policy_config


# Diaas Visual Theme Palette
DIAAS_NAVY = "#0F172A"
DIAAS_BLUE = "#2563EB"
DIAAS_ORANGE = "#F97316"
DIAAS_GREEN = "#10B981"
DIAAS_PURPLE = "#7C3AED"
DIAAS_ROSE = "#EF4444"


def apply_plotly_diaas_theme(fig, height=310):
    """Apply modern corporate Diaas styling to any Plotly chart."""
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Plus Jakarta Sans, sans-serif", color="#334155", size=12),
        margin=dict(l=15, r=15, t=30, b=15),
        height=height,
        hoverlabel=dict(
            bgcolor="#0F172A",
            font_size=12,
            font_family="Plus Jakarta Sans, sans-serif",
            font_color="#FFFFFF"
        ),
        xaxis=dict(showgrid=True, gridcolor="#F1F5F9", zeroline=False, tickfont=dict(size=11)),
        yaxis=dict(showgrid=True, gridcolor="#F1F5F9", zeroline=False, tickfont=dict(size=11)),
    )
    return fig


def render_leave_application_status_section(user: dict, section_title: str = "Leave Applications Status Board", key_prefix: str = "dash"):
    """
    Requirement 3: Add proper status of leave applications on the dashboard.
    Renders status metrics, filter controls, and detailed data table with badges.
    """
    st.markdown(f"##### {section_title}")

    # Fetch applications scoped to user role
    raw_apps = list_leave_applications(current_user=user)

    # 1. Status Breakdown Metric Cards
    pending_count = sum(1 for a in raw_apps if a["status"] == "Pending")
    approved_count = sum(1 for a in raw_apps if a["status"] == "Approved")
    rejected_count = sum(1 for a in raw_apps if a["status"] == "Rejected")
    cancel_req_count = sum(1 for a in raw_apps if a["status"] == "Cancellation Requested")
    cancelled_count = sum(1 for a in raw_apps if a["status"] == "Cancelled")

    sc1, sc2, sc3, sc4, sc5 = st.columns(5)
    with sc1:
        st.markdown(f'<div style="background: #FFFBEB; border: 1px solid #FDE68A; border-radius: 12px; padding: 0.85rem 0.5rem; text-align: center; box-shadow: 0 1px 3px rgba(0,0,0,0.02);"><div style="font-size: 0.72rem; font-weight: 700; color: #B45309; text-transform: uppercase; letter-spacing: 0.04em;">Pending</div><div style="font-size: 1.55rem; font-weight: 800; color: #92400E; margin-top: 3px; line-height: 1;">{pending_count}</div></div>', unsafe_allow_html=True)
    with sc2:
        st.markdown(f'<div style="background: #F0FDF4; border: 1px solid #BBF7D0; border-radius: 12px; padding: 0.85rem 0.5rem; text-align: center; box-shadow: 0 1px 3px rgba(0,0,0,0.02);"><div style="font-size: 0.72rem; font-weight: 700; color: #15803D; text-transform: uppercase; letter-spacing: 0.04em;">Approved</div><div style="font-size: 1.55rem; font-weight: 800; color: #166534; margin-top: 3px; line-height: 1;">{approved_count}</div></div>', unsafe_allow_html=True)
    with sc3:
        st.markdown(f'<div style="background: #FEF2F2; border: 1px solid #FECACA; border-radius: 12px; padding: 0.85rem 0.5rem; text-align: center; box-shadow: 0 1px 3px rgba(0,0,0,0.02);"><div style="font-size: 0.72rem; font-weight: 700; color: #DC2626; text-transform: uppercase; letter-spacing: 0.04em;">Rejected</div><div style="font-size: 1.55rem; font-weight: 800; color: #991B1B; margin-top: 3px; line-height: 1;">{rejected_count}</div></div>', unsafe_allow_html=True)
    with sc4:
        st.markdown(f'<div style="background: #FFF7ED; border: 1px solid #FFEDD5; border-radius: 12px; padding: 0.85rem 0.5rem; text-align: center; box-shadow: 0 1px 3px rgba(0,0,0,0.02);"><div style="font-size: 0.72rem; font-weight: 700; color: #EA580C; text-transform: uppercase; letter-spacing: 0.04em;">Cancellation</div><div style="font-size: 1.55rem; font-weight: 800; color: #9A3412; margin-top: 3px; line-height: 1;">{cancel_req_count}</div></div>', unsafe_allow_html=True)
    with sc5:
        st.markdown(f'<div style="background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 12px; padding: 0.85rem 0.5rem; text-align: center; box-shadow: 0 1px 3px rgba(0,0,0,0.02);"><div style="font-size: 0.72rem; font-weight: 700; color: #475569; text-transform: uppercase; letter-spacing: 0.04em;">Cancelled</div><div style="font-size: 1.55rem; font-weight: 800; color: #334155; margin-top: 3px; line-height: 1;">{cancelled_count}</div></div>', unsafe_allow_html=True)

    # 2. Filters Row
    f_col1, f_col2, f_col3 = st.columns([1.5, 1.5, 2])
    with f_col1:
        status_filter = st.selectbox(
            "Filter by Status",
            ["All", "Pending", "Approved", "Rejected", "Cancellation Requested", "Cancelled"],
            key=f"{key_prefix}_status_filter"
        )
    with f_col2:
        source_filter = st.selectbox(
            "Filter by Source",
            ["All", "Project", "Internal Office", "Internal Office & Project"],
            key=f"{key_prefix}_source_filter"
        )
    with f_col3:
        search_kw = st.text_input("Search (App #, Name, Project)", placeholder="Type to filter...", key=f"{key_prefix}_kw").strip().lower()

    # Apply filters
    filtered_apps = raw_apps
    if status_filter != "All":
        filtered_apps = [a for a in filtered_apps if a["status"] == status_filter]
    if source_filter != "All":
        filtered_apps = [a for a in filtered_apps if a.get("leave_source") == source_filter]
    if search_kw:
        filtered_apps = [
            a for a in filtered_apps
            if search_kw in a["application_no"].lower()
            or search_kw in f"{a['first_name']} {a['last_name']}".lower()
            or search_kw in str(a.get("project_code") or "").lower()
            or search_kw in str(a.get("secondary_project_code") or "").lower()
        ]

    if not filtered_apps:
        st.info("No leave applications found matching the selected status filters.")
        return

    status_badge_map = {
        "Pending": "⏳ Pending",
        "Approved": "✅ Approved",
        "Rejected": "❌ Rejected",
        "Cancellation Requested": "🔄 Cancellation Requested",
        "Cancelled": "🚫 Cancelled"
    }

    display_rows = []
    for a in filtered_apps[:25]:
        # Source formatting
        p_code = a.get("project_code")
        sec_code = a.get("secondary_project_code")
        codes_str = f"{p_code} + {sec_code}" if (p_code and sec_code) else (p_code or "DI-0001")
        if p_code == "DI-0001" and not sec_code:
            src_str = "Office (DI-0001)"
        elif a.get("leave_source") == "Internal Office & Project":
            src_str = f"Dual ({codes_str})"
        elif p_code:
            src_str = codes_str
        else:
            src_str = "Office (DI-0001)" if a.get("leave_source") == "Internal Office" else "Project"

        # Duration formatting
        if a.get("is_hourly") and a.get("hours_requested"):
            dur_str = f"{a['hours_requested']:.1f} hrs ({a['total_days']:.1f} d)"
        else:
            dur_str = f"{a['total_days']} day(s)"

        display_rows.append({
            "App No": a["application_no"],
            "Employee": f"{a['first_name']} {a['last_name']} ({a['emp_code']})",
            "Category": a.get("employee_category", "Full-Time"),
            "Type": a["leave_type_name"],
            "Source": src_str,
            "Dates": f"{a['start_date']} to {a['end_date']}" if a["start_date"] != a["end_date"] else a["start_date"],
            "Duration": dur_str,
            "Status": status_badge_map.get(a["status"], a["status"]),
            "Approver": a["approver_name"] or "HR / Admin",
            "Applied": a["applied_at"][:10] if a.get("applied_at") else ""
        })

    st.dataframe(pd.DataFrame(display_rows), use_container_width=True, hide_index=True)


def render_admin_dashboard(user: dict):
    """Administrator Dashboard with high-level organizational analytics."""
    today_str = date.today().isoformat()
    current_year = date.today().year

    # Top Page Banner & Quick Action Buttons
    render_page_banner(
        "Organization Overview",
        "Real-time enterprise workforce analytics, leave balances, and departmental attendance.",
        icon=""
    )

    # Interactive Quick Actions Row
    q1, q2, q3, q4 = st.columns(4)
    with q1:
        if st.button("Apply Leave", use_container_width=True, type="secondary"):
            st.session_state["active_tab"] = "Leave Applications"
            st.rerun()
    with q2:
        if st.button("Team Calendar", use_container_width=True, type="secondary"):
            st.session_state["active_tab"] = "Leave Calendar"
            st.rerun()
    with q3:
        if st.button("Directory", use_container_width=True, type="secondary"):
            st.session_state["active_tab"] = "Employee Management"
            st.rerun()
    with q4:
        if st.button("Export Master Excel", use_container_width=True, type="secondary"):
            st.session_state["active_tab"] = "Reports & Excel"
            st.rerun()

    st.markdown("<div style='margin-bottom: 0.8rem;'></div>", unsafe_allow_html=True)

    # 1. Fetch Core Metrics
    total_emps = execute_query("SELECT COUNT(*) AS c FROM employees;", fetch_one=True)["c"]
    active_emps = execute_query("SELECT COUNT(*) AS c FROM employees WHERE employment_status = 'Active';", fetch_one=True)["c"]
    
    on_leave_today_query = """
        SELECT COUNT(DISTINCT employee_id) AS c 
        FROM leave_applications 
        WHERE status = 'Approved' AND ? BETWEEN start_date AND end_date;
    """
    on_leave_today = execute_query(on_leave_today_query, (today_str,), fetch_one=True)["c"]
    
    pending_apps = execute_query("SELECT COUNT(*) AS c FROM leave_applications WHERE status = 'Pending';", fetch_one=True)["c"]
    approved_apps = execute_query("SELECT COUNT(*) AS c FROM leave_applications WHERE status = 'Approved';", fetch_one=True)["c"]
    rejected_apps = execute_query("SELECT COUNT(*) AS c FROM leave_applications WHERE status = 'Rejected';", fetch_one=True)["c"]
    
    upcoming_query = """
        SELECT COUNT(*) AS c 
        FROM leave_applications 
        WHERE status = 'Approved' AND start_date > ? AND start_date <= date(?, '+30 days');
    """
    upcoming_leaves = execute_query(upcoming_query, (today_str, today_str), fetch_one=True)["c"]

    # Top Metric Cards Row 1
    m1, m2, m3, m4 = st.columns(4)
    with m1:
        render_kpi_card("Total Employees", str(total_emps), f"{active_emps} Active Accounts", variant="blue")
    with m2:
        render_kpi_card("On Leave Today", str(on_leave_today), "Scheduled absences", variant="orange")
    with m3:
        render_kpi_card("Pending Approvals", str(pending_apps), "Awaiting review", variant="purple")
    with m4:
        render_kpi_card("Upcoming (30 Days)", str(upcoming_leaves), "Scheduled leaves", variant="green")

    # Top Metric Cards Row 2
    n1, n2, n3, n4 = st.columns(4)
    with n1:
        render_kpi_card("Approved Requests", str(approved_apps), "All-time approved", variant="green")
    with n2:
        render_kpi_card("Rejected Requests", str(rejected_apps), "All-time rejected", variant="rose")
    with n3:
        total_depts = execute_query("SELECT COUNT(*) as c FROM departments;", fetch_one=True)["c"]
        render_kpi_card("Active Departments", str(total_depts), "Operational units", variant="blue")
    with n4:
        holidays_rem = execute_query("SELECT COUNT(*) as c FROM holidays WHERE holiday_date >= ?;", (today_str,), fetch_one=True)["c"]
        render_kpi_card("Holidays Remaining", str(holidays_rem), f"{current_year} Calendar", variant="orange")

    st.markdown("<div style='margin-bottom: 1.5rem;'></div>", unsafe_allow_html=True)

    # 2. Monthly Trends
    st.markdown(f"##### Monthly Leave Utilization Trends ({current_year})")
    monthly_data = execute_query("""
        SELECT strftime('%m', start_date) AS month_num, SUM(total_days) AS total_days
        FROM leave_applications
        WHERE status = 'Approved' AND strftime('%Y', start_date) = ?
        GROUP BY month_num
        ORDER BY month_num ASC;
    """, (str(current_year),), fetch_all=True)

    month_map = {f"{i:02d}": date(2000, i, 1).strftime("%b") for i in range(1, 13)}
    monthly_dict = {month_map[f"{i:02d}"]: 0.0 for i in range(1, 13)}
    for m in monthly_data:
        m_name = month_map.get(m["month_num"])
        if m_name:
            monthly_dict[m_name] = m["total_days"]

    df_monthly = pd.DataFrame(list(monthly_dict.items()), columns=["Month", "Approved Leave Days"])
    fig_month = px.area(
        df_monthly, x="Month", y="Approved Leave Days",
        markers=True, line_shape="spline",
        color_discrete_sequence=[DIAAS_BLUE]
    )
    fig_month = apply_plotly_diaas_theme(fig_month, height=270)
    fig_month.update_traces(fillcolor="rgba(37, 99, 235, 0.15)", line=dict(width=3, color=DIAAS_BLUE))
    st.plotly_chart(fig_month, use_container_width=True)

    # 4. Status Tables
    t_col1, t_col2 = st.columns(2)
    with t_col1:
        st.markdown("##### Employees on Leave Today")
        on_leave_today_list = execute_query("""
            SELECT e.employee_id AS "Emp Code", (e.first_name || ' ' || e.last_name) AS "Name", d.name AS "Department",
                   lt.name AS "Leave Type", la.end_date AS "Returning"
            FROM leave_applications la
            JOIN employees e ON la.employee_id = e.id
            LEFT JOIN departments d ON e.department_id = d.id
            JOIN leave_types lt ON la.leave_type_id = lt.id
            WHERE la.status = 'Approved' AND ? BETWEEN la.start_date AND la.end_date;
        """, (today_str,), fetch_all=True)
        if on_leave_today_list:
            st.dataframe(pd.DataFrame(on_leave_today_list), use_container_width=True, hide_index=True)
        else:
            st.info("All employees are present today. Zero active absences.")

    with t_col2:
        st.markdown("##### Upcoming Leaves (Next 14 Days)")
        upcoming_list = execute_query("""
            SELECT e.employee_id AS "Emp Code", (e.first_name || ' ' || e.last_name) AS "Name", lt.name AS "Leave Type",
                   la.start_date AS "Start", la.end_date AS "End", la.total_days AS "Days"
            FROM leave_applications la
            JOIN employees e ON la.employee_id = e.id
            JOIN leave_types lt ON la.leave_type_id = lt.id
            WHERE la.status = 'Approved' AND la.start_date > ? AND la.start_date <= date(?, '+14 days')
            ORDER BY la.start_date ASC;
        """, (today_str, today_str), fetch_all=True)
        if upcoming_list:
            st.dataframe(pd.DataFrame(upcoming_list), use_container_width=True, hide_index=True)
        else:
            st.info("No upcoming leaves scheduled in the next 14 days.")

    st.markdown("<div style='margin-bottom: 1.5rem;'></div>", unsafe_allow_html=True)
    # Organization-wide Leave Status Board (Requirement 3)
    render_leave_application_status_section(user, section_title="Organization Leave Applications Status Board", key_prefix="admin_dash")


def render_manager_dashboard(user: dict):
    """Manager Dashboard focused on direct reporting team members."""
    my_emp_id = user.get("employee_id")
    if not my_emp_id:
        st.error("No employee profile linked to this manager user.")
        return

    today_str = date.today().isoformat()
    current_year = date.today().year

    render_page_banner(
        "Manager Team Dashboard",
        "Review team attendance, upcoming scheduled absences, and urgent approval queues.",
        icon=""
    )

    # Quick Actions Row
    mq1, mq2, mq3, mq4 = st.columns(4)
    with mq1:
        if st.button("Review Approvals", use_container_width=True, type="secondary"):
            st.session_state["active_tab"] = "Pending Approvals"
            st.rerun()
    with mq2:
        if st.button("Team Calendar", use_container_width=True, type="secondary"):
            st.session_state["active_tab"] = "Team Leave Calendar"
            st.rerun()
    with mq3:
        if st.button("Apply for Leave", use_container_width=True, type="secondary"):
            st.session_state["active_tab"] = "Apply for Leave"
            st.rerun()
    with mq4:
        if st.button("Team Reports", use_container_width=True, type="secondary"):
            st.session_state["active_tab"] = "Reports & Excel"
            st.rerun()

    st.markdown("<div style='margin-bottom: 0.8rem;'></div>", unsafe_allow_html=True)

    # Metrics
    team_count = execute_query("SELECT COUNT(*) AS c FROM employees WHERE reporting_manager_id = ?;", (my_emp_id,), fetch_one=True)["c"]
    
    on_leave_today = execute_query("""
        SELECT COUNT(DISTINCT la.employee_id) AS c
        FROM leave_applications la
        JOIN employees e ON la.employee_id = e.id
        WHERE e.reporting_manager_id = ? AND la.status = 'Approved' AND ? BETWEEN la.start_date AND la.end_date;
    """, (my_emp_id, today_str), fetch_one=True)["c"]

    pending_approvals = execute_query("""
        SELECT COUNT(*) AS c
        FROM leave_applications la
        JOIN employees e ON la.employee_id = e.id
        WHERE e.reporting_manager_id = ? AND la.status IN ('Pending', 'Cancellation Requested');
    """, (my_emp_id,), fetch_one=True)["c"]

    upcoming_team = execute_query("""
        SELECT COUNT(*) AS c
        FROM leave_applications la
        JOIN employees e ON la.employee_id = e.id
        WHERE e.reporting_manager_id = ? AND la.status = 'Approved' AND la.start_date > ? AND la.start_date <= date(?, '+30 days');
    """, (my_emp_id, today_str, today_str), fetch_one=True)["c"]

    m1, m2, m3, m4 = st.columns(4)
    with m1:
        render_kpi_card("Direct Reports", f"{team_count} People", "Supervised staff", variant="blue")
    with m2:
        render_kpi_card("Team on Leave Today", f"{on_leave_today} People", "Absent today", variant="orange")
    with m3:
        render_kpi_card("Pending Approvals", f"{pending_approvals} Requests", "Needs review", variant="purple")
    with m4:
        render_kpi_card("Upcoming Leaves", f"{upcoming_team} Requests", "Next 30 days", variant="green")

    st.markdown("<div style='margin-bottom: 1.5rem;'></div>", unsafe_allow_html=True)

    # Team Leave Utilization Chart
    st.markdown("##### Team Member Leave Utilization")
    team_util = execute_query("""
        SELECT (e.first_name || ' ' || e.last_name) AS member,
               COALESCE(SUM(lb.used_paid_days), 0.0) AS used_days,
               COALESCE(SUM(lb.annual_allocation), 0.0) AS total_allocated
        FROM employees e
        LEFT JOIN leave_balances lb ON e.id = lb.employee_id AND lb.financial_year = ?
        WHERE e.reporting_manager_id = ?
        GROUP BY e.id
        ORDER BY used_days DESC;
    """, (current_year, my_emp_id), fetch_all=True)

    if team_util:
        df_tu = pd.DataFrame(team_util)
        fig_tu = px.bar(
            df_tu, x="member", y=["used_days", "total_allocated"],
            barmode="group",
            labels={"member": "Team Member", "value": "Days", "variable": "Metric"},
            color_discrete_map={"used_days": DIAAS_ORANGE, "total_allocated": DIAAS_BLUE}
        )
        fig_tu = apply_plotly_diaas_theme(fig_tu)
        fig_tu.update_traces(marker=dict(cornerradius=6))
        st.plotly_chart(fig_tu, use_container_width=True)
    else:
        st.info("No leave balance utilization data for team members yet.")

    # Team members on leave & pending action queue
    tc1, tc2 = st.columns(2)
    with tc1:
        st.markdown("##### Team Absences Today")
        team_absences = execute_query("""
            SELECT (e.first_name || ' ' || e.last_name) AS "Name", lt.name AS "Leave Type", la.end_date AS "Returning"
            FROM leave_applications la
            JOIN employees e ON la.employee_id = e.id
            JOIN leave_types lt ON la.leave_type_id = lt.id
            WHERE e.reporting_manager_id = ? AND la.status = 'Approved' AND ? BETWEEN la.start_date AND la.end_date;
        """, (my_emp_id, today_str), fetch_all=True)
        if team_absences:
            st.dataframe(pd.DataFrame(team_absences), use_container_width=True, hide_index=True)
        else:
            st.info("All team members are present today.")

    with tc2:
        st.markdown("##### Urgent Approvals Queue")
        urgent_apps = execute_query("""
            SELECT la.application_no AS "App #", (e.first_name || ' ' || e.last_name) AS "Applicant",
                   lt.name AS "Type", la.start_date AS "Start", la.total_days AS "Days"
            FROM leave_applications la
            JOIN employees e ON la.employee_id = e.id
            JOIN leave_types lt ON la.leave_type_id = lt.id
            WHERE e.reporting_manager_id = ? AND la.status = 'Pending'
            ORDER BY la.created_at ASC LIMIT 5;
        """, (my_emp_id,), fetch_all=True)
        if urgent_apps:
            st.dataframe(pd.DataFrame(urgent_apps), use_container_width=True, hide_index=True)
        else:
            st.info("No applications awaiting approval.")

    st.markdown("<div style='margin-bottom: 1.5rem;'></div>", unsafe_allow_html=True)
    # Team Leave Status Board (Requirement 3)
    render_leave_application_status_section(user, section_title="Team Leave Applications Status Board", key_prefix="mgr_dash")


def render_employee_dashboard(user: dict):
    """Employee Personal Dashboard displaying balances, quotas, and history."""
    emp_id = user.get("employee_id")
    if not emp_id:
        st.error("No employee profile is connected to this user.")
        return

    today_str = date.today().isoformat()
    current_year = date.today().year

    first_name = user.get("first_name") or user.get("username")
    render_page_banner(
        f"Welcome back, {first_name}!",
        "Monitor your real-time leave quotas, track pending applications, and plan time off.",
        icon=""
    )

    # Quick Actions Row
    eq1, eq2, eq3, eq4 = st.columns(4)
    with eq1:
        if st.button("Request Leave Now", use_container_width=True, type="secondary"):
            st.session_state["active_tab"] = "Apply for Leave"
            st.rerun()
    with eq2:
        if st.button("Full Application History", use_container_width=True, type="secondary"):
            st.session_state["active_tab"] = "My Applications"
            st.rerun()
    with eq3:
        if st.button("Leave Calendar", use_container_width=True, type="secondary"):
            st.session_state["active_tab"] = "Leave Calendar"
            st.rerun()
    with eq4:
        if st.button("Company Holidays", use_container_width=True, type="secondary"):
            st.session_state["active_tab"] = "Company Holidays"
            st.rerun()

    st.markdown("<div style='margin-bottom: 0.8rem;'></div>", unsafe_allow_html=True)

    # Fetch balances
    balances = get_detailed_employee_balances(emp_id, current_year)

    # Core Metric Calculations
    total_remaining = sum(b["remaining_balance"] for b in balances if b["is_paid"])
    total_used = sum(b["used_paid_days"] for b in balances if b["is_paid"])
    total_pending = sum(b["pending_days"] for b in balances)

    upcoming_approved = execute_query("""
        SELECT COUNT(*) AS c 
        FROM leave_applications 
        WHERE employee_id = ? AND status = 'Approved' AND start_date >= ?;
    """, (emp_id, today_str), fetch_one=True)["c"]

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        render_kpi_card("Remaining Paid Leave", f"{total_remaining:.1f} Days", f"{current_year} Total Balance", variant="green")
    with c2:
        render_kpi_card("Used Leaves", f"{total_used:.1f} Days", "Approved leaves used", variant="orange")
    with c3:
        render_kpi_card("Pending Requests", f"{total_pending:.1f} Days", "Awaiting review", variant="purple")
    with c4:
        render_kpi_card("Upcoming Leaves", f"{upcoming_approved}", "Approved future dates", variant="blue")

    st.markdown("<div style='margin-bottom: 1.5rem;'></div>", unsafe_allow_html=True)

    # Personal Leave Applications Status Board (front & center for Requestee)
    render_leave_application_status_section(user, section_title="My Leave Applications Status", key_prefix="emp_dash")

    st.markdown("<div style='margin-bottom: 1.5rem;'></div>", unsafe_allow_html=True)

    # Leave Quota Breakdown Chart & Donut
    bc1, bc2 = st.columns([1.5, 1])
    with bc1:
        st.markdown("##### Leave Entitlements & Utilization")
        bal_rows = []
        for b in balances:
            bal_rows.append({
                "Leave Type": f"{b['leave_code']} ({b['leave_name'].split()[0]})",
                "Used (Days)": b["used_paid_days"],
                "Remaining (Days)": max(0.0, b["remaining_balance"])
            })
        df_bal = pd.DataFrame(bal_rows)

        fig_bal = px.bar(
            df_bal, x="Leave Type", y=["Remaining (Days)", "Used (Days)"],
            barmode="group",
            labels={"value": "Days", "variable": "Allocation"},
            color_discrete_map={"Remaining (Days)": "#10B981", "Used (Days)": "#F59E0B"}
        )
        fig_bal = apply_plotly_diaas_theme(fig_bal, height=270)
        fig_bal.update_traces(marker=dict(cornerradius=8))
        fig_bal.update_layout(
            xaxis_title="",
            yaxis_title="Days",
            xaxis_tickangle=0,
            legend_title="",
            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
        )
        st.plotly_chart(fig_bal, use_container_width=True)

    with bc2:
        st.markdown("##### Quota Balance Ratio")
        if total_remaining + total_used > 0:
            fig_ratio = px.pie(
                values=[total_remaining, total_used],
                names=["Available Quota", "Used Days"],
                hole=0.70,
                color_discrete_sequence=["#10B981", "#F59E0B"]
            )
            fig_ratio = apply_plotly_diaas_theme(fig_ratio, height=270)
            fig_ratio.update_traces(textposition='inside', textinfo='percent', textfont=dict(size=13, family="Plus Jakarta Sans", color="#FFFFFF"))
            fig_ratio.update_layout(
                annotations=[dict(
                    text=f"<b>{total_remaining:.0f}d</b><br><span style='font-size:10px;color:#64748B;'>AVAILABLE</span>",
                    x=0.5, y=0.5, font_size=15, font_family="Plus Jakarta Sans", showarrow=False
                )],
                legend_title="",
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="center", x=0.5)
            )
            st.plotly_chart(fig_ratio, use_container_width=True)
        else:
            st.info("No balance allocation data for current year.")


def render_dashboard():
    """Main entry point router for the dashboard view."""
    user = st.session_state.get("user")
    if not user:
        st.warning("Please log in to view the dashboard.")
        return

    # Trigger background impending leave reminders scan (Requirement 2)
    try:
        from services.reminder_service import check_and_send_impending_leave_reminders
        check_and_send_impending_leave_reminders()
    except Exception as e:
        logger.warning(f"Reminder background check exception: {e}")

    if is_admin(user):
        render_admin_dashboard(user)
    elif is_manager(user):
        render_manager_dashboard(user)
    else:
        render_employee_dashboard(user)
