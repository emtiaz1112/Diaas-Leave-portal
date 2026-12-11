"""
Office Leave Management System - Configuration Module
Provides centralized, environment-aware configuration management.
"""

import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import List
import logging
from dotenv import load_dotenv

# Load environment variables from .env file if present
load_dotenv()

# Root directory of the project
BASE_DIR = Path(__file__).resolve().parent

# Ensure essential runtime directories exist
def ensure_directories():
    """Ensure that runtime data and artifact directories exist."""
    dirs = [
        BASE_DIR / os.getenv("DATA_DIR", "data"),
        BASE_DIR / os.getenv("BACKUP_DIR", "backups"),
        BASE_DIR / os.getenv("EXPORT_DIR", "exports"),
        BASE_DIR / os.getenv("ASSETS_DIR", "assets"),
        BASE_DIR / os.getenv("LOGS_DIR", "logs"),
        BASE_DIR / "database" / "migrations",
    ]
    for directory in dirs:
        directory.mkdir(parents=True, exist_ok=True)

# Run directory check on import
ensure_directories()


@dataclass(frozen=True)
class AppConfig:
    """Core Application Settings."""
    APP_NAME: str = os.getenv("APP_NAME", "Diaas Leave Management")
    APP_VERSION: str = "1.0.0"
    APP_ENV: str = os.getenv("APP_ENV", "development")
    APP_DEBUG: bool = os.getenv("APP_DEBUG", "False").lower() in ("true", "1", "yes")
    APP_HOST: str = os.getenv("APP_HOST", "0.0.0.0")
    APP_PORT: int = int(os.getenv("APP_PORT", "8501"))

    # UI Branding & Styling
    PAGE_TITLE: str = "Diaas Leave Management"
    PAGE_ICON: str = "🏢"
    THEME_PRIMARY_COLOR: str = "#1E88E5"       # Professional deep blue
    THEME_SECONDARY_COLOR: str = "#26C6DA"     # Teal accent
    THEME_BACKGROUND_COLOR: str = "#F8F9FA"    # Light grey background
    THEME_TEXT_COLOR: str = "#212529"          # Dark grey text


@dataclass(frozen=True)
class SecurityConfig:
    """Security, Session, and Authentication Settings."""
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-insecure-secret-key-change-in-production-32b")
    SESSION_EXPIRY_HOURS: int = int(os.getenv("SESSION_EXPIRY_HOURS", "8"))
    MAX_LOGIN_ATTEMPTS: int = int(os.getenv("MAX_LOGIN_ATTEMPTS", "5"))
    LOCKOUT_DURATION_MINUTES: int = int(os.getenv("LOCKOUT_DURATION_MINUTES", "15"))
    PASSWORD_MIN_LENGTH: int = 8


@dataclass(frozen=True)
class DatabaseConfig:
    """Database Connection Settings."""
    DB_PATH: Path = BASE_DIR / os.getenv("DATABASE_PATH", "data/leave_management.db")
    SQLITE_TIMEOUT_SECONDS: int = int(os.getenv("SQLITE_TIMEOUT_SECONDS", "30"))
    SQLITE_WAL_MODE: bool = os.getenv("SQLITE_WAL_MODE", "True").lower() in ("true", "1", "yes")
    DB_BACKUP_DIR: Path = BASE_DIR / os.getenv("BACKUP_DIR", "backups")
    EXCEL_EXPORT_DIR: Path = BASE_DIR / os.getenv("EXPORT_DIR", "exports")


@dataclass(frozen=True)
class PolicyConfig:
    """Leave Policy Defaults and Rules."""
    # 1 for Calendar Year (Jan 1 - Dec 31); 4 for Financial Year (Apr 1 - Mar 31)
    FINANCIAL_YEAR_START_MONTH: int = int(os.getenv("FINANCIAL_YEAR_START_MONTH", "1"))
    
    # Default weekly off days (0 = Monday, 6 = Sunday)
    # Streamlit & date calculations will treat Saturday & Sunday as default weekly off
    DEFAULT_WEEKLY_HOLIDAYS: tuple = ("Saturday", "Sunday")
    
    # Standard Leave Types
    DEFAULT_LEAVE_TYPES: tuple = (
        ("CL", "Casual Leave", 12.0, "Short notice, general purpose leave"),
        ("SL", "Sick Leave", 10.0, "Medical and health related absence"),
        ("EL", "Earned Leave", 15.0, "Annual leave accrued over service period"),
        ("LWP", "Leave Without Pay", 0.0, "Non-paid leave when paid quotas are exhausted"),
    )

    # Standard User Roles
    ROLE_ADMIN: str = "Admin"
    ROLE_MANAGER: str = "Manager"
    ROLE_EMPLOYEE: str = "Employee"
    ALL_ROLES: tuple = ("Admin", "Manager", "Employee")

    # Standard Leave Statuses
    STATUS_PENDING: str = "Pending"
    STATUS_APPROVED: str = "Approved"
    STATUS_REJECTED: str = "Rejected"
    STATUS_CANCELLATION_REQUESTED: str = "Cancellation Requested"
    STATUS_CANCELLED: str = "Cancelled"


@dataclass(frozen=True)
class ExternalAuthConfig:
    """External Database Authentication configuration (MySQL / MariaDB / SQLite)."""
    ENABLED: bool = os.getenv("EXTERNAL_AUTH_ENABLED", "False").lower() in ("true", "1", "yes")
    DB_TYPE: str = os.getenv("EXTERNAL_AUTH_DB_TYPE", "mysql").lower()
    DB_HOST: str = os.getenv("EXTERNAL_AUTH_DB_HOST", "localhost")
    DB_PORT: int = int(os.getenv("EXTERNAL_AUTH_DB_PORT", "3306"))
    DB_USER: str = os.getenv("EXTERNAL_AUTH_DB_USER", "root")
    DB_PASSWORD: str = os.getenv("EXTERNAL_AUTH_DB_PASSWORD", "")
    DB_NAME: str = os.getenv("EXTERNAL_AUTH_DB_NAME", "company_auth")

    # Table & Column mappings
    TABLE: str = os.getenv("EXTERNAL_AUTH_TABLE", "users")
    USER_COL: str = os.getenv("EXTERNAL_AUTH_USER_COL", "username")
    EMAIL_COL: str = os.getenv("EXTERNAL_AUTH_EMAIL_COL", "email")
    PASS_COL: str = os.getenv("EXTERNAL_AUTH_PASS_COL", "password")
    SALT_COL: str = os.getenv("EXTERNAL_AUTH_SALT_COL", "salt")
    ROLE_COL: str = os.getenv("EXTERNAL_AUTH_ROLE_COL", "role")
    EMP_ID_COL: str = os.getenv("EXTERNAL_AUTH_EMP_ID_COL", "employee_id")
    FIRST_NAME_COL: str = os.getenv("EXTERNAL_AUTH_FIRST_NAME_COL", "first_name")
    LAST_NAME_COL: str = os.getenv("EXTERNAL_AUTH_LAST_NAME_COL", "last_name")
    DEPT_COL: str = os.getenv("EXTERNAL_AUTH_DEPT_COL", "department")
    PHONE_COL: str = os.getenv("EXTERNAL_AUTH_PHONE_COL", "phone")
    DESIGNATION_COL: str = os.getenv("EXTERNAL_AUTH_DESIGNATION_COL", "designation")
    JOINING_DATE_COL: str = os.getenv("EXTERNAL_AUTH_JOINING_DATE_COL", "joining_date")
    MANAGER_COL: str = os.getenv("EXTERNAL_AUTH_MANAGER_COL", "reporting_manager")
    STATUS_COL: str = os.getenv("EXTERNAL_AUTH_STATUS_COL", "status")
    DOB_COL: str = os.getenv("EXTERNAL_AUTH_DOB_COL", "date_of_birth")

    # Hashing parameters
    HASH_ALGO: str = os.getenv("EXTERNAL_AUTH_HASH_ALGO", "sha256").lower()  # sha256 or sha512
    SALT_POSITION: str = os.getenv("EXTERNAL_AUTH_SALT_POSITION", "prefix").lower()  # prefix, suffix, embedded


@dataclass(frozen=True)
class EntraOIDCConfig:
    """Microsoft Entra ID (formerly Azure AD) OpenID Connect (OIDC) SSO Settings."""
    ENABLED: bool = os.getenv("ENTRA_SSO_ENABLED", "True").lower() in ("true", "1", "yes")
    TENANT_ID: str = os.getenv("ENTRA_TENANT_ID", "common")
    CLIENT_ID: str = os.getenv("ENTRA_CLIENT_ID", "")
    CLIENT_SECRET: str = os.getenv("ENTRA_CLIENT_SECRET", "")
    REDIRECT_URI: str = os.getenv("ENTRA_REDIRECT_URI", "http://localhost:8501")
    AUTO_PROVISION: bool = os.getenv("ENTRA_AUTO_PROVISION", "True").lower() in ("true", "1", "yes")
    DEFAULT_ROLE: str = os.getenv("ENTRA_DEFAULT_ROLE", "Employee")
    SCOPES: str = os.getenv("ENTRA_SCOPES", "openid email profile User.Read")

    @property
    def authority(self) -> str:
        return f"https://login.microsoftonline.com/{self.TENANT_ID}/v2.0"

    @property
    def authorization_endpoint(self) -> str:
        return f"https://login.microsoftonline.com/{self.TENANT_ID}/oauth2/v2.0/authorize"

    @property
    def token_endpoint(self) -> str:
        return f"https://login.microsoftonline.com/{self.TENANT_ID}/oauth2/v2.0/token"

    @property
    def userinfo_endpoint(self) -> str:
        return "https://graph.microsoft.com/v1.0/me"


@dataclass(frozen=True)
class SMTPConfig:
    """Transactional SMTP Email Notification Settings."""
    ENABLED: bool = os.getenv("SMTP_ENABLED", "True").lower() in ("true", "1", "yes")
    MOCK_MODE: bool = os.getenv("SMTP_MOCK_MODE", "True").lower() in ("true", "1", "yes")
    HOST: str = os.getenv("SMTP_HOST", "smtp.gmail.com")
    PORT: int = int(os.getenv("SMTP_PORT", "587"))
    USER: str = os.getenv("SMTP_USER", "")
    PASSWORD: str = os.getenv("SMTP_PASSWORD", "")
    FROM_EMAIL: str = os.getenv("SMTP_FROM_EMAIL", "notifications@diaas.com")
    FROM_NAME: str = os.getenv("SMTP_FROM_NAME", "Diaas Leave Management")
    USE_TLS: bool = os.getenv("SMTP_USE_TLS", "True").lower() in ("true", "1", "yes")


# Instantiate configuration singletons
app_config = AppConfig()
security_config = SecurityConfig()
db_config = DatabaseConfig()
policy_config = PolicyConfig()
external_auth_config = ExternalAuthConfig()
entra_oidc_config = EntraOIDCConfig()
smtp_config = SMTPConfig()


def setup_logger(name: str = "leave_management") -> logging.Logger:
    """
    Configures and returns a centralized application logger.
    Logs to both console and file with standardized formatting.
    """
    logger = logging.getLogger(name)
    if not logger.handlers:
        level = logging.DEBUG if app_config.APP_DEBUG else logging.INFO
        logger.setLevel(level)

        formatter = logging.Formatter(
            "[%(asctime)s] [%(levelname)s] [%(name)s:%(lineno)d] - %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S"
        )

        # Console handler
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

        # File handler
        log_file = BASE_DIR / os.getenv("LOGS_DIR", "logs") / "app.log"
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

    return logger

logger = setup_logger()
