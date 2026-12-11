"""
Diaas Leave Management - System Settings Module
Provides an administrative control panel for managing organizational parameters,
leave policy rules, and security/session configurations.
"""

import json
import streamlit as st
import pandas as pd
from database.connection import execute_query
from services.settings_service import get_all_settings, get_setting_value, update_setting, bulk_update_settings
from services.auth_service import is_admin
from services.ui_components import render_page_banner, render_microsoft_svg_icon, render_html
from modules.project_management import render_project_management
from services.entra_sso_service import (
    get_entra_sso_config,
    test_entra_connection,
    simulate_entra_sso_login
)
from services.email_service import (
    list_email_logs,
    send_test_email,
    EMAIL_TEMPLATE_DEFINITIONS,
    get_email_template,
    save_email_template,
    reset_email_template,
    format_diaas_email_html,
    _render_template_text,
    _body_to_html_paragraphs,
    get_portal_url,
)
from services.reminder_service import check_and_send_impending_leave_reminders
from services.project_service import get_eligible_project_managers
from services.leave_service import (
    get_all_leave_types,
    get_leave_type_usage_count,
    create_leave_type,
    update_leave_type,
    delete_leave_type
)


def render_system_settings():
    """Main view for System Settings Management."""
    user = st.session_state.get("user")
    if not user or not is_admin(user):
        st.error("Unauthorized: Only Administrators have permission to modify system settings.")
        return

    render_page_banner(
        "System Settings & Policies",
        "Configure organizational defaults, advance leave rules, carry-forward policies, and security parameters.",
        icon=""
    )

    tab_org, tab_leave, tab_ltypes, tab_flow, tab_proj, tab_sec, tab_entra, tab_ext, tab_email = st.tabs([
        "Organization & Calendar",
        "Leave Rules & Policies",
        "Leave Types",
        "Approval Flow",
        "Project Codes",
        "Security & Sessions",
        "Microsoft Entra ID (SSO)",
        "External DB Auth",
        "Email & Escalations"
    ])

    # Tab 1: Organization & Calendar
    with tab_org:
        st.subheader("Organization Defaults")
        with st.form("org_settings_form"):
            curr_org_name = get_setting_value("organization_name", "Diaas Leave Management")
            curr_fy_month = get_setting_value("financial_year_start_month", "1")
            curr_wk_off = get_setting_value("weekly_holidays", "Saturday,Sunday")

            org_name = st.text_input("Organization Name", value=curr_org_name)
            fy_start = st.selectbox(
                "Financial Year Cycle",
                ["1 (Calendar Year: January - December)", "4 (Fiscal Year: April - March)"],
                index=0 if curr_fy_month == "1" else 1
            )
            weekly_off = st.text_input("Default Weekly Holidays (Comma-separated)", value=curr_wk_off)

            save_org = st.form_submit_button("Save Organization Settings", type="primary")

            if save_org:
                fy_val = "1" if "1" in fy_start else "4"
                updates = {
                    "organization_name": org_name,
                    "financial_year_start_month": fy_val,
                    "weekly_holidays": weekly_off
                }
                ok, msg = bulk_update_settings(updates, user)
                if ok:
                    st.success("Organization settings updated successfully!")
                else:
                    st.error(msg)

    # Tab 2: Leave Rules & Policies
    with tab_leave:
        st.subheader("Leave Restrictions & Policies")
        with st.form("leave_settings_form"):
            curr_adv = get_setting_value("advance_application_days", "0")
            curr_pl_cl = get_setting_value("pl_cl_advance_notice_working_days", "3")
            curr_neg = get_setting_value("allow_negative_balance", "False")
            curr_cf = get_setting_value("max_earned_leave_carry_forward", "10")
            curr_contractor_hrs = get_setting_value("contractor_daily_working_hours", "9")
            curr_contractor_max_d = get_setting_value("contractor_max_leave_days", "3")

            st.markdown("##### Advance Notice Policies")
            col_adv1, col_adv2 = st.columns(2)
            with col_adv1:
                pl_cl_opts = ["3 Working Days", "4 Working Days", "0 (Disabled / Same Day Allowed)"]
                curr_idx = 0 if curr_pl_cl == "3" else (1 if curr_pl_cl == "4" else 2)
                pl_cl_sel = st.selectbox(
                    "PL / CL Advance Notice (Working Days) *",
                    pl_cl_opts,
                    index=curr_idx,
                    help="Policy requirement for Privilege Leave (PL) and Casual Leave (CL): must apply 3 or 4 working days in advance."
                )
            with col_adv2:
                adv_days = st.number_input(
                    "Global Advance Application Notice (Calendar Days)",
                    min_value=0, max_value=90, value=int(curr_adv) if curr_adv.isdigit() else 0,
                    help="General minimum days before leave start date for other leave types (0 = same-day allowed)."
                )

            st.markdown("##### Contractor Quota & Hourly Rules")
            col_cnt1, col_cnt2 = st.columns(2)
            with col_cnt1:
                cnt_hours = st.number_input(
                    "Contractor Standard Daily Hours",
                    min_value=1, max_value=24, value=int(curr_contractor_hrs) if curr_contractor_hrs.isdigit() else 9,
                    help="Standard hours in a working day for contractor hour-to-day conversion (Default: 9 hours)."
                )
            with col_cnt2:
                cnt_max_days = st.number_input(
                    "Contractor Max Consecutive Leave (Working Days)",
                    min_value=1, max_value=30, value=int(curr_contractor_max_d) if curr_contractor_max_d.isdigit() else 3,
                    help="Maximum working days (or hours equivalent) a contractor can apply per request (e.g. 3 days = 27 hours)."
                )

            st.markdown("##### Quotas & Balances")
            col_q1, col_q2 = st.columns(2)
            with col_q1:
                allow_neg = st.selectbox(
                    "Allow Negative Paid Leave Balance",
                    ["False (Strict quota enforcement)", "True (Allow employees to borrow future days)"],
                    index=0 if curr_neg.lower() == "false" else 1
                )
            with col_q2:
                max_cf = st.number_input(
                    "Max Earned Leave Carry Forward Limit (Days)",
                    min_value=0, max_value=45, value=int(curr_cf) if curr_cf.isdigit() else 10,
                    help="Maximum number of unused EL days rolled over to the next financial year."
                )

            save_policy = st.form_submit_button("Save Leave Policies", type="primary")

            if save_policy:
                pl_cl_val = "3" if "3" in pl_cl_sel else ("4" if "4" in pl_cl_sel else "0")
                updates = {
                    "pl_cl_advance_notice_working_days": pl_cl_val,
                    "advance_application_days": str(adv_days),
                    "contractor_daily_working_hours": str(cnt_hours),
                    "contractor_max_leave_days": str(cnt_max_days),
                    "allow_negative_balance": "True" if "True" in allow_neg else "False",
                    "max_earned_leave_carry_forward": str(max_cf)
                }
                ok, msg = bulk_update_settings(updates, user)
                if ok:
                    st.success("Leave policies updated successfully!")
                else:
                    st.error(msg)

    # Tab: Leave Types Management (Add, Modify, Remove)
    with tab_ltypes:
        st.subheader("Leave Types Configuration")
        st.caption("Add new leave types, modify quotas/rules, or deactivate/remove unused leave types.")

        all_lts = get_all_leave_types(active_only=False)
        lt_filter = st.selectbox(
            "Filter Leave Types",
            ["All", "Active Only", "Inactive Only"],
            key="settings_lt_filter"
        )
        filtered_lts = all_lts
        if lt_filter == "Active Only":
            filtered_lts = [lt for lt in all_lts if lt["is_active"]]
        elif lt_filter == "Inactive Only":
            filtered_lts = [lt for lt in all_lts if not lt["is_active"]]

        if filtered_lts:
            lt_rows = []
            for lt in filtered_lts:
                usage = get_leave_type_usage_count(lt["id"])
                lt_rows.append({
                    "ID": lt["id"],
                    "Code": lt["code"],
                    "Name": lt["name"],
                    "Pay Type": "Paid" if lt["is_paid"] else "Unpaid",
                    "Default Days": lt["default_days"],
                    "Carry Forward": f"Yes (Max {lt['max_carry_forward_days']}d)" if lt["is_carry_forward"] else "No",
                    "Status": "Active" if lt["is_active"] else "Inactive",
                    "Used In Apps": usage,
                    "Description": lt.get("description") or "—"
                })
            st.dataframe(pd.DataFrame(lt_rows), use_container_width=True, hide_index=True)
        else:
            st.info("No leave types match the selected filter.")

        st.markdown("---")
        lt_col_add, lt_col_edit = st.columns(2)

        with lt_col_add:
            st.markdown("##### Add New Leave Type")
            with st.form("add_leave_type_form", clear_on_submit=True):
                new_lt_code = st.text_input("Code *", placeholder="e.g. ML, BL, WFH").strip().upper()
                new_lt_name = st.text_input("Name *", placeholder="e.g. Bereavement Leave").strip()
                new_lt_days = st.number_input("Default Annual Allocation (Days)", min_value=0.0, max_value=365.0, value=0.0, step=0.5)
                new_lt_paid = st.checkbox("Paid Leave", value=True)
                new_lt_cf = st.checkbox("Allow Carry Forward", value=False)
                new_lt_max_cf = st.number_input("Max Carry Forward Days", min_value=0.0, max_value=365.0, value=0.0, step=0.5)
                new_lt_active = st.checkbox("Active (Available in Leave Form)", value=True)
                new_lt_desc = st.text_area("Description / Policy Note", placeholder="When and how this leave type should be used...").strip()

                if st.form_submit_button("Add Leave Type", type="primary", use_container_width=True):
                    ok_lt, _, msg_lt = create_leave_type(
                        code=new_lt_code,
                        name=new_lt_name,
                        default_days=new_lt_days,
                        is_paid=new_lt_paid,
                        is_carry_forward=new_lt_cf,
                        max_carry_forward_days=new_lt_max_cf,
                        description=new_lt_desc,
                        is_active=new_lt_active,
                        actor_user=user
                    )
                    if ok_lt:
                        st.success(msg_lt)
                        st.rerun()
                    else:
                        st.error(msg_lt)

        with lt_col_edit:
            st.markdown("##### Modify / Remove Leave Type")
            if not all_lts:
                st.info("No leave types available.")
            else:
                sel_lt = st.selectbox(
                    "Select Leave Type",
                    options=all_lts,
                    format_func=lambda x: f"{x['code']} — {x['name']} [{'Active' if x['is_active'] else 'Inactive'}]",
                    key="settings_edit_lt_select"
                )
                if sel_lt:
                    lt_id = sel_lt["id"]
                    with st.form(f"edit_leave_type_form_{lt_id}"):
                        ed_code = st.text_input("Code *", value=sel_lt["code"]).strip().upper()
                        ed_name = st.text_input("Name *", value=sel_lt["name"]).strip()
                        ed_days = st.number_input("Default Annual Allocation (Days)", min_value=0.0, max_value=365.0, value=float(sel_lt["default_days"]), step=0.5)
                        ed_paid = st.checkbox("Paid Leave", value=bool(sel_lt["is_paid"]))
                        ed_cf = st.checkbox("Allow Carry Forward", value=bool(sel_lt["is_carry_forward"]))
                        ed_max_cf = st.number_input("Max Carry Forward Days", min_value=0.0, max_value=365.0, value=float(sel_lt.get("max_carry_forward_days") or 0.0), step=0.5)
                        ed_active = st.checkbox("Active", value=bool(sel_lt["is_active"]))
                        ed_desc = st.text_area("Description / Policy Note", value=sel_lt.get("description") or "").strip()

                        if st.form_submit_button("Update Leave Type", type="primary", use_container_width=True):
                            ok_up, msg_up = update_leave_type(
                                leave_type_id=lt_id,
                                code=ed_code,
                                name=ed_name,
                                default_days=ed_days,
                                is_paid=ed_paid,
                                is_carry_forward=ed_cf,
                                max_carry_forward_days=ed_max_cf,
                                description=ed_desc,
                                is_active=ed_active,
                                actor_user=user
                            )
                            if ok_up:
                                st.success(msg_up)
                                st.rerun()
                            else:
                                st.error(msg_up)

                    lt_usage = get_leave_type_usage_count(lt_id)
                    if lt_usage > 0:
                        st.caption(f"⚠️ Linked to **{lt_usage}** leave application(s) — uncheck **Active** above to hide it from employees.")
                    else:
                        if st.button(f"Remove Leave Type '{sel_lt['code']}'", type="secondary", key=f"del_lt_btn_{lt_id}", use_container_width=True):
                            ok_del, msg_del = delete_leave_type(lt_id, actor_user=user)
                            if ok_del:
                                st.success(msg_del)
                                st.rerun()
                            else:
                                st.error(msg_del)

    # Tab: Approval Flow Configuration (Admin Only)
    with tab_flow:
        st.subheader("Approval Flow & Routing Configuration")
        st.caption("Define how leave requests are routed, who has approval authority, and whether short leaves are auto-approved.")

        curr_flow_mode = get_setting_value("approval_flow_mode", "manager_only")
        curr_auto_days_raw = get_setting_value("auto_approve_days_threshold", "0")
        try:
            curr_auto_days = float(curr_auto_days_raw)
        except ValueError:
            curr_auto_days = 0.0
        curr_req_rej = get_setting_value("require_rejection_reason", "True").lower() in ("true", "1", "yes")
        curr_allow_ovr = get_setting_value("allow_admin_override", "True").lower() in ("true", "1", "yes")
        curr_allow_self = get_setting_value("allow_self_approval", "False").lower() in ("true", "1", "yes")
        curr_esc_appr_raw = get_setting_value("escalation_approver_id", "")
        curr_esc_appr_id = int(curr_esc_appr_raw) if str(curr_esc_appr_raw).isdigit() else None

        eligible_approvers = get_eligible_project_managers()
        esc_appr_options = [{"id": None, "label": "— None (Fallback to System Administrators) —"}] + [
            {"id": m["id"], "label": f"{m['first_name']} {m['last_name']} ({m['emp_code']} | {m['role']})"}
            for m in eligible_approvers
        ]
        esc_appr_name = next((o["label"] for o in esc_appr_options if o["id"] == curr_esc_appr_id), "System Administrators")

        flow_labels = {
            "manager_only": "Standard: Reporting Manager (with Admin Override)",
            "manager_or_hr": "Dual Track: Reporting Manager or HR Team",
            "admin_only": "Centralized: Administrator Approval Only"
        }
        flow_chain_preview = {
            "manager_only": "Employee Submits → Reporting Manager Reviews (Admin can override) → Approved / Rejected",
            "manager_or_hr": "Employee Submits → Reporting Manager OR HR Manager Reviews → Approved / Rejected",
            "admin_only": "Employee Submits → Central Administrator Reviews Only → Approved / Rejected"
        }
        esc_suffix = f" | **Escalation Approver:** {esc_appr_name}" if curr_esc_appr_id else ""
        st.info(f"**Active Approval Chain:** {flow_chain_preview.get(curr_flow_mode, flow_chain_preview['manager_only'])}{esc_suffix}")

        with st.form("approval_flow_settings_form"):
            af_col1, af_col2 = st.columns(2)
            with af_col1:
                mode_keys = list(flow_labels.keys())
                mode_idx = mode_keys.index(curr_flow_mode) if curr_flow_mode in mode_keys else 0
                sel_flow_mode = st.selectbox(
                    "Approval Routing Mode *",
                    options=mode_keys,
                    index=mode_idx,
                    format_func=lambda k: flow_labels[k],
                    help="Controls which roles can review and approve leave applications."
                )
                esc_ids = [o["id"] for o in esc_appr_options]
                esc_idx = esc_ids.index(curr_esc_appr_id) if curr_esc_appr_id in esc_ids else 0
                sel_esc_appr = st.selectbox(
                    "Escalation Approver (Secondary / Escalated Queue)",
                    options=esc_appr_options,
                    index=esc_idx,
                    format_func=lambda o: o["label"],
                    help="Receives impending leave escalations and has authority to approve/reject escalated pending requests."
                )
                auto_days_in = st.number_input(
                    "Auto-Approve Short Leaves Up To (Days)",
                    min_value=0.0,
                    max_value=10.0,
                    value=curr_auto_days,
                    step=0.5,
                    help="Set to 0.0 to disable auto-approval. Leaves <= this duration are approved immediately upon submission."
                )
            with af_col2:
                st.markdown("**Governance & Guardrails**")
                req_rej_in = st.checkbox(
                    "Require Mandatory Remarks When Rejecting",
                    value=curr_req_rej,
                    help="Forces approvers to provide a written reason when rejecting a leave application."
                )
                allow_ovr_in = st.checkbox(
                    "Allow Administrative Decision Overrides",
                    value=curr_allow_ovr,
                    help="Allows Administrators to override manager decisions or force-update status with audit logging."
                )
                allow_self_in = st.checkbox(
                    "Allow Managers to Self-Approve Own Leave",
                    value=curr_allow_self,
                    help="If unchecked, Managers' own leave requests must be approved by an Administrator or higher manager."
                )

            save_flow = st.form_submit_button("Save Approval Flow Settings", type="primary")
            if save_flow:
                flow_updates = {
                    "approval_flow_mode": sel_flow_mode,
                    "escalation_approver_id": str(sel_esc_appr["id"]) if sel_esc_appr["id"] is not None else "",
                    "auto_approve_days_threshold": str(auto_days_in),
                    "require_rejection_reason": "True" if req_rej_in else "False",
                    "allow_admin_override": "True" if allow_ovr_in else "False",
                    "allow_self_approval": "True" if allow_self_in else "False",
                }
                ok_fl, msg_fl = bulk_update_settings(flow_updates, user)
                if ok_fl:
                    st.success("Approval flow configuration updated successfully!")
                    st.rerun()
                else:
                    st.error(msg_fl)

        st.markdown("---")
        st.markdown("##### Department-Specific & Leave-Type-Specific Routing Overrides")
        st.caption("Override the global approval flow for specific departments or leave types (Priority: Leave Type > Department > Global).")

        def _load_overrides(setting_key: str) -> dict:
            raw = get_setting_value(setting_key, "{}")
            try:
                parsed = json.loads(raw) if raw else {}
                return parsed if isinstance(parsed, dict) else {}
            except Exception:
                return {}

        dept_overrides = _load_overrides("approval_flow_dept_overrides")
        lt_overrides = _load_overrides("approval_flow_leave_type_overrides")

        all_depts = execute_query("SELECT id, name FROM departments ORDER BY name;", fetch_all=True) or []
        all_ltypes = get_all_leave_types(active_only=True) or []
        approver_opts = [{"id": None, "label": "— Default (Based on Routing Mode) —"}] + [
            {"id": m["id"], "label": f"{m['first_name']} {m['last_name']} ({m['emp_code']} | {m['role']})"}
            for m in eligible_approvers
        ]
        approver_label_map = {o["id"]: o["label"] for o in approver_opts}

        ov_col1, ov_col2 = st.columns(2)

        with ov_col1:
            st.markdown("**1. Department Routing Overrides**")
            if dept_overrides:
                dept_name_map = {str(d["id"]): d["name"] for d in all_depts}
                dept_rows = []
                for dk, dv in dept_overrides.items():
                    appr_id = dv.get("approver_id")
                    dept_rows.append({
                        "Department": dept_name_map.get(str(dk), f"Dept #{dk}"),
                        "Routing Mode": flow_labels.get(dv.get("flow_mode", ""), dv.get("flow_mode", "")),
                        "Specific Approver": approver_label_map.get(appr_id, "Default"),
                    })
                st.dataframe(pd.DataFrame(dept_rows), use_container_width=True, hide_index=True)

            if all_depts:
                with st.form("dept_routing_override_form"):
                    sel_dept = st.selectbox(
                        "Department",
                        options=all_depts,
                        format_func=lambda d: d["name"],
                        key="ov_dept_sel"
                    )
                    sel_dept_mode = st.selectbox(
                        "Routing Mode",
                        options=list(flow_labels.keys()),
                        format_func=lambda k: flow_labels[k],
                        key="ov_dept_mode"
                    )
                    sel_dept_appr = st.selectbox(
                        "Specific Approver (Optional)",
                        options=approver_opts,
                        format_func=lambda o: o["label"],
                        key="ov_dept_appr"
                    )
                    d_b1, d_b2 = st.columns(2)
                    with d_b1:
                        save_dept_ov = st.form_submit_button("Save Dept Rule", type="primary", use_container_width=True)
                    with d_b2:
                        clear_dept_ov = st.form_submit_button("Remove Dept Rule", use_container_width=True)

                    if save_dept_ov:
                        dept_overrides[str(sel_dept["id"])] = {
                            "flow_mode": sel_dept_mode,
                            "approver_id": sel_dept_appr["id"],
                        }
                        ok_d, msg_d = update_setting("approval_flow_dept_overrides", json.dumps(dept_overrides), user)
                        if ok_d:
                            st.success(f"Saved routing rule for {sel_dept['name']}.")
                            st.rerun()
                        else:
                            st.error(msg_d)
                    if clear_dept_ov:
                        if str(sel_dept["id"]) in dept_overrides:
                            dept_overrides.pop(str(sel_dept["id"]), None)
                            ok_d, msg_d = update_setting("approval_flow_dept_overrides", json.dumps(dept_overrides), user)
                            if ok_d:
                                st.success(f"Removed routing override for {sel_dept['name']}.")
                                st.rerun()
                            else:
                                st.error(msg_d)
                        else:
                            st.info(f"No override configured for {sel_dept['name']}.")

        with ov_col2:
            st.markdown("**2. Leave-Type Routing Overrides**")
            if lt_overrides:
                lt_name_map = {str(lt["id"]): f"{lt['name']} ({lt['code']})" for lt in all_ltypes}
                lt_rows = []
                for lk, lv in lt_overrides.items():
                    appr_id = lv.get("approver_id")
                    lt_rows.append({
                        "Leave Type": lt_name_map.get(str(lk), f"Type #{lk}"),
                        "Routing Mode": flow_labels.get(lv.get("flow_mode", ""), lv.get("flow_mode", "")),
                        "Specific Approver": approver_label_map.get(appr_id, "Default"),
                    })
                st.dataframe(pd.DataFrame(lt_rows), use_container_width=True, hide_index=True)

            if all_ltypes:
                with st.form("lt_routing_override_form"):
                    sel_lt = st.selectbox(
                        "Leave Type",
                        options=all_ltypes,
                        format_func=lambda lt: f"{lt['name']} ({lt['code']})",
                        key="ov_lt_sel"
                    )
                    sel_lt_mode = st.selectbox(
                        "Routing Mode",
                        options=list(flow_labels.keys()),
                        format_func=lambda k: flow_labels[k],
                        key="ov_lt_mode"
                    )
                    sel_lt_appr = st.selectbox(
                        "Specific Approver (Optional)",
                        options=approver_opts,
                        format_func=lambda o: o["label"],
                        key="ov_lt_appr"
                    )
                    l_b1, l_b2 = st.columns(2)
                    with l_b1:
                        save_lt_ov = st.form_submit_button("Save Leave-Type Rule", type="primary", use_container_width=True)
                    with l_b2:
                        clear_lt_ov = st.form_submit_button("Remove Leave-Type Rule", use_container_width=True)

                    if save_lt_ov:
                        lt_overrides[str(sel_lt["id"])] = {
                            "flow_mode": sel_lt_mode,
                            "approver_id": sel_lt_appr["id"],
                        }
                        ok_l, msg_l = update_setting("approval_flow_leave_type_overrides", json.dumps(lt_overrides), user)
                        if ok_l:
                            st.success(f"Saved routing rule for {sel_lt['name']}.")
                            st.rerun()
                        else:
                            st.error(msg_l)
                    if clear_lt_ov:
                        if str(sel_lt["id"]) in lt_overrides:
                            lt_overrides.pop(str(sel_lt["id"]), None)
                            ok_l, msg_l = update_setting("approval_flow_leave_type_overrides", json.dumps(lt_overrides), user)
                            if ok_l:
                                st.success(f"Removed routing override for {sel_lt['name']}.")
                                st.rerun()
                            else:
                                st.error(msg_l)
                        else:
                            st.info(f"No override configured for {sel_lt['name']}.")

    # Tab 4: Project Codes Management (Admin Only)
    with tab_proj:
        render_project_management(show_banner=False)

    # Tab 4: Security & Sessions
    with tab_sec:
        st.subheader("Authentication & Session Controls")
        with st.form("security_settings_form"):
            curr_lockout_attempts = get_setting_value("max_login_attempts", "5")
            curr_lockout_mins = get_setting_value("lockout_duration_minutes", "15")
            curr_session_hrs = get_setting_value("session_expiry_hours", "8")

            max_attempts = st.number_input(
                "Max Failed Login Attempts Before Lockout",
                min_value=3, max_value=10, value=int(curr_lockout_attempts) if curr_lockout_attempts.isdigit() else 5
            )
            lockout_mins = st.number_input(
                "Account Lockout Duration (Minutes)",
                min_value=5, max_value=120, value=int(curr_lockout_mins) if curr_lockout_mins.isdigit() else 15
            )
            session_hrs = st.number_input(
                "Session Inactivity Expiry (Hours)",
                min_value=1, max_value=24, value=int(curr_session_hrs) if curr_session_hrs.isdigit() else 8
            )

            save_sec = st.form_submit_button("Save Security Parameters", type="primary")

            if save_sec:
                updates = {
                    "max_login_attempts": str(max_attempts),
                    "lockout_duration_minutes": str(lockout_mins),
                    "session_expiry_hours": str(session_hrs)
                }
                ok, msg = bulk_update_settings(updates, user)
                if ok:
                    st.success("Security settings updated successfully!")
                else:
                    st.error(msg)

    # Tab 4: Microsoft Entra ID (Azure AD) SSO
    with tab_entra:
        st.subheader("Microsoft Entra ID (Azure AD) OIDC Single Sign-On")
        st.caption("Enable OpenID Connect authentication to allow employees to sign in using their corporate Microsoft work or school account.")

        cfg = get_entra_sso_config()

        # Status Pill
        status_color = "#15803D" if cfg["enabled"] and cfg["client_id"] else ("#B45309" if cfg["enabled"] else "#64748B")
        status_text = "Configured & Active" if cfg["enabled"] and cfg["client_id"] else ("Enabled (Credentials Incomplete)" if cfg["enabled"] else "Disabled")
        render_html(f"""
<div style="background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 12px; padding: 0.9rem 1.2rem; margin-bottom: 1.25rem; display: flex; justify-content: space-between; align-items: center;">
<div style="display: flex; align-items: center; gap: 0.75rem;">
{render_microsoft_svg_icon(24)}
<div>
<strong style="color: #0F172A; font-size: 0.95rem;">Microsoft Entra ID Protocol: OpenID Connect (v2.0)</strong>
<div style="font-size: 0.78rem; color: #64748B;">Discovery: <code>https://login.microsoftonline.com/{cfg['tenant_id']}/v2.0/.well-known/openid-configuration</code></div>
</div>
</div>
<div>
<span style="background: {status_color}20; color: {status_color}; font-weight: 700; font-size: 0.78rem; padding: 4px 10px; border-radius: 9999px;">
● {status_text}
</span>
</div>
</div>
""")

        with st.form("entra_sso_settings_form"):
            c_en, c_prov = st.columns(2)
            with c_en:
                entra_enabled = st.checkbox("Enable Microsoft Entra ID SSO", value=cfg["enabled"])
            with c_prov:
                entra_auto_prov = st.checkbox("Auto-Provision New Users on First Login", value=cfg["auto_provision"],
                                             help="Automatically creates employee profile, login credentials, and initial leave quotas when a new employee signs in with Microsoft.")

            col1, col2 = st.columns(2)
            with col1:
                tenant_in = st.text_input("Tenant ID", value=cfg["tenant_id"],
                                         help="Enter your Azure Directory (tenant) ID GUID, or 'common' / 'organizations'.")
                client_id_in = st.text_input("Application (Client) ID", value=cfg["client_id"],
                                             help="The Application (client) ID from your Azure App Registration.")
                redirect_uri_in = st.text_input("OAuth Redirect URI", value=cfg["redirect_uri"],
                                                help="Must match a Redirect URI configured in Azure Portal (e.g. http://localhost:8501).")

            with col2:
                client_secret_in = st.text_input("Client Secret", value=cfg["client_secret"], type="password",
                                                 help="The client secret value generated in Azure Portal under Certificates & secrets.")
                default_role_in = st.selectbox(
                    "Default Role for Auto-Provisioned Users",
                    ["Employee", "Manager"],
                    index=0 if cfg["default_role"] == "Employee" else 1,
                    help="Role assigned to newly provisioned users who sign in via Entra ID SSO."
                )

            save_entra = st.form_submit_button("Save Entra ID SSO Settings", type="primary")
            if save_entra:
                updates = {
                    "entra_sso_enabled": "True" if entra_enabled else "False",
                    "entra_auto_provision": "True" if entra_auto_prov else "False",
                    "entra_tenant_id": tenant_in.strip(),
                    "entra_client_id": client_id_in.strip(),
                    "entra_client_secret": client_secret_in.strip(),
                    "entra_redirect_uri": redirect_uri_in.strip(),
                    "entra_default_role": default_role_in
                }
                ok, msg = bulk_update_settings(updates, user)
                if ok:
                    st.success("Microsoft Entra ID SSO settings updated successfully!")
                    st.rerun()
                else:
                    st.error(msg)

        # Connection Diagnostic Tool
        st.markdown("##### Test Entra ID Connection & Endpoints")
        c_test1, c_test2 = st.columns([3, 1])
        with c_test1:
            test_tenant = st.text_input("Tenant to Test", value=cfg["tenant_id"], key="test_tenant_input")
        with c_test2:
            st.markdown("<div style='margin-top: 1.8rem;'></div>", unsafe_allow_html=True)
            if st.button("Test Endpoint", use_container_width=True):
                with st.spinner("Connecting to Microsoft Entra ID OpenID Discovery..."):
                    ok, msg = test_entra_connection(test_tenant, cfg["client_id"])
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)

        # Azure Portal App Registration Walkthrough
        with st.expander("How to Register Diaas in Microsoft Entra ID (Azure Portal)"):
            st.markdown("""
1. Navigate to **Microsoft Entra ID (formerly Azure Active Directory)** in the [Azure Portal](https://portal.azure.com/).
2. Select **App registrations** > **New registration**.
3. Set Name to `Diaas Leave Management`.
4. Select Supported account types (e.g. *Accounts in this organizational directory only* or *Multitenant*).
5. Under **Redirect URI (optional)**, select platform **Web** and enter `http://localhost:8501` (or your production URL).
6. Click **Register**. Copy the **Application (client) ID** and **Directory (tenant) ID** into the fields above.
7. Under **Certificates & secrets**, create a **New client secret** and paste its value into the **Client Secret** field above.
8. Under **API permissions**, ensure `User.Read` (delegated) is granted.
""")

    # Tab 5: External DB Authentication
    with tab_ext:
        st.subheader("MySQL / MariaDB Authentication Integration")
        st.markdown("""
            Configure connection to your external database for **Dual Authentication**.
            When enabled, users logging in are verified against your external database using salted SHA-256 / SHA-512.
            If the external database is unreachable or the user is a local admin, the system automatically falls back to local accounts.
        """)

        from services.external_auth_service import test_external_db_connection
        from config import external_auth_config

        curr_enabled = get_setting_value("external_auth_enabled", str(external_auth_config.ENABLED))
        curr_host = get_setting_value("external_auth_db_host", external_auth_config.DB_HOST)
        curr_port = get_setting_value("external_auth_db_port", str(external_auth_config.DB_PORT))
        curr_user = get_setting_value("external_auth_db_user", external_auth_config.DB_USER)
        curr_pass = get_setting_value("external_auth_db_password", external_auth_config.DB_PASSWORD)
        curr_db = get_setting_value("external_auth_db_name", external_auth_config.DB_NAME)
        curr_tbl = get_setting_value("external_auth_table", external_auth_config.TABLE)
        curr_ucol = get_setting_value("external_auth_user_col", external_auth_config.USER_COL)
        curr_ecol = get_setting_value("external_auth_email_col", external_auth_config.EMAIL_COL)
        curr_pcol = get_setting_value("external_auth_pass_col", external_auth_config.PASS_COL)
        curr_scol = get_setting_value("external_auth_salt_col", external_auth_config.SALT_COL)
        curr_algo = get_setting_value("external_auth_hash_algo", external_auth_config.HASH_ALGO)
        curr_pos = get_setting_value("external_auth_salt_position", external_auth_config.SALT_POSITION)
        curr_phone = get_setting_value("external_auth_phone_col", external_auth_config.PHONE_COL)
        curr_desig = get_setting_value("external_auth_designation_col", external_auth_config.DESIGNATION_COL)
        curr_join = get_setting_value("external_auth_joining_date_col", external_auth_config.JOINING_DATE_COL)
        curr_status = get_setting_value("external_auth_status_col", external_auth_config.STATUS_COL)
        curr_dob = get_setting_value("external_auth_dob_col", external_auth_config.DOB_COL)
        curr_mgr = get_setting_value("external_auth_manager_col", external_auth_config.MANAGER_COL)

        with st.form("ext_auth_form"):
            enable_ext = st.toggle("Enable External Database Authentication", value=(curr_enabled.lower() == "true"))

            c1, c2, c3 = st.columns(3)
            with c1:
                db_host = st.text_input("Database Host", value=curr_host, placeholder="e.g. localhost or db.company.com")
            with c2:
                db_port = st.number_input("Database Port", min_value=1, max_value=65535, value=int(curr_port) if curr_port.isdigit() else 3306)
            with c3:
                db_name = st.text_input("Database Name", value=curr_db, placeholder="e.g. company_db")

            c4, c5 = st.columns(2)
            with c4:
                db_user = st.text_input("Database Username", value=curr_user, placeholder="e.g. root or app_user")
            with c5:
                db_pass = st.text_input("Database Password", value=curr_pass, type="password", placeholder="••••••••")

            st.markdown("##### Core Credentials & Identity Mappings")
            c6, c7, c8 = st.columns(3)
            with c6:
                db_table = st.text_input("User Table Name", value=curr_tbl, placeholder="e.g. users or employees")
            with c7:
                col_user = st.text_input("Username Column", value=curr_ucol, placeholder="username")
            with c8:
                col_email = st.text_input("Email Column", value=curr_ecol, placeholder="email")

            c9, c10, c11 = st.columns(3)
            with c9:
                col_pass = st.text_input("Password Hash Column", value=curr_pcol, placeholder="password")
            with c10:
                col_salt = st.text_input("Salt Column (optional if embedded)", value=curr_scol, placeholder="salt")
            with c11:
                hash_algo = st.selectbox("Hash Algorithm", ["sha256", "sha512"], index=0 if curr_algo.lower() == "sha256" else 1)

            salt_pos = st.selectbox(
                "Salt Order / Placement",
                ["prefix (salt + password)", "suffix (password + salt)", "embedded (salt$hash or hash:salt in password column)"],
                index=0 if "prefix" in curr_pos else (1 if "suffix" in curr_pos else 2)
            )

            st.markdown("##### Extended Employee Profile Attributes")
            a1, a2, a3 = st.columns(3)
            with a1:
                col_phone = st.text_input("Phone Number Column", value=curr_phone, placeholder="phone")
            with a2:
                col_desig = st.text_input("Designation / Title Column", value=curr_desig, placeholder="designation")
            with a3:
                col_join = st.text_input("Joining / Hire Date Column", value=curr_join, placeholder="joining_date")

            a4, a5, a6 = st.columns(3)
            with a4:
                col_status = st.text_input("Status Column", value=curr_status, placeholder="status (Active/Inactive)")
            with a5:
                col_dob = st.text_input("Date of Birth Column", value=curr_dob, placeholder="date_of_birth")
            with a6:
                col_mgr = st.text_input("Manager Identifier Column", value=curr_mgr, placeholder="manager_id / manager_email")

            submit_ext = st.form_submit_button("Save External Auth & Attribute Mappings", type="primary", use_container_width=True)

            if submit_ext:
                pos_val = "prefix" if "prefix" in salt_pos else ("suffix" if "suffix" in salt_pos else "embedded")
                updates = {
                    "external_auth_enabled": "True" if enable_ext else "False",
                    "external_auth_db_host": db_host.strip(),
                    "external_auth_db_port": str(db_port),
                    "external_auth_db_user": db_user.strip(),
                    "external_auth_db_password": db_pass.strip(),
                    "external_auth_db_name": db_name.strip(),
                    "external_auth_table": db_table.strip(),
                    "external_auth_user_col": col_user.strip(),
                    "external_auth_email_col": col_email.strip(),
                    "external_auth_pass_col": col_pass.strip(),
                    "external_auth_salt_col": col_salt.strip(),
                    "external_auth_hash_algo": hash_algo.strip(),
                    "external_auth_salt_position": pos_val,
                    "external_auth_phone_col": col_phone.strip(),
                    "external_auth_designation_col": col_desig.strip(),
                    "external_auth_joining_date_col": col_join.strip(),
                    "external_auth_status_col": col_status.strip(),
                    "external_auth_dob_col": col_dob.strip(),
                    "external_auth_manager_col": col_mgr.strip()
                }
                ok, msg = bulk_update_settings(updates, user)
                if ok:
                    st.success("External database authentication and attribute settings saved successfully!")
                else:
                    st.error(msg)

        # Operational Action Buttons
        col_test, col_sync = st.columns([1, 1])
        with col_test:
            if st.button("Test External DB Connection", use_container_width=True):
                test_cfg = {
                    "host": get_setting_value("external_auth_db_host", external_auth_config.DB_HOST),
                    "port": int(get_setting_value("external_auth_db_port", str(external_auth_config.DB_PORT))),
                    "user": get_setting_value("external_auth_db_user", external_auth_config.DB_USER),
                    "password": get_setting_value("external_auth_db_password", external_auth_config.DB_PASSWORD),
                    "database": get_setting_value("external_auth_db_name", external_auth_config.DB_NAME),
                    "table": get_setting_value("external_auth_table", external_auth_config.TABLE)
                }
                with st.spinner("Testing connection to external database..."):
                    conn_ok, conn_msg = test_external_db_connection(test_cfg)
                    if conn_ok:
                        st.success(conn_msg)
                    else:
                        st.error(conn_msg)

        with col_sync:
            if st.button("Sync All Users from External DB Now", type="primary", use_container_width=True):
                from services.external_auth_service import sync_all_external_users
                with st.spinner("Pulling directory records, mapping attributes, and synchronizing profiles..."):
                    created, updated, errors = sync_all_external_users(current_user=user)
                    st.success(f"Directory Sync Complete: **{created} created**, **{updated} updated**.")
                    if errors:
                        with st.expander(f"Sync Notices / Warnings ({len(errors)})"):
                            for err in errors:
                                st.write(f"- {err}")

    # Tab 5: Email Notifications & Escalations
    with tab_email:
        st.subheader("Email Notifications & Automated Escalations")

        # Load current dynamic notification & escalation rules
        curr_sub_en = get_setting_value("notify_on_submit_enabled", "True").lower() in ("true", "1", "yes")
        curr_sub_mgr = get_setting_value("notify_submit_manager", "True").lower() in ("true", "1", "yes")
        curr_sub_hr = get_setting_value("notify_submit_hr", "True").lower() in ("true", "1", "yes")
        curr_sub_adm = get_setting_value("notify_submit_admin", "True").lower() in ("true", "1", "yes")
        curr_sub_extra = get_setting_value("notify_submit_extra_emails", "")

        curr_esc_en = get_setting_value("approver_escalation_enabled", "True").lower() in ("true", "1", "yes")
        raw_esc_days = get_setting_value("approver_escalation_days_before", "2")
        curr_esc_days = int(raw_esc_days) if str(raw_esc_days).isdigit() else 2

        curr_rem_en = get_setting_value("requestee_reminder_enabled", "True").lower() in ("true", "1", "yes")
        raw_rem_days = get_setting_value("requestee_reminder_days_before", "1")
        curr_rem_days = int(raw_rem_days) if str(raw_rem_days).isdigit() else 1

        active_recips = []
        if curr_sub_mgr:
            active_recips.append("Reporting Manager")
        if curr_sub_hr:
            active_recips.append("HR Team")
        if curr_sub_adm:
            active_recips.append("Administrators")
        recip_str = ", ".join(active_recips) if active_recips else "No default roles selected"
        if curr_sub_extra:
            recip_str += f" (+ {curr_sub_extra})"

        st.markdown(f"""
            Configure SMTP email delivery settings, dynamic notification recipients, and automated reminder escalations:
            - **Email on submission**: {'✅ Enabled — Delivered to ' + recip_str if curr_sub_en else '⏸️ Disabled'}
            - **{curr_esc_days}-Day Approver Escalation**: {'✅ Enabled — Follow-back sent to approvers ' + str(curr_esc_days) + ' day(s) prior to leave start date if unapproved.' if curr_esc_en else '⏸️ Disabled'}
            - **{curr_rem_days}-Day Requestee Reminder**: {'✅ Enabled — Handover notice sent to approved employees ' + str(curr_rem_days) + ' day(s) prior to leave start date.' if curr_rem_en else '⏸️ Disabled'}
        """)

        # Quick Trigger Action
        col_rem1, col_rem2 = st.columns([2, 1])
        with col_rem1:
            st.info("**Automated Scheduler:** Impending leave reminders scan automatically on every dashboard visit and can also be triggered manually below.")
        with col_rem2:
            if st.button("Run Reminders Scan Now", type="primary", use_container_width=True):
                with st.spinner("Scanning pending and approved applications for impending reminders..."):
                    res = check_and_send_impending_leave_reminders()
                    st.success(f"Reminders Scan Complete: Dispatched **{res['approver_reminders_sent']} Approver Escalation(s)** and **{res['requestee_reminders_sent']} Employee Handover Reminder(s)**.")
                    if res.get("logs"):
                        for l in res["logs"]:
                            st.write(f"- {l}")

        # Dynamic Notification & Escalation Rules Section
        st.markdown("---")
        st.markdown("##### Dynamic Notification & Escalation Rules")
        st.caption("Customize who receives leave submission emails and adjust reminder lead times at any time.")

        with st.form("notification_escalation_rules_form"):
            r_col1, r_col2, r_col3 = st.columns(3)
            with r_col1:
                st.markdown("**1. Email on Submission**")
                sub_en_in = st.checkbox("Enable Submission Emails", value=curr_sub_en, key="dyn_sub_en")
                sub_mgr_in = st.checkbox("Notify Reporting Manager", value=curr_sub_mgr, key="dyn_sub_mgr")
                sub_hr_in = st.checkbox("Notify HR Team", value=curr_sub_hr, key="dyn_sub_hr")
                sub_adm_in = st.checkbox("Notify Administrators", value=curr_sub_adm, key="dyn_sub_adm")
                sub_extra_in = st.text_input(
                    "Additional CC Emails (Optional)",
                    value=curr_sub_extra,
                    placeholder="e.g. ops@diaas.in, lead@diaas.in",
                    help="Comma-separated email addresses to also notify on every leave submission."
                )
            with r_col2:
                st.markdown("**2. Approver Escalation**")
                esc_en_in = st.checkbox("Enable Approver Escalation", value=curr_esc_en, key="dyn_esc_en")
                esc_days_in = st.number_input(
                    "Escalate Before Leave Start (Days)",
                    min_value=1,
                    max_value=30,
                    value=max(1, curr_esc_days),
                    help="Send follow-back reminder to approver N days before leave start date if still Pending."
                )
            with r_col3:
                st.markdown("**3. Requestee Handover Reminder**")
                rem_en_in = st.checkbox("Enable Requestee Reminder", value=curr_rem_en, key="dyn_rem_en")
                rem_days_in = st.number_input(
                    "Remind Before Leave Start (Days)",
                    min_value=1,
                    max_value=30,
                    value=max(1, curr_rem_days),
                    help="Send handover reminder to approved employee N days before leave start date."
                )

            save_rules = st.form_submit_button("Save Notification & Escalation Rules", type="primary")
            if save_rules:
                rule_updates = {
                    "notify_on_submit_enabled": "True" if sub_en_in else "False",
                    "notify_submit_manager": "True" if sub_mgr_in else "False",
                    "notify_submit_hr": "True" if sub_hr_in else "False",
                    "notify_submit_admin": "True" if sub_adm_in else "False",
                    "notify_submit_extra_emails": sub_extra_in.strip(),
                    "approver_escalation_enabled": "True" if esc_en_in else "False",
                    "approver_escalation_days_before": str(int(esc_days_in)),
                    "requestee_reminder_enabled": "True" if rem_en_in else "False",
                    "requestee_reminder_days_before": str(int(rem_days_in)),
                }
                ok_rules, msg_rules = bulk_update_settings(rule_updates, user)
                if ok_rules:
                    st.success("Notification & escalation rules updated successfully!")
                    st.rerun()
                else:
                    st.error(msg_rules)

        st.markdown("---")
        st.markdown("##### Email Templates by Notification Type")
        st.caption("Customize the subject, headline, badge, and body text for each automated email type.")

        tpl_keys = list(EMAIL_TEMPLATE_DEFINITIONS.keys())
        selected_tpl_key = st.selectbox(
            "Select Email Type",
            options=tpl_keys,
            format_func=lambda k: EMAIL_TEMPLATE_DEFINITIONS[k]["label"],
            key="email_template_type_selector"
        )
        tpl_defn = EMAIL_TEMPLATE_DEFINITIONS[selected_tpl_key]
        curr_tpl = get_email_template(selected_tpl_key)

        st.info(
            f"**{tpl_defn['label']}:** {tpl_defn['description']}\n\n"
            f"**Available Placeholders:** `{'`, `'.join(tpl_defn['placeholders'])}`"
        )

        with st.form(f"email_template_form_{selected_tpl_key}"):
            tpl_subject_in = st.text_input("Email Subject", value=curr_tpl["subject"])
            t_col1, t_col2 = st.columns(2)
            with t_col1:
                tpl_headline_in = st.text_input("Email Headline", value=curr_tpl["headline"])
            with t_col2:
                tpl_badge_in = st.text_input("Header Badge Label", value=curr_tpl["badge"])
            tpl_body_in = st.text_area(
                "Email Body",
                value=curr_tpl["body"],
                height=160,
                help="Separate paragraphs with a blank line. Supported placeholders will be replaced automatically."
            )

            btn_col1, btn_col2 = st.columns([3, 1])
            with btn_col1:
                save_tpl = st.form_submit_button("Save Email Template", type="primary", use_container_width=True)
            with btn_col2:
                reset_tpl = st.form_submit_button("Reset to Default", use_container_width=True)

            if save_tpl:
                ok_tpl, msg_tpl = save_email_template(
                    selected_tpl_key,
                    tpl_subject_in,
                    tpl_headline_in,
                    tpl_badge_in,
                    tpl_body_in,
                    user,
                )
                if ok_tpl:
                    st.success(f"Template for '{tpl_defn['label']}' saved successfully!")
                    st.rerun()
                else:
                    st.error(msg_tpl)

            if reset_tpl:
                ok_rst, msg_rst = reset_email_template(selected_tpl_key, user)
                if ok_rst:
                    st.success(f"Template for '{tpl_defn['label']}' reset to default!")
                    st.rerun()
                else:
                    st.error(msg_rst)

        with st.expander("Preview Rendered Email Template", expanded=False):
            sample_ctx = {
                "application_no": "LV-2026-0025",
                "applicant_name": "Emtiaz Ahmed",
                "applicant_code": "2026025",
                "recipient_name": "Sumesh Shaji",
                "role_title": "Reporting Manager",
                "approver_name": "Sumesh Shaji",
                "employee_name": "Emtiaz Ahmed",
                "manager_name": "Sumesh Shaji",
                "leave_type": "Casual Leave",
                "leave_source": "Internal Office (DI-0001)",
                "start_date": "2026-12-15",
                "end_date": "2026-12-16",
                "duration": "2.0 working day(s)",
                "total_days": "2.0",
                "reason": "Personal family commitment",
                "comments": "Approved. Please ensure handover.",
                "portal_url": get_portal_url(),
            }
            preview_subject = _render_template_text(curr_tpl["subject"], sample_ctx)
            preview_headline = _render_template_text(curr_tpl["headline"], sample_ctx)
            preview_badge = _render_template_text(curr_tpl["badge"], sample_ctx)
            preview_body = _render_template_text(curr_tpl["body"], sample_ctx)
            st.markdown(f"**Subject:** `{preview_subject}`")
            preview_html = format_diaas_email_html(
                headline=preview_headline,
                greeting="Hello Sample Recipient",
                content_paragraphs=_body_to_html_paragraphs(preview_body),
                meta_table={"Application No": "LV-2026-0025", "Leave Type": "Casual Leave", "Dates": "2026-12-15 to 2026-12-16"},
                action_url=sample_ctx["portal_url"],
                action_label="Open Diaas Portal",
                badge_text=preview_badge,
            )
            st.components.v1.html(preview_html, height=420, scrolling=True)

        st.markdown("---")
        st.markdown("##### SMTP Mail Server Configuration")
        st.caption("Configure outgoing email delivery to dispatch transactional notifications to employees and managers.")

        # Preset Quick Pickers
        st.markdown("**Quick Fill Provider Presets:**")
        p_col1, p_col2, p_col3, p_col4 = st.columns(4)
        with p_col1:
            if st.button("Gmail Preset", use_container_width=True):
                st.session_state["smtp_host_override"] = "smtp.gmail.com"
                st.session_state["smtp_port_override"] = 587
                st.session_state["smtp_mock_override"] = False
                st.rerun()
        with p_col2:
            if st.button("Office 365 Preset", use_container_width=True):
                st.session_state["smtp_host_override"] = "smtp.office365.com"
                st.session_state["smtp_port_override"] = 587
                st.session_state["smtp_mock_override"] = False
                st.rerun()
        with p_col3:
            if st.button("Local MailHog (1025)", use_container_width=True):
                st.session_state["smtp_host_override"] = "localhost"
                st.session_state["smtp_port_override"] = 1025
                st.session_state["smtp_mock_override"] = False
                st.rerun()
        with p_col4:
            if st.button("Simulated (Mock)", use_container_width=True):
                st.session_state["smtp_mock_override"] = True
                st.rerun()

        curr_smtp_en = get_setting_value("smtp_enabled", "True")
        curr_mock = "False" if st.session_state.get("smtp_mock_override") is False else ("True" if st.session_state.get("smtp_mock_override") is True else get_setting_value("smtp_mock_mode", "True"))
        curr_host = st.session_state.get("smtp_host_override") or get_setting_value("smtp_host", "smtp.gmail.com")
        curr_port_val = st.session_state.get("smtp_port_override") or get_setting_value("smtp_port", "587")
        curr_port = int(curr_port_val) if str(curr_port_val).isdigit() else 587
        curr_user = get_setting_value("smtp_user", "notifications@diaas.com")
        curr_pass = get_setting_value("smtp_password", "")
        curr_from = get_setting_value("smtp_from_email", "notifications@diaas.com")
        curr_name = get_setting_value("smtp_from_name", "Diaas Leave Management")
        curr_portal_url = get_setting_value("portal_url", get_setting_value("entra_redirect_uri", "http://localhost:8501"))

        with st.form("email_settings_form"):
            c_e1, c_e2 = st.columns(2)
            with c_e1:
                smtp_en = st.checkbox("Enable Outgoing Email Service", value=(curr_smtp_en.lower() == "true"))
                smtp_mock = st.checkbox(
                    "Simulated / Mock Mode (Save to database only, do not connect to real mail server)",
                    value=(curr_mock.lower() == "true"),
                    help="Uncheck this box to send actual live emails to recipient inboxes over the network."
                )
                host_in = st.text_input("SMTP Host", value=curr_host, help="e.g. smtp.gmail.com, smtp.office365.com, or localhost")
                port_in = st.number_input("SMTP Port", value=curr_port, min_value=1, max_value=65535, help="Usually 587 (STARTTLS) or 465 (SSL)")
                portal_url_in = st.text_input("Application Portal Base URL", value=curr_portal_url, help="The URL approvers will be directed to when clicking 'Open Portal to Review' in notification emails (e.g. http://localhost:8501 or https://your-domain.com)")
            with c_e2:
                from_name_in = st.text_input("Sender Display Name", value=curr_name)
                from_email_in = st.text_input("Sender Email Address", value=curr_from)
                user_in = st.text_input("SMTP Username / Account", value=curr_user, help="Your full email address or SMTP login username")
                pass_in = st.text_input("SMTP Password / App Key", value=curr_pass, type="password", help="For Gmail, use a 16-character Google App Password (not your account password)")

            save_smtp = st.form_submit_button("Save Email Configuration", type="primary")
            if save_smtp:
                smtp_updates = {
                    "smtp_enabled": "True" if smtp_en else "False",
                    "smtp_mock_mode": "True" if smtp_mock else "False",
                    "smtp_host": host_in.strip(),
                    "smtp_port": str(port_in),
                    "smtp_from_name": from_name_in.strip(),
                    "smtp_from_email": from_email_in.strip(),
                    "smtp_user": user_in.strip(),
                    "smtp_password": pass_in.strip(),
                    "portal_url": portal_url_in.strip()
                }
                ok, msg = bulk_update_settings(smtp_updates, user)
                if ok:
                    st.success("SMTP email configuration saved successfully!")
                    # Clear session overrides
                    st.session_state.pop("smtp_host_override", None)
                    st.session_state.pop("smtp_port_override", None)
                    st.session_state.pop("smtp_mock_override", None)
                    st.rerun()
                else:
                    st.error(msg)

        # Informational Banner on Google App Passwords
        if "gmail.com" in curr_host.lower():
            st.info("""
                **Gmail SMTP Setup Guide:**
                1. Enable **2-Step Verification** on your Google Account: [myaccount.google.com/security](https://myaccount.google.com/security)
                2. Search for **"App passwords"** (or visit [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords)).
                3. Create a new App Password named **Diaas Leave Management**.
                4. Copy the generated **16-character passcode** and paste it into **SMTP Password / App Key** above.
                5. **Uncheck** "Simulated / Mock Mode", click **Save Email Configuration**, and test below!
            """)

        # Section: Test SMTP Mail Server (Send Sample Mail)
        st.markdown("<div style='margin-top: 1.5rem;'></div>", unsafe_allow_html=True)
        st.markdown("##### Test SMTP Mail Server (Send Sample Mail)")
        st.caption("Verify your SMTP connection, credentials, TLS handshake, and delivery by sending a sample test notification.")

        t_col1, t_col2, t_col3 = st.columns([2.5, 1.2, 1.3])
        with t_col1:
            test_recipient = st.text_input(
                "Target Recipient Email Address",
                value=user.get("email") or "admin@company.com",
                key="smtp_test_target_recipient",
                help="Destination email address where the test email should arrive."
            )
        with t_col2:
            force_live_opt = st.checkbox(
                "Live Delivery",
                value=True,
                key="smtp_test_force_live",
                help="Send actual email across the internet (bypasses mock mode)."
            )
        with t_col3:
            st.markdown("<div style='margin-top: 1.8rem;'></div>", unsafe_allow_html=True)
            if st.button("Send Sample Mail", use_container_width=True, type="primary"):
                with st.spinner(f"Connecting to {curr_host}:{curr_port} and dispatching test email..."):
                    ok, msg = send_test_email(
                        to_email=test_recipient.strip(),
                        recipient_name=user.get("first_name") or user.get("username", "Administrator"),
                        force_live=force_live_opt
                    )
                    if ok:
                        st.success(msg)
                    else:
                        st.error(msg)
                    st.rerun()

        # Recent Outgoing Email Logs
        st.markdown("##### Recent Outgoing Email Audit Logs")
        logs = list_email_logs(limit=25)
        if logs:
            st.dataframe(pd.DataFrame(logs), use_container_width=True, hide_index=True)
        else:
            st.info("No outgoing emails recorded yet.")
