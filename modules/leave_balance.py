"""
Diaas Leave Management - Leave Balance UI Module
Provides balance overview, team utilization metrics, manual adjustments,
custom allocations, year-end carry forward, and adjustments ledger.
"""

import streamlit as st
from datetime import date
import pandas as pd
from services.balance_service import (
    get_detailed_employee_balances,
    get_organization_balances_summary,
    adjust_leave_balance,
    update_annual_allocation,
    execute_year_end_carry_forward,
    get_adjustment_history
)
from services.employee_service import list_employees, get_employee_by_id, get_all_departments
from services.auth_service import is_admin, is_manager, is_employee
from services.ui_components import render_page_banner
from database.connection import execute_query


def render_leave_balance():
    """Main view for leave balances, adjustments, and carry forward."""
    user = st.session_state.get("user")
    if not user:
        st.warning("Please sign in to view leave balances.")
        return

    render_page_banner(
        "Leave Balance Management",
        "Track annual quotas, pending requests, utilization rates, adjustments, and carry-forward entitlements.",
        icon=""
    )

    current_year = date.today().year
    year_selection = st.sidebar.selectbox("Financial / Calendar Year", [current_year - 1, current_year, current_year + 1], index=1)

    # ==========================================================================
    # 1. EMPLOYEE PERSONAL BALANCE VIEW
    # ==========================================================================
    if is_employee(user) and not is_admin(user):
        emp_id = user.get("employee_id")
        if not emp_id:
            st.error("No employee profile linked to this user account.")
            return

        balances = get_detailed_employee_balances(emp_id, year_selection)
        st.subheader(f"My Leave Balances ({year_selection})")

        for b in balances:
            with st.container():
                st.markdown(f"### {b['leave_name']} ({b['leave_code']}) {'• Paid' if b['is_paid'] else '• Unpaid'}")
                c1, c2, c3, c4, c5 = st.columns(5)
                with c1:
                    st.metric("Annual Allocation", f"{b['annual_allocation']} days")
                with c2:
                    st.metric("Carried Forward", f"{b['carried_forward']} days")
                with c3:
                    st.metric("Adjustments", f"{b['adjustments']:+g} days")
                with c4:
                    st.metric("Used (Approved)", f"{b['used_paid_days']} days")
                with c5:
                    st.metric("Remaining Balance", f"{b['remaining_balance']:.1f} days", delta=f"{b['pending_days']} pending", delta_color="off")

                # Progress bar for paid leave
                if b["is_paid"]:
                    tot = b["opening_balance"] + b["annual_allocation"] + b["adjustments"] + b["carried_forward"]
                    used_ratio = min(1.0, max(0.0, b["used_paid_days"] / tot)) if tot > 0 else 0.0
                    st.progress(used_ratio, text=f"Utilization: {b['utilization_pct']}% of {tot} total entitled days")
                st.divider()

        # My Adjustments
        my_adjs = get_adjustment_history(employee_id=emp_id, financial_year=year_selection)
        if my_adjs:
            with st.expander("My Balance Adjustment Records"):
                st.dataframe(pd.DataFrame(my_adjs), use_container_width=True)
        return

    # ==========================================================================
    # 2. MANAGER TEAM BALANCES VIEW
    # ==========================================================================
    if is_manager(user) and not is_admin(user):
        st.subheader(f"Team Leave Balances ({year_selection})")
        my_emp_id = user.get("employee_id")
        team_members = list_employees()
        my_team = [e for e in team_members if e["reporting_manager_id"] == my_emp_id or e["id"] == my_emp_id]

        if not my_team:
            st.info("No team members currently report to you.")
        else:
            team_rows = []
            for tm in my_team:
                bals = get_detailed_employee_balances(tm["id"], year_selection)
                row_dict = {
                    "Employee": f"{tm['first_name']} {tm['last_name']}",
                    "Department": tm["department_name"],
                    "Designation": tm["designation"]
                }
                for b in bals:
                    row_dict[f"{b['leave_code']} Remaining"] = f"{b['remaining_balance']:.1f}"
                    row_dict[f"{b['leave_code']} Used"] = f"{b['used_paid_days']}"
                team_rows.append(row_dict)
            st.dataframe(pd.DataFrame(team_rows), use_container_width=True)
        return

    # ==========================================================================
    # 3. ADMINISTRATOR FULL MANAGEMENT TABS
    # ==========================================================================
    tab_matrix, tab_adjust, tab_alloc, tab_carry, tab_ledger = st.tabs([
        "Organization Balance Matrix",
        "Manual Balance Adjustment",
        "Custom Allocations",
        "Year-End Carry Forward",
        "Adjustments Ledger"
    ])

    # Tab 1: Organization Balance Matrix
    with tab_matrix:
        st.subheader(f"Organization-Wide Leave Balances ({year_selection})")
        depts = get_all_departments()
        dept_filter = st.selectbox("Filter Department", ["All"] + [d["name"] for d in depts])
        sel_dept_id = None
        if dept_filter != "All":
            for d in depts:
                if d["name"] == dept_filter:
                    sel_dept_id = d["id"]
                    break

        summary_records = get_organization_balances_summary(year_selection, department_id=sel_dept_id)
        if not summary_records:
            st.info("No balance records available.")
        else:
            # Pivot into Employee rows with Leave Type columns
            pivoted = {}
            for r in summary_records:
                key = (r["emp_code"], f"{r['first_name']} {r['last_name']}", r["department_name"], r["designation"])
                if key not in pivoted:
                    pivoted[key] = {
                        "Employee ID": r["emp_code"],
                        "Name": f"{r['first_name']} {r['last_name']}",
                        "Department": r["department_name"],
                        "Designation": r["designation"],
                    }
                pivoted[key][f"{r['leave_code']} Alloc"] = r["allocation"]
                pivoted[key][f"{r['leave_code']} Rem"] = r["remaining"]
                pivoted[key][f"{r['leave_code']} Used"] = r["used_days"]

            st.dataframe(pd.DataFrame(list(pivoted.values())), use_container_width=True)

    # Tab 2: Manual Balance Adjustment
    with tab_adjust:
        st.subheader("Manual Leave Balance Adjustment")
        st.caption("Apply manual credits (+days) or debits (-days) to an employee's leave balance with a mandatory audit justification.")

        active_emps = list_employees(employment_status="Active")
        leave_types = execute_query("SELECT id, code, name FROM leave_types WHERE is_active = 1;", fetch_all=True)

        with st.form("manual_adjustment_form"):
            adj_col1, adj_col2 = st.columns(2)
            with adj_col1:
                target_emp = st.selectbox(
                    "Select Employee *",
                    active_emps,
                    format_func=lambda e: f"{e['employee_id']} - {e['first_name']} {e['last_name']} ({e['department_name']})"
                )
                target_lt = st.selectbox("Select Leave Type *", leave_types, format_func=lambda lt: f"{lt['name']} ({lt['code']})")
            with adj_col2:
                adjustment_days = st.number_input("Adjustment Days (+ to add, - to deduct) *", value=1.0, step=0.5)
                adj_reason = st.text_input("Mandatory Reason / Justification *", placeholder="e.g. Compensation for weekend deployment")

            submit_adj = st.form_submit_button("Apply Balance Adjustment", type="primary", use_container_width=True)
            if submit_adj:
                ok, msg = adjust_leave_balance(
                    target_emp["id"], target_lt["id"], year_selection, adjustment_days, adj_reason, user
                )
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)

    # Tab 3: Custom Annual Allocations
    with tab_alloc:
        st.subheader("Customize Employee Annual Entitlements")
        st.caption("Override standard organization quotas for individual employees (e.g. senior executives or contractual agreements).")

        with st.form("custom_alloc_form"):
            al_col1, al_col2 = st.columns(2)
            with al_col1:
                al_emp = st.selectbox(
                    "Employee *",
                    active_emps,
                    format_func=lambda e: f"{e['employee_id']} - {e['first_name']} {e['last_name']}",
                    key="alloc_emp_select"
                )
                al_lt = st.selectbox("Leave Type *", leave_types, format_func=lambda lt: f"{lt['name']} ({lt['code']})", key="alloc_lt_select")
            with al_col2:
                new_alloc_val = st.number_input("New Annual Quota (Days) *", min_value=0.0, max_value=100.0, value=15.0, step=1.0)
                alloc_reason = st.text_input("Reason / Agreement Reference", placeholder="e.g. Senior partner employment contract")

            if st.form_submit_button("Update Annual Allocation", type="primary", use_container_width=True):
                ok, msg = update_annual_allocation(al_emp["id"], al_lt["id"], year_selection, new_alloc_val, user, alloc_reason)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)

    # Tab 4: Year-End Carry Forward
    with tab_carry:
        st.subheader("Automated Year-End Carry Forward Engine")
        st.info("""
            **Carry-Forward Rules:**
            - **Earned Leave (EL):** Unused days are carried forward up to a maximum cap of **10.0 days**.
            - **Casual Leave (CL) & Sick Leave (SL):** Lapsed at year-end (no carry-forward permitted).
            - **Leave Without Pay (LWP):** Non-accumulative.
        """)

        cf_col1, cf_col2 = st.columns(2)
        with cf_col1:
            from_yr = st.number_input("Source Year", value=current_year, step=1)
        with cf_col2:
            to_yr = st.number_input("Target Year", value=current_year + 1, step=1)

        if st.button("Execute Annual Roll-Forward", type="primary", use_container_width=True):
            with st.spinner("Processing carry forward calculations across active employees..."):
                count, logs = execute_year_end_carry_forward(from_yr, to_yr, user)
                if count > 0:
                    st.success(f"Successfully processed carry forward for {count} records into {to_yr}!")
                    with st.expander("Inspection Log", expanded=True):
                        for log_line in logs:
                            st.write(f"- {log_line}")
                else:
                    st.warning("No records processed. Please verify that carry-forward leave types and active employees exist.")

    # Tab 5: Adjustments Ledger
    with tab_ledger:
        st.subheader("Balance Adjustments Audit Ledger")
        ledger = get_adjustment_history(financial_year=year_selection)
        if not ledger:
            st.info("No balance adjustments recorded for this financial year.")
        else:
            ledger_table = []
            for l in ledger:
                ledger_table.append({
                    "Date": l["created_at"][:19],
                    "Employee": f"{l['first_name']} {l['last_name']} ({l['emp_code']})",
                    "Leave Type": l["leave_type_name"],
                    "Adjustment": f"{l['adjustment_days']:+g} days",
                    "Reason": l["reason"],
                    "Adjusted By": l["adjusted_by_user"]
                })
            st.dataframe(pd.DataFrame(ledger_table), use_container_width=True)
