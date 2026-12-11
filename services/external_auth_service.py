"""
Diaas Leave Management - External Database Authentication Service
Provides integration with external databases (MySQL / MariaDB / SQLite)
supporting salted SHA-256 and SHA-512 password verification, Dual Authentication,
and automated employee profile synchronization into Diaas.
"""

import hashlib
import hmac
import sqlite3
from typing import Optional, Dict, Any, Tuple, List
from datetime import datetime

import pymysql
import pymysql.cursors

from database.connection import get_db_connection, execute_query
from services.auth_service import hash_password
from config import external_auth_config, policy_config, logger


# =============================================================================
# 1. Salted Hash Computation and Verification
# =============================================================================

def compute_salted_hash(
    raw_password: str,
    salt: Optional[str] = None,
    algo: str = "sha256",
    salt_position: str = "prefix"
) -> str:
    """
    Compute salted hash using SHA-256 or SHA-512.
    
    Args:
        raw_password: The plaintext password entered by the user
        salt: Optional salt string
        algo: 'sha256' or 'sha512'
        salt_position: 'prefix' (salt + password) or 'suffix' (password + salt)
    """
    salt_str = str(salt) if salt is not None else ""
    raw_pwd_str = str(raw_password)

    if salt_position == "suffix":
        combined = (raw_pwd_str + salt_str).encode("utf-8")
    else:  # default 'prefix'
        combined = (salt_str + raw_pwd_str).encode("utf-8")

    if algo.lower() == "sha512":
        return hashlib.sha512(combined).hexdigest()
    return hashlib.sha256(combined).hexdigest()


def verify_salted_hash(
    raw_password: str,
    stored_hash: str,
    salt: Optional[str] = None,
    algo: str = "sha256",
    salt_position: str = "prefix"
) -> bool:
    """
    Verify plaintext password against stored hash using constant-time comparison.
    Handles separate salt column as well as embedded delimiter formats ($ or :).
    """
    if not stored_hash or not raw_password:
        return False

    clean_stored = stored_hash.strip().lower()

    # 1. Check embedded salt format (e.g. salt$hash or hash:salt) if no separate salt provided
    if (salt is None or str(salt).strip() == "") and any(sep in clean_stored for sep in ("$", ":")):
        sep = "$" if "$" in clean_stored else ":"
        parts = clean_stored.split(sep)
        if len(parts) == 2:
            # Try part[0]=salt, part[1]=hash
            cand1 = compute_salted_hash(raw_password, salt=parts[0], algo=algo, salt_position="prefix").lower()
            if hmac.compare_digest(cand1, parts[1]):
                return True
            cand2 = compute_salted_hash(raw_password, salt=parts[0], algo=algo, salt_position="suffix").lower()
            if hmac.compare_digest(cand2, parts[1]):
                return True
            # Try part[1]=salt, part[0]=hash
            cand3 = compute_salted_hash(raw_password, salt=parts[1], algo=algo, salt_position="prefix").lower()
            if hmac.compare_digest(cand3, parts[0]):
                return True
            cand4 = compute_salted_hash(raw_password, salt=parts[1], algo=algo, salt_position="suffix").lower()
            if hmac.compare_digest(cand4, parts[0]):
                return True

    # 2. Check with provided salt (primary position)
    cand_primary = compute_salted_hash(raw_password, salt=salt, algo=algo, salt_position=salt_position).lower()
    if hmac.compare_digest(cand_primary, clean_stored):
        return True

    # 3. Fallback: Check opposite salt position for maximum compatibility
    alt_pos = "suffix" if salt_position == "prefix" else "prefix"
    cand_alt = compute_salted_hash(raw_password, salt=salt, algo=algo, salt_position=alt_pos).lower()
    if hmac.compare_digest(cand_alt, clean_stored):
        return True

    # 4. Check unsalted hash if salt was empty
    cand_raw = compute_salted_hash(raw_password, salt="", algo=algo).lower()
    if hmac.compare_digest(cand_raw, clean_stored):
        return True

    return False


# =============================================================================
# 2. External Database Connection Management
# =============================================================================

def get_active_external_auth_config() -> Dict[str, Any]:
    """Retrieve external auth configuration from system_settings with fallback to external_auth_config."""
    from services.settings_service import get_setting_value

    enabled_str = get_setting_value("external_auth_enabled", str(external_auth_config.ENABLED))
    port_str = get_setting_value("external_auth_db_port", str(external_auth_config.DB_PORT))
    db_name_str = get_setting_value("external_auth_db_name", external_auth_config.DB_NAME)

    return {
        "enabled": enabled_str.lower() == "true",
        "db_type": get_setting_value("external_auth_db_type", external_auth_config.DB_TYPE).lower(),
        "host": get_setting_value("external_auth_db_host", external_auth_config.DB_HOST),
        "port": int(port_str) if port_str.isdigit() else 3306,
        "user": get_setting_value("external_auth_db_user", external_auth_config.DB_USER),
        "password": get_setting_value("external_auth_db_password", external_auth_config.DB_PASSWORD),
        "database": db_name_str,
        "db_name": db_name_str,
        "table": get_setting_value("external_auth_table", external_auth_config.TABLE),
        "user_col": get_setting_value("external_auth_user_col", external_auth_config.USER_COL),
        "email_col": get_setting_value("external_auth_email_col", external_auth_config.EMAIL_COL),
        "pass_col": get_setting_value("external_auth_pass_col", external_auth_config.PASS_COL),
        "salt_col": get_setting_value("external_auth_salt_col", external_auth_config.SALT_COL),
        "role_col": get_setting_value("external_auth_role_col", external_auth_config.ROLE_COL),
        "emp_col": get_setting_value("external_auth_emp_id_col", external_auth_config.EMP_ID_COL),
        "first_name_col": get_setting_value("external_auth_first_name_col", external_auth_config.FIRST_NAME_COL),
        "last_name_col": get_setting_value("external_auth_last_name_col", external_auth_config.LAST_NAME_COL),
        "dept_col": get_setting_value("external_auth_dept_col", external_auth_config.DEPT_COL),
        "phone_col": get_setting_value("external_auth_phone_col", external_auth_config.PHONE_COL),
        "designation_col": get_setting_value("external_auth_designation_col", external_auth_config.DESIGNATION_COL),
        "joining_date_col": get_setting_value("external_auth_joining_date_col", external_auth_config.JOINING_DATE_COL),
        "manager_col": get_setting_value("external_auth_manager_col", external_auth_config.MANAGER_COL),
        "status_col": get_setting_value("external_auth_status_col", external_auth_config.STATUS_COL),
        "dob_col": get_setting_value("external_auth_dob_col", external_auth_config.DOB_COL),
        "algo": get_setting_value("external_auth_hash_algo", external_auth_config.HASH_ALGO),
        "salt_pos": get_setting_value("external_auth_salt_position", external_auth_config.SALT_POSITION)
    }


def get_external_db_connection(cfg: Optional[Dict[str, Any]] = None):
    """
    Create a connection to the external authentication database.
    Supports MySQL, MariaDB, and SQLite (for tests and local setups).
    """
    if cfg is None:
        cfg = get_active_external_auth_config()

    db_type = str(cfg.get("db_type", "mysql")).lower()

    if db_type == "sqlite":
        db_path = cfg.get("db_name") or cfg.get("database") or external_auth_config.DB_NAME
        conn = sqlite3.connect(db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        return conn

    # Default: MySQL / MariaDB via PyMySQL
    host = cfg.get("host", external_auth_config.DB_HOST)
    port = int(cfg.get("port", external_auth_config.DB_PORT))
    user = cfg.get("user", external_auth_config.DB_USER)
    password = cfg.get("password", external_auth_config.DB_PASSWORD)
    database = cfg.get("database") or cfg.get("db_name", external_auth_config.DB_NAME)

    return pymysql.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=6,
        charset="utf8mb4"
    )


def test_external_db_connection(cfg: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]:
    """
    Test connectivity to the external authentication database and verify table existence.
    """
    if cfg is None:
        cfg = get_active_external_auth_config()

    table = cfg.get("table", external_auth_config.TABLE)
    try:
        conn = get_external_db_connection(cfg)
        with conn:
            cursor = conn.cursor()
            cursor.execute("SELECT 1;")
            # Verify table existence
            try:
                cursor.execute(f"SELECT COUNT(*) FROM {table};")
            except Exception as te:
                return False, f"Connected to database, but table '{table}' was not accessible: {str(te)}"
        return True, f"Successfully connected to external database and verified table '{table}'."
    except Exception as e:
        return False, f"Connection failed: {str(e)}"


# =============================================================================
# 3. External Authentication Pipeline
# =============================================================================

def authenticate_external_user(
    username_or_email: str,
    password: str,
    cfg: Optional[Dict[str, Any]] = None
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """
    Authenticate against external MySQL/MariaDB database.
    
    Returns:
        (success: bool, external_user_data: Optional[Dict], message: str)
    """
    if cfg is None:
        cfg = get_active_external_auth_config()

    table = cfg.get("table", external_auth_config.TABLE)
    u_col = cfg.get("user_col", external_auth_config.USER_COL)
    e_col = cfg.get("email_col", external_auth_config.EMAIL_COL)
    p_col = cfg.get("pass_col", external_auth_config.PASS_COL)
    s_col = cfg.get("salt_col", external_auth_config.SALT_COL)
    r_col = cfg.get("role_col", external_auth_config.ROLE_COL)
    emp_col = cfg.get("emp_col", external_auth_config.EMP_ID_COL)
    fn_col = cfg.get("first_name_col", external_auth_config.FIRST_NAME_COL)
    ln_col = cfg.get("last_name_col", external_auth_config.LAST_NAME_COL)
    d_col = cfg.get("dept_col", external_auth_config.DEPT_COL)
    algo = cfg.get("algo", external_auth_config.HASH_ALGO)
    pos = cfg.get("salt_pos", external_auth_config.SALT_POSITION)
    db_type = cfg.get("db_type", external_auth_config.DB_TYPE)

    clean_id = username_or_email.strip()
    param_marker = "?" if str(db_type).lower() == "sqlite" else "%s"

    query = f"""
        SELECT * FROM {table}
        WHERE {u_col} = {param_marker} OR {e_col} = {param_marker}
        LIMIT 1;
    """

    try:
        conn = get_external_db_connection(cfg)
        with conn:
            cursor = conn.cursor()
            cursor.execute(query, (clean_id, clean_id))
            row = cursor.fetchone()

        if not row:
            return False, None, "User not found in external database."

        # Convert SQLite Row to dict if needed
        row_dict = dict(row) if not isinstance(row, dict) else row

        stored_hash = str(row_dict.get(p_col) or "")
        salt_val = str(row_dict.get(s_col) or "") if s_col in row_dict else None

        # Verify salted password
        is_valid = verify_salted_hash(
            raw_password=password,
            stored_hash=stored_hash,
            salt=salt_val,
            algo=algo,
            salt_position=pos
        )

        if not is_valid:
            return False, None, "Invalid password credentials in external database."

        # Verify active status
        status_col = cfg.get("status_col", external_auth_config.STATUS_COL)
        raw_status = str(row_dict.get(status_col) or "Active").strip()
        norm_status = "Active" if raw_status.upper() in ("ACTIVE", "1", "TRUE", "ENABLED") else "Inactive"
        if norm_status != "Active":
            return False, None, f"External account status is '{raw_status}'. Access restricted."

        # Map external user fields
        raw_role = str(row_dict.get(r_col, "Employee")).strip()
        # Normalize role to Diaas standard: Admin, Manager, Employee
        if any(w in raw_role.lower() for w in ("admin", "super", "director")):
            role = policy_config.ROLE_ADMIN
        elif any(w in raw_role.lower() for w in ("manager", "lead", "supervisor")):
            role = policy_config.ROLE_MANAGER
        else:
            role = policy_config.ROLE_EMPLOYEE

        phone_col = cfg.get("phone_col", external_auth_config.PHONE_COL)
        desig_col = cfg.get("designation_col", external_auth_config.DESIGNATION_COL)
        join_col = cfg.get("joining_date_col", external_auth_config.JOINING_DATE_COL)
        dob_col = cfg.get("dob_col", external_auth_config.DOB_COL)
        mgr_col = cfg.get("manager_col", external_auth_config.MANAGER_COL)

        ext_user_payload = {
            "username": str(row_dict.get(u_col) or clean_id).strip(),
            "email": str(row_dict.get(e_col) or "").strip().lower(),
            "role": role,
            "employee_id": str(row_dict.get(emp_col) or "").strip().upper() or None,
            "first_name": str(row_dict.get(fn_col) or "").strip() or clean_id,
            "last_name": str(row_dict.get(ln_col) or "").strip() or "",
            "department": str(row_dict.get(d_col) or "General").strip(),
            "phone": str(row_dict.get(phone_col) or "").strip() or None,
            "designation": str(row_dict.get(desig_col) or "Staff").strip(),
            "joining_date": str(row_dict.get(join_col) or "").strip() or None,
            "status": norm_status,
            "date_of_birth": str(row_dict.get(dob_col) or "").strip() or None,
            "reporting_manager_raw": str(row_dict.get(mgr_col) or "").strip() or None
        }

        return True, ext_user_payload, "External authentication successful."

    except Exception as e:
        logger.error(f"External authentication query failed: {str(e)}", exc_info=True)
        return False, None, f"External database error: {str(e)}"


# =============================================================================
# 4. Profile Synchronization into Diaas
# =============================================================================

def sync_external_user_to_diaas(external_user: Dict[str, Any]) -> Dict[str, Any]:
    """
    Synchronize an authenticated external user into Diaas SQLite database.
    Maps all available employee attributes (name, email, phone, department,
    designation, joining date, status, date of birth, and role).
    If the user does not exist locally:
      1. Provisions department if needed.
      2. Creates employee record with full attributes.
      3. Creates login user account.
      4. Initializes annual leave balances for current financial year.
    Returns the synchronized local user dictionary for Streamlit session state.
    """
    username = external_user["username"]
    email = external_user["email"] or f"{username.lower()}@company.com"
    role = external_user.get("role", policy_config.ROLE_EMPLOYEE)
    first_name = external_user.get("first_name") or username
    last_name = external_user.get("last_name") or ""
    dept_name = external_user.get("department") or "General"
    emp_code = external_user.get("employee_id") or f"EXT_{username.upper()[:8]}"
    phone = external_user.get("phone") or None
    designation = external_user.get("designation") or "Staff"
    now_date = datetime.now().strftime("%Y-%m-%d")
    joining_date = external_user.get("joining_date") or now_date
    raw_status = str(external_user.get("status") or "Active").strip()
    norm_status = "Active" if raw_status.upper() in ("ACTIVE", "1", "TRUE", "ENABLED") else "Inactive"
    is_active_flag = 1 if norm_status == "Active" else 0
    dob = external_user.get("date_of_birth") or None

    with get_db_connection() as conn:
        cursor = conn.cursor()

        # 1. Ensure department exists
        cursor.execute("SELECT id FROM departments WHERE LOWER(name) = LOWER(?);", (dept_name,))
        d_row = cursor.fetchone()
        if d_row:
            dept_id = d_row["id"]
        else:
            cursor.execute("INSERT INTO departments (name, description) VALUES (?, 'Synced from external DB');", (dept_name,))
            dept_id = cursor.lastrowid

        # 2. Check if user already exists locally
        cursor.execute("SELECT id, employee_id, role, is_active FROM users WHERE LOWER(username) = LOWER(?) OR LOWER(email) = LOWER(?);", (username, email))
        user_row = cursor.fetchone()

        if user_row:
            user_id = user_row["id"]
            local_emp_id = user_row["employee_id"]

            # Update role and active status
            cursor.execute(
                "UPDATE users SET role = ?, is_active = ?, last_login_at = CURRENT_TIMESTAMP WHERE id = ?;",
                (role, is_active_flag, user_id)
            )

            # Update all employee attributes if mapped
            if local_emp_id:
                cursor.execute(
                    """UPDATE employees 
                       SET first_name = ?, last_name = ?, department_id = ?,
                           phone = COALESCE(?, phone),
                           designation = COALESCE(?, designation),
                           joining_date = COALESCE(?, joining_date),
                           employment_status = ?,
                           account_status = ?,
                           date_of_birth = COALESCE(?, date_of_birth)
                       WHERE id = ?;""",
                    (first_name, last_name, dept_id, phone, designation, joining_date, norm_status, norm_status, dob, local_emp_id)
                )
        else:
            # Check if employee code exists
            cursor.execute("SELECT id FROM employees WHERE employee_id = ?;", (emp_code,))
            emp_existing = cursor.fetchone()
            if emp_existing:
                local_emp_id = emp_existing["id"]
            else:
                # Insert new employee with full attributes
                cursor.execute(
                    """INSERT INTO employees 
                       (employee_id, first_name, last_name, email, phone, department_id, designation, 
                        joining_date, employment_status, date_of_birth, account_status)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);""",
                    (emp_code, first_name, last_name, email, phone, dept_id, designation, joining_date, norm_status, dob, norm_status)
                )
                local_emp_id = cursor.lastrowid

            # Provision local user account (with randomized bcrypt hash since auth is external)
            dummy_hash = hash_password(f"EXT_AUTH_{username}_{datetime.now().isoformat()}")
            cursor.execute(
                """INSERT INTO users 
                   (employee_id, username, email, password_hash, role, is_active, last_login_at)
                   VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP);""",
                (local_emp_id, username, email, dummy_hash, role, is_active_flag)
            )
            user_id = cursor.lastrowid

            # Initialize annual leave balances for current year (prorated from joining month for PL/CL)
            from services.balance_service import calculate_prorated_allocation
            current_year = datetime.now().year
            cursor.execute("SELECT id, code, default_days FROM leave_types WHERE is_active = 1;")
            leave_types = cursor.fetchall()
            for lt in leave_types:
                alloc = calculate_prorated_allocation(lt["code"], lt["default_days"], joining_date, current_year)
                cursor.execute(
                    """INSERT OR IGNORE INTO leave_balances 
                       (employee_id, leave_type_id, financial_year, opening_balance, annual_allocation, adjustments, carried_forward, used_paid_days)
                       VALUES (?, ?, ?, 0.0, ?, 0.0, 0.0, 0.0);""",
                    (local_emp_id, lt["id"], current_year, alloc)
                )

        # 3. Retrieve full profile for session state
        cursor.execute("""
            SELECT 
                u.id AS user_id,
                u.username,
                u.email,
                u.role,
                u.is_active,
                u.must_change_password,
                e.id AS employee_id,
                e.employee_id AS emp_code,
                e.first_name,
                e.last_name,
                e.phone,
                e.designation,
                e.department_id,
                d.name AS department_name,
                e.reporting_manager_id
            FROM users u
            LEFT JOIN employees e ON u.employee_id = e.id
            LEFT JOIN departments d ON e.department_id = d.id
            WHERE u.id = ?;
        """, (user_id,))
        synced_user = dict(cursor.fetchone())

    return synced_user


def sync_all_external_users(
    cfg: Optional[Dict[str, Any]] = None,
    current_user: Optional[Dict[str, Any]] = None
) -> Tuple[int, int, List[str]]:
    """
    Perform a complete directory synchronization from the external database.
    Pulls ALL user records, maps all attributes, provisions departments, employees,
    login accounts, annual leave quotas, and resolves reporting manager hierarchies.
    
    Returns:
        (created_count: int, updated_count: int, errors: List[str])
    """
    if cfg is None:
        cfg = get_active_external_auth_config()

    from services.backup_service import create_database_backup
    from services.auth_service import log_audit_event

    # 1. Automatic database backup before bulk sync
    create_database_backup("pre_bulk_user_sync", current_user)

    table = cfg.get("table", external_auth_config.TABLE)
    u_col = cfg.get("user_col", external_auth_config.USER_COL)
    e_col = cfg.get("email_col", external_auth_config.EMAIL_COL)
    r_col = cfg.get("role_col", external_auth_config.ROLE_COL)
    emp_col = cfg.get("emp_col", external_auth_config.EMP_ID_COL)
    fn_col = cfg.get("first_name_col", external_auth_config.FIRST_NAME_COL)
    ln_col = cfg.get("last_name_col", external_auth_config.LAST_NAME_COL)
    d_col = cfg.get("dept_col", external_auth_config.DEPT_COL)
    phone_col = cfg.get("phone_col", external_auth_config.PHONE_COL)
    desig_col = cfg.get("designation_col", external_auth_config.DESIGNATION_COL)
    join_col = cfg.get("joining_date_col", external_auth_config.JOINING_DATE_COL)
    status_col = cfg.get("status_col", external_auth_config.STATUS_COL)
    dob_col = cfg.get("dob_col", external_auth_config.DOB_COL)
    mgr_col = cfg.get("manager_col", external_auth_config.MANAGER_COL)

    created_count = 0
    updated_count = 0
    errors = []
    manager_mappings = []  # (emp_code, raw_manager_ref)

    try:
        conn = get_external_db_connection(cfg)
        with conn:
            cursor = conn.cursor()
            cursor.execute(f"SELECT * FROM {table};")
            rows = cursor.fetchall()

        if not rows:
            return 0, 0, [f"No records found in table '{table}'."]

        # Pass 1: Sync all user and employee records
        for idx, row in enumerate(rows):
            row_dict = dict(row) if not isinstance(row, dict) else row
            username = str(row_dict.get(u_col) or "").strip()
            email = str(row_dict.get(e_col) or "").strip().lower()

            if not username and not email:
                errors.append(f"Row {idx+1}: Skipped (missing both username and email).")
                continue

            raw_role = str(row_dict.get(r_col, "Employee")).strip()
            if any(w in raw_role.lower() for w in ("admin", "super", "director")):
                role = policy_config.ROLE_ADMIN
            elif any(w in raw_role.lower() for w in ("manager", "lead", "supervisor")):
                role = policy_config.ROLE_MANAGER
            else:
                role = policy_config.ROLE_EMPLOYEE

            emp_code = str(row_dict.get(emp_col) or "").strip().upper() or f"EXT_{username.upper()[:8]}"

            payload = {
                "username": username or email.split("@")[0],
                "email": email,
                "role": role,
                "employee_id": emp_code,
                "first_name": str(row_dict.get(fn_col) or username or "").strip(),
                "last_name": str(row_dict.get(ln_col) or "").strip(),
                "department": str(row_dict.get(d_col) or "General").strip(),
                "phone": str(row_dict.get(phone_col) or "").strip() or None,
                "designation": str(row_dict.get(desig_col) or "Staff").strip(),
                "joining_date": str(row_dict.get(join_col) or "").strip() or None,
                "status": str(row_dict.get(status_col) or "Active").strip(),
                "date_of_birth": str(row_dict.get(dob_col) or "").strip() or None
            }

            # Check if user already exists
            existing_user = execute_query(
                "SELECT id FROM users WHERE LOWER(username) = LOWER(?) OR LOWER(email) = LOWER(?);",
                (payload["username"], payload["email"]), fetch_one=True
            )

            try:
                sync_external_user_to_diaas(payload)
                if existing_user:
                    updated_count += 1
                else:
                    created_count += 1

                # Track manager mapping for Pass 2
                raw_mgr = str(row_dict.get(mgr_col) or "").strip()
                if raw_mgr:
                    manager_mappings.append((emp_code, raw_mgr))
            except Exception as se:
                errors.append(f"User '{username}': Sync error: {str(se)}")

        # Pass 2: Resolve and link reporting managers
        for emp_code, mgr_ref in manager_mappings:
            try:
                # Find manager's local employee id by matching employee_id, email, or username
                mgr_row = execute_query("""
                    SELECT e.id FROM employees e
                    LEFT JOIN users u ON u.employee_id = e.id
                    WHERE e.employee_id = ? OR LOWER(e.email) = LOWER(?) OR LOWER(u.username) = LOWER(?);
                """, (mgr_ref, mgr_ref, mgr_ref), fetch_one=True)

                if mgr_row:
                    execute_query(
                        "UPDATE employees SET reporting_manager_id = ? WHERE employee_id = ?;",
                        (mgr_row["id"], emp_code),
                        commit=True
                    )
            except Exception as me:
                errors.append(f"Manager linking for '{emp_code}': {str(me)}")

        # Log audit trail
        actor_id = current_user.get("user_id") if current_user else 1
        actor_name = current_user.get("username", "admin") if current_user else "admin"
        log_audit_event(
            actor_id, actor_name, "BULK_EXTERNAL_USER_SYNC", "Employee",
            f"Created: {created_count}, Updated: {updated_count}",
            new_state=f"Table: {table}, Total processed: {len(rows)}"
        )

        return created_count, updated_count, errors

    except Exception as e:
        logger.error(f"Bulk external user sync failed: {str(e)}", exc_info=True)
        return 0, 0, [f"Bulk synchronization failed: {str(e)}"]
