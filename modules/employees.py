"""
Diaas Leave Management - Employee Management UI Module
Provides administrative interfaces for employee directory, onboarding,
profile editing, status changes, and Excel import/export.
"""

import io
import streamlit as st
from datetime import datetime, date
import pandas as pd
from services.employee_service import (
    list_employees,
    get_employee_by_id,
    create_employee,
    update_employee,
    deactivate_employee,
    activate_employee,
    get_all_departments,
    get_potential_managers,
    export_employees_to_excel,
    import_employees_from_excel
)
from services.auth_service import is_admin
from services.ui_components import render_page_banner, render_kpi_card
from config import policy_config


def render_employee_management():
    """Main entry for the Employee Management interface."""
    user = st.session_state.get("user")
    if not is_admin(user):
        st.error("Access Denied: Only Administrators can access Employee Management.")
        return

    render_page_banner(
        "Employee Directory & Management",
        "Manage employee records, organizational departments, reporting hierarchies, and login credentials.",
        icon=""
    )

    tab_dir, tab_add, tab_edit, tab_excel = st.tabs([
        "Employee Directory",
        "Add Employee",
        "Edit Employee",
        "Excel Import / Export"
    ])

    departments = get_all_departments()
    dept_options = {d["id"]: d["name"] for d in departments}

    # ==========================================================================
    # TAB 1: EMPLOYEE DIRECTORY
    # ==========================================================================
    with tab_dir:
        st.subheader("Employee Directory")
        
        # Search & Filter Controls
        f_col1, f_col2, f_col3, f_col4, f_col5 = st.columns([1.8, 1.2, 1.0, 1.0, 1.0])
        with f_col1:
            search_query = st.text_input("Search by ID, Name or Email", placeholder="e.g. EMP001, John...")
        with f_col2:
            dept_filter = st.selectbox("Department", ["All"] + [d["name"] for d in departments])
            selected_dept_id = None
            if dept_filter != "All":
                for d in departments:
                    if d["name"] == dept_filter:
                        selected_dept_id = d["id"]
                        break
        with f_col3:
            emp_status_filter = st.selectbox("Employment Status", ["All", "Active", "On Leave", "Resigned", "Inactive"])
        with f_col4:
            acc_status_filter = st.selectbox("Account Status", ["All", "Active", "Deactivated"])
        with f_col5:
            cat_filter = st.selectbox("Category", ["All", "Full-Time", "Contractor", "Intern"])

        employees = list_employees(
            search_term=search_query,
            department_id=selected_dept_id,
            employment_status=emp_status_filter,
            account_status=acc_status_filter,
            employee_category=cat_filter if cat_filter != "All" else None
        )

        st.markdown(f"**Found {len(employees)} employee(s)**")

        if not employees:
            st.info("No employee records matching the search criteria.")
        else:
            # Display Table
            table_data = []
            for e in employees:
                table_data.append({
                    "ID": e["employee_id"],
                    "Name": f"{e['first_name']} {e['last_name']}",
                    "Category": e.get("employee_category", "Full-Time"),
                    "Email": e["email"],
                    "Department": e["department_name"] or "Unassigned",
                    "Designation": e["designation"],
                    "Manager": e["manager_name"] or "None (Direct)",
                    "Status": e["employment_status"],
                    "Account": e["account_status"],
                    "Role": e["user_role"] or "Employee"
                })
            st.dataframe(pd.DataFrame(table_data), use_container_width=True)

            # Quick Status Toggle Section
            with st.expander("Quick Account Status Action (Activate / Deactivate)"):
                q_col1, q_col2, q_col3 = st.columns([2, 1, 1])
                with q_col1:
                    emp_selector = st.selectbox(
                        "Select Employee",
                        employees,
                        format_func=lambda x: f"{x['employee_id']} - {x['first_name']} {x['last_name']} ({x['account_status']})"
                    )
                with q_col2:
                    if emp_selector and emp_selector["account_status"] == "Active":
                        if st.button("Deactivate Account", type="primary", use_container_width=True):
                            ok, msg = deactivate_employee(emp_selector["id"], user)
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)
                with q_col3:
                    if emp_selector and emp_selector["account_status"] != "Active":
                        if st.button("Reactivate Account", use_container_width=True):
                            ok, msg = activate_employee(emp_selector["id"], user)
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)

    # ==========================================================================
    # TAB 2: ADD NEW EMPLOYEE
    # ==========================================================================
    with tab_add:
        st.subheader("Register New Employee")
        st.caption("Onboarding an employee automatically creates their user login and initializes annual leave quotas.")

        with st.form("add_employee_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                new_emp_code = st.text_input("Employee ID *", placeholder="e.g. EMP001").strip().upper()
                new_first_name = st.text_input("First Name *", placeholder="e.g. Jane")
                new_last_name = st.text_input("Last Name *", placeholder="e.g. Doe")
                new_email = st.text_input("Work Email *", placeholder="jane.doe@diaas.com").strip().lower()
                new_phone = st.text_input("Phone Number", placeholder="+1 555-0199")
                new_category = st.selectbox("Employee Category *", ["Full-Time", "Contractor", "Intern"], index=0)
            with c2:
                new_dept = st.selectbox(
                    "Department *",
                    departments,
                    format_func=lambda d: d["name"]
                )
                new_designation = st.text_input("Designation / Title *", placeholder="e.g. Senior Software Engineer")
                new_joining_date = st.date_input("Joining Date *", value=date.today())
                new_dob = st.date_input("Date of Birth (Optional)", value=None)
                
                managers = get_potential_managers()
                manager_options = [{"id": None, "name": "None (Reports to HR / Admin)"}] + [
                    {"id": m["id"], "name": f"{m['first_name']} {m['last_name']} ({m['designation']})"}
                    for m in managers
                ]
                selected_mgr = st.selectbox(
                    "Reporting Manager",
                    manager_options,
                    format_func=lambda m: m["name"]
                )

            st.markdown("#### User Account & Access")
            u1, u2 = st.columns(2)
            with u1:
                new_role = st.selectbox("System Role", list(policy_config.ALL_ROLES), index=2) # Default Employee
            with u2:
                initial_password = st.text_input("Initial Password", value="Welcome@123", type="password")

            submitted = st.form_submit_button("Create Employee Record", type="primary", use_container_width=True)
            if submitted:
                payload = {
                    "employee_id": new_emp_code,
                    "first_name": new_first_name,
                    "last_name": new_last_name,
                    "email": new_email,
                    "phone": new_phone,
                    "department_id": new_dept["id"],
                    "designation": new_designation,
                    "joining_date": new_joining_date.strftime("%Y-%m-%d"),
                    "date_of_birth": new_dob.strftime("%Y-%m-%d") if new_dob else None,
                    "reporting_manager_id": selected_mgr["id"],
                    "role": new_role,
                    "password": initial_password,
                    "employment_status": "Active",
                    "account_status": "Active",
                    "employee_category": new_category
                }
                ok, new_id, msg = create_employee(payload, user)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)

    # ==========================================================================
    # TAB 3: EDIT EMPLOYEE
    # ==========================================================================
    with tab_edit:
        st.subheader("Edit Employee Profile")
        all_emps = list_employees()
        if not all_emps:
            st.info("No employee records to edit.")
        else:
            target_emp = st.selectbox(
                "Select Employee to Edit",
                all_emps,
                format_func=lambda e: f"{e['employee_id']} - {e['first_name']} {e['last_name']} ({e['designation']})"
            )
            
            if target_emp:
                emp_details = get_employee_by_id(target_emp["id"])
                with st.form("edit_employee_form"):
                    e1, e2 = st.columns(2)
                    with e1:
                        st.text_input("Employee ID (Immutable)", value=emp_details["employee_id"], disabled=True)
                        edit_first = st.text_input("First Name", value=emp_details["first_name"])
                        edit_last = st.text_input("Last Name", value=emp_details["last_name"])
                        edit_email = st.text_input("Work Email", value=emp_details["email"])
                        edit_phone = st.text_input("Phone Number", value=emp_details["phone"] or "")
                    with e2:
                        current_dept_idx = 0
                        for idx, d in enumerate(departments):
                            if d["id"] == emp_details["department_id"]:
                                current_dept_idx = idx
                                break
                        edit_dept = st.selectbox("Department", departments, index=current_dept_idx, format_func=lambda d: d["name"])
                        edit_desig = st.text_input("Designation", value=emp_details["designation"])
                        
                        # Eligible managers excluding self
                        avail_managers = get_potential_managers(exclude_emp_id=emp_details["id"])
                        mgr_opts = [{"id": None, "name": "None (Reports to HR / Admin)"}] + [
                            {"id": m["id"], "name": f"{m['first_name']} {m['last_name']} ({m['designation']})"}
                            for m in avail_managers
                        ]
                        current_mgr_idx = 0
                        if emp_details["reporting_manager_id"]:
                            for idx, m in enumerate(mgr_opts):
                                if m["id"] == emp_details["reporting_manager_id"]:
                                    current_mgr_idx = idx
                                    break
                        edit_mgr = st.selectbox("Reporting Manager", mgr_opts, index=current_mgr_idx, format_func=lambda m: m["name"])
                        
                        status_opts = ["Active", "On Leave", "Resigned", "Inactive"]
                        curr_status_idx = status_opts.index(emp_details["employment_status"]) if emp_details["employment_status"] in status_opts else 0
                        edit_emp_status = st.selectbox("Employment Status", status_opts, index=curr_status_idx)

                    st.markdown("#### System Role & Category")
                    col_r1, col_r2 = st.columns(2)
                    with col_r1:
                        role_opts = list(policy_config.ALL_ROLES)
                        curr_role_idx = role_opts.index(emp_details["user_role"]) if emp_details["user_role"] in role_opts else 2
                        edit_role = st.selectbox("Assigned Role", role_opts, index=curr_role_idx)
                    with col_r2:
                        cat_opts = ["Full-Time", "Contractor", "Intern"]
                        curr_cat_idx = cat_opts.index(emp_details.get("employee_category", "Full-Time")) if emp_details.get("employee_category") in cat_opts else 0
                        edit_category = st.selectbox("Employee Category", cat_opts, index=curr_cat_idx)

                    update_btn = st.form_submit_button("Save Profile Changes", type="primary", use_container_width=True)
                    if update_btn:
                        update_payload = {
                            "first_name": edit_first,
                            "last_name": edit_last,
                            "email": edit_email,
                            "phone": edit_phone,
                            "department_id": edit_dept["id"],
                            "designation": edit_desig,
                            "reporting_manager_id": edit_mgr["id"],
                            "employment_status": edit_emp_status,
                            "role": edit_role,
                            "employee_category": edit_category
                        }
                        ok, msg = update_employee(emp_details["id"], update_payload, user)
                        if ok:
                            st.success(msg)
                            st.rerun()
                        else:
                            st.error(msg)

    # ==========================================================================
    # TAB 4: EXCEL IMPORT & EXPORT
    # ==========================================================================
    with tab_excel:
        st.subheader("Excel Data Integration")
        
        ex_col1, ex_col2 = st.columns(2)
        with ex_col1:
            st.markdown("### Export Employee Records")
            st.caption("Download the complete employee directory as an Excel spreadsheet for records or audits.")
            excel_bytes = export_employees_to_excel()
            st.download_button(
                label="Download Diaas_Employees.xlsx",
                data=excel_bytes,
                file_name=f"Diaas_Employees_{datetime.now().strftime('%Y%m%d')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
                type="primary"
            )

        with ex_col2:
            st.markdown("### Import Employees from Excel")
            st.caption("Upload a populated `.xlsx` spreadsheet. Validated row-by-row before committing.")

            # Sample template download
            template_df = pd.DataFrame([{
                "Employee ID": "EMP010",
                "First Name": "Alex",
                "Last Name": "Morgan",
                "Email": "alex.morgan@diaas.com",
                "Phone": "+1 555-0144",
                "Department": "Engineering",
                "Designation": "QA Engineer",
                "Employee Category": "Full-Time",
                "Joining Date": "2026-02-01",
                "Employment Status": "Active",
                "Account Status": "Active",
                "System Role": "Employee"
            }])
            template_buffer = io.BytesIO()
            with pd.ExcelWriter(template_buffer, engine="openpyxl") as writer:
                template_df.to_excel(writer, index=False, sheet_name="Template")
            st.download_button(
                label="Download Sample Import Template",
                data=template_buffer.getvalue(),
                file_name="Diaas_Employee_Import_Template.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )

            uploaded_file = st.file_uploader("Choose an Excel file (.xlsx)", type=["xlsx"])
            if uploaded_file is not None:
                if st.button("Process & Import Records", use_container_width=True, type="primary"):
                    with st.spinner("Validating and importing records..."):
                        imported, errors = import_employees_from_excel(uploaded_file.getvalue(), user)
                        if imported > 0:
                            st.success(f"Successfully imported {imported} employee(s)!")
                        if errors:
                            st.warning(f"Encountered {len(errors)} validation issue(s):")
                            for err in errors:
                                st.write(f"- {err}")
                        if imported > 0:
                            st.rerun()
