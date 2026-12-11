"""
Office Leave Management System - Main Application Entry Point
Supports Authentication, Microsoft Entra ID (Azure AD) OIDC SSO,
Role-Based Access Control, Session State, and Module Routing.
"""

import secrets
import streamlit as st
from pathlib import Path
from datetime import datetime, timedelta
from database.schema import setup_database
from services.auth_service import (
    authenticate_user,
    change_password,
    is_admin,
    is_manager,
    is_employee,
    is_admin_or_hr,
    log_audit_event,
    get_user_by_id,
    create_session_token,
    verify_session_token,
    sync_browser_session,
    _build_session_cookie_attrs
)
from services.entra_sso_service import (
    get_entra_sso_config,
    build_entra_auth_url,
    create_oidc_state_token,
    verify_oidc_state_token,
    verify_entra_id_token,
    exchange_code_for_tokens,
    fetch_graph_user_profile,
    process_entra_authenticated_user,
    simulate_entra_sso_login
)
from modules.employees import render_employee_management
from modules.project_management import render_project_management
from modules.leave_application import render_leave_application
from modules.leave_approval import render_leave_approval
from modules.leave_balance import render_leave_balance
from modules.holidays import render_holiday_management
from modules.dashboard import render_dashboard
from modules.leave_calendar import render_leave_calendar
from modules.reports import render_reports_management
from modules.notifications import render_notification_center
from modules.audit_logs import render_audit_logs
from modules.settings import render_system_settings
from services.notification_service import (
    get_unread_notification_count,
    get_user_notifications,
    mark_all_notifications_as_read
)
from services.ui_components import (
    inject_custom_css,
    render_logo,
    render_html,
    get_logo_base64,
    render_user_profile_hero,
    render_page_banner,
    render_microsoft_sso_button,
    render_microsoft_svg_icon,
    render_sso_divider,
    render_trust_footer
)
from config import app_config, security_config, policy_config, logger


def init_app_state():
    """Initialize Streamlit session state keys, database, and restore persistent sessions across refreshes."""
    # Ensure database tables, migrations and seeds exist
    setup_database()

    if "authenticated" not in st.session_state:
        st.session_state["authenticated"] = False
    if "user" not in st.session_state:
        st.session_state["user"] = None
    if "session_start" not in st.session_state:
        st.session_state["session_start"] = None
    if "active_tab" not in st.session_state:
        st.session_state["active_tab"] = "Dashboard"

    # Restore persistent session across browser reloads / refreshes (F5)
    # Uses secure browser cookies; does NOT pass session ID in URL
    if not st.session_state.get("authenticated") and not st.session_state.get("just_logged_out"):
        session_token = None
        if hasattr(st, "context") and hasattr(st.context, "cookies"):
            session_token = st.context.cookies.get("diaas_session")

        # Fallback / migration for existing browser tabs that still have ?session=... in URL
        if not session_token and "session" in st.query_params:
            session_token = st.query_params.get("session")

        if session_token:
            uid = verify_session_token(session_token)
            if uid:
                restored_user = get_user_by_id(uid)
                if restored_user:
                    st.session_state["authenticated"] = True
                    st.session_state["user"] = restored_user
                    st.session_state["session_start"] = datetime.now()
                    st.session_state["session_token"] = session_token
                    sync_browser_session(session_token)

    # Clean session parameter from URL query params immediately so it never shows in address bar
    if "session" in st.query_params:
        try:
            del st.query_params["session"]
        except Exception:
            st.query_params.clear()
        sync_browser_session(st.session_state.get("session_token"))


def _sync_oidc_state_cookie(token: Optional[str] = None, clear: bool = False):
    """Persist or clear short-lived signed OIDC state cookie across browser redirects."""
    try:
        import streamlit.components.v1 as components
        attrs = _build_session_cookie_attrs(0 if clear else 600)
        val = "" if clear else (token or "")
        js = f'<script>try{{document.cookie="diaas_oidc_state={val}; {attrs}";if(window.parent&&window.parent!==window){{try{{window.parent.document.cookie="diaas_oidc_state={val}; {attrs}";}}catch(e){{}}}}}}catch(e){{}}</script>'
        components.html(js, height=0, width=0)
    except Exception:
        pass


def check_entra_sso_callback():
    """
    Handle Microsoft Entra ID OpenID Connect redirect authorization callback.
    Validates OIDC state (CSRF) and nonce, exchanges code, and verifies ID token signature via JWKS.
    """
    if st.session_state.get("authenticated"):
        return

    # Check query params for OIDC authorization code
    params = dict(st.query_params)
    code = params.get("code")
    if code:
        # Prevent re-trigger on immediate rerun
        if st.session_state.get("_last_processed_sso_code") == code:
            return
        st.session_state["_last_processed_sso_code"] = code

        returned_state = params.get("state")
        oidc_cookie = None
        if hasattr(st, "context") and hasattr(st.context, "cookies"):
            oidc_cookie = st.context.cookies.get("diaas_oidc_state")
        if not oidc_cookie:
            oidc_cookie = st.session_state.get("_entra_oidc_state_token")

        state_ok, expected_nonce, state_err = verify_oidc_state_token(oidc_cookie, returned_state)
        if not state_ok:
            _sync_oidc_state_cookie(clear=True)
            st.session_state.pop("_entra_oidc_state_token", None)
            st.query_params.clear()
            st.error(f"Microsoft Entra ID Authentication Error: {state_err}")
            return

        with st.spinner("Authenticating with Microsoft Entra ID..."):
            ok, tokens, msg = exchange_code_for_tokens(code)
            if ok and tokens:
                id_token = tokens.get("id_token")
                access_token = tokens.get("access_token")
                if not id_token:
                    _sync_oidc_state_cookie(clear=True)
                    st.query_params.clear()
                    st.error("Microsoft Entra ID Authentication Error: Missing ID token in token response.")
                    return

                id_ok, claims, id_err = verify_entra_id_token(id_token, expected_nonce=expected_nonce)
                if not id_ok:
                    _sync_oidc_state_cookie(clear=True)
                    st.query_params.clear()
                    st.error(f"Microsoft Entra ID Authentication Error: {id_err}")
                    return

                # If access_token is present, query Microsoft Graph for rich profile claims
                if access_token:
                    graph_ok, graph_profile, _ = fetch_graph_user_profile(access_token)
                    if graph_ok and graph_profile:
                        claims.update(graph_profile)

                login_ok, user_data, login_msg = process_entra_authenticated_user(claims)
                _sync_oidc_state_cookie(clear=True)
                st.session_state.pop("_entra_oidc_state_token", None)
                if login_ok and user_data:
                    st.session_state["authenticated"] = True
                    st.session_state["user"] = user_data
                    st.session_state["session_start"] = datetime.now()
                    token = create_session_token(user_data["user_id"])
                    st.session_state["session_token"] = token
                    st.query_params.clear()  # Ensure NO query params in URL
                    sync_browser_session(token)
                    st.success(f"Welcome, {user_data.get('first_name', user_data['username'])}! Authenticated via Microsoft Entra ID.")
                    st.rerun()
                else:
                    st.error(login_msg)
            else:
                _sync_oidc_state_cookie(clear=True)
                st.error(f"Microsoft Entra ID Authentication Error: {msg}")

        st.query_params.clear()


def check_session_expiry():
    """Verify session timeout. Force logout if expired."""
    if st.session_state.get("authenticated") and st.session_state.get("session_start"):
        now = datetime.now()
        start = st.session_state["session_start"]
        max_duration = timedelta(hours=security_config.SESSION_EXPIRY_HOURS)
        if now - start > max_duration:
            logout_user(expired=True)


def logout_user(expired: bool = False):
    """Terminate user session, clear persistent session token, and reset state."""
    user = st.session_state.get("user")
    if user:
        log_audit_event(user.get("user_id"), user.get("username"), "USER_LOGOUT", "User", str(user.get("user_id")))
    
    st.session_state["authenticated"] = False
    st.session_state["user"] = None
    st.session_state["session_start"] = None
    st.session_state["just_logged_out"] = True
    st.session_state.pop("session_token", None)
    st.session_state.pop("login_user_input", None)
    st.session_state.pop("login_pwd_input", None)
    st.query_params.clear()
    if expired:
        st.session_state["logout_expired"] = True
    st.rerun()


def render_login_page():
    """Render modern corporate login portal with Diaas branding, Microsoft Entra SSO, and lockout protection."""
    col1, col2, col3 = st.columns([1, 2.2, 1])
    with col2:
        with st.container(border=True):
            # 1. Clean Self-Contained Brand Header
            b64_logo = get_logo_base64("dark")
            logo_img = f'<div style="text-align: center; margin-bottom: 0.75rem;"><img src="data:image/png;base64,{b64_logo}" width="155" style="max-width: 100%; height: auto;" alt="Diaas Logo" /></div>' if b64_logo else ''
            
            render_html(f"""
<div style="text-align: center; padding: 0.75rem 0.5rem 1.25rem 0.5rem;">
{logo_img}
<div style="color: #0F172A; font-size: 1.45rem; font-weight: 800; letter-spacing: -0.02em;">
Diaas Leave Management
</div>
<div style="color: #64748B; font-size: 0.85rem; margin-top: 0.25rem;">
Enterprise Attendance, Leave & Availability Cloud Portal
</div>
</div>
""")

            entra_cfg = get_entra_sso_config()

            # Primary Authentication: Microsoft Entra ID Single Sign-On
            if entra_cfg["enabled"]:
                if entra_cfg["client_id"] and entra_cfg["client_secret"]:
                    if "_entra_oidc_state" not in st.session_state or "_entra_oidc_nonce" not in st.session_state:
                        st.session_state["_entra_oidc_state"] = secrets.token_urlsafe(32)
                        st.session_state["_entra_oidc_nonce"] = secrets.token_urlsafe(32)
                    oidc_state = st.session_state["_entra_oidc_state"]
                    oidc_nonce = st.session_state["_entra_oidc_nonce"]
                    oidc_state_token = create_oidc_state_token(oidc_state, oidc_nonce)
                    st.session_state["_entra_oidc_state_token"] = oidc_state_token
                    _sync_oidc_state_cookie(oidc_state_token)
                    auth_url = build_entra_auth_url(state=oidc_state, nonce=oidc_nonce)
                    render_microsoft_sso_button(auth_url, button_label="Sign in with Microsoft Entra ID")
                else:
                    ms_icon = render_microsoft_svg_icon(20)
                    render_html(f"""
<div style="display: flex; align-items: center; justify-content: center; gap: 10px; background: #FFFFFF; color: #0F172A; border: 1.5px solid #CBD5E1; border-radius: 12px; padding: 0.75rem 1rem; font-weight: 600; font-size: 0.95rem; box-shadow: 0 2px 4px rgba(15,23,42,0.05); margin-bottom: 0.35rem;">
{ms_icon}
<span>Sign in with Microsoft Entra ID</span>
</div>
""")
                    st.caption("*To enable live Azure Tenant redirect, configure Client ID & Secret in Admin Settings.*")

                # Entra SSO Interactive Demo / Sandbox
                with st.expander("Microsoft Entra ID SSO (Interactive Demo / Sandbox)", expanded=False):
                    st.caption("Simulate real Azure AD / Microsoft 365 token claims verification & auto-provisioning:")
                    demo_user = st.selectbox(
                        "Select Microsoft 365 Enterprise Identity",
                        [
                            "Sarah Chen (Principal Architect | Cloud Engineering) - sarah.chen@microsoft.onmicrosoft.com",
                            "Alex Morgan (Project Director | Operations) - alex.morgan@contoso.com",
                            "Priya Sharma (Staff Consultant | Engineering) - priya.sharma@diaas.com"
                        ],
                        key="entra_demo_user_select"
                    )
                    demo_role = st.selectbox("Assign System Role", ["Employee", "Manager", "Admin"], index=0, key="entra_demo_role_select")

                    if st.button("Execute Entra ID OIDC SSO Login", type="primary", use_container_width=True):
                        with st.spinner("Verifying simulated Microsoft Entra ID OIDC claims..."):
                            email_extracted = demo_user.split(" - ")[-1].strip()
                            name_extracted = demo_user.split(" (")[0].strip()
                            dept_extracted = "Cloud Engineering" if "Cloud" in demo_user else "Operations"
                            title_extracted = "Principal Architect" if "Architect" in demo_user else "Staff Consultant"

                            ok, user_data, msg = simulate_entra_sso_login(
                                email=email_extracted,
                                name=name_extracted,
                                role=demo_role,
                                department=dept_extracted,
                                job_title=title_extracted
                            )
                            if ok and user_data:
                                st.session_state["authenticated"] = True
                                st.session_state["user"] = user_data
                                st.session_state["session_start"] = datetime.now()
                                token = create_session_token(user_data["user_id"])
                                st.session_state["session_token"] = token
                                st.query_params.clear()
                                sync_browser_session(token)
                                st.success(f"Successfully authenticated as {name_extracted} via Microsoft Entra ID!")
                                st.rerun()
                            else:
                                st.error(msg)

                render_sso_divider("OR SIGN IN WITH PASSWORD")

            # Local & External DB Password Sign-In
            prefill_user = st.session_state.get("login_user_input", "")
            prefill_pwd = st.session_state.get("login_pwd_input", "")

            with st.form("login_form"):
                username_or_email = st.text_input(
                    "Username or Work Email",
                    value=prefill_user,
                    placeholder="e.g. admin or employee@flexipay.com"
                )
                password = st.text_input(
                    "Password",
                    value=prefill_pwd,
                    type="password",
                    placeholder="••••••••"
                )
                submit_btn = st.form_submit_button("Sign In with Credentials →", use_container_width=True, type="primary")

                if submit_btn:
                    if not username_or_email or not password:
                        st.error("Please enter both username/email and password.")
                    else:
                        with st.spinner("Authenticating credentials..."):
                            success, user, message = authenticate_user(username_or_email, password)
                            if success:
                                st.session_state["authenticated"] = True
                                st.session_state["user"] = user
                                st.session_state["session_start"] = datetime.now()
                                token = create_session_token(user["user_id"])
                                st.session_state["session_token"] = token
                                st.query_params.clear()
                                sync_browser_session(token)
                                st.success("Authentication successful! Loading your dashboard...")
                                st.rerun()
                            else:
                                st.error(message)

            render_trust_footer()


def render_top_navbar(user: dict):
    """
    Render modern corporate SaaS top navigation bar at the top of the main container.
    Houses the Notification center popover and User Profile card popover with Sign Out.
    """
    # Scoped immediate styles for avatar circle and notification pill
    render_html("""
<style>
/* Notification Pill Button */
div[data-testid="stColumn"]:has(.diaas-notif-col) div[data-testid="stPopover"] button,
.stColumn:has(.diaas-notif-col) div[data-testid="stPopover"] button {
    border-radius: 9999px !important;
    background: #EFF6FF !important;
    border: 1.5px solid #93C5FD !important;
    padding: 0 0.85rem !important;
    height: 38px !important;
    min-height: 38px !important;
    max-height: 38px !important;
    width: auto !important;
    min-width: 65px !important;
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    box-shadow: 0 1px 3px rgba(37, 99, 235, 0.1) !important;
    cursor: pointer !important;
}

div[data-testid="stColumn"]:has(.diaas-notif-col) div[data-testid="stPopover"] button * {
    color: #1D4ED8 !important;
    font-weight: 700 !important;
    font-size: 0.86rem !important;
}

div[data-testid="stColumn"]:has(.diaas-notif-col) div[data-testid="stPopover"] button:hover,
.stColumn:has(.diaas-notif-col) div[data-testid="stPopover"] button:hover {
    border-color: #2563EB !important;
    background: #DBEAFE !important;
}

div[data-testid="stColumn"]:has(.diaas-notif-col) div[data-testid="stPopover"] button svg {
    display: none !important;
}

/* Profile Avatar Circular Button */
div[data-testid="stColumn"]:has(.diaas-profile-col) div[data-testid="stPopover"] button,
.stColumn:has(.diaas-profile-col) div[data-testid="stPopover"] button {
    width: 40px !important;
    height: 40px !important;
    min-width: 40px !important;
    max-width: 40px !important;
    min-height: 40px !important;
    max-height: 40px !important;
    border-radius: 50% !important;
    background: linear-gradient(135deg, #1E3A8A 0%, #2563EB 55%, #3B82F6 100%) !important;
    border: 2px solid #FFFFFF !important;
    box-shadow: 0 2px 8px rgba(37, 99, 235, 0.35) !important;
    padding: 0 !important;
    margin: 0 auto !important;
    display: flex !important;
    align-items: center !important;
    justify-content: center !important;
    cursor: pointer !important;
}

div[data-testid="stColumn"]:has(.diaas-profile-col) div[data-testid="stPopover"] button * {
    color: #FFFFFF !important;
    font-weight: 800 !important;
    font-size: 0.95rem !important;
    line-height: 1 !important;
}

div[data-testid="stColumn"]:has(.diaas-profile-col) div[data-testid="stPopover"] button:hover,
.stColumn:has(.diaas-profile-col) div[data-testid="stPopover"] button:hover {
    transform: scale(1.08) !important;
    box-shadow: 0 4px 16px rgba(37, 99, 235, 0.5), 0 0 0 2px #60A5FA !important;
}

div[data-testid="stColumn"]:has(.diaas-profile-col) div[data-testid="stPopover"] button svg {
    display: none !important;
}

div[data-testid="stColumn"]:has(.diaas-notif-col),
.stColumn:has(.diaas-notif-col),
div[data-testid="stColumn"]:has(.diaas-profile-col),
.stColumn:has(.diaas-profile-col) {
    display: flex !important;
    align-items: center !important;
    justify-content: flex-end !important;
}
</style>
""")

    col_left, col_spacer, col_notif, col_profile = st.columns([5.5, 2.5, 1.2, 0.8], vertical_alignment="center")

    current_tab = st.session_state.get("active_tab", "Dashboard")
    today_str = datetime.now().strftime("%a, %b %d, %Y")

    with col_left:
        render_html(f"""
<div style="display: flex; align-items: center; gap: 8px; padding: 4px 0;">
    <span style="font-size: 1.15rem; font-weight: 800; color: #0F172A; letter-spacing: -0.02em;">Diaas</span>
    <span style="color: #94A3B8; font-weight: 400;">/</span>
    <span style="font-size: 0.95rem; font-weight: 600; color: #2563EB;">{current_tab}</span>
    <span style="font-size: 0.72rem; color: #64748B; background: #F1F5F9; border: 1px solid #E2E8F0; padding: 2px 8px; border-radius: 9999px; margin-left: 4px;">{today_str}</span>
</div>
""")

    with col_notif:
        unread_count = get_unread_notification_count(user["user_id"])
        render_html("<span class='diaas-notif-col'></span>")
        notif_btn_label = f"🔔 {unread_count}"
        with st.popover(notif_btn_label, use_container_width=False, help=f"{unread_count} active notifications"):
            st.markdown(f"#### Notifications ({unread_count} Active)")
            if unread_count > 0:
                if st.button("Mark all as read", key="topbar_mark_all_read", use_container_width=True, type="secondary"):
                    mark_all_notifications_as_read(user["user_id"])
                    st.rerun()

            recent_notifs = get_user_notifications(user["user_id"], limit=5)
            if not recent_notifs:
                st.caption("No notifications to display.")
            else:
                for n in recent_notifs:
                    is_unread = not n.get("is_read")
                    dot_bg = "#2563EB" if is_unread else "#CBD5E1"
                    dot = f'<span style="display:inline-block;width:7px;height:7px;border-radius:50%;background:{dot_bg};margin-right:6px;vertical-align:middle;"></span>'
                    created = n.get("created_at", "")[:16]
                    title = n.get("title", "Notification")
                    msg = n.get("message", "")
                    bg_color = "#EFF6FF" if is_unread else "#FFFFFF"
                    border_color = "#BFDBFE" if is_unread else "#E2E8F0"
                    render_html(f"""
<div style="background: {bg_color}; border: 1px solid {border_color}; border-radius: 8px; padding: 8px 10px; margin-bottom: 8px; font-size: 0.82rem;">
    <div style="font-weight: 700; color: #0F172A; display: flex; justify-content: space-between; align-items: center;">
        <span>{dot}{title}</span>
        <span style="font-size: 0.7rem; color: #94A3B8; font-weight: 400;">{created}</span>
    </div>
    <div style="color: #475569; margin-top: 3px; font-size: 0.78rem;">{msg}</div>
</div>
""")

            if st.button("Open Notification Center", key="topbar_open_notif_center", use_container_width=True):
                st.session_state["active_tab"] = "Notifications"
                st.rerun()

    with col_profile:
        first = user.get("first_name") or ""
        last = user.get("last_name") or ""
        name = f"{first} {last}".strip() or user["username"]
        role = user.get("role", "Employee")
        initials = ((first[:1] if first else "") + (last[:1] if last else "")).upper()
        if not initials:
            initials = user["username"][:1].upper()
        if len(initials) > 2:
            initials = initials[:2]

        render_html("<span class='diaas-profile-col'></span>")
        with st.popover(initials, use_container_width=False, help=f"Profile: {name} ({role})"):
            role_badge_class = "badge-role-admin" if role == "Admin" else ("badge-role-mgr" if role == "Manager" else "badge-role-emp")
            auth_prov = user.get("auth_provider", "local")
            auth_prov_label = "Microsoft Entra ID" if auth_prov == "entra_sso" else "Local DB"
            desig = user.get("designation") or "Team Member"
            dept = user.get("department_name") or ""
            email = user.get("email") or ""
            emp_code = user.get("employee_code") or (f"EMP{user.get('employee_id', 0):04d}" if user.get("employee_id") else "Admin Account")

            # 1. Profile Hero Card
            render_html(f"""
<div style="background: linear-gradient(135deg, #0F172A 0%, #1E293B 100%); border-radius: 12px; padding: 1rem; color: #FFFFFF; margin-bottom: 0.75rem; border: 1px solid rgba(255,255,255,0.08); box-shadow: 0 4px 12px rgba(15,23,42,0.12);">
    <div style="display: flex; align-items: center; gap: 10px; margin-bottom: 0.6rem;">
        <div style="width: 42px; height: 42px; border-radius: 50%; background: linear-gradient(135deg, #2563EB, #0284C7); display: flex; align-items: center; justify-content: center; font-size: 1rem; font-weight: 700; color: #FFFFFF; flex-shrink: 0; box-shadow: 0 2px 6px rgba(37,99,235,0.3);">
            {initials}
        </div>
        <div style="flex: 1; min-width: 0;">
            <div style="font-weight: 700; font-size: 0.95rem; color: #FFFFFF; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">
                {name}
            </div>
            <div style="font-size: 0.74rem; color: #94A3B8; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">
                {email}
            </div>
        </div>
    </div>
    <div style="display: flex; justify-content: space-between; align-items: center; padding-top: 6px; border-top: 1px solid rgba(255,255,255,0.1); font-size: 0.72rem;">
        <div>
            <span class="diaas-badge {role_badge_class}">{role.upper()}</span>
        </div>
        <span style="color: #94A3B8;">{emp_code}</span>
    </div>
</div>
""")

            # 2. Key Metadata list
            render_html(f"""
<div style="background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 10px; padding: 0.65rem 0.85rem; margin-bottom: 0.75rem; font-size: 0.76rem; color: #475569;">
    <div style="display: flex; justify-content: space-between; margin-bottom: 4px;">
        <span style="color: #64748B;">Category:</span>
        <strong style="color: #0F172A;">{user.get('employee_category', 'Full-Time')}</strong>
    </div>
    <div style="display: flex; justify-content: space-between; margin-bottom: 4px;">
        <span style="color: #64748B;">Designation:</span>
        <strong style="color: #0F172A;">{desig}</strong>
    </div>
    <div style="display: flex; justify-content: space-between; margin-bottom: 4px;">
        <span style="color: #64748B;">Department:</span>
        <strong style="color: #0F172A;">{dept or 'Corporate'}</strong>
    </div>
    <div style="display: flex; justify-content: space-between; margin-bottom: 4px;">
        <span style="color: #64748B;">Authentication:</span>
        <strong style="color: #0F172A;">{auth_prov_label}</strong>
    </div>
    <div style="display: flex; justify-content: space-between;">
        <span style="color: #64748B;">Session Status:</span>
        <strong style="color: #10B981;">● Active Session</strong>
    </div>
</div>
""")

            # 3. Quick Navigation / Action links
            q_col1, q_col2 = st.columns(2)
            with q_col1:
                balances_tab = "My Leave Balances" if role == "Employee" else "Leave Balances"
                if st.button("Balances", key="topbar_my_balances", use_container_width=True):
                    st.session_state["active_tab"] = balances_tab
                    st.rerun()
            with q_col2:
                if st.button("Apply", key="topbar_apply_leave", use_container_width=True):
                    st.session_state["active_tab"] = "Apply for Leave"
                    st.rerun()

            # 4. Change Password (expandable inside profile popover)
            with st.expander("Change Password", expanded=False):
                with st.form("topbar_pwd_change_form"):
                    curr_pwd = st.text_input("Current Password", type="password", key="tb_curr_pwd")
                    new_pwd = st.text_input("New Password", type="password", key="tb_new_pwd")
                    confirm_pwd = st.text_input("Confirm New Password", type="password", key="tb_conf_pwd")
                    change_btn = st.form_submit_button("Update Password", use_container_width=True)
                    if change_btn:
                        if new_pwd != confirm_pwd:
                            st.error("New passwords do not match.")
                        else:
                            ok, msg = change_password(user["user_id"], curr_pwd, new_pwd)
                            if ok:
                                st.success(msg)
                            else:
                                st.error(msg)

            st.divider()

            # 5. Prominent Logout Button
            if st.button("Sign Out", key="topbar_logout_btn", type="primary", use_container_width=True):
                logout_user()

    # Subtle separator line under top navbar
    render_html("<div style='border-bottom: 1px solid #E2E8F0; margin-top: 0.35rem; margin-bottom: 1.25rem;'></div>")


def render_sidebar():
    """Render modern sidebar with official Diaas branding and clean navigation."""
    user = st.session_state.get("user")
    if not user:
        return

    with st.sidebar:
        # Official Diaas Logo & Title
        render_logo("dark", width=145, align="center")
        render_html("""
<div style="text-align: center; margin-top: -0.4rem; margin-bottom: 1.1rem;">
<span style="font-size: 0.74rem; font-weight: 700; color: #64748B; letter-spacing: 0.05em; text-transform: uppercase;">
Leave Management System
</span>
<span style="background: #E2E8F0; color: #334155; font-size: 0.65rem; font-weight: 700; padding: 2px 7px; border-radius: 9999px; margin-left: 4px;">v1.2</span>
</div>
""")

        # Compact user pill indicator
        first = user.get("first_name") or ""
        last = user.get("last_name") or ""
        name = f"{first} {last}".strip() or user["username"]
        role = user.get("role", "Employee")
        role_class = "badge-role-admin" if role == "Admin" else ("badge-role-mgr" if role == "Manager" else "badge-role-emp")
        category = user.get("employee_category", "Full-Time")
        cat_badge = f'<span style="background: #FEF3C7; color: #92400E; font-size: 0.65rem; font-weight: 700; padding: 2px 6px; border-radius: 9999px; margin-left: 4px;">CONTRACTOR</span>' if category == "Contractor" else ""
        render_html(f"""
<div style="background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 10px; padding: 0.55rem 0.75rem; margin-bottom: 1.1rem; display: flex; align-items: center; justify-content: space-between;">
    <div style="display: flex; align-items: center; gap: 8px; min-width: 0;">
        <span style="color: #10B981; font-size: 0.65rem;">●</span>
        <span style="font-size: 0.82rem; font-weight: 600; color: #1E293B; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;">{name}</span>
    </div>
    <div style="display: flex; align-items: center; gap: 4px;">
        {cat_badge}
        <span class="diaas-badge {role_class}">{role.upper()}</span>
    </div>
</div>
""")

        # Navigation Menu Options by Role with clean SaaS typography
        nav_options = ["Dashboard"]
        if is_admin(user):
            nav_options.extend([
                "Employee Management",
                "Project Codes",
                "Leave Applications",
                "Approvals & Overrides",
                "Leave Balances",
                "Leave Calendar",
                "Holiday Calendar",
                "Reports & Excel",
                "Audit Logs",
                "System Settings"
            ])
        elif is_manager(user):
            nav_options.extend([
                "Pending Approvals",
                "Team Leave Calendar",
                "Team Leave Balances",
                "Apply for Leave",
                "My Leave History",
                "Company Holidays",
                "Reports & Excel"
            ])
        else: # Employee
            nav_options.extend([
                "Apply for Leave",
                "My Leave Balances",
                "My Applications",
                "Leave Calendar",
                "Company Holidays",
                "Reports & Excel"
            ])

        # Auto-heal legacy or truncated tab names in session state
        LEGACY_TAB_REPAIR = {
            "Management": "Employee Management",
            "Applications": "Leave Applications",
            "& Overrides": "Approvals & Overrides",
            "Balances": "Leave Balances",
            "Calendar": "Leave Calendar",
            "& Excel": "Reports & Excel",
            "Logs": "Audit Logs",
            "Settings": "System Settings",
            "Approvals": "Pending Approvals",
            "for Leave": "Apply for Leave",
            "Leave History": "My Leave History",
            "Holidays": "Holiday Calendar",
        }
        current_active = st.session_state.get("active_tab", "Dashboard")
        if current_active in LEGACY_TAB_REPAIR:
            current_active = LEGACY_TAB_REPAIR[current_active]
            st.session_state["active_tab"] = current_active

        # Cross-role tab aliases
        TAB_ALIASES = {
            "Apply for Leave": ["Leave Applications", "My Applications"],
            "Leave Applications": ["Apply for Leave", "My Applications"],
            "My Applications": ["Leave Applications", "Apply for Leave"],
            "Pending Approvals": ["Approvals & Overrides"],
            "Approvals & Overrides": ["Pending Approvals"],
            "Leave Balances": ["My Leave Balances", "Team Leave Balances"],
            "My Leave Balances": ["Leave Balances", "Team Leave Balances"],
            "Team Leave Balances": ["Leave Balances", "My Leave Balances"],
            "Leave Calendar": ["Team Leave Calendar"],
            "Team Leave Calendar": ["Leave Calendar"],
            "Holiday Calendar": ["Company Holidays"],
            "Company Holidays": ["Holiday Calendar"],
        }

        default_index = 0
        if current_active in nav_options:
            default_index = nav_options.index(current_active)
        else:
            found = False
            for alias in TAB_ALIASES.get(current_active, []):
                if alias in nav_options:
                    default_index = nav_options.index(alias)
                    found = True
                    break
            if not found:
                default_index = None if current_active.startswith("Notifications") else 0

        # Scoped immediate styles for sidebar navigation: constant 100% width and constant 42px height
        render_html("""
<style>
section[data-testid="stSidebar"] div[data-testid="stRadio"],
section[data-testid="stSidebar"] div[data-testid="stRadio"] > div,
section[data-testid="stSidebar"] div[role="radiogroup"] {
    width: 100% !important;
    max-width: 100% !important;
    display: flex !important;
    flex-direction: column !important;
    align-items: stretch !important;
    gap: 0.3rem !important;
    box-sizing: border-box !important;
}

section[data-testid="stSidebar"] div[role="radiogroup"] label,
section[data-testid="stSidebar"] label[data-baseweb="radio"],
[data-testid="stSidebar"] div[role="radiogroup"] label,
[data-testid="stSidebar"] label[data-baseweb="radio"] {
    position: relative !important;
    background: transparent !important;
    border-radius: 10px !important;
    height: 42px !important;
    min-height: 42px !important;
    max-height: 42px !important;
    width: 100% !important;
    min-width: 100% !important;
    max-width: 100% !important;
    align-self: stretch !important;
    flex: 1 1 100% !important;
    padding: 0 0.85rem !important;
    margin: 0 !important;
    cursor: pointer !important;
    pointer-events: auto !important;
    display: flex !important;
    align-items: center !important;
    border: 1px solid transparent !important;
    box-sizing: border-box !important;
    overflow: hidden !important;
}

/* Hide radio circle bullet visual elements in sidebar */
section[data-testid="stSidebar"] div[data-testid="stRadio"] div[role="radiogroup"] label div:first-child:not([data-testid="stMarkdownContainer"]),
section[data-testid="stSidebar"] div[data-testid="stRadio"] label[data-baseweb="radio"] div:first-child:not([data-testid="stMarkdownContainer"]),
section[data-testid="stSidebar"] div[data-testid="stRadio"] [data-baseweb="radio"] div[aria-hidden="true"],
section[data-testid="stSidebar"] div[data-testid="stRadio"] span[data-baseweb="radio"] {
    display: none !important;
    width: 0 !important;
    height: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
}

/* Keep input in DOM and rendered for W3C/React change events, but visually hidden */
section[data-testid="stSidebar"] div[data-testid="stRadio"] input[type="radio"] {
    position: absolute !important;
    opacity: 0 !important;
    width: 1px !important;
    height: 1px !important;
    margin: -1px !important;
    clip: rect(0,0,0,0) !important;
    pointer-events: none !important;
}

section[data-testid="stSidebar"] div[role="radiogroup"] label div[data-testid="stMarkdownContainer"],
section[data-testid="stSidebar"] label[data-baseweb="radio"] div[data-testid="stMarkdownContainer"] {
    width: 100% !important;
    display: flex !important;
    align-items: center !important;
    height: 100% !important;
    min-height: 100% !important;
    max-height: 100% !important;
    margin: 0 !important;
    padding: 0 !important;
    overflow: hidden !important;
    box-sizing: border-box !important;
    pointer-events: none !important;
}

section[data-testid="stSidebar"] div[role="radiogroup"] label div[data-testid="stMarkdownContainer"] p,
section[data-testid="stSidebar"] label[data-baseweb="radio"] div[data-testid="stMarkdownContainer"] p {
    font-size: 0.88rem !important;
    font-weight: 500 !important;
    color: #475569 !important;
    margin: 0 !important;
    padding: 0 !important;
    line-height: 1 !important;
    white-space: nowrap !important;
    overflow: hidden !important;
    text-overflow: ellipsis !important;
    pointer-events: none !important;
}

section[data-testid="stSidebar"] div[role="radiogroup"] label:not(:has(input:checked)):hover {
    background: #F1F5F9 !important;
    border-color: #E2E8F0 !important;
    height: 42px !important;
    width: 100% !important;
}

section[data-testid="stSidebar"] div[role="radiogroup"] label:not(:has(input:checked)):hover p {
    color: #0F172A !important;
    font-weight: 600 !important;
}

section[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked),
section[data-testid="stSidebar"] div[role="radiogroup"] label[data-checked="true"],
section[data-testid="stSidebar"] label[data-baseweb="radio"]:has(input:checked) {
    background: linear-gradient(135deg, #0F172A 0%, #1E3A8A 100%) !important;
    box-shadow: 0 4px 14px rgba(15, 23, 42, 0.18) !important;
    border: 1px solid #1E3A8A !important;
    height: 42px !important;
    min-height: 42px !important;
    max-height: 42px !important;
    width: 100% !important;
    min-width: 100% !important;
    max-width: 100% !important;
    box-sizing: border-box !important;
}

section[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) p,
section[data-testid="stSidebar"] label[data-baseweb="radio"]:has(input:checked) p {
    color: #FFFFFF !important;
    font-weight: 700 !important;
}
</style>
""")

        selected_page = st.radio("MAIN NAVIGATION", nav_options, index=default_index, label_visibility="visible")
        if selected_page:
            st.session_state["active_tab"] = selected_page

        st.markdown("<div style='margin-top: 1.5rem;'></div>", unsafe_allow_html=True)

        # System Health Pill with Auth Status
        auth_prov_label = "Microsoft Entra SSO" if user.get("auth_provider") == "entra_sso" else "Local DB"
        render_html(f"""
<div style="background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 10px; padding: 0.65rem 0.85rem; margin-top: 1rem; margin-bottom: 0.75rem; font-size: 0.72rem; color: #64748B;">
<div style="display: flex; justify-content: space-between; margin-bottom: 3px;">
<span>Auth Provider</span>
<strong style="color: #0F172A;">{auth_prov_label}</strong>
</div>
<div style="display: flex; justify-content: space-between; margin-bottom: 3px;">
<span>Database Engine</span>
<strong style="color: #0F172A;">SQLite WAL</strong>
</div>
<div style="display: flex; justify-content: space-between;">
<span>System Status</span>
<strong style="color: #15803D;">● Online & Healthy</strong>
</div>
</div>
""")


def main():
    fav_icon = "assets/diaas_logo_dark.png" if Path("assets/diaas_logo_dark.png").exists() else app_config.PAGE_ICON
    st.set_page_config(
        page_title="Diaas Leave Management",
        page_icon=fav_icon,
        layout="wide",
        initial_sidebar_state="expanded"
    )
    inject_custom_css()
    init_app_state()
    check_session_expiry()
    check_entra_sso_callback()

    if not st.session_state.get("authenticated"):
        if st.session_state.pop("just_logged_out", False):
            sync_browser_session(clear=True)
        if st.session_state.pop("logout_expired", False):
            st.warning("Your session has expired due to inactivity. Please log in again.")
        render_login_page()
    else:
        # Keep URL completely clean: strip any session param and sync browser cookie
        if "session" in st.query_params:
            try:
                del st.query_params["session"]
            except Exception:
                st.query_params.clear()
            sync_browser_session(st.session_state.get("session_token"))

        render_sidebar()
        render_top_navbar(st.session_state["user"])
        active_tab = st.session_state.get("active_tab", "Dashboard")
        LEGACY_TAB_REPAIR = {
            "Management": "Employee Management",
            "Applications": "Leave Applications",
            "& Overrides": "Approvals & Overrides",
            "Balances": "Leave Balances",
            "Calendar": "Leave Calendar",
            "& Excel": "Reports & Excel",
            "Logs": "Audit Logs",
            "Settings": "System Settings",
            "Approvals": "Pending Approvals",
            "for Leave": "Apply for Leave",
            "Leave History": "My Leave History",
            "Holidays": "Holiday Calendar",
        }
        if active_tab in LEGACY_TAB_REPAIR:
            active_tab = LEGACY_TAB_REPAIR[active_tab]
            st.session_state["active_tab"] = active_tab
        
        if active_tab == "Employee Management":
            render_employee_management()
        elif active_tab == "Project Codes":
            render_project_management()
        elif active_tab.startswith("Notifications"):
            render_notification_center()
        elif active_tab in ("Leave Applications", "Apply for Leave", "My Applications", "My Leave History"):
            render_leave_application()
        elif active_tab in ("Approvals & Overrides", "Pending Approvals"):
            render_leave_approval()
        elif active_tab in ("Leave Balances", "My Leave Balances", "Team Leave Balances"):
            render_leave_balance()
        elif active_tab in ("Holiday Calendar", "Company Holidays"):
            render_holiday_management()
        elif active_tab in ("Leave Calendar", "Team Leave Calendar"):
            render_leave_calendar()
        elif active_tab == "Dashboard":
            render_dashboard()
        elif active_tab == "Reports & Excel":
            render_reports_management()
        elif active_tab == "Audit Logs":
            render_audit_logs()
        elif active_tab == "System Settings":
            render_system_settings()
        else:
            st.markdown(f"## {active_tab}")
            st.info(f"The module **'{active_tab}'** is currently not available.")


if __name__ == "__main__":
    main()
