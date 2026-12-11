"""
Diaas Leave Management - Project Code Management Module
Provides an administrative and HR control panel to create, update,
and manage authorized Project Codes and Dual Assignment codes.
"""

import streamlit as st
import pandas as pd
from services.auth_service import is_admin
from services.project_service import (
    get_all_project_codes,
    get_project_code_by_id,
    create_project_code,
    update_project_code,
    delete_project_code,
    get_project_code_usage_count,
    get_eligible_project_managers
)
from services.ui_components import render_page_banner, render_kpi_card, render_html


def render_project_management(show_banner: bool = True):
    """Main view for Predefined Project Codes Management (Admin Only)."""
    user = st.session_state.get("user")
    if not user or not is_admin(user):
        st.error("Unauthorized: Only Administrators have permission to manage predefined Project Codes.")
        return

    if show_banner:
        render_page_banner(
            "Project Code Management",
            "Configure and maintain authorized project codes, client deliverables, and dual internal/project assignments.",
            icon=""
        )

    all_projects = get_all_project_codes(active_only=False)
    eligible_pms = get_eligible_project_managers()
    pm_options = [{"id": None, "label": "— Unassigned (Fallback to Reporting Manager) —"}] + [
        {"id": m["id"], "label": f"{m['first_name']} {m['last_name']} ({m['emp_code']} | {m['role']})"}
        for m in eligible_pms
    ]

    # 1. Top KPI Summary Cards
    total_count = len(all_projects)
    active_count = len([p for p in all_projects if p["is_active"]])
    internal_dual_count = len([p for p in all_projects if p.get("category") in ("Internal Office", "Internal Office & Project")])
    client_count = len([p for p in all_projects if p.get("category") == "Project"])

    kpi_col1, kpi_col2, kpi_col3, kpi_col4 = st.columns(4)
    with kpi_col1:
        render_kpi_card("Total Codes", str(total_count), subtitle="Configured in System", icon="folder")
    with kpi_col2:
        render_kpi_card("Active Codes", str(active_count), subtitle="Available for Leave", icon="check_circle")
    with kpi_col3:
        render_kpi_card("Internal / Dual", str(internal_dual_count), subtitle="DI-0001 & DI-0002", icon="business")
    with kpi_col4:
        render_kpi_card("Client Projects", str(client_count), subtitle="Billable Deliverables", icon="computer")

    st.markdown("<div style='margin-top: 1.25rem;'></div>", unsafe_allow_html=True)

    # 2. Main Tabs
    tab_list, tab_add, tab_edit = st.tabs([
        "Project Codes Directory",
        "Add New Project Code",
        "Update / Deactivate Code"
    ])

    # Tab 1: Project Codes Directory
    with tab_list:
        st.subheader("Configured Project Codes")
        f_col1, f_col2, f_col3 = st.columns(3)
        with f_col1:
            cat_filter = st.selectbox(
                "Filter by Category",
                ["All", "Internal Office", "Internal Office & Project", "Project"],
                key="proj_cat_filter"
            )
        with f_col2:
            status_filter = st.selectbox(
                "Filter by Status",
                ["All", "Active Only", "Inactive Only"],
                key="proj_status_filter"
            )
        with f_col3:
            search_kw = st.text_input("Search Code or Name", placeholder="e.g. DI-0001, FINTECH", key="proj_search_kw").strip().lower()

        filtered_projects = all_projects
        if cat_filter != "All":
            filtered_projects = [p for p in filtered_projects if p.get("category") == cat_filter]
        if status_filter == "Active Only":
            filtered_projects = [p for p in filtered_projects if p["is_active"]]
        elif status_filter == "Inactive Only":
            filtered_projects = [p for p in filtered_projects if not p["is_active"]]
        if search_kw:
            filtered_projects = [
                p for p in filtered_projects
                if search_kw in p["code"].lower()
                or search_kw in p["name"].lower()
                or search_kw in (p.get("description") or "").lower()
            ]

        if not filtered_projects:
            st.info("No project codes found matching the filter criteria.")
        else:
            table_rows = []
            for p in filtered_projects:
                usage = get_project_code_usage_count(p["code"])
                status_label = "Active" if p["is_active"] else "Inactive"
                table_rows.append({
                    "ID": p["id"],
                    "Project Code": p["code"],
                    "Project Name": p["name"],
                    "Category": p.get("category", "Project"),
                    "Project Manager": p.get("project_manager_name") or "Reporting Manager Fallback",
                    "Status": status_label,
                    "Usage Count": f"{usage} app(s)",
                    "Description": p.get("description") or "—",
                    "Created At": p["created_at"][:10] if p.get("created_at") else ""
                })
            st.dataframe(pd.DataFrame(table_rows), use_container_width=True, hide_index=True)

    # Tab 2: Add New Project Code
    with tab_add:
        st.subheader("Register a New Project Code")
        st.write("Authorized Administrators and HR Personnel can register new client deliverables or internal project codes.")

        with st.form("add_project_code_form", clear_on_submit=True):
            col_a1, col_a2 = st.columns(2)
            with col_a1:
                new_code = st.text_input(
                    "Project Code *",
                    placeholder="e.g. PRJ-202, DIAAS-CLOUD",
                    help="Unique project identifier (letters, numbers, hyphens)."
                ).strip().upper()
                new_name = st.text_input(
                    "Project Name *",
                    placeholder="e.g. Cloud Banking Modernization",
                    help="Official project or deliverable name."
                ).strip()
            with col_a2:
                new_category = st.selectbox(
                    "Category *",
                    ["Project", "Internal Office", "Internal Office & Project"],
                    index=0,
                    help="Specify whether this is a client billable project, internal office operations, or dual assignment."
                )
                new_pm_sel = st.selectbox(
                    "Assigned Project Manager",
                    options=pm_options,
                    format_func=lambda m: m["label"],
                    help="Project Manager responsible for pre-approving project leave requests."
                )
                new_is_active = st.checkbox("Active (Immediately available in Leave Application form)", value=True)

            new_desc = st.text_area(
                "Description / Client Notes",
                placeholder="Brief notes about the client, scope, or department assignment...",
                help="Optional additional details."
            ).strip()

            submit_new = st.form_submit_button("Create Project Code", type="primary")

            if submit_new:
                if not new_code or not new_name:
                    st.error("Project Code and Project Name are required.")
                else:
                    ok, new_id, msg = create_project_code(
                        code=new_code,
                        name=new_name,
                        category=new_category,
                        description=new_desc,
                        is_active=new_is_active,
                        actor_user=user,
                        project_manager_id=new_pm_sel["id"]
                    )
                    if ok:
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

    # Tab 3: Update / Deactivate Code
    with tab_edit:
        st.subheader("Update Existing Project Code")
        if not all_projects:
            st.info("No project codes available to edit.")
        else:
            selected_proj_obj = st.selectbox(
                "Select Project Code to Update",
                all_projects,
                format_func=lambda p: f"{p['code']} — {p['name']} ({p.get('category', 'Project')}) [{'Active' if p['is_active'] else 'Inactive'}]",
                key="edit_proj_select"
            )

            if selected_proj_obj:
                proj_id = selected_proj_obj["id"]
                current_p = get_project_code_by_id(proj_id)

                if current_p:
                    is_core_code = current_p["code"] in ("DI-0001", "DI-0002")
                    if is_core_code:
                        st.info(f"ℹ️ **Note:** '{current_p['code']}' is a protected core system code. You can update its name and description, but the code string itself cannot be modified.")

                    with st.form(f"edit_proj_form_{proj_id}"):
                        col_e1, col_e2 = st.columns(2)
                        with col_e1:
                            edit_code = st.text_input(
                                "Project Code *",
                                value=current_p["code"],
                                disabled=is_core_code,
                                help="Project Code identifier."
                            ).strip().upper()
                            edit_name = st.text_input(
                                "Project Name *",
                                value=current_p["name"],
                                help="Official project title."
                            ).strip()
                        with col_e2:
                            cat_opts = ["Project", "Internal Office", "Internal Office & Project"]
                            curr_cat_idx = cat_opts.index(current_p.get("category", "Project")) if current_p.get("category") in cat_opts else 0
                            edit_category = st.selectbox(
                                "Category *",
                                cat_opts,
                                index=curr_cat_idx,
                                disabled=(current_p["code"] == "DI-0001")
                            )
                            curr_pm_id = current_p.get("project_manager_id")
                            pm_ids_list = [m["id"] for m in pm_options]
                            curr_pm_idx = pm_ids_list.index(curr_pm_id) if curr_pm_id in pm_ids_list else 0
                            edit_pm_sel = st.selectbox(
                                "Assigned Project Manager",
                                options=pm_options,
                                index=curr_pm_idx,
                                format_func=lambda m: m["label"]
                            )
                            edit_active = st.checkbox(
                                "Active Status",
                                value=bool(current_p["is_active"]),
                                disabled=(current_p["code"] == "DI-0001"),
                                help="Deactivating a code hides it from the leave application form without deleting historical data."
                            )

                        edit_desc = st.text_area(
                            "Description",
                            value=current_p.get("description") or "",
                            help="Project notes or scope description."
                        ).strip()

                        save_btn = st.form_submit_button("Update Project Code", type="primary")

                        if save_btn:
                            ok_up, msg_up = update_project_code(
                                project_id=proj_id,
                                code=edit_code,
                                name=edit_name,
                                category=edit_category,
                                description=edit_desc,
                                is_active=edit_active,
                                actor_user=user,
                                project_manager_id=edit_pm_sel["id"]
                            )
                            if ok_up:
                                st.success(msg_up)
                                st.rerun()
                            else:
                                st.error(msg_up)

                    # Deletion / Danger Zone for non-core codes
                    if not is_core_code:
                        st.markdown("---")
                        st.markdown("##### Danger Zone")
                        usage_cnt = get_project_code_usage_count(current_p["code"])
                        if usage_cnt > 0:
                            st.caption(f"⚠️ This code is linked to **{usage_cnt}** existing leave applications. It cannot be permanently deleted, but you can uncheck 'Active Status' above to deactivate it.")
                        else:
                            st.caption(f"This project code has not been used in any leave applications and can be safely deleted.")
                            if st.button(f"Delete Project Code '{current_p['code']}'", type="secondary", key=f"del_proj_{proj_id}"):
                                ok_del, msg_del = delete_project_code(proj_id, actor_user=user)
                                if ok_del:
                                    st.success(msg_del)
                                    st.rerun()
                                else:
                                    st.error(msg_del)
