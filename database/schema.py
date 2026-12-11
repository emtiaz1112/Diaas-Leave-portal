"""
Office Leave Management System - Database Schema and Initialization
Defines the complete relational schema, indexes, constraints, and default seed data.
"""

import sqlite3
from pathlib import Path
from typing import Optional
import bcrypt
from database.connection import get_db_connection, get_db_cursor
from config import db_config, policy_config, logger


SCHEMA_SQL = """
-- 1. Departments
CREATE TABLE IF NOT EXISTS departments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL,
    description TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 2. Employees
CREATE TABLE IF NOT EXISTS employees (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id TEXT UNIQUE NOT NULL,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    phone TEXT,
    department_id INTEGER NOT NULL,
    designation TEXT NOT NULL,
    joining_date DATE NOT NULL,
    reporting_manager_id INTEGER,
    employment_status TEXT NOT NULL DEFAULT 'Active', -- Active, Inactive, On Leave, Resigned
    date_of_birth DATE,
    account_status TEXT NOT NULL DEFAULT 'Active',    -- Active, Deactivated, Suspended
    employee_category TEXT NOT NULL DEFAULT 'Full-Time', -- Full-Time, Contractor, Intern
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE RESTRICT,
    FOREIGN KEY (reporting_manager_id) REFERENCES employees(id) ON DELETE SET NULL
);

-- 3. Users (Authentication & Roles)
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER UNIQUE,
    username TEXT UNIQUE NOT NULL,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL, -- Admin, Manager, Employee
    is_active BOOLEAN NOT NULL DEFAULT 1,
    failed_login_attempts INTEGER NOT NULL DEFAULT 0,
    locked_until TIMESTAMP NULL,
    last_login_at TIMESTAMP NULL,
    must_change_password BOOLEAN NOT NULL DEFAULT 0,
    auth_provider TEXT NOT NULL DEFAULT 'local', -- local, entra_sso, external_db
    entra_oid TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE
);

-- 4. Leave Types Configuration
CREATE TABLE IF NOT EXISTS leave_types (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,       -- CL, SL, EL, LWP
    name TEXT NOT NULL,              -- Casual Leave, Sick Leave, etc.
    default_days REAL NOT NULL DEFAULT 0.0,
    is_paid BOOLEAN NOT NULL DEFAULT 1,
    is_carry_forward BOOLEAN NOT NULL DEFAULT 0,
    max_carry_forward_days REAL DEFAULT 0.0,
    description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 5. Leave Balances Ledger (Per Employee, Leave Type, and Year)
CREATE TABLE IF NOT EXISTS leave_balances (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL,
    leave_type_id INTEGER NOT NULL,
    financial_year INTEGER NOT NULL,
    opening_balance REAL NOT NULL DEFAULT 0.0,
    annual_allocation REAL NOT NULL DEFAULT 0.0,
    adjustments REAL NOT NULL DEFAULT 0.0,
    carried_forward REAL NOT NULL DEFAULT 0.0,
    used_paid_days REAL NOT NULL DEFAULT 0.0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE,
    FOREIGN KEY (leave_type_id) REFERENCES leave_types(id) ON DELETE RESTRICT,
    UNIQUE(employee_id, leave_type_id, financial_year)
);

-- 6. Leave Applications
CREATE TABLE IF NOT EXISTS leave_applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_no TEXT UNIQUE NOT NULL,
    employee_id INTEGER NOT NULL,
    leave_type_id INTEGER NOT NULL,
    start_date DATE NOT NULL,
    end_date DATE NOT NULL,
    is_half_day BOOLEAN NOT NULL DEFAULT 0,
    half_day_period TEXT NULL,           -- 'First Half', 'Second Half'
    total_days REAL NOT NULL,
    reason TEXT NOT NULL,
    supporting_document_path TEXT NULL,
    status TEXT NOT NULL DEFAULT 'Pending', -- Pending PM Pre-Approval, Pending, Approved, Rejected, Cancellation Requested, Cancelled
    applied_by_id INTEGER NOT NULL,
    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    current_approver_id INTEGER NULL,
    rejection_reason TEXT NULL,
    leave_source TEXT NOT NULL DEFAULT 'Internal Office', -- Internal Office, Project, Internal Office & Project
    project_code TEXT NULL,
    secondary_project_code TEXT NULL,
    project_manager_id INTEGER NULL,
    pm_pre_approved BOOLEAN NOT NULL DEFAULT 0,
    pm_pre_approved_by INTEGER NULL,
    pm_pre_approved_at TIMESTAMP NULL,
    pm_pre_approval_comments TEXT NULL,
    pm_pre_approval_ref TEXT NULL,
    is_hourly BOOLEAN NOT NULL DEFAULT 0,
    hours_requested REAL NULL,
    approver_reminder_sent_at TIMESTAMP NULL,
    requestee_reminder_sent_at TIMESTAMP NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE,
    FOREIGN KEY (leave_type_id) REFERENCES leave_types(id) ON DELETE RESTRICT,
    FOREIGN KEY (applied_by_id) REFERENCES users(id) ON DELETE RESTRICT,
    FOREIGN KEY (current_approver_id) REFERENCES employees(id) ON DELETE SET NULL,
    FOREIGN KEY (project_manager_id) REFERENCES employees(id) ON DELETE SET NULL
);

-- 7. Leave Approval History (Immutable Audit of Approval Actions)
CREATE TABLE IF NOT EXISTS approval_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id INTEGER NOT NULL,
    approver_user_id INTEGER NOT NULL,
    action TEXT NOT NULL,               -- Submitted, Approved, Rejected, Cancellation Requested, Cancelled, Overridden
    previous_status TEXT,
    new_status TEXT NOT NULL,
    comments TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (application_id) REFERENCES leave_applications(id) ON DELETE CASCADE,
    FOREIGN KEY (approver_user_id) REFERENCES users(id) ON DELETE RESTRICT
);

-- 8. Leave Adjustments (Direct HR/Admin Balance Modifications)
CREATE TABLE IF NOT EXISTS leave_adjustments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id INTEGER NOT NULL,
    leave_type_id INTEGER NOT NULL,
    financial_year INTEGER NOT NULL,
    adjustment_days REAL NOT NULL,      -- Positive for credit, negative for debit
    reason TEXT NOT NULL,
    adjusted_by_user_id INTEGER NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE,
    FOREIGN KEY (leave_type_id) REFERENCES leave_types(id) ON DELETE RESTRICT,
    FOREIGN KEY (adjusted_by_user_id) REFERENCES users(id) ON DELETE RESTRICT
);

-- 9. Holidays
CREATE TABLE IF NOT EXISTS holidays (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    holiday_date DATE UNIQUE NOT NULL,
    financial_year INTEGER NOT NULL,
    is_optional BOOLEAN NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 10. Audit Logs
CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NULL,
    username TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NULL,
    previous_state TEXT NULL,
    new_state TEXT NULL,
    ip_address TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
);

-- 11. System Settings
CREATE TABLE IF NOT EXISTS system_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    description TEXT,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 12. In-App Notifications
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipient_user_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    link TEXT NULL,
    is_read BOOLEAN NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (recipient_user_id) REFERENCES users(id) ON DELETE CASCADE
);

-- 13. Outgoing Email Logs
CREATE TABLE IF NOT EXISTS email_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipient_email TEXT NOT NULL,
    recipient_name TEXT NULL,
    subject TEXT NOT NULL,
    body_html TEXT NOT NULL,
    body_text TEXT NOT NULL,
    event_type TEXT NOT NULL,
    reference_id TEXT NULL,
    status TEXT NOT NULL DEFAULT 'Sent',
    error_message TEXT NULL,
    sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 14. Project Codes (Admin / HR Managed)
CREATE TABLE IF NOT EXISTS project_codes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'Project', -- 'Internal Office', 'Project', 'Internal Office & Project'
    description TEXT,
    project_manager_id INTEGER NULL,
    is_active BOOLEAN NOT NULL DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (project_manager_id) REFERENCES employees(id) ON DELETE SET NULL
);

-- Performance & Foreign Key Indexes
CREATE INDEX IF NOT EXISTS idx_employees_dept ON employees(department_id);
CREATE INDEX IF NOT EXISTS idx_employees_manager ON employees(reporting_manager_id);
CREATE INDEX IF NOT EXISTS idx_users_username ON users(username);
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
CREATE INDEX IF NOT EXISTS idx_leave_apps_emp ON leave_applications(employee_id);
CREATE INDEX IF NOT EXISTS idx_leave_apps_status ON leave_applications(status);
CREATE INDEX IF NOT EXISTS idx_leave_balances_lookup ON leave_balances(employee_id, financial_year);
CREATE INDEX IF NOT EXISTS idx_approval_history_app ON approval_history(application_id);
CREATE INDEX IF NOT EXISTS idx_audit_logs_timestamp ON audit_logs(created_at);
CREATE INDEX IF NOT EXISTS idx_notifications_recipient ON notifications(recipient_user_id, is_read);
CREATE INDEX IF NOT EXISTS idx_email_logs_event ON email_logs(event_type, reference_id);
CREATE INDEX IF NOT EXISTS idx_project_codes_code ON project_codes(code);
CREATE INDEX IF NOT EXISTS idx_project_codes_active ON project_codes(is_active);
"""


def migrate_schema_columns(cursor: sqlite3.Cursor) -> None:
    """Safely apply schema enhancements (columns & tables) to existing databases."""
    # 1. Employees: employee_category
    try:
        cursor.execute("ALTER TABLE employees ADD COLUMN employee_category TEXT NOT NULL DEFAULT 'Full-Time';")
    except sqlite3.OperationalError:
        pass

    # 2. Leave Applications: leave_source, project_code, secondary_project_code, PM pre-approval columns, is_hourly, etc.
    cols_to_add = [
        ("leave_source", "TEXT NOT NULL DEFAULT 'Internal Office'"),
        ("project_code", "TEXT NULL"),
        ("secondary_project_code", "TEXT NULL"),
        ("project_manager_id", "INTEGER NULL"),
        ("pm_pre_approved", "BOOLEAN NOT NULL DEFAULT 0"),
        ("pm_pre_approved_by", "INTEGER NULL"),
        ("pm_pre_approved_at", "TIMESTAMP NULL"),
        ("pm_pre_approval_comments", "TEXT NULL"),
        ("pm_pre_approval_ref", "TEXT NULL"),
        ("is_hourly", "BOOLEAN NOT NULL DEFAULT 0"),
        ("hours_requested", "REAL NULL"),
        ("approver_reminder_sent_at", "TIMESTAMP NULL"),
        ("requestee_reminder_sent_at", "TIMESTAMP NULL")
    ]
    for col_name, col_def in cols_to_add:
        try:
            cursor.execute(f"ALTER TABLE leave_applications ADD COLUMN {col_name} {col_def};")
        except sqlite3.OperationalError:
            pass

    # 3. Email Logs table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS email_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            recipient_email TEXT NOT NULL,
            recipient_name TEXT NULL,
            subject TEXT NOT NULL,
            body_html TEXT NOT NULL,
            body_text TEXT NOT NULL,
            event_type TEXT NOT NULL,
            reference_id TEXT NULL,
            status TEXT NOT NULL DEFAULT 'Sent',
            error_message TEXT NULL,
            sent_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_email_logs_event ON email_logs(event_type, reference_id);")

    # 4. Users: auth_provider, entra_oid
    user_cols_to_add = [
        ("auth_provider", "TEXT NOT NULL DEFAULT 'local'"),
        ("entra_oid", "TEXT NULL")
    ]
    for col_name, col_def in user_cols_to_add:
        try:
            cursor.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_def};")
        except sqlite3.OperationalError:
            pass

    # 5. Project Codes table & Initial Standard Seed Data
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS project_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'Project',
            description TEXT,
            project_manager_id INTEGER NULL,
            is_active BOOLEAN NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (project_manager_id) REFERENCES employees(id) ON DELETE SET NULL
        );
    """)
    try:
        cursor.execute("ALTER TABLE project_codes ADD COLUMN project_manager_id INTEGER NULL;")
    except sqlite3.OperationalError:
        pass
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_project_codes_code ON project_codes(code);")
    cursor.execute("CREATE INDEX IF NOT EXISTS idx_project_codes_active ON project_codes(is_active);")

    # Seed baseline project codes if table is empty or missing standard codes
    seed_projects = [
        ("DI-0001", "Internal Office", "Internal Office", "Standard internal office operations, internal deliverables, and bench operations."),
        ("DI-0002", "Internal Office & Project", "Internal Office & Project", "Dual assignment covering both client project deliverables and internal office responsibilities."),
        ("PRJ-101", "Client Core Delivery", "Project", "Enterprise client delivery and billable project work."),
        ("DIAAS-FINTECH", "Diaas Fintech Platform", "Project", "Financial technology engineering initiative.")
    ]
    for p_code, p_name, p_cat, p_desc in seed_projects:
        cursor.execute("""
            INSERT OR IGNORE INTO project_codes (code, name, category, description, is_active)
            VALUES (?, ?, ?, ?, 1);
        """, (p_code, p_name, p_cat, p_desc))


def init_database(db_path: Optional[Path] = None) -> None:
    """
    Initializes the SQLite database by creating all tables, indexes, and constraints.
    """
    with get_db_cursor(db_path) as cursor:
        cursor.executescript(SCHEMA_SQL)
        migrate_schema_columns(cursor)
    logger.info("Database schema initialized successfully.")


def seed_default_data(db_path: Optional[Path] = None) -> None:
    """
    Populates the database with initial standard departments, leave types,
    system settings, and the default Administrator account if not already present.
    """
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()

        # 1. Seed Standard Departments (only when departments table is empty)
        cursor.execute("SELECT COUNT(*) FROM departments;")
        if cursor.fetchone()[0] == 0:
            departments = [
                ("Human Resources", "People operations and HR management"),
                ("Engineering", "Software development, architecture, and IT systems"),
                ("Product & Design", "Product management, UI/UX design"),
                ("Finance & Accounts", "Financial planning, accounting, and payroll"),
                ("Operations", "General organizational and facilities operations"),
                ("Sales & Marketing", "Business growth, sales, and branding"),
            ]
            for name, desc in departments:
                cursor.execute(
                    "INSERT OR IGNORE INTO departments (name, description) VALUES (?, ?);",
                    (name, desc)
                )

        # 2. Seed Default Leave Types
        leave_types = [
            ("CL", "Casual Leave", 12.0, 1, 0, 0.0, "Short notice, general purpose leave"),
            ("SL", "Sick Leave", 10.0, 1, 0, 0.0, "Medical and health related absence"),
            ("EL", "Earned Leave", 15.0, 1, 1, 10.0, "Annual leave accrued over service period; carry forward allowed"),
            ("LWP", "Leave Without Pay", 0.0, 0, 0, 0.0, "Non-paid leave when paid leave entitlements are exhausted"),
        ]
        for code, name, default_days, is_paid, is_carry, max_carry, desc in leave_types:
            cursor.execute(
                """INSERT OR IGNORE INTO leave_types 
                   (code, name, default_days, is_paid, is_carry_forward, max_carry_forward_days, description)
                   VALUES (?, ?, ?, ?, ?, ?, ?);""",
                (code, name, default_days, is_paid, is_carry, max_carry, desc)
            )

        # 3. Seed Default System Settings
        settings = [
            ("organization_name", "Diaas", "Organization / Company Name"),
            ("financial_year_start_month", "1", "1 for Jan-Dec, 4 for Apr-Mar"),
            ("weekly_holidays", "Saturday,Sunday", "Comma-separated list of weekly off days"),
            ("advance_application_days", "0", "Minimum days of advance notice required for leave"),
            ("pl_cl_advance_notice_working_days", "3", "Advance notice in working days required for PL/CL leave requests"),
            ("contractor_daily_working_hours", "9", "Standard working hours per day for contractors"),
            ("contractor_max_leave_days", "3", "Maximum consecutive working days allowed per contractor leave request"),
            ("smtp_enabled", "True", "Enable or disable email dispatching"),
            ("smtp_mock_mode", "True", "Simulate sending emails and log to email_logs table without network connection"),
            ("smtp_host", "smtp.gmail.com", "SMTP Mail Server Host"),
            ("smtp_port", "587", "SMTP Mail Server Port"),
            ("smtp_user", "notifications@diaas.com", "SMTP Username / Account"),
            ("smtp_password", "", "SMTP Password or App Password"),
            ("smtp_from_email", "notifications@diaas.com", "Default Sender Email Address"),
            ("smtp_from_name", "Diaas Leave Management", "Default Sender Display Name"),
            ("allow_negative_balance", "False", "Allow paid leave balance to go negative"),
            ("entra_sso_enabled", "True", "Enable or disable Microsoft Entra ID (Azure AD) OIDC Single Sign-On"),
            ("entra_tenant_id", "common", "Microsoft Entra ID Tenant ID (or common/organizations)"),
            ("entra_client_id", "", "Microsoft Entra ID Application (Client) ID"),
            ("entra_client_secret", "", "Microsoft Entra ID Client Secret"),
            ("entra_redirect_uri", "http://localhost:8501", "Microsoft Entra ID OAuth Redirect URI"),
            ("entra_auto_provision", "True", "Auto-provision new local employee accounts upon initial Entra ID SSO login"),
            ("entra_default_role", "Employee", "Default user role for newly auto-provisioned Entra SSO users (Employee, Manager)"),
            ("portal_url", "http://localhost:8501", "Base URL for the Diaas Leave Management Portal"),
        ]
        for key, val, desc in settings:
            cursor.execute(
                "INSERT OR IGNORE INTO system_settings (key, value, description) VALUES (?, ?, ?);",
                (key, val, desc)
            )

        # 4. Seed Default Administrator Account
        cursor.execute("SELECT id FROM users WHERE username = 'admin';")
        admin_user = cursor.fetchone()
        if not admin_user:
            # Default password: Admin@123 (forced to change on first login if desired)
            hashed_pwd = bcrypt.hashpw(b"Admin@123", bcrypt.gensalt()).decode("utf-8")
            cursor.execute(
                """INSERT INTO users 
                   (username, email, password_hash, role, is_active, must_change_password)
                   VALUES (?, ?, ?, ?, 1, 0);""",
                ("admin", "admin@company.com", hashed_pwd, policy_config.ROLE_ADMIN)
            )
            admin_user_id = cursor.lastrowid

            # Create an audit log record for admin initialization
            cursor.execute(
                """INSERT INTO audit_logs (user_id, username, action, entity_type, entity_id, new_state)
                   VALUES (?, ?, 'SYSTEM_INIT', 'User', ?, 'Initial Administrator account provisioned');""",
                (admin_user_id, "admin", str(admin_user_id))
            )
            logger.info("Default Administrator account provisioned (admin / Admin@123).")


def setup_database(db_path: Optional[Path] = None) -> None:
    """Convenience helper to initialize schema and seed default data."""
    init_database(db_path)
    seed_default_data(db_path)
