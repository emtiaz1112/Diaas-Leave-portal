"""
Diaas Leave Management - System Settings Service
Provides centralized access and modifications for organizational parameters,
leave rules, and system configuration stored in the system_settings table.
"""

from typing import Dict, Any, Optional, List, Tuple
from database.connection import get_db_connection, execute_query
from services.auth_service import is_admin, log_audit_event
from config import logger


def get_all_settings() -> List[Dict[str, Any]]:
    """Retrieve all configuration settings from the database."""
    query = """
        SELECT key, value, description, updated_at
        FROM system_settings
        ORDER BY key ASC;
    """
    return execute_query(query, fetch_all=True)


def get_setting_value(key: str, default: Optional[str] = None) -> Optional[str]:
    """Retrieve the string value of a specific setting key."""
    query = "SELECT value FROM system_settings WHERE key = ?;"
    row = execute_query(query, (key,), fetch_one=True)
    return row["value"] if row else default


def update_setting(
    key: str,
    value: str,
    current_user: Dict[str, Any]
) -> Tuple[bool, str]:
    """
    Update or insert a system setting key with an administrative audit record.
    """
    if not is_admin(current_user):
        return False, "Unauthorized: Only Administrators can modify system configuration."

    key_clean = key.strip()
    val_clean = str(value).strip()

    # Fetch previous state
    prev = execute_query("SELECT value FROM system_settings WHERE key = ?;", (key_clean,), fetch_one=True)
    prev_val = prev["value"] if prev else None

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """INSERT INTO system_settings (key, value, updated_at) 
               VALUES (?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP;""",
            (key_clean, val_clean)
        )

        log_audit_event(
            current_user.get("user_id"),
            current_user.get("username", "admin"),
            "SETTINGS_UPDATE",
            "SystemSetting",
            key_clean,
            previous_state=prev_val,
            new_state=val_clean,
            conn=conn
        )

    logger.info(f"Setting '{key_clean}' updated to '{val_clean}' by {current_user.get('username')}.")
    return True, f"Setting '{key_clean}' updated successfully."


def bulk_update_settings(
    settings_dict: Dict[str, str],
    current_user: Dict[str, Any]
) -> Tuple[bool, str]:
    """
    Atomically update multiple system settings in a single transaction.
    """
    if not is_admin(current_user):
        return False, "Unauthorized: Only Administrators can modify system configuration."

    with get_db_connection() as conn:
        cursor = conn.cursor()
        for key, val in settings_dict.items():
            key_clean = key.strip()
            val_clean = str(val).strip()

            cursor.execute("SELECT value FROM system_settings WHERE key = ?;", (key_clean,))
            prev_row = cursor.fetchone()
            prev_val = prev_row["value"] if prev_row else None

            cursor.execute(
                """INSERT INTO system_settings (key, value, updated_at) 
                   VALUES (?, ?, CURRENT_TIMESTAMP)
                   ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP;""",
                (key_clean, val_clean)
            )

            log_audit_event(
                current_user.get("user_id"),
                current_user.get("username", "admin"),
                "SETTINGS_UPDATE",
                "SystemSetting",
                key_clean,
                previous_state=prev_val,
                new_state=val_clean,
                conn=conn
            )

    return True, f"Successfully updated {len(settings_dict)} system setting(s)."
