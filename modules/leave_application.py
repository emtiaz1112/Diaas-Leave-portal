"""
Diaas Leave Management - Leave Application UI Module
Provides self-service and HR-direct leave submission interfaces with
real-time working day calculation, quota checks, and history.
"""

import streamlit as st
from datetime import datetime, date, timedelta
import pandas as pd
from services.leave_service import (
    get_employee_leave_balances,
    submit_leave_application,
    list_leave_applications,
    get_leave_application_details,
    cancel_pending_leave,
    request_approved_leave_cancellation,
    check_leave_overlap
)
from services.leave_calculator import calculate_leave_duration
from services.employee_service import list_employees, get_employee_by_id
from services.project_service import get_all_project_codes
from services.settings_service import get_setting_value
from services.auth_service import is_admin, is_manager
from services.ui_components import render_page_banner, render_kpi_card
from database.connection import execute_query


def render_leave_application():
    """Main UI view for submitting and managing leave applications."""
    user = st.session_state.get("user")
    if not user:
        st.warning("Please log in to submit a leave application.")
        return

    render_page_banner(
        "Leave Applications",
        "Submit self-service leave requests, calculate working-day durations, or view historical records.",
        icon=""
    )

    tab_apply, tab_history = st.tabs(["Apply for Leave", "Application History"])

    # ==========================================================================
    # TAB 1: APPLY FOR LEAVE
    # ==========================================================================
    with tab_apply:
        st.subheader("New Leave Application Form")

        # 1. Employee Target Resolution
        target_emp_id = None
        if is_admin(user):
            st.markdown("##### Applicant Selection (HR / Admin Direct Entry)")
            active_employees = list_employees(employment_status="Active")
            if not active_employees:
                st.error("No active employees registered in the system.")
                return

            emp_selection = st.selectbox(
                "Select Employee to Apply For *",
                active_employees,
                format_func=lambda e: f"{e['employee_id']} - {e['first_name']} {e['last_name']} ({e['department_name']} | {e['designation']} | {e.get('employee_category', 'Full-Time')})"
            )
            target_emp_id = emp_selection["id"]
            target_emp = emp_selection
        else:
            target_emp_id = user.get("employee_id")
            if not target_emp_id:
                st.error("No employee profile is linked to your user account. Please contact HR.")
                return
            target_emp = get_employee_by_id(target_emp_id)

        # 2. Display Employee Quota & Summary Cards
        current_year = date.today().year
        balances = get_employee_leave_balances(target_emp_id, current_year)

        emp_cat = target_emp.get("employee_category", "Full-Time")
        st.markdown(f"##### Available Balances for {target_emp['first_name']} {target_emp['last_name']} ({emp_cat}) ({current_year}):")
        bal_cols = st.columns(len(balances))
        variants = ["blue", "green", "orange", "purple"]
        for idx, b in enumerate(balances):
            with bal_cols[idx]:
                v = variants[idx % len(variants)]
                pend_str = f"{b['pending_days']} pending" if b['pending_days'] > 0 else "0 pending"
                render_kpi_card(
                    title=f"{b['leave_name']}",
                    value=f"{b['remaining_balance']:.1f} Days",
                    subtitle=pend_str,
                    variant=v
                )

        st.markdown("<div style='margin-bottom: 1rem;'></div>", unsafe_allow_html=True)

        # 3. Application Form Inputs
        # Check if applicant is a contractor (Requirement 6 & 7)
        is_contractor = (emp_cat == "Contractor")
        contractor_hrs_setting = get_setting_value("contractor_daily_working_hours", "9")
        std_daily_hours = float(contractor_hrs_setting) if str(contractor_hrs_setting).isdigit() else 9.0
        contractor_max_days_setting = get_setting_value("contractor_max_leave_days", "3")
        max_contractor_days = float(contractor_max_days_setting) if str(contractor_max_days_setting).isdigit() else 3.0
        max_contractor_hours = max_contractor_days * std_daily_hours

        if is_contractor:
            st.warning(f"**Contractor Profile Detected:** As a contractor, your leave is requested in **Hours** (Maximum {int(max_contractor_days)} working days / {int(max_contractor_hours)} hours allowed per request at {int(std_daily_hours)} hrs/day).")
            hours_col, days_eq_col = st.columns(2)
            with hours_col:
                hours_requested = st.number_input(
                    "Hours Requested *",
                    min_value=1.0,
                    max_value=float(max_contractor_hours),
                    value=min(float(std_daily_hours), float(max_contractor_hours)),
                    step=1.0,
                    help=f"Contractors can apply for a maximum of {int(max_contractor_hours)} hours ({int(max_contractor_days)} working days equivalent at {int(std_daily_hours)} hrs/day)."
                )
            with days_eq_col:
                deducted_days = round(hours_requested / std_daily_hours, 2)
                st.metric("Working Days Equivalent", f"{deducted_days:.2f} Days", help=f"Calculated based on standard {int(std_daily_hours)} working hours/day.")
        else:
            hours_requested = None

        # Project Code Selection: 1st Dropdown (Mandatory) + 2nd Dropdown (Optional)
        active_projects = get_all_project_codes(active_only=True)
        if not active_projects:
            active_projects = [
                {"code": "DI-0001", "name": "Internal Office", "category": "Internal Office", "project_manager_id": None},
                {"code": "DI-0002", "name": "Internal Office & Project", "category": "Internal Office & Project", "project_manager_id": None}
            ]

        col_proj1, col_proj2 = st.columns(2)
        with col_proj1:
            selected_proj = st.selectbox(
                "Primary Project Code *",
                options=active_projects,
                format_func=lambda p: f"{p['code']} — {p['name']} [{p.get('category', 'Project')}]",
                help="Mandatory: Select your primary Project Code (choose DI-0001 for Internal Office, or DI-0002 for Dual assignment)."
            )
            project_code = selected_proj["code"]
            proj_cat = selected_proj.get("category", "Project")

        with col_proj2:
            sec_options = [None] + [p for p in active_projects if p["code"] != project_code]
            selected_sec_proj = st.selectbox(
                "Secondary Project Code (Optional)",
                options=sec_options,
                format_func=lambda p: "— None (Optional) —" if p is None else f"{p['code']} — {p['name']} [{p.get('category', 'Project')}]",
                help="Optional: Select an additional Project Code if your absence spans a second project or office code."
            )
            secondary_project_code = selected_sec_proj["code"] if selected_sec_proj else None
            sec_cat = selected_sec_proj.get("category") if selected_sec_proj else None

        # Determine Leave Source & Project Manager Pre-Approval Requirement
        if project_code == "DI-0001" and not secondary_project_code:
            leave_source = "Internal Office"
        elif (
            project_code == "DI-0002"
            or proj_cat == "Internal Office & Project"
            or (project_code == "DI-0001" and secondary_project_code is not None)
            or (project_code != "DI-0001" and secondary_project_code == "DI-0001")
            or sec_cat == "Internal Office & Project"
        ):
            leave_source = "Internal Office & Project"
        else:
            leave_source = "Project"

        is_project_leave = (
            (leave_source in ("Project", "Internal Office & Project"))
            or (project_code != "DI-0001")
            or (secondary_project_code is not None and secondary_project_code != "DI-0001")
        )
        requires_pm_pre_approval = bool(is_contractor or is_project_leave)

        if requires_pm_pre_approval:
            st.warning(
                "🛡️ **Project Manager Pre-Approval Required:** Leaves from a **Project** and **Contractor** leave requests "
                "require **Pre-Approval from your client-side Project Manager** prior to final Manager / HR approval."
            )

        # Initialize default session state values for start and end dates
        if "leave_app_start_date" not in st.session_state:
            st.session_state["leave_app_start_date"] = date.today()
        if "leave_app_end_date" not in st.session_state or st.session_state["leave_app_end_date"] < st.session_state["leave_app_start_date"]:
            st.session_state["leave_app_end_date"] = st.session_state["leave_app_start_date"]

        col_type, col_mode = st.columns(2)
        with col_type:
            leave_types = execute_query("SELECT id, code, name, is_paid, description FROM leave_types WHERE is_active = 1 ORDER BY id ASC;", fetch_all=True)
            selected_lt = st.selectbox(
                "Leave Type *",
                leave_types,
                format_func=lambda lt: f"{lt['name']} ({lt['code']}) {'[Paid]' if lt['is_paid'] else '[Unpaid]'}"
            )
            if selected_lt.get("description"):
                st.caption(selected_lt["description"])
            if selected_lt["code"] in ("PL", "CL") or "Planned" in selected_lt["name"] or "Privilege" in selected_lt["name"] or "Casual" in selected_lt["name"]:
                st.caption("**Notice Policy:** PL leave requests require advance notice prior to the intended leave dates (excluding weekends and public holidays).")

        with col_mode:
            is_half_day = st.checkbox("Half Day Application", disabled=is_contractor)
            half_day_period = None
            if is_half_day:
                half_day_period = st.radio("Half Day Period", ["First Half (Morning)", "Second Half (Afternoon)"], horizontal=True)

        def _on_start_date_changed():
            # Keep end_date >= start_date whenever start_date is updated
            if "leave_app_start_date" in st.session_state:
                s_date = st.session_state["leave_app_start_date"]
                if "leave_app_end_date" in st.session_state and st.session_state["leave_app_end_date"] < s_date:
                    st.session_state["leave_app_end_date"] = s_date

        col_dates1, col_dates2 = st.columns(2)
        with col_dates1:
            start_date = st.date_input(
                "Start Date *",
                key="leave_app_start_date",
                on_change=_on_start_date_changed
            )

        with col_dates2:
            if is_half_day:
                end_date = start_date
                st.date_input("End Date *", value=start_date, disabled=True, key="leave_app_end_date_half", help="Half-day leaves apply to a single date.")
            else:
                # Ensure session state end date is at least start_date before rendering
                if st.session_state.get("leave_app_end_date", start_date) < start_date:
                    st.session_state["leave_app_end_date"] = start_date

                end_date = st.date_input(
                    "End Date *",
                    min_value=start_date,
                    key="leave_app_end_date",
                    help="For a single day leave, select the same date as Start Date. For multi-day leave, pick your end date."
                )

        st.caption("**Tip:** To apply for a **single-day full leave**, keep Start Date and End Date the same.")

        reason = st.text_area("Reason for Leave *", placeholder="Provide relevant details for your manager/HR...")

        # Admin Override Checkbox
        admin_override = False
        if is_admin(user):
            admin_override = st.checkbox("Admin Override (Bypass advance notice, negative balance, and overlap restrictions with audit log)")

        # Live Calculator Preview Box outside the form
        if start_date <= end_date:
            working_days, breakdown, calc_msg = calculate_leave_duration(
                start_date, end_date, is_half_day,
                half_day_period.split()[0] + " " + half_day_period.split()[1] if half_day_period else None
            )
            if is_contractor:
                contractor_exceeded = (working_days > max_contractor_days) or (hours_requested > max_contractor_hours)
                if contractor_exceeded:
                    st.error(
                        f"**Contractor Limit Exceeded:** The selected date range spans {working_days:.1f} working days ({hours_requested:.1f} hours requested). "
                        f"Contractors cannot submit a leave request exceeding {int(max_contractor_days)} working days ({int(max_contractor_hours)} hours)."
                    )
                else:
                    deducted_days = round(hours_requested / std_daily_hours, 2)
                    st.info(
                        f"**Contractor Leave Selected:** {start_date.strftime('%d %b %Y')} to {end_date.strftime('%d %b %Y')} — "
                        f"**{hours_requested:.1f} hours** requested across {working_days:.1f} working day(s) "
                        f"({deducted_days:.2f} days deducted at {int(std_daily_hours)} hrs/day)."
                    )
            elif start_date == end_date:
                day_label = "0.5 working day (Half Day)" if is_half_day else "1.0 working day (Single Day)"
                st.info(f"**1-Day Leave Selected:** {start_date.strftime('%A, %d %B %Y')} — **{day_label}** will be deducted.")
            else:
                st.info(f"**Multi-Day Leave Selected:** {start_date.strftime('%d %b %Y')} to {end_date.strftime('%d %b %Y')} — **{working_days:.1f} working day(s)** will be deducted.")

            with st.expander("Live Working Day Calculation Breakdown", expanded=False):
                st.write(calc_msg)
                if breakdown:
                    st.dataframe(pd.DataFrame(breakdown), use_container_width=True)

        submit_btn = st.button("Submit Leave Application", type="primary", use_container_width=True)

        if submit_btn:
            if not reason or not reason.strip():
                st.error("Please provide a reason for the leave application.")
            elif not project_code or not project_code.strip():
                st.error("Project Code is required for all leave applications (Select or enter 'DI-0001' for Internal Office).")
            elif start_date > end_date:
                st.error("Start date cannot be after end date.")
            elif is_contractor and not admin_override and (working_days > max_contractor_days or hours_requested > max_contractor_hours):
                st.error(
                    f"Contractor limit exceeded: Maximum allowed leave is {int(max_contractor_days)} working days ({int(max_contractor_hours)} hours). "
                    f"Your selection spans {working_days:.1f} working days with {hours_requested:.1f} hours requested."
                )
            else:
                payload = {
                    "employee_id": target_emp_id,
                    "leave_type_id": selected_lt["id"],
                    "start_date": start_date.strftime("%Y-%m-%d"),
                    "end_date": end_date.strftime("%Y-%m-%d"),
                    "is_half_day": is_half_day,
                    "half_day_period": half_day_period.split()[0] + " " + half_day_period.split()[1] if half_day_period else None,
                    "reason": reason.strip(),
                    "leave_source": leave_source,
                    "project_code": project_code,
                    "secondary_project_code": secondary_project_code,
                    "is_hourly": is_contractor,
                    "hours_requested": hours_requested if is_contractor else None
                }

                ok, app_no, msg = submit_leave_application(payload, user, admin_override=admin_override)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)

    # ==========================================================================
    # TAB 2: APPLICATION HISTORY
    # ==========================================================================
    with tab_history:
        st.subheader("Submitted Applications")

        # History Filters
        h_col1, h_col2, h_col3 = st.columns([1.5, 1.5, 2])
        with h_col1:
            status_filter = st.selectbox(
                "Filter by Status",
                ["All", "Pending", "Approved", "Rejected", "Cancellation Requested", "Cancelled"]
            )
        with h_col2:
            all_lts = execute_query("SELECT id, name FROM leave_types;", fetch_all=True)
            lt_filter_opts = [{"id": None, "name": "All Leave Types"}] + all_lts
            selected_lt_filter = st.selectbox("Leave Type", lt_filter_opts, format_func=lambda x: x["name"])

        filters = {
            "status": status_filter,
            "leave_type_id": selected_lt_filter["id"]
        }
        applications = list_leave_applications(filters=filters, current_user=user)

        if not applications:
            st.info("No leave applications found matching the selected filter.")
        else:
            table_rows = []
            for app in applications:
                # Format duration
                if app.get("is_hourly") and app.get("hours_requested"):
                    dur_display = f"{app['hours_requested']:.1f} hrs ({app['total_days']:.1f} d)"
                else:
                    dur_display = f"{app['total_days']} day(s)" + (" (Half)" if app["is_half_day"] else "")

                # Format source & project codes
                p_code = app.get("project_code") or "DI-0001"
                sec_code = app.get("secondary_project_code")
                codes_str = f"{p_code} + {sec_code}" if sec_code else p_code
                if p_code == "DI-0001" and not sec_code:
                    src_display = "Office (DI-0001)"
                elif app.get("leave_source") == "Internal Office & Project":
                    src_display = f"Office & Project ({codes_str})"
                else:
                    src_display = f"Project ({codes_str})"

                table_rows.append({
                    "App No": app["application_no"],
                    "Employee": f"{app['first_name']} {app['last_name']}",
                    "Category": app.get("employee_category", "Full-Time"),
                    "Type": app["leave_type_name"],
                    "Project / Source": src_display,
                    "Start Date": app["start_date"],
                    "End Date": app["end_date"],
                    "Duration": dur_display,
                    "Status": app["status"],
                    "Approver": app["approver_name"] or "HR / Admin",
                    "Applied At": app["applied_at"][:10] if app["applied_at"] else ""
                })

            st.dataframe(pd.DataFrame(table_rows), use_container_width=True)

            # Application Details & Action Expander
            st.markdown("#### View Application Details & Actions")
            selected_app_to_view = st.selectbox(
                "Select Application",
                applications,
                format_func=lambda a: f"{a['application_no']} - {a['first_name']} {a['last_name']} ({a['leave_type_name']}, {a['start_date']} to {a['end_date']}) [{a['status']}]"
            )

            if selected_app_to_view:
                app_details = get_leave_application_details(selected_app_to_view["id"], user)
                if app_details:
                    d_col1, d_col2 = st.columns(2)
                    with d_col1:
                        st.write(f"- **Application No:** `{app_details['application_no']}`")
                        st.write(f"- **Applicant:** {app_details['first_name']} {app_details['last_name']} ({app_details['emp_code']})")
                        st.write(f"- **Category:** {app_details.get('employee_category', 'Full-Time')}")
                        st.write(f"- **Department:** {app_details['department_name']}")
                        st.write(f"- **Leave Type:** {app_details['leave_type_name']} ({'Paid' if app_details['is_paid'] else 'Unpaid'})")
                    with d_col2:
                        p_code = app_details.get("project_code") or "DI-0001"
                        sec_code = app_details.get("secondary_project_code")
                        st.write(f"- **Primary Project Code:** `{p_code}`")
                        if sec_code:
                            st.write(f"- **Secondary Project Code:** `{sec_code}`")
                        st.write(f"- **Leave Source:** {app_details.get('leave_source') or 'Internal Office'}")
                        st.write(f"- **Period:** {app_details['start_date']} to {app_details['end_date']}")
                        if app_details.get("is_hourly") and app_details.get("hours_requested"):
                            st.write(f"- **Duration:** **{app_details['hours_requested']:.1f} Hours** ({app_details['total_days']:.1f} working day(s))")
                        else:
                            st.write(f"- **Duration:** {app_details['total_days']} working day(s)")
                        st.write(f"- **Current Status:** **{app_details['status']}**")
                        st.write(f"- **Reason:** {app_details['reason']}")

                    # Approval History Timeline
                    if app_details.get("history"):
                        st.markdown("##### Approval Timeline")
                        hist_data = []
                        for h in app_details["history"]:
                            hist_data.append({
                                "Action": h["action"],
                                "By User": f"{h['approver_username']} ({h['approver_role']})",
                                "Previous": h["previous_status"] or "-",
                                "New": h["new_status"],
                                "Comments": h["comments"] or "-",
                                "Timestamp": h["created_at"]
                            })
                        st.dataframe(pd.DataFrame(hist_data), use_container_width=True)

                    # Actions: Cancel Pending or Request Cancellation
                    if app_details["status"] in ("Pending", "Pending PM Pre-Approval"):
                        with st.form("cancel_pending_form"):
                            cancel_reason = st.text_input("Cancellation Reason", placeholder="e.g. Plans changed")
                            if st.form_submit_button("Cancel Application", type="primary"):
                                ok, msg = cancel_pending_leave(app_details["id"], user, cancel_reason)
                                if ok:
                                    st.success(msg)
                                    st.rerun()
                                else:
                                    st.error(msg)
                    elif app_details["status"] == "Approved":
                        with st.form("request_cancellation_form"):
                            req_reason = st.text_input("Reason for Requesting Cancellation", placeholder="e.g. Emergency postponed")
                            if st.form_submit_button("Request Leave Cancellation"):
                                ok, msg = request_approved_leave_cancellation(app_details["id"], user, req_reason)
                                if ok:
                                    st.success(msg)
                                    st.rerun()
                                else:
                                    st.error(msg)
