"""
Office Leave Management System - Authentication & RBAC Service
Handles secure password hashing with bcrypt, brute-force lockout, session validation,
password changes, and role-based authorization.
"""

import os
import sqlite3
import hmac
import hashlib
import json
import base64
import time
from datetime import datetime, timedelta
from typing import Optional, Tuple, Dict, Any, List
import bcrypt
from database.connection import get_db_connection, execute_query
from config import app_config, security_config, policy_config, logger


def hash_password(password: str, rounds: int = 10) -> str:
    """Hash a plaintext password using bcrypt with automated salt generation."""
    salt = bcrypt.gensalt(rounds=rounds)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against a bcrypt hash."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception as e:
        logger.error(f"Error verifying password: {e}")
        return False


def log_audit_event(
    user_id: Optional[int],
    username: str,
    action: str,
    entity_type: str,
    entity_id: Optional[str] = None,
    previous_state: Optional[str] = None,
    new_state: Optional[str] = None,
    ip_address: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None
) -> None:
    """
    Record an immutable audit log entry.
    Reuses the existing connection if provided to prevent nested transaction deadlocks.
    """
    sql = """INSERT INTO audit_logs 
             (user_id, username, action, entity_type, entity_id, previous_state, new_state, ip_address)
             VALUES (?, ?, ?, ?, ?, ?, ?, ?);"""
    params = (user_id, username, action, entity_type, entity_id, previous_state, new_state, ip_address)
    try:
        if conn is not None:
            cursor = conn.cursor()
            cursor.execute(sql, params)
        else:
            execute_query(sql, params, commit=True)
    except Exception as e:
        logger.error(f"Failed to record audit log: {e}")


def authenticate_user(
    username_or_email: str,
    password: str,
    ip_address: Optional[str] = None
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """
    Authenticate a user by username or email.
    
    Returns:
        (success: bool, user_data: Optional[Dict], message: str)
    """
    cleaned_input = username_or_email.strip().lower()

    # 1. Dual Authentication: Check External Database First if enabled
    from config import external_auth_config
    ext_enabled = external_auth_config.ENABLED
    if not ext_enabled:
        try:
            row_setting = execute_query("SELECT value FROM system_settings WHERE key = 'external_auth_enabled';", fetch_one=True)
            if row_setting and row_setting["value"].lower() == "true":
                ext_enabled = True
        except Exception:
            pass

    if ext_enabled:
        try:
            from services.external_auth_service import authenticate_external_user, sync_external_user_to_diaas
            ext_ok, ext_user, ext_msg = authenticate_external_user(cleaned_input, password)
            if ext_ok and ext_user:
                synced_user = sync_external_user_to_diaas(ext_user)
                log_audit_event(
                    synced_user.get("user_id"),
                    synced_user.get("username"),
                    "USER_LOGIN_EXTERNAL",
                    "User",
                    str(synced_user.get("user_id")),
                    ip_address=ip_address
                )
                return True, synced_user, "Authentication successful (External DB)."
        except Exception as ext_err:
            logger.warning(f"External authentication attempt failed, falling back to local DB: {ext_err}")

    with get_db_connection() as conn:
        cursor = conn.cursor()
        
        # Query user record along with employee and department details
        query = """
            SELECT 
                u.id AS user_id,
                u.employee_id,
                u.username,
                u.email,
                u.password_hash,
                u.role,
                u.is_active,
                u.failed_login_attempts,
                u.locked_until,
                u.must_change_password,
                e.first_name,
                e.last_name,
                e.designation,
                e.reporting_manager_id,
                e.account_status,
                e.employee_category,
                d.name AS department_name,
                d.id AS department_id
            FROM users u
            LEFT JOIN employees e ON u.employee_id = e.id
            LEFT JOIN departments d ON e.department_id = d.id
            WHERE LOWER(u.username) = ? OR LOWER(u.email) = ?;
        """
        cursor.execute(query, (cleaned_input, cleaned_input))
        row = cursor.fetchone()
        
        if not row:
            return False, None, "Invalid username/email or password."
        
        user = dict(row)
        now = datetime.now()
        
        # 1. Check account active status
        if not user["is_active"]:
            return False, None, "This account has been deactivated. Please contact HR."
        
        acc_status = str(user.get("account_status") or "Active").strip()
        if acc_status.upper() not in ("ACTIVE", "1", "TRUE", "ENABLED"):
            return False, None, f"Employee account is {acc_status}. Access restricted."
        
        # 2. Check lockout status
        if user["locked_until"]:
            try:
                locked_until_dt = datetime.fromisoformat(user["locked_until"])
                if now < locked_until_dt:
                    remaining_secs = int((locked_until_dt - now).total_seconds())
                    remaining_mins = max(1, remaining_secs // 60)
                    return False, None, f"Account is locked due to multiple failed attempts. Try again in {remaining_mins} minute(s)."
            except Exception:
                pass  # If date parsing fails, continue to authenticate
        
        # 3. Verify password
        if not verify_password(password, user["password_hash"]):
            failed_attempts = user["failed_login_attempts"] + 1
            max_attempts = security_config.MAX_LOGIN_ATTEMPTS
            
            if failed_attempts >= max_attempts:
                lockout_time = now + timedelta(minutes=security_config.LOCKOUT_DURATION_MINUTES)
                cursor.execute(
                    "UPDATE users SET failed_login_attempts = ?, locked_until = ? WHERE id = ?;",
                    (failed_attempts, lockout_time.isoformat(), user["user_id"])
                )
                log_audit_event(
                    user["user_id"], user["username"], "ACCOUNT_LOCKOUT", "User",
                    str(user["user_id"]), ip_address=ip_address, conn=conn
                )
                return False, None, f"Account locked for {security_config.LOCKOUT_DURATION_MINUTES} minutes due to {max_attempts} failed attempts."
            else:
                cursor.execute(
                    "UPDATE users SET failed_login_attempts = ? WHERE id = ?;",
                    (failed_attempts, user["user_id"])
                )
                remaining = max_attempts - failed_attempts
                return False, None, f"Invalid username/email or password. ({remaining} attempt(s) remaining)"
        
        # 4. Successful login: reset failed attempts and update last login
        cursor.execute(
            """UPDATE users 
               SET failed_login_attempts = 0, locked_until = NULL, last_login_at = ?
               WHERE id = ?;""",
            (now.isoformat(), user["user_id"])
        )
        
        # Strip password hash before returning user session payload
        user.pop("password_hash", None)
        
        log_audit_event(
            user["user_id"], user["username"], "USER_LOGIN", "User",
            str(user["user_id"]), ip_address=ip_address, conn=conn
        )
        
        return True, user, "Login successful."


def change_password(
    user_id: int,
    current_password: str,
    new_password: str
) -> Tuple[bool, str]:
    """Change an authenticated user's password with validation."""
    if len(new_password) < security_config.PASSWORD_MIN_LENGTH:
        return False, f"Password must be at least {security_config.PASSWORD_MIN_LENGTH} characters long."
    
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT password_hash, username FROM users WHERE id = ?;", (user_id,))
        row = cursor.fetchone()
        if not row:
            return False, "User not found."
        
        if not verify_password(current_password, row["password_hash"]):
            return False, "Current password is incorrect."
        
        if verify_password(new_password, row["password_hash"]):
            return False, "New password cannot be the same as the current password."
        
        new_hash = hash_password(new_password)
        cursor.execute(
            "UPDATE users SET password_hash = ?, must_change_password = 0, updated_at = ? WHERE id = ?;",
            (new_hash, datetime.now().isoformat(), user_id)
        )
        log_audit_event(user_id, row["username"], "PASSWORD_CHANGE", "User", str(user_id), conn=conn)
        return True, "Password changed successfully."


def admin_reset_password(
    admin_user: Dict[str, Any],
    target_user_id: int,
    new_password: str
) -> Tuple[bool, str]:
    """Reset a user's password by an Administrator."""
    if not is_admin(admin_user):
        return False, "Unauthorized: Only Administrators can reset passwords."
    
    if len(new_password) < security_config.PASSWORD_MIN_LENGTH:
        return False, f"Password must be at least {security_config.PASSWORD_MIN_LENGTH} characters."
    
    new_hash = hash_password(new_password)
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT username FROM users WHERE id = ?;", (target_user_id,))
        row = cursor.fetchone()
        if not row:
            return False, "Target user not found."
        
        cursor.execute(
            """UPDATE users 
               SET password_hash = ?, failed_login_attempts = 0, locked_until = NULL,
                   must_change_password = 1, updated_at = ?
               WHERE id = ?;""",
            (new_hash, datetime.now().isoformat(), target_user_id)
        )
        log_audit_event(
            admin_user["user_id"], admin_user["username"], "ADMIN_PASSWORD_RESET", "User",
            str(target_user_id), new_state=f"Password reset for {row['username']}", conn=conn
        )
        return True, f"Password for '{row['username']}' reset successfully."


# ==============================================================================
# Role-Based Access Control (RBAC) Authorization Checkers
# ==============================================================================

def has_role(user: Optional[Dict[str, Any]], allowed_roles: List[str]) -> bool:
    """Verify that user possesses one of the allowed roles."""
    if not user or not user.get("role"):
        return False
    return user["role"] in allowed_roles


def is_admin(user: Optional[Dict[str, Any]]) -> bool:
    """Check if user is an Administrator."""
    return has_role(user, [policy_config.ROLE_ADMIN])


def is_manager(user: Optional[Dict[str, Any]]) -> bool:
    """Check if user has Manager role."""
    return has_role(user, [policy_config.ROLE_MANAGER])


def is_employee(user: Optional[Dict[str, Any]]) -> bool:
    """Check if user has Employee role."""
    return has_role(user, [policy_config.ROLE_EMPLOYEE])


def is_hr(user: Optional[Dict[str, Any]]) -> bool:
    """Check if user belongs to Human Resources department or has HR role."""
    if not user:
        return False
    if is_admin(user):
        return True
    if user.get("role") in ("Admin", "HR"):
        return True
    emp_id = user.get("employee_id")
    if emp_id:
        row = execute_query(
            """SELECT d.name FROM departments d
               JOIN employees e ON e.department_id = d.id
               WHERE e.id = ?;""",
            (emp_id,), fetch_one=True
        )
        if row and ("human resource" in row["name"].lower() or row["name"].lower() == "hr"):
            return True
    return False


def is_admin_or_hr(user: Optional[Dict[str, Any]]) -> bool:
    """Check if user has Administrator or HR staff access rights."""
    return is_admin(user) or is_hr(user)


def can_view_employee(current_user: Dict[str, Any], target_employee_id: int) -> bool:
    """
    Enforce permission rule:
    - Admin: can view any employee.
    - Manager: can view own record and directly reporting employees.
    - Employee: can ONLY view own record.
    """
    if not current_user:
        return False
    if is_admin(current_user):
        return True
    
    my_employee_id = current_user.get("employee_id")
    if not my_employee_id:
        return False
    
    if my_employee_id == target_employee_id:
        return True
    
    if is_manager(current_user):
        # Check if target employee reports to current manager
        row = execute_query(
            "SELECT id FROM employees WHERE id = ? AND reporting_manager_id = ?;",
            (target_employee_id, my_employee_id),
            fetch_one=True
        )
        return row is not None
    
    return False


def _load_json_setting(key: str) -> Dict[str, Any]:
    """Load a JSON object setting from system_settings, returning {} on missing/invalid."""
    import json
    row = execute_query("SELECT value FROM system_settings WHERE key = ?;", (key,), fetch_one=True)
    if not row or not row.get("value"):
        return {}
    try:
        parsed = json.loads(row["value"])
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def resolve_effective_approval_rule(
    applicant_employee_id: int,
    leave_type_id: Optional[int] = None
) -> Tuple[str, Optional[int]]:
    """
    Resolve effective (flow_mode, custom_approver_id) for an employee and optional leave type.
    Priority: Leave-Type Override > Department Override > Global approval_flow_mode.
    """
    mode_row = execute_query("SELECT value FROM system_settings WHERE key = 'approval_flow_mode';", fetch_one=True)
    global_mode = mode_row["value"] if mode_row and mode_row.get("value") else "manager_only"

    if leave_type_id is not None:
        lt_overrides = _load_json_setting("approval_flow_leave_type_overrides")
        lt_rule = lt_overrides.get(str(leave_type_id))
        if isinstance(lt_rule, dict):
            mode = lt_rule.get("flow_mode") or global_mode
            appr = lt_rule.get("approver_id")
            return mode, (int(appr) if str(appr).isdigit() else None)

    dept_overrides = _load_json_setting("approval_flow_dept_overrides")
    if dept_overrides:
        emp_row = execute_query(
            "SELECT department_id FROM employees WHERE id = ?;",
            (applicant_employee_id,),
            fetch_one=True
        )
        if emp_row and emp_row.get("department_id") is not None:
            dept_rule = dept_overrides.get(str(emp_row["department_id"]))
            if isinstance(dept_rule, dict):
                mode = dept_rule.get("flow_mode") or global_mode
                appr = dept_rule.get("approver_id")
                return mode, (int(appr) if str(appr).isdigit() else None)

    return global_mode, None


def can_approve_application(
    current_user: Dict[str, Any],
    applicant_employee_id: int,
    leave_type_id: Optional[int] = None
) -> bool:
    """
    Enforce permission rule for leave approvals based on dynamic approval_flow_mode
    and optional department / leave-type overrides:
    - Admin: can approve any application.
    - Manager / Custom Approver: depends on resolved flow_mode & overrides.
    - Employee: cannot approve applications unless explicitly designated as custom approver.
    """
    if not current_user:
        return False
    if is_admin(current_user):
        return True

    flow_mode, custom_approver_id = resolve_effective_approval_rule(applicant_employee_id, leave_type_id)

    my_employee_id = current_user.get("employee_id")

    # Optional self-approval check for Managers
    if my_employee_id and my_employee_id == applicant_employee_id:
        self_row = execute_query("SELECT value FROM system_settings WHERE key = 'allow_self_approval';", fetch_one=True)
        if self_row and str(self_row["value"]).lower() in ("true", "1", "yes") and is_manager(current_user):
            return True
        return False

    if custom_approver_id and my_employee_id == custom_approver_id:
        return True

    if flow_mode == "admin_only":
        return False

    if flow_mode == "manager_or_hr" and is_hr(current_user) and is_manager(current_user):
        return True

    # Configured Escalation Approver can approve any non-self pending request
    if my_employee_id:
        esc_row = execute_query("SELECT value FROM system_settings WHERE key = 'escalation_approver_id';", fetch_one=True)
        if esc_row and str(esc_row.get("value", "")).isdigit() and int(esc_row["value"]) == my_employee_id:
            return True

    if is_manager(current_user):
        if not my_employee_id:
            return False
        row = execute_query(
            "SELECT id FROM employees WHERE id = ? AND reporting_manager_id = ?;",
            (applicant_employee_id, my_employee_id),
            fetch_one=True
        )
        return row is not None
    return False


def get_user_by_id(user_id: int) -> Optional[Dict[str, Any]]:
    """Retrieve full user profile by user_id for persistent session restoration."""
    with get_db_connection() as conn:
        cursor = conn.cursor()
        query = """
            SELECT 
                u.id AS user_id,
                u.employee_id,
                u.username,
                u.email,
                u.role,
                u.is_active,
                u.auth_provider,
                u.failed_login_attempts,
                u.locked_until,
                u.must_change_password,
                e.first_name,
                e.last_name,
                e.designation,
                e.reporting_manager_id,
                e.account_status,
                e.employee_category,
                d.name AS department_name,
                d.id AS department_id
            FROM users u
            LEFT JOIN employees e ON u.employee_id = e.id
            LEFT JOIN departments d ON e.department_id = d.id
            WHERE u.id = ?;
        """
        cursor.execute(query, (user_id,))
        row = cursor.fetchone()
        if not row:
            return None
        user = dict(row)
        if not user.get("is_active"):
            return None
        acc_status = str(user.get("account_status") or "Active").strip()
        if acc_status.upper() not in ("ACTIVE", "1", "TRUE", "ENABLED"):
            return None
        return user


def create_session_token(user_id: int, expiry_hours: Optional[int] = None) -> str:
    """Create a tamper-proof cryptographically signed HMAC-SHA256 session token."""
    if expiry_hours is None:
        expiry_hours = security_config.SESSION_EXPIRY_HOURS
    payload = {
        "uid": user_id,
        "exp": int(time.time()) + int(expiry_hours * 3600)
    }
    raw = json.dumps(payload, separators=(',', ':')).encode('utf-8')
    sig = hmac.new(security_config.SECRET_KEY.encode('utf-8'), raw, hashlib.sha256).hexdigest()
    b64_payload = base64.urlsafe_b64encode(raw).decode('utf-8').rstrip('=')
    return f"{b64_payload}.{sig}"


def verify_session_token(token: str) -> Optional[int]:
    """Verify session token signature and expiration, returning user_id if valid."""
    if not token or not isinstance(token, str) or "." not in token:
        return None
    try:
        parts = token.split(".")
        if len(parts) != 2:
            return None
        b64_payload, sig = parts
        padded = b64_payload + '=' * (-len(b64_payload) % 4)
        raw = base64.urlsafe_b64decode(padded)
        expected_sig = hmac.new(security_config.SECRET_KEY.encode('utf-8'), raw, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        data = json.loads(raw.decode('utf-8'))
        if data.get("exp", 0) < time.time():
            return None
        return data.get("uid")
    except Exception:
        return None


def _build_session_cookie_attrs(max_age: int) -> str:
    """Build cookie attributes using configured expiry and Secure flag in production/HTTPS."""
    is_secure = (
        app_config.APP_ENV.strip().lower() == "production"
        or os.getenv("APP_BASE_URL", "").strip().lower().startswith("https://")
    )
    secure_attr = "; Secure" if is_secure else ""
    return f"path=/; max-age={max_age}; SameSite=Lax{secure_attr}"


def sync_browser_session(session_token: Optional[str] = None, clear: bool = False):
    """
    Synchronize user authentication session with browser cookies and clean URL query params.
    Ensures session tokens/IDs are NEVER visible or passed in the browser URL address bar.
    """
    try:
        import streamlit as st
    except ImportError:
        return

    max_age = max(60, int(security_config.SESSION_EXPIRY_HOURS * 3600))
    if clear:
        cookie_attrs = _build_session_cookie_attrs(0)
        cookie_js = f'document.cookie = "diaas_session=; {cookie_attrs}";'
    elif session_token:
        cookie_attrs = _build_session_cookie_attrs(max_age)
        cookie_js = f'document.cookie = "diaas_session={session_token}; {cookie_attrs}";'
    else:
        cookie_js = ''

    parent_cookie_js = cookie_js.replace('document.cookie', 'window.parent.document.cookie') if cookie_js else ''

    full_js = f"""
    <script>
    try {{
        {cookie_js}
        if (window.parent && window.parent !== window) {{
            try {{ {parent_cookie_js} }} catch(e) {{}}
        }}
    }} catch(e) {{}}
    try {{
        if (window.location.search.includes('session=')) {{
            const u = new URL(window.location);
            u.searchParams.delete('session');
            window.history.replaceState({{}}, '', u.pathname + (u.search || ''));
        }}
    }} catch(e) {{}}
    try {{
        if (window.parent && window.parent.location.search.includes('session=')) {{
            const up = new URL(window.parent.location);
            up.searchParams.delete('session');
            window.parent.history.replaceState({{}}, '', up.pathname + (up.search || ''));
        }}
    }} catch(e) {{}}
    </script>
    """

    clean_img_action = "if(window.location.search.includes('session=')){const u=new URL(window.location);u.searchParams.delete('session');window.history.replaceState({},'',u.pathname+(u.search||''));}"
    if clear:
        img_action = f"document.cookie='diaas_session=; {_build_session_cookie_attrs(0)}'; " + clean_img_action
    elif session_token:
        img_action = f"document.cookie='diaas_session={session_token}; {_build_session_cookie_attrs(max_age)}'; " + clean_img_action
    else:
        img_action = clean_img_action

    img_fallback = f"""<img src="data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7" style="display:none;" onload="{img_action}">"""

    try:
        import streamlit.components.v1 as components
        components.html(full_js, height=0, width=0)
    except Exception:
        pass

    try:
        if hasattr(st, "html"):
            st.html(img_fallback)
        else:
            st.markdown(img_fallback, unsafe_allow_html=True)
    except Exception:
        pass


