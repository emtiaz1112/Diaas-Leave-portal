"""
Diaas Leave Management - Audit Log Module
Provides an administrative viewer for the immutable audit_logs ledger,
supporting multi-dimensional filtering, keyword search, and Excel export.
"""

import io
import streamlit as st
import pandas as pd
from datetime import datetime, date, timedelta
import openpyxl

from database.connection import execute_query
from services.auth_service import is_admin
from services.excel_service import _style_worksheet
from services.ui_components import render_page_banner


def render_audit_logs():
    """Main view for Administrative Audit Log Viewer."""
    user = st.session_state.get("user")
    if not user or not is_admin(user):
        st.error("Unauthorized: Only Administrators have permission to inspect system audit logs.")
        return

    render_page_banner(
        "Immutable System Audit Logs",
        "Chronological audit trail of all logins, leave decisions, quota adjustments, and administrative modifications.",
        icon=""
    )

    # 1. Filters Bar
    col1, col2, col3, col4 = st.columns([1.5, 1.5, 1.5, 2])

    today = date.today()
    default_start = today - timedelta(days=30)

    with col1:
        start_dt = st.date_input("From Date", value=default_start)
    with col2:
        end_dt = st.date_input("To Date", value=today)

    # Distinct actions in DB
    raw_actions = execute_query("SELECT DISTINCT action FROM audit_logs ORDER BY action ASC;", fetch_all=True)
    action_options = ["All Actions"] + [a["action"] for a in raw_actions]
    with col3:
        sel_action = st.selectbox("Action Type", action_options)

    # Distinct entity types
    raw_entities = execute_query("SELECT DISTINCT entity_type FROM audit_logs ORDER BY entity_type ASC;", fetch_all=True)
    entity_options = ["All Entities"] + [e["entity_type"] for e in raw_entities]
    with col4:
        sel_entity = st.selectbox("Entity Type", entity_options)

    search_term = st.text_input("Search Actor / Details / State", placeholder="Search by username, employee code, or change description...")

    # 2. Query Construction
    query = """
        SELECT 
            al.id AS "ID",
            al.created_at AS "Timestamp",
            al.username AS "Actor",
            al.action AS "Action",
            al.entity_type AS "Entity",
            al.entity_id AS "Entity_ID",
            al.previous_state AS "Previous_State",
            al.new_state AS "New_State",
            al.ip_address AS "IP_Address"
        FROM audit_logs al
        WHERE date(al.created_at, 'localtime') >= ? AND date(al.created_at, 'localtime') <= ?
    """
    params = [start_dt.isoformat(), end_dt.isoformat()]

    if sel_action != "All Actions":
        query += " AND al.action = ?"
        params.append(sel_action)

    if sel_entity != "All Entities":
        query += " AND al.entity_type = ?"
        params.append(sel_entity)

    if search_term and search_term.strip():
        term = f"%{search_term.strip().lower()}%"
        query += """ AND (
            LOWER(al.username) LIKE ? OR 
            LOWER(COALESCE(al.entity_id, '')) LIKE ? OR 
            LOWER(COALESCE(al.previous_state, '')) LIKE ? OR 
            LOWER(COALESCE(al.new_state, '')) LIKE ?
        )"""
        params.extend([term, term, term, term])

    query += " ORDER BY al.created_at DESC, al.id DESC LIMIT 500;"

    logs = execute_query(query, tuple(params), fetch_all=True)

    # 3. Quick Metrics
    m1, m2, m3, m4 = st.columns(4)
    with m1:
        st.metric("Total Events", len(logs), delta=f"Last {(end_dt - start_dt).days + 1} Days")
    with m2:
        actors_count = len(set(l["Actor"] for l in logs)) if logs else 0
        st.metric("Unique Actors", actors_count)
    with m3:
        security_count = len([l for l in logs if "USER" in l["Action"] or "AUTH" in l["Action"]])
        st.metric("Auth Events", security_count)
    with m4:
        ops_count = len([l for l in logs if "LEAVE" in l["Action"] or "ADJUST" in l["Action"]])
        st.metric("Leave & Quota Events", ops_count)

    st.divider()

    # 4. Data Display & Export
    if not logs:
        st.info("No audit logs found matching the selected filter criteria.")
    else:
        df_logs = pd.DataFrame(logs)
        st.dataframe(df_logs, use_container_width=True, height=450)

        # Excel Export Button
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            df_logs.to_excel(writer, sheet_name="Audit_Logs", index=False)
        output.seek(0)
        wb = openpyxl.load_workbook(output)
        _style_worksheet(wb.active, "Audit Trail")
        styled_output = io.BytesIO()
        wb.save(styled_output)

        timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
        st.download_button(
            label="Export Filtered Audit Logs (.xlsx)",
            data=styled_output.getvalue(),
            file_name=f"Audit_Logs_{timestamp_str}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
