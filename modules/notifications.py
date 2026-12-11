"""
Diaas Leave Management - Notifications Module
Provides an interactive in-app notification center for all authenticated users
with unread filtering, instant read toggling, and bulk mark-all-read capabilities.
"""

import streamlit as st
import pandas as pd
from datetime import datetime
from services.notification_service import (
    get_user_notifications,
    get_unread_notification_count,
    mark_notification_as_read,
    mark_all_notifications_as_read,
    delete_notification
)
from services.ui_components import render_page_banner, render_html


def render_notification_center():
    """Main view for user notifications."""
    user = st.session_state.get("user")
    if not user:
        st.warning("Please sign in to view notifications.")
        return

    user_id = user["user_id"]
    unread_count = get_unread_notification_count(user_id)

    render_page_banner(
        "Notifications Center",
        f"You have {unread_count} unread notification(s)." if unread_count > 0 else "All caught up! No unread notifications.",
        icon=""
    )

    tab_inapp, tab_emails = st.tabs(["In-App Alerts", "Outgoing Email Audit Logs"])

    with tab_inapp:
        # Action bar
        col_filter, col_actions = st.columns([2, 2])
        with col_filter:
            view_filter = st.radio("View", ["All Notifications", "Unread Only"], horizontal=True, label_visibility="collapsed")
            unread_only = (view_filter == "Unread Only")
        with col_actions:
            if unread_count > 0:
                if st.button("Mark All as Read", type="secondary"):
                    mark_all_notifications_as_read(user_id)
                    st.toast("All notifications marked as read.")
                    st.rerun()

        st.divider()

        notifications = get_user_notifications(user_id, unread_only=unread_only, limit=50)

        if not notifications:
            st.info("No notifications found.")
        else:
            for notif in notifications:
                notif_id = notif["id"]
                is_read = bool(notif["is_read"])
                created_str = notif["created_at"]
                
                # Format display card
                bg_style = "background-color: #F8FAFC; border-left: 4px solid #CBD5E0;" if is_read else "background-color: #EFF6FF; border-left: 4px solid #3B82F6;"
                dot_indicator = '<span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:#2563EB;margin-right:6px;vertical-align:middle;"></span>' if not is_read else ''
                
                with st.container():
                    render_html(f"""
<div style="{bg_style} padding: 12px 16px; border-radius: 8px; margin-bottom: 8px; border: 1px solid #E2E8F0;">
<div style="font-weight: 700; color: #1E293B; font-size: 0.95rem;">
{dot_indicator}{notif['title']}
</div>
<div style="color: #475569; font-size: 0.88rem; margin-top: 4px;">
{notif['message']}
</div>
<div style="color: #94A3B8; font-size: 0.75rem; margin-top: 6px;">
{created_str} • {'Unread' if not is_read else 'Read'}
</div>
</div>
""")

                    btn_col1, btn_col2, btn_spacer = st.columns([1, 1, 4])
                    with btn_col1:
                        if not is_read:
                            if st.button("Mark as Read", key=f"read_{notif_id}"):
                                mark_notification_as_read(notif_id, user_id)
                                st.rerun()
                    with btn_col2:
                        if st.button("Delete", key=f"del_{notif_id}"):
                            delete_notification(notif_id, user_id)
                            st.rerun()

    with tab_emails:
        st.subheader("Transactional Email Delivery Audit")
        from services.email_service import list_email_logs
        user_email = user.get("email", "")
        is_admin_user = (user.get("role") == "Admin")

        if is_admin_user:
            email_records = list_email_logs(limit=50)
        else:
            email_records = execute_query(
                "SELECT id, recipient_email, recipient_name, subject, event_type, reference_id, status, error_message, sent_at FROM email_logs WHERE recipient_email = ? ORDER BY sent_at DESC LIMIT 50;",
                (user_email,), fetch_all=True
            )

        if email_records:
            st.dataframe(pd.DataFrame(email_records), use_container_width=True, hide_index=True)
        else:
            st.info("No outgoing email records found for your account.")
