"""
Diaas Leave Management - Holiday Management UI Module
Provides holiday calendar view, CRUD operations, Excel import/export,
and standard corporate holiday templates.
"""

import streamlit as st
from datetime import datetime, date
import pandas as pd
import io
from services.holiday_service import (
    list_holidays,
    get_holiday_by_id,
    add_holiday,
    update_holiday,
    delete_holiday,
    seed_standard_holidays,
    export_holidays_to_excel,
    import_holidays_from_excel
)
from services.auth_service import is_admin
from services.ui_components import render_page_banner


def render_holiday_management():
    """Main UI view for holidays."""
    user = st.session_state.get("user")
    if not user:
        st.warning("Please log in to view holidays.")
        return

    render_page_banner(
        "Holiday Calendar & Management",
        "Official company public holidays, optional festival observances, and default weekly off schedules.",
        icon=""
    )

    current_year = date.today().year
    year_selection = st.sidebar.selectbox("Holiday Year", [current_year - 1, current_year, current_year + 1], index=1)

    holidays = list_holidays(year_selection)
    mandatory_count = len([h for h in holidays if not h["is_optional"]])
    optional_count = len([h for h in holidays if h["is_optional"]])

    # Metrics Row
    m1, m2, m3 = st.columns(3)
    with m1:
        st.metric("Total Public Holidays", f"{len(holidays)} Days", delta=f"{year_selection} Calendar")
    with m2:
        st.metric("Mandatory Holidays", f"{mandatory_count} Days", delta="Office Closed")
    with m3:
        st.metric("Optional / Floater", f"{optional_count} Days", delta="Floater Quota")

    st.divider()

    # ==========================================================================
    # EMPLOYEE / MANAGER VIEW (READ-ONLY CALENDAR)
    # ==========================================================================
    if not is_admin(user):
        st.subheader(f"Company Public Holidays ({year_selection})")
        st.info("Weekly Off: Saturdays and Sundays are default non-working days excluded from leave deductions.")

        if not holidays:
            st.info(f"No public holidays configured yet for {year_selection}.")
        else:
            table_rows = []
            today_str = date.today().isoformat()
            for h in holidays:
                is_passed = h["holiday_date"] < today_str
                status_badge = "Concluded" if is_passed else "Upcoming"
                table_rows.append({
                    "Holiday Name": h["name"],
                    "Date": h["holiday_date"],
                    "Day of Week": h["day_of_week"],
                    "Status": status_badge,
                    "Type": "Optional / Floater" if h["is_optional"] else "Mandatory"
                })
            st.dataframe(pd.DataFrame(table_rows), use_container_width=True)
        return

    # ==========================================================================
    # ADMINISTRATOR FULL MANAGEMENT TABS
    # ==========================================================================
    tab_list, tab_add, tab_seed, tab_excel = st.tabs([
        "Public Holidays List",
        "Add Public Holiday",
        "Standard Holiday Templates",
        "Excel Import / Export"
    ])

    # Tab 1: Holidays List with Edit/Delete
    with tab_list:
        st.subheader(f"Configured Holidays ({year_selection})")
        if not holidays:
            st.info(f"No holidays registered for {year_selection}. You can add them manually, seed standards, or import via Excel.")
        else:
            t_rows = []
            for h in holidays:
                t_rows.append({
                    "ID": h["id"],
                    "Holiday Name": h["name"],
                    "Date": h["holiday_date"],
                    "Day": h["day_of_week"],
                    "Type": "Optional" if h["is_optional"] else "Mandatory"
                })
            st.dataframe(pd.DataFrame(t_rows), use_container_width=True)

            st.markdown("#### Manage Holiday (Edit / Delete)")
            selected_h = st.selectbox(
                "Select Holiday",
                holidays,
                format_func=lambda h: f"{h['holiday_date']} ({h['day_of_week']}): {h['name']} {'[Optional]' if h['is_optional'] else ''}"
            )

            if selected_h:
                act_col1, act_col2 = st.columns(2)
                with act_col1:
                    with st.expander("Edit Selected Holiday"):
                        with st.form("edit_holiday_form"):
                            edit_name = st.text_input("Holiday Name", value=selected_h["name"])
                            edit_date = st.date_input("Date", value=datetime.strptime(selected_h["holiday_date"], "%Y-%m-%d").date())
                            edit_opt = st.checkbox("Optional / Floating Holiday", value=bool(selected_h["is_optional"]))
                            if st.form_submit_button("Save Changes", type="primary"):
                                ok, msg = update_holiday(
                                    selected_h["id"], edit_name, edit_date.strftime("%Y-%m-%d"),
                                    edit_date.year, edit_opt, user
                                )
                                if ok:
                                    st.success(msg)
                                    st.rerun()
                                else:
                                    st.error(msg)
                with act_col2:
                    with st.expander("Delete Selected Holiday"):
                        st.warning(f"Are you sure you want to delete **{selected_h['name']}** ({selected_h['holiday_date']})?")
                        if st.button("Confirm Delete Holiday", type="primary", use_container_width=True):
                            ok, msg = delete_holiday(selected_h["id"], user)
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)

    # Tab 2: Add Holiday
    with tab_add:
        st.subheader("Add Public Holiday")
        with st.form("add_holiday_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            with c1:
                h_name = st.text_input("Holiday Name *", placeholder="e.g. Independence Day")
            with c2:
                h_date = st.date_input("Holiday Date *", value=date.today())

            h_optional = st.checkbox("Optional / Floating Holiday (Employees can select as floater)")

            if st.form_submit_button("Add Public Holiday", type="primary", use_container_width=True):
                ok, msg = add_holiday(h_name, h_date.strftime("%Y-%m-%d"), h_date.year, h_optional, user)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)

    # Tab 3: Standard Holiday Templates
    with tab_seed:
        st.subheader("Standard Corporate Holiday Presets")
        st.caption("Quickly populate recognized official national and corporate holidays for any selected year.")

        st.write(f"This will seed 12 standard holidays for calendar year **{year_selection}** (e.g. New Year's Day, Memorial Day, Independence Day, Labor Day, Thanksgiving, Christmas Day).")
        if st.button(f"Populate Standard Holidays for {year_selection}", type="primary", use_container_width=True):
            added, logs = seed_standard_holidays(year_selection, user)
            if added > 0:
                st.success(f"Successfully added {added} standard holidays for {year_selection}!")
                with st.expander("View Seeding Details", expanded=True):
                    for l in logs:
                        st.write(f"- {l}")
                st.rerun()
            else:
                st.info("Standard holidays already present or duplicate dates exist.")

    # Tab 4: Excel Import / Export
    with tab_excel:
        st.subheader("Excel Holiday Integration")
        ex1, ex2 = st.columns(2)
        with ex1:
            st.markdown("### Export Holidays")
            st.caption(f"Export configured holidays for {year_selection} to an Excel spreadsheet.")
            excel_bytes = export_holidays_to_excel(year_selection)
            st.download_button(
                label=f"Download Holidays_{year_selection}.xlsx",
                data=excel_bytes,
                file_name=f"Diaas_Holidays_{year_selection}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True,
                type="primary"
            )

        with ex2:
            st.markdown("### Import Holidays from Excel")
            st.caption("Upload an Excel file with columns: `Holiday Name`, `Date (YYYY-MM-DD)`, and optional `Optional / Floater`.")

            # Sample Template
            sample_df = pd.DataFrame([
                {"Holiday Name": "Spring Festival", "Date (YYYY-MM-DD)": f"{year_selection}-03-21", "Optional / Floater": "No"},
                {"Holiday Name": "Founder's Day", "Date (YYYY-MM-DD)": f"{year_selection}-08-14", "Optional / Floater": "Yes"}
            ])
            sample_io = io.BytesIO()
            with pd.ExcelWriter(sample_io, engine="openpyxl") as w:
                sample_df.to_excel(w, index=False, sheet_name="Holidays")
            st.download_button(
                label="Download Sample Holiday Template",
                data=sample_io.getvalue(),
                file_name="Diaas_Holiday_Import_Template.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )

            h_file = st.file_uploader("Upload Excel File (.xlsx)", type=["xlsx"])
            if h_file is not None:
                if st.button("Process & Import Holidays", type="primary", use_container_width=True):
                    with st.spinner("Validating and importing holidays..."):
                        imp_count, imp_errors = import_holidays_from_excel(h_file.getvalue(), user)
                        if imp_count > 0:
                            st.success(f"Successfully imported {imp_count} holiday(s)!")
                        if imp_errors:
                            st.warning(f"Validation notices ({len(imp_errors)}):")
                            for err in imp_errors:
                                st.write(f"- {err}")
                        if imp_count > 0:
                            st.rerun()
