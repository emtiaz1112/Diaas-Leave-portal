"""
Diaas Leave Management - Leave Approval UI Module
Provides managerial and administrative interfaces for approving, rejecting,
processing cancellation requests, and executing administrative overrides.
"""

import streamlit as st
from datetime import datetime
import pandas as pd
from services.approval_service import (
    get_pending_approvals,
    approve_leave_application,
    reject_leave_application,
    process_cancellation_request,
    admin_override_application_status,
    get_applicant_leave_summary
)
from services.leave_service import list_leave_applications, get_leave_application_details
from services.auth_service import is_admin, is_manager
from database.connection import execute_query
from services.ui_components import render_page_banner, render_kpi_card, render_html
from config import policy_config


def render_leave_approval():
    """Main view for managerial and administrative leave approvals."""
    user = st.session_state.get("user")
    if not is_admin(user) and not is_manager(user):
        st.error("Access Denied: You do not possess approval permissions.")
        return

    render_page_banner(
        "Leave Approvals & Workflow",
        "Review pending team leave applications, process cancellation requests, or perform administrative overrides.",
        icon=""
    )

    pending_items = get_pending_approvals(user)
    normal_pending = [p for p in pending_items if p["status"] == "Pending"]
    cancel_pending = [p for p in pending_items if p["status"] == "Cancellation Requested"]

    col1, col2, col3 = st.columns(3)
    with col1:
        render_kpi_card("Pending Approvals", f"{len(normal_pending)} Requests", "Requires decision", variant="purple")
    with col2:
        render_kpi_card("Cancellation Requests", f"{len(cancel_pending)} Requests", "Action required", variant="orange")
    with col3:
        render_kpi_card("Reviewer Role", user["role"], "Active Approver", variant="blue")

    st.markdown("<div style='margin-bottom: 1.25rem;'></div>", unsafe_allow_html=True)

    tab_names = ["Pending Requests", "Cancellation Requests", "History & Timeline"]
    if is_admin(user):
        tab_names.append("Admin Overrides")

    tabs = st.tabs(tab_names)

    # ==========================================================================
    # TAB 1: PENDING LEAVE REQUESTS
    # ==========================================================================
    with tabs[0]:
        st.subheader("Pending Leave Requests")
        if not normal_pending:
            st.success("You're all caught up! No pending leave applications require your review.")
        else:
            for app in normal_pending:
                dur_label = f"{app['hours_requested']:.1f} hrs ({app['total_days']:.1f} d)" if app.get("is_hourly") and app.get("hours_requested") else f"{app['total_days']} Day(s)"
                with st.expander(
                    f"{app['application_no']} - {app['first_name']} {app['last_name']} ({app['department_name']} | {app['leave_type_name']}) - {dur_label}",
                    expanded=True
                ):
                    c1, c2 = st.columns(2)
                    with c1:
                        st.write(f"- **Applicant:** {app['first_name']} {app['last_name']} (`{app['emp_code']}`)")
                        st.write(f"- **Category:** {app.get('employee_category', 'Full-Time')} • **Dept:** {app['department_name']}")
                        st.write(f"- **Leave Type:** {app['leave_type_name']} ({app['leave_type_code']}) {'[Paid]' if app['is_paid'] else '[Unpaid]'}")
                    with c2:
                        p_code = app.get("project_code") or "DI-0001"
                        sec_code = app.get("secondary_project_code")
                        codes_str = f"`{p_code}` + `{sec_code}`" if sec_code else f"`{p_code}`"
                        st.write(f"- **Project Code(s):** {codes_str}")
                        st.write(f"- **Leave Source:** {app.get('leave_source') or 'Internal Office'}")
                        if app.get("is_hourly") and app.get("hours_requested"):
                            st.write(f"- **Duration:** {app['start_date']} to {app['end_date']} (**{app['hours_requested']:.1f} Hours / {app['total_days']:.1f} Days**)")
                        else:
                            st.write(f"- **Duration:** {app['start_date']} to {app['end_date']} (**{app['total_days']} working day(s)**)")
                        st.write(f"- **Reason:** {app['reason']}")

                    # Highlighted Requestee Leave Snapshot (Last Leave Taken & Available Balances)
                    app_year = datetime.strptime(app["start_date"], "%Y-%m-%d").year
                    summary = get_applicant_leave_summary(app["employee_id"], exclude_app_id=app["id"], financial_year=app_year)
                    last_lv = summary.get("last_leave")
                    if last_lv:
                        last_dates = f"{last_lv['start_date']} to {last_lv['end_date']}" if last_lv["start_date"] != last_lv["end_date"] else last_lv["start_date"]
                        last_dur = f"{last_lv['hours_requested']:.1f} hrs" if last_lv.get("is_hourly") and last_lv.get("hours_requested") else f"{last_lv['total_days']} day(s)"
                        last_leave_html = f"<strong>{last_dates}</strong> &mdash; {last_dur} ({last_lv['leave_type_name']})"
                    else:
                        last_leave_html = "<span style='color:#64748B;'>No prior approved leave on record</span>"

                    bal_pills = []
                    for b in summary.get("paid_balances", []):
                        bal_pills.append(f"<span style='background:#EFF6FF;border:1px solid #BFDBFE;color:#1E3A8A;padding:2px 8px;border-radius:9999px;font-size:0.75rem;font-weight:600;margin-right:4px;'>{b['leave_code']}: {max(0.0, b['remaining_balance']):.1f}d</span>")
                    bal_pills_html = "".join(bal_pills) if bal_pills else "<span style='color:#64748B;'>No paid quota configured</span>"

                    render_html(f"""
<div style="background: #F8FAFC; border-left: 4px solid #2563EB; border-top: 1px solid #E2E8F0; border-right: 1px solid #E2E8F0; border-bottom: 1px solid #E2E8F0; border-radius: 8px; padding: 0.75rem 1rem; margin: 0.65rem 0;">
    <div style="font-size: 0.75rem; font-weight: 700; color: #1E3A8A; text-transform: uppercase; letter-spacing: 0.04em; margin-bottom: 0.45rem;">
        Applicant Leave Snapshot ({summary['financial_year']})
    </div>
    <div style="display: flex; flex-wrap: wrap; gap: 1.5rem; font-size: 0.86rem; color: #1E293B;">
        <div>
            <span style="color:#64748B; font-weight:600;">Last Leave Taken:</span> {last_leave_html}
        </div>
        <div>
            <span style="color:#64748B; font-weight:600;">Available Leave Balance:</span>
            <strong style="color:#047857;">{summary['total_remaining_paid']:.1f} Days Remaining</strong>
            <span style="color:#64748B; font-size:0.8rem;">(Used: {summary['total_used_paid']:.1f}d • Pending: {summary['total_pending']:.1f}d)</span>
        </div>
    </div>
    <div style="margin-top: 0.45rem;">
        {bal_pills_html}
    </div>
</div>
""")

                    st.markdown("---")
                    btn_col1, btn_col2 = st.columns(2)
                    with btn_col1:
                        with st.form(f"approve_form_{app['id']}"):
                            appr_comments = st.text_input("Approval Remarks (Optional)", placeholder="e.g. Approved, coverage confirmed")
                            if st.form_submit_button("Approve Leave", type="primary", use_container_width=True):
                                ok, msg = approve_leave_application(app["id"], user, appr_comments)
                                if ok:
                                    st.success(msg)
                                    st.rerun()
                                else:
                                    st.error(msg)
                    with btn_col2:
                        with st.form(f"reject_form_{app['id']}"):
                            rej_reason = st.text_input("Rejection Reason (Mandatory) *", placeholder="e.g. Project critical release date")
                            if st.form_submit_button("Reject Leave", use_container_width=True):
                                ok, msg = reject_leave_application(app["id"], user, rej_reason)
                                if ok:
                                    st.warning(msg)
                                    st.rerun()
                                else:
                                    st.error(msg)

    # ==========================================================================
    # TAB 2: CANCELLATION REQUESTS
    # ==========================================================================
    with tabs[1]:
        st.subheader("Leave Cancellation Requests")
        if not cancel_pending:
            st.info("No approved leave cancellation requests currently awaiting review.")
        else:
            for app in cancel_pending:
                with st.expander(f"{app['application_no']} - {app['first_name']} {app['last_name']} ({app['leave_type_name']}, {app['start_date']} to {app['end_date']})", expanded=True):
                    st.write(f"**Applicant:** {app['first_name']} {app['last_name']} ({app['emp_code']})")
                    st.write(f"**Leave Period:** {app['start_date']} to {app['end_date']} ({app['total_days']} working day(s))")
                    st.write(f"**Original Reason:** {app['reason']}")
                    
                    # Fetch cancellation reason from history
                    hist = execute_query(
                        "SELECT comments FROM approval_history WHERE application_id = ? AND action = 'Cancellation Requested' ORDER BY id DESC LIMIT 1;",
                        (app["id"],), fetch_one=True
                    )
                    if hist and hist["comments"]:
                        st.warning(f"**Reason for Cancellation:** {hist['comments']}")

                    c_btn1, c_btn2 = st.columns(2)
                    with c_btn1:
                        if st.button("Approve Cancellation (Restore Quota)", key=f"appr_canc_{app['id']}", type="primary", use_container_width=True):
                            ok, msg = process_cancellation_request(app["id"], user, approve_cancellation=True)
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)
                    with c_btn2:
                        if st.button("Decline Cancellation (Keep Approved)", key=f"decl_canc_{app['id']}", use_container_width=True):
                            ok, msg = process_cancellation_request(app["id"], user, approve_cancellation=False)
                            if ok:
                                st.warning(msg)
                                st.rerun()
                            else:
                                st.error(msg)

    # ==========================================================================
    # TAB 3: APPROVAL HISTORY & TIMELINE
    # ==========================================================================
    with tabs[2]:
        st.subheader("Team Leave History")
        all_apps = list_leave_applications(current_user=user)
        if not all_apps:
            st.info("No historical applications found for your team.")
        else:
            hist_rows = []
            for a in all_apps:
                dur_disp = f"{a['hours_requested']:.1f} hrs ({a['total_days']:.1f} d)" if a.get("is_hourly") and a.get("hours_requested") else f"{a['total_days']} day(s)"
                p_c = a.get("project_code") or "DI-0001"
                s_c = a.get("secondary_project_code")
                codes_disp = f"{p_c} + {s_c}" if s_c else p_c
                hist_rows.append({
                    "App No": a["application_no"],
                    "Employee": f"{a['first_name']} {a['last_name']}",
                    "Department": a["department_name"],
                    "Type": a["leave_type_name"],
                    "Project Code(s)": codes_disp,
                    "Dates": f"{a['start_date']} to {a['end_date']}",
                    "Duration": dur_disp,
                    "Status": a["status"],
                    "Applied": a["applied_at"][:10] if a["applied_at"] else ""
                })
            st.dataframe(pd.DataFrame(hist_rows), use_container_width=True)

    # ==========================================================================
    # TAB 4: ADMIN OVERRIDES (ADMIN ONLY)
    # ==========================================================================
    if is_admin(user):
        with tabs[3]:
            st.subheader("Administrative Decision Override")
            st.caption("Administrators may override any manager decision, cancel approved leaves, or reactivate rejected leaves with an audit trail.")

            all_records = list_leave_applications()
            if not all_records:
                st.info("No applications in system.")
            else:
                target_override_app = st.selectbox(
                    "Select Application to Override",
                    all_records,
                    format_func=lambda a: f"{a['application_no']} - {a['first_name']} {a['last_name']} [{a['status']}] ({a['leave_type_name']}, {a['start_date']})"
                )

                if target_override_app:
                    det = get_leave_application_details(target_override_app["id"], user)
                    dur_disp = f"{det['hours_requested']:.1f} hrs ({det['total_days']:.1f} d)" if det.get("is_hourly") and det.get("hours_requested") else f"{det['total_days']} days"
                    st.info(f"Current Status: **{det['status']}** | Applicant: **{det['first_name']} {det['last_name']}** | Duration: **{dur_disp}** ({det['leave_type_name']})")

                    with st.form("admin_override_form"):
                        new_target_status = st.selectbox(
                            "New Status *",
                            ["Approved", "Rejected", "Cancelled", "Pending"]
                        )
                        override_justification = st.text_input("Mandatory Override Justification *", placeholder="e.g. Executive approval granted per CEO exception")

                        if st.form_submit_button("Execute Administrative Override", type="primary", use_container_width=True):
                            if not override_justification.strip():
                                st.error("A justification is mandatory for administrative overrides.")
                            else:
                                ok, msg = admin_override_application_status(
                                    det["id"], user, new_target_status, override_justification
                                )
                                if ok:
                                    st.success(msg)
                                    st.rerun()
                                else:
                                    st.error(msg)
