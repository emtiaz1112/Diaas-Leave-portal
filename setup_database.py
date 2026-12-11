"""
================================================================================
Diaas Leave Management - Database Setup & Initialization Script
================================================================================
Run this file to automatically connect to your database, create all required
relational schemas, tables, indexes, constraints, and seed initial default data.

USAGE:
    1. Edit your database credentials below in the CONFIGURATION section.
    2. Run:
          python setup_database.py
       OR with command-line arguments:
          python setup_database.py --type mysql --host localhost --user root --password mypass --db leave_management
          python setup_database.py --type sqlite
================================================================================
"""

import os
import sys
import getpass
import argparse
from pathlib import Path
from typing import Dict, Any, Optional

# Load .env if present
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass


# ==============================================================================
# ⚙️ STEP 1: CONFIGURE YOUR DATABASE CREDENTIALS HERE
# ==============================================================================
# Database type: "mysql" (or "mariadb") or "sqlite"
DB_TYPE = "mysql"

# Database Connection Details (for MySQL / MariaDB)
DB_HOST = "localhost"
DB_PORT = 3306
DB_USER = "root"
DB_PASSWORD = os.getenv("DB_PASSWORD") or os.getenv("EXTERNAL_AUTH_DB_PASSWORD") or ""
DB_NAME = "leave_management"

# SQLite Path (only used if DB_TYPE = "sqlite")
SQLITE_PATH = "data/leave_management.db"

# Execution Options
CREATE_DATABASE_IF_MISSING = True   # Automatically creates MySQL database if not exists
SETUP_CORE_TABLES = True            # Creates all 12 Diaas Leave Management core tables
SETUP_EXTERNAL_AUTH_TABLE = True    # Creates external_users directory for dual auth
SEED_DEFAULT_ADMIN = True           # Default admin account: admin / Admin@123
SEED_POLICY_DEFAULTS = True         # Seed standard departments, leave types, system settings
SEED_SAMPLE_EMPLOYEES = True        # Seed realistic sample managers & staff with quotas
SYNC_WITH_ENV_FILE = True           # Automatically update .env with these credentials upon success
# ==============================================================================


# Colors for terminal styling
class Colors:
    HEADER = '\033[95m'
    OKBLUE = '\033[94m'
    OKCYAN = '\033[96m'
    OKGREEN = '\033[92m'
    WARNING = '\033[93m'
    FAIL = '\033[91m'
    ENDC = '\033[0m'
    BOLD = '\033[1m'


def print_banner(db_type: str, host: str, port: int, user: str, db_name: str, has_password: bool = False):
    print("\n" + "=" * 76)
    print(f"{Colors.BOLD}{Colors.OKBLUE}   DIAAS LEAVE MANAGEMENT SYSTEM - DATABASE INITIALIZATION UTILITY{Colors.ENDC}")
    print("=" * 76)
    print(f" • Database Engine : {Colors.OKCYAN}{db_type.upper()}{Colors.ENDC}")
    if db_type == "mysql":
        print(f" • Server Host     : {Colors.OKCYAN}{host}:{port}{Colors.ENDC}")
        print(f" • Database User   : {Colors.OKCYAN}{user}{Colors.ENDC}")
        print(f" • Target Database : {Colors.OKCYAN}{db_name}{Colors.ENDC}")
        pwd_display = "******" if has_password else "(None / Blank)"
        print(f" • Password Set    : {Colors.OKCYAN}{pwd_display}{Colors.ENDC}")
    else:
        print(f" • Database File   : {Colors.OKCYAN}{host}{Colors.ENDC}")
    print("=" * 76 + "\n")


def resolve_credentials() -> Dict[str, Any]:
    """Resolve credentials prioritizing CLI args -> In-file variables -> .env values."""
    parser = argparse.ArgumentParser(description="Diaas Leave Management Database Setup")
    parser.add_argument("--type", choices=["mysql", "mariadb", "sqlite"], help="Database engine type")
    parser.add_argument("--host", help="Database host (e.g. localhost, 127.0.0.1)")
    parser.add_argument("--port", type=int, help="Database port (e.g. 3306)")
    parser.add_argument("--user", help="Database username")
    parser.add_argument("--password", help="Database password")
    parser.add_argument("--db", help="Target database name or SQLite path")
    parser.add_argument("--no-samples", action="store_true", help="Skip seeding sample employees")
    parser.add_argument("--no-env-sync", action="store_true", help="Do not update .env file")
    args = parser.parse_args()

    # Determine DB Engine
    engine = (args.type or DB_TYPE or os.getenv("EXTERNAL_AUTH_DB_TYPE", "mysql")).lower()
    if engine == "mariadb":
        engine = "mysql"

    if engine == "sqlite":
        db_path = args.db or SQLITE_PATH or os.getenv("DATABASE_PATH", "data/leave_management.db")
        return {
            "type": "sqlite",
            "path": db_path,
            "seed_samples": not args.no_samples and SEED_SAMPLE_EMPLOYEES,
            "sync_env": not args.no_env_sync and SYNC_WITH_ENV_FILE
        }

    # MySQL Credentials resolution
    host = args.host or DB_HOST or os.getenv("EXTERNAL_AUTH_DB_HOST", "localhost")
    port = args.port or DB_PORT or int(os.getenv("EXTERNAL_AUTH_DB_PORT", "3306"))
    user = args.user or DB_USER or os.getenv("EXTERNAL_AUTH_DB_USER", "root")
    
    # Password: Check CLI arg, DB_PASSWORD / EXTERNAL_AUTH_DB_PASSWORD env vars, then interactive getpass prompt
    password = args.password if args.password is not None else (
        os.getenv("DB_PASSWORD") or os.getenv("EXTERNAL_AUTH_DB_PASSWORD") or DB_PASSWORD
    )
    if not password:
        if sys.stdin.isatty():
            password = getpass.getpass(f"Enter MySQL password for '{user}@{host}': ")
        else:
            raise SystemExit("Error: Database password is required. Set DB_PASSWORD env var or pass --password.")

    db_name = args.db or DB_NAME or os.getenv("EXTERNAL_AUTH_DB_NAME", "leave_management")

    return {
        "type": "mysql",
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "database": db_name,
        "seed_samples": not args.no_samples and SEED_SAMPLE_EMPLOYEES,
        "sync_env": not args.no_env_sync and SYNC_WITH_ENV_FILE
    }


def update_env_credentials(cfg: Dict[str, Any]):
    """Update .env file with active database credentials."""
    env_file = Path(__file__).resolve().parent / ".env"
    if not env_file.exists():
        return

    try:
        content = env_file.read_text(encoding="utf-8")
        if cfg["type"] == "mysql":
            replacements = {
                "EXTERNAL_AUTH_ENABLED=": "EXTERNAL_AUTH_ENABLED=True",
                "EXTERNAL_AUTH_DB_TYPE=": f"EXTERNAL_AUTH_DB_TYPE={cfg['type']}",
                "EXTERNAL_AUTH_DB_HOST=": f"EXTERNAL_AUTH_DB_HOST={cfg['host']}",
                "EXTERNAL_AUTH_DB_PORT=": f"EXTERNAL_AUTH_DB_PORT={cfg['port']}",
                "EXTERNAL_AUTH_DB_USER=": f"EXTERNAL_AUTH_DB_USER={cfg['user']}",
                "EXTERNAL_AUTH_DB_PASSWORD=": f"EXTERNAL_AUTH_DB_PASSWORD={cfg['password']}",
                "EXTERNAL_AUTH_DB_NAME=": f"EXTERNAL_AUTH_DB_NAME={cfg['database']}",
            }
        else:
            replacements = {
                "DATABASE_PATH=": f"DATABASE_PATH={cfg['path']}",
            }

        lines = content.splitlines()
        new_lines = []
        for line in lines:
            matched = False
            for prefix, full_val in replacements.items():
                if line.strip().startswith(prefix):
                    new_lines.append(full_val)
                    matched = True
                    break
            if not matched:
                new_lines.append(line)

        env_file.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
        print(f" {Colors.OKGREEN}[✓]{Colors.ENDC} Updated {Colors.BOLD}.env{Colors.ENDC} with active database connection parameters.")
    except Exception as e:
        print(f" {Colors.WARNING}[!]{Colors.ENDC} Could not auto-update .env file: {e}")


# ==============================================================================
# MYSQL INITIALIZATION LOGIC
# ==============================================================================
def setup_mysql(cfg: Dict[str, Any]):
    """Connect to MySQL, create database, tables, indexes, and seed initial data."""
    try:
        import pymysql
        import pymysql.cursors
    except ImportError:
        print(f"{Colors.FAIL}Error: 'pymysql' package is not installed.{Colors.ENDC}")
        print("Please install it using: pip install pymysql")
        sys.exit(1)

    print(f" {Colors.OKBLUE}[i]{Colors.ENDC} Connecting to MySQL server at {cfg['host']}:{cfg['port']}...")
    
    # 1. Connect without database to verify login & create DB
    try:
        root_conn = pymysql.connect(
            host=cfg["host"],
            port=cfg["port"],
            user=cfg["user"],
            password=cfg["password"],
            charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor
        )
    except pymysql.err.OperationalError as e:
        print(f"\n{Colors.FAIL}❌ Failed to connect to MySQL server:{Colors.ENDC} {e}")
        print(f"{Colors.WARNING}Troubleshooting Tips:{Colors.ENDC}")
        print(f"  1. Ensure your MySQL server service is running on {cfg['host']}:{cfg['port']}.")
        print(f"  2. Check user '{cfg['user']}' and verify password in this script or .env.")
        print(f"  3. Grant user privileges: GRANT ALL PRIVILEGES ON *.* TO '{cfg['user']}'@'{cfg['host']}';\n")
        sys.exit(1)

    with root_conn.cursor() as cur:
        if CREATE_DATABASE_IF_MISSING:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{cfg['database']}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
            print(f" {Colors.OKGREEN}[✓]{Colors.ENDC} Database `{Colors.BOLD}{cfg['database']}{Colors.ENDC}` verified/created.")
    root_conn.close()

    # 2. Connect directly to target database
    conn = pymysql.connect(
        host=cfg["host"],
        port=cfg["port"],
        user=cfg["user"],
        password=cfg["password"],
        database=cfg["database"],
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor
    )

    tables_created = []
    indexes_created = []

    with conn.cursor() as cur:
        cur.execute("SET FOREIGN_KEY_CHECKS = 0;")

        # Table definitions
        table_ddls = {
            "departments": """
                CREATE TABLE IF NOT EXISTS `departments` (
                    `id` INT AUTO_INCREMENT PRIMARY KEY,
                    `name` VARCHAR(100) NOT NULL UNIQUE,
                    `description` VARCHAR(255) NULL,
                    `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            "employees": """
                CREATE TABLE IF NOT EXISTS `employees` (
                    `id` INT AUTO_INCREMENT PRIMARY KEY,
                    `employee_id` VARCHAR(50) NOT NULL UNIQUE,
                    `first_name` VARCHAR(100) NOT NULL,
                    `last_name` VARCHAR(100) NOT NULL,
                    `email` VARCHAR(150) NOT NULL UNIQUE,
                    `phone` VARCHAR(30) NULL,
                    `department_id` INT NOT NULL,
                    `designation` VARCHAR(100) NOT NULL,
                    `joining_date` DATE NOT NULL,
                    `reporting_manager_id` INT NULL,
                    `employment_status` VARCHAR(30) NOT NULL DEFAULT 'Active',
                    `date_of_birth` DATE NULL,
                    `account_status` VARCHAR(30) NOT NULL DEFAULT 'Active',
                    `employee_category` VARCHAR(30) NOT NULL DEFAULT 'Full-Time',
                    `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
                    `updated_at` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    CONSTRAINT `fk_emp_dept` FOREIGN KEY (`department_id`) REFERENCES `departments` (`id`) ON DELETE RESTRICT,
                    CONSTRAINT `fk_emp_mgr` FOREIGN KEY (`reporting_manager_id`) REFERENCES `employees` (`id`) ON DELETE SET NULL
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            "users": """
                CREATE TABLE IF NOT EXISTS `users` (
                    `id` INT AUTO_INCREMENT PRIMARY KEY,
                    `employee_id` INT NULL UNIQUE,
                    `username` VARCHAR(100) NOT NULL UNIQUE,
                    `email` VARCHAR(150) NOT NULL UNIQUE,
                    `password_hash` VARCHAR(255) NOT NULL,
                    `role` VARCHAR(30) NOT NULL DEFAULT 'Employee',
                    `is_active` TINYINT(1) NOT NULL DEFAULT 1,
                    `failed_login_attempts` INT NOT NULL DEFAULT 0,
                    `locked_until` DATETIME NULL,
                    `last_login_at` DATETIME NULL,
                    `must_change_password` TINYINT(1) NOT NULL DEFAULT 0,
                    `auth_provider` VARCHAR(50) NOT NULL DEFAULT 'local',
                    `entra_oid` VARCHAR(100) NULL,
                    `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
                    `updated_at` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    CONSTRAINT `fk_user_emp` FOREIGN KEY (`employee_id`) REFERENCES `employees` (`id`) ON DELETE CASCADE
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            "leave_types": """
                CREATE TABLE IF NOT EXISTS `leave_types` (
                    `id` INT AUTO_INCREMENT PRIMARY KEY,
                    `code` VARCHAR(20) NOT NULL UNIQUE,
                    `name` VARCHAR(100) NOT NULL,
                    `default_days` DECIMAL(5,2) NOT NULL DEFAULT 0.00,
                    `is_paid` TINYINT(1) NOT NULL DEFAULT 1,
                    `is_carry_forward` TINYINT(1) NOT NULL DEFAULT 0,
                    `max_carry_forward_days` DECIMAL(5,2) NOT NULL DEFAULT 0.00,
                    `description` VARCHAR(255) NULL,
                    `is_active` TINYINT(1) NOT NULL DEFAULT 1,
                    `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            "leave_balances": """
                CREATE TABLE IF NOT EXISTS `leave_balances` (
                    `id` INT AUTO_INCREMENT PRIMARY KEY,
                    `employee_id` INT NOT NULL,
                    `leave_type_id` INT NOT NULL,
                    `financial_year` INT NOT NULL,
                    `opening_balance` DECIMAL(5,2) NOT NULL DEFAULT 0.00,
                    `annual_allocation` DECIMAL(5,2) NOT NULL DEFAULT 0.00,
                    `adjustments` DECIMAL(5,2) NOT NULL DEFAULT 0.00,
                    `carried_forward` DECIMAL(5,2) NOT NULL DEFAULT 0.00,
                    `used_paid_days` DECIMAL(5,2) NOT NULL DEFAULT 0.00,
                    `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
                    `updated_at` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    CONSTRAINT `uq_emp_type_year` UNIQUE (`employee_id`, `leave_type_id`, `financial_year`),
                    CONSTRAINT `fk_bal_emp` FOREIGN KEY (`employee_id`) REFERENCES `employees` (`id`) ON DELETE CASCADE,
                    CONSTRAINT `fk_bal_type` FOREIGN KEY (`leave_type_id`) REFERENCES `leave_types` (`id`) ON DELETE RESTRICT
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            "leave_applications": """
                CREATE TABLE IF NOT EXISTS `leave_applications` (
                    `id` INT AUTO_INCREMENT PRIMARY KEY,
                    `application_no` VARCHAR(50) NOT NULL UNIQUE,
                    `employee_id` INT NOT NULL,
                    `leave_type_id` INT NOT NULL,
                    `start_date` DATE NOT NULL,
                    `end_date` DATE NOT NULL,
                    `is_half_day` TINYINT(1) NOT NULL DEFAULT 0,
                    `half_day_period` VARCHAR(20) NULL,
                    `total_days` DECIMAL(5,2) NOT NULL,
                    `reason` TEXT NOT NULL,
                    `supporting_document_path` VARCHAR(255) NULL,
                    `status` VARCHAR(30) NOT NULL DEFAULT 'Pending',
                    `applied_by_id` INT NOT NULL,
                    `applied_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
                    `current_approver_id` INT NULL,
                    `rejection_reason` TEXT NULL,
                    `leave_source` VARCHAR(50) NOT NULL DEFAULT 'Internal Office',
                    `project_code` VARCHAR(50) NULL,
                    `is_hourly` TINYINT(1) NOT NULL DEFAULT 0,
                    `hours_requested` DECIMAL(5,2) NULL,
                    `approver_reminder_sent_at` DATETIME NULL,
                    `requestee_reminder_sent_at` DATETIME NULL,
                    `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
                    `updated_at` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                    CONSTRAINT `fk_app_emp` FOREIGN KEY (`employee_id`) REFERENCES `employees` (`id`) ON DELETE CASCADE,
                    CONSTRAINT `fk_app_type` FOREIGN KEY (`leave_type_id`) REFERENCES `leave_types` (`id`) ON DELETE RESTRICT,
                    CONSTRAINT `fk_app_user` FOREIGN KEY (`applied_by_id`) REFERENCES `users` (`id`) ON DELETE RESTRICT,
                    CONSTRAINT `fk_app_approver` FOREIGN KEY (`current_approver_id`) REFERENCES `employees` (`id`) ON DELETE SET NULL
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            "approval_history": """
                CREATE TABLE IF NOT EXISTS `approval_history` (
                    `id` INT AUTO_INCREMENT PRIMARY KEY,
                    `application_id` INT NOT NULL,
                    `approver_user_id` INT NOT NULL,
                    `action` VARCHAR(50) NOT NULL,
                    `previous_status` VARCHAR(30) NULL,
                    `new_status` VARCHAR(30) NOT NULL,
                    `comments` TEXT NULL,
                    `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
                    CONSTRAINT `fk_hist_app` FOREIGN KEY (`application_id`) REFERENCES `leave_applications` (`id`) ON DELETE CASCADE,
                    CONSTRAINT `fk_hist_user` FOREIGN KEY (`approver_user_id`) REFERENCES `users` (`id`) ON DELETE RESTRICT
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            "company_holidays": """
                CREATE TABLE IF NOT EXISTS `company_holidays` (
                    `id` INT AUTO_INCREMENT PRIMARY KEY,
                    `holiday_date` DATE NOT NULL UNIQUE,
                    `name` VARCHAR(100) NOT NULL,
                    `is_restricted_holiday` TINYINT(1) NOT NULL DEFAULT 0,
                    `description` VARCHAR(255) NULL,
                    `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            "system_settings": """
                CREATE TABLE IF NOT EXISTS `system_settings` (
                    `key` VARCHAR(100) PRIMARY KEY,
                    `value` TEXT NULL,
                    `description` VARCHAR(255) NULL,
                    `updated_at` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            "audit_logs": """
                CREATE TABLE IF NOT EXISTS `audit_logs` (
                    `id` INT AUTO_INCREMENT PRIMARY KEY,
                    `user_id` INT NULL,
                    `username` VARCHAR(100) NOT NULL,
                    `action` VARCHAR(50) NOT NULL,
                    `entity_type` VARCHAR(50) NOT NULL,
                    `entity_id` VARCHAR(50) NULL,
                    `previous_state` TEXT NULL,
                    `new_state` TEXT NULL,
                    `ip_address` VARCHAR(50) NULL,
                    `user_agent` VARCHAR(255) NULL,
                    `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            "notifications": """
                CREATE TABLE IF NOT EXISTS `notifications` (
                    `id` INT AUTO_INCREMENT PRIMARY KEY,
                    `recipient_user_id` INT NOT NULL,
                    `title` VARCHAR(200) NOT NULL,
                    `message` TEXT NOT NULL,
                    `link` VARCHAR(255) NULL,
                    `is_read` TINYINT(1) NOT NULL DEFAULT 0,
                    `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP,
                    CONSTRAINT `fk_notif_user` FOREIGN KEY (`recipient_user_id`) REFERENCES `users` (`id`) ON DELETE CASCADE
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """,
            "email_logs": """
                CREATE TABLE IF NOT EXISTS `email_logs` (
                    `id` INT AUTO_INCREMENT PRIMARY KEY,
                    `recipient_email` VARCHAR(150) NOT NULL,
                    `recipient_name` VARCHAR(100) NULL,
                    `subject` VARCHAR(255) NOT NULL,
                    `body_html` MEDIUMTEXT NOT NULL,
                    `body_text` TEXT NOT NULL,
                    `event_type` VARCHAR(50) NOT NULL,
                    `reference_id` VARCHAR(50) NULL,
                    `status` VARCHAR(30) NOT NULL DEFAULT 'Sent',
                    `error_message` TEXT NULL,
                    `sent_at` DATETIME DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """
        }

        if SETUP_EXTERNAL_AUTH_TABLE:
            table_ddls["external_users"] = """
                CREATE TABLE IF NOT EXISTS `external_users` (
                    `id` INT AUTO_INCREMENT PRIMARY KEY,
                    `employee_id` VARCHAR(50) NOT NULL UNIQUE,
                    `first_name` VARCHAR(100) NOT NULL,
                    `last_name` VARCHAR(100) NOT NULL,
                    `email` VARCHAR(150) NOT NULL UNIQUE,
                    `phone` VARCHAR(30) NULL,
                    `department` VARCHAR(100) NOT NULL,
                    `designation` VARCHAR(100) NOT NULL,
                    `date_of_birth` DATE NULL,
                    `joining_date` DATE NOT NULL,
                    `address` VARCHAR(255) NULL,
                    `reporting_manager` VARCHAR(150) NULL,
                    `status` VARCHAR(30) NOT NULL DEFAULT 'ACTIVE',
                    `password_hash` VARCHAR(128) NOT NULL,
                    `salt` VARCHAR(64) NOT NULL,
                    `role` VARCHAR(30) NOT NULL DEFAULT 'Employee',
                    `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
            """

        print(f"\n {Colors.BOLD}--- Creating Database Tables ---{Colors.ENDC}")
        for t_name, ddl in table_ddls.items():
            cur.execute(ddl)
            tables_created.append(t_name)
            print(f"  {Colors.OKGREEN}[✓]{Colors.ENDC} Table `{t_name}` initialized.")

        # Indexes
        index_queries = [
            ("idx_employees_dept", "CREATE INDEX `idx_employees_dept` ON `employees` (`department_id`);"),
            ("idx_employees_mgr", "CREATE INDEX `idx_employees_mgr` ON `employees` (`reporting_manager_id`);"),
            ("idx_users_username", "CREATE INDEX `idx_users_username` ON `users` (`username`);"),
            ("idx_users_email", "CREATE INDEX `idx_users_email` ON `users` (`email`);"),
            ("idx_leave_apps_emp", "CREATE INDEX `idx_leave_apps_emp` ON `leave_applications` (`employee_id`);"),
            ("idx_leave_apps_status", "CREATE INDEX `idx_leave_apps_status` ON `leave_applications` (`status`);"),
            ("idx_leave_balances_lookup", "CREATE INDEX `idx_leave_balances_lookup` ON `leave_balances` (`employee_id`, `financial_year`);"),
            ("idx_approval_history_app", "CREATE INDEX `idx_approval_history_app` ON `approval_history` (`application_id`);"),
            ("idx_audit_logs_timestamp", "CREATE INDEX `idx_audit_logs_timestamp` ON `audit_logs` (`created_at`);"),
            ("idx_notifications_recipient", "CREATE INDEX `idx_notifications_recipient` ON `notifications` (`recipient_user_id`, `is_read`);"),
            ("idx_email_logs_event", "CREATE INDEX `idx_email_logs_event` ON `email_logs` (`event_type`, `reference_id`);")
        ]
        if SETUP_EXTERNAL_AUTH_TABLE:
            index_queries.extend([
                ("idx_ext_users_email", "CREATE INDEX `idx_ext_users_email` ON `external_users` (`email`);"),
                ("idx_ext_users_empid", "CREATE INDEX `idx_ext_users_empid` ON `external_users` (`employee_id`);")
            ])

        for idx_name, idx_sql in index_queries:
            try:
                cur.execute(idx_sql)
                indexes_created.append(idx_name)
            except pymysql.err.OperationalError:
                pass  # Index already exists

        # Re-enable foreign keys
        cur.execute("SET FOREIGN_KEY_CHECKS = 1;")
        conn.commit()

        # ----------------------------------------------------------------------
        # Data Seeding
        # ----------------------------------------------------------------------
        print(f"\n {Colors.BOLD}--- Seeding Essential & Default Data ---{Colors.ENDC}")
        if SEED_POLICY_DEFAULTS:
            # 1. Departments
            depts = [
                ("Human Resources", "People operations and HR management"),
                ("Engineering", "Software development, architecture, and IT systems"),
                ("Product & Design", "Product management, UI/UX design"),
                ("Finance & Accounts", "Financial planning, accounting, and payroll"),
                ("Operations", "General organizational and facilities operations"),
                ("Sales & Marketing", "Business growth, sales, and branding")
            ]
            for d_name, d_desc in depts:
                cur.execute("INSERT IGNORE INTO `departments` (`name`, `description`) VALUES (%s, %s);", (d_name, d_desc))
            print(f"  {Colors.OKGREEN}[✓]{Colors.ENDC} Seeded {len(depts)} standard departments.")

            # 2. Leave Types
            ltypes = [
                ("CL", "Casual Leave", 12.00, 1, 0, 0.00, "Short notice, general purpose leave"),
                ("SL", "Sick Leave", 10.00, 1, 0, 0.00, "Medical and health related absence"),
                ("EL", "Earned Leave", 15.00, 1, 1, 10.00, "Annual leave accrued over service period; carry forward allowed"),
                ("LWP", "Leave Without Pay", 0.00, 0, 0, 0.00, "Non-paid leave when paid entitlements are exhausted")
            ]
            for code, name, days, paid, carry, max_c, desc in ltypes:
                cur.execute("""
                    INSERT IGNORE INTO `leave_types`
                    (`code`, `name`, `default_days`, `is_paid`, `is_carry_forward`, `max_carry_forward_days`, `description`)
                    VALUES (%s, %s, %s, %s, %s, %s, %s);
                """, (code, name, days, paid, carry, max_c, desc))
            print(f"  {Colors.OKGREEN}[✓]{Colors.ENDC} Seeded {len(ltypes)} standard leave types (CL, SL, EL, LWP).")

            # 3. System Settings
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
                ("portal_url", "http://localhost:8501", "Base URL for the Diaas Leave Management Portal")
            ]
            for key, val, desc in settings:
                cur.execute("INSERT IGNORE INTO `system_settings` (`key`, `value`, `description`) VALUES (%s, %s, %s);", (key, val, desc))
            print(f"  {Colors.OKGREEN}[✓]{Colors.ENDC} Seeded default system settings.")

        if SEED_DEFAULT_ADMIN:
            # Default bcrypt hash for 'Admin@123'
            admin_hash = "$2b$12$e6yR8/4t78r9V3sA9tqT4eJ.MwqnQ8Z0vY7E1a3H3lQvX7Xl8sMbm"
            cur.execute("""
                INSERT IGNORE INTO `users`
                (`username`, `email`, `password_hash`, `role`, `is_active`, `must_change_password`)
                VALUES (%s, %s, %s, %s, 1, 0);
            """, ("admin", "admin@company.com", admin_hash, "Admin"))
            print(f"  {Colors.OKGREEN}[✓]{Colors.ENDC} Default Administrator seeded: {Colors.BOLD}admin / Admin@123{Colors.ENDC}")

        if SETUP_EXTERNAL_AUTH_TABLE:
            # Seed 2 sample external directory users with salted SHA-256
            cur.execute("""
                INSERT IGNORE INTO `external_users` 
                (`employee_id`, `first_name`, `last_name`, `email`, `phone`, `department`,
                 `designation`, `date_of_birth`, `joining_date`, `address`, `reporting_manager`,
                 `status`, `role`, `password_hash`, `salt`)
                VALUES 
                ('EMP0002', 'David', 'Wilson', 'david.wilson@flexipay.com', '9811223344',
                 'Customer Operations', 'Operations Manager', '1985-04-12', '2020-03-01',
                 'Flat 402, Green Avenue, Gurugram 122001', NULL, 'ACTIVE', 'Manager',
                 SHA2(CONCAT('salt_david_flexi', 'David@123'), 256), 'salt_david_flexi'),
                ('EMP0007', 'Devansh', 'Subramanian', 'devansh.subramanian@flexipay.com', '8757957904',
                 'Customer Operations', 'Collections Specialist', '1989-09-18', '2022-11-10',
                 '15, Sachdeva Road, Panipat 939935', 'david.wilson@flexipay.com', 'ACTIVE', 'Employee',
                 SHA2(CONCAT('salt_devansh_flexi', 'Devansh@123'), 256), 'salt_devansh_flexi');
            """)
            print(f"  {Colors.OKGREEN}[✓]{Colors.ENDC} Seeded sample external users (David Wilson, Devansh Subramanian).")

        conn.commit()

    conn.close()
    print(f"\n{Colors.OKGREEN}{Colors.BOLD}🎉 MySQL schema initialization completed successfully!{Colors.ENDC}\n")


# ==============================================================================
# SQLITE INITIALIZATION LOGIC
# ==============================================================================
def setup_sqlite(cfg: Dict[str, Any]):
    """Initialize SQLite database using the native schema and employee seeders."""
    db_path = Path(cfg["path"]).resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    
    print(f" {Colors.OKBLUE}[i]{Colors.ENDC} Initializing SQLite database at: {db_path}")

    from database.schema import setup_database
    from database.connection import get_db_cursor
    setup_database(db_path)
    print(f"  {Colors.OKGREEN}[✓]{Colors.ENDC} Core database schema & default administrator initialized.")

    if SETUP_EXTERNAL_AUTH_TABLE:
        with get_db_cursor(db_path) as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS external_users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    employee_id TEXT UNIQUE NOT NULL,
                    first_name TEXT NOT NULL,
                    last_name TEXT NOT NULL,
                    email TEXT UNIQUE NOT NULL,
                    phone TEXT,
                    department TEXT NOT NULL,
                    designation TEXT NOT NULL,
                    date_of_birth DATE,
                    joining_date DATE NOT NULL,
                    address TEXT,
                    reporting_manager TEXT,
                    status TEXT NOT NULL DEFAULT 'ACTIVE',
                    password_hash TEXT NOT NULL,
                    salt TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'Employee',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
            """)
            cur.execute("CREATE INDEX IF NOT EXISTS idx_ext_users_email ON external_users(email);")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_ext_users_empid ON external_users(employee_id);")
            
            # Seed external users into SQLite
            import hashlib
            h1 = hashlib.sha256("salt_david_flexiDavid@123".encode()).hexdigest()
            h2 = hashlib.sha256("salt_devansh_flexiDevansh@123".encode()).hexdigest()
            cur.execute("""
                INSERT OR IGNORE INTO external_users 
                (employee_id, first_name, last_name, email, phone, department, designation, date_of_birth, joining_date, address, reporting_manager, status, role, password_hash, salt)
                VALUES 
                ('EMP0002', 'David', 'Wilson', 'david.wilson@flexipay.com', '9811223344', 'Customer Operations', 'Operations Manager', '1985-04-12', '2020-03-01', 'Flat 402, Green Avenue, Gurugram 122001', NULL, 'ACTIVE', 'Manager', ?, 'salt_david_flexi'),
                ('EMP0007', 'Devansh', 'Subramanian', 'devansh.subramanian@flexipay.com', '8757957904', 'Customer Operations', 'Collections Specialist', '1989-09-18', '2022-11-10', '15, Sachdeva Road, Panipat 939935', 'david.wilson@flexipay.com', 'ACTIVE', 'Employee', ?, 'salt_devansh_flexi');
            """, (h1, h2))
        print(f"  {Colors.OKGREEN}[✓]{Colors.ENDC} External users directory schema and sample records initialized.")

    if cfg["seed_samples"]:
        try:
            from database.seed_employees import seed_sample_organization
            seed_sample_organization()
            print(f"  {Colors.OKGREEN}[✓]{Colors.ENDC} Sample employees, managers, and leave quota ledgers seeded.")
        except Exception as e:
            print(f"  {Colors.WARNING}[!]{Colors.ENDC} Note during sample seeding: {e}")

    print(f"\n{Colors.OKGREEN}{Colors.BOLD}🎉 SQLite database initialization completed successfully!{Colors.ENDC}\n")


# ==============================================================================
# MAIN ENTRYPOINT
# ==============================================================================
def main():
    cfg = resolve_credentials()
    
    if cfg["type"] == "mysql":
        print_banner(cfg["type"], cfg["host"], cfg["port"], cfg["user"], cfg["database"], has_password=bool(cfg.get("password")))
        setup_mysql(cfg)
    else:
        print_banner(cfg["type"], cfg["path"], 0, "", "")
        setup_sqlite(cfg)

    if cfg["sync_env"]:
        update_env_credentials(cfg)

    print("=" * 76)
    print(f"{Colors.BOLD}{Colors.OKGREEN}NEXT STEPS:{Colors.ENDC}")
    print(f" 1. Start Diaas Leave Management:")
    print(f"    {Colors.OKCYAN}streamlit run app.py{Colors.ENDC}")
    print(f" 2. Sign in as Administrator:")
    print(f"    • Username: {Colors.BOLD}admin{Colors.ENDC}")
    print(f"    • Password: {Colors.BOLD}Admin@123{Colors.ENDC}")
    print("=" * 76 + "\n")


if __name__ == "__main__":
    main()
