"""
Diaas Leave Management - Project Service
Provides CRUD and validation services for predefined enterprise Project Codes.
Accessible to Administrators only.
"""

from typing import List, Dict, Any, Optional, Tuple
from datetime import datetime
from database.connection import execute_query, get_db_connection
from services.auth_service import is_admin, log_audit_event
from config import logger


def get_all_project_codes(active_only: bool = False) -> List[Dict[str, Any]]:
    """
    Fetch all configured project codes ordered by category and code.
    If active_only is True, returns only active project codes.
    """
    query = """
        SELECT pc.id, pc.code, pc.name, pc.category, pc.description,
               pc.project_manager_id,
               (pm.first_name || ' ' || pm.last_name) AS project_manager_name,
               pm.email AS project_manager_email,
               pc.is_active, pc.created_at, pc.updated_at
        FROM project_codes pc
        LEFT JOIN employees pm ON pc.project_manager_id = pm.id
    """
    params = []
    if active_only:
        query += " WHERE pc.is_active = 1"
    query += " ORDER BY CASE WHEN pc.code = 'DI-0001' THEN 0 WHEN pc.code = 'DI-0002' THEN 1 ELSE 2 END, pc.code ASC;"
    
    rows = execute_query(query, tuple(params), fetch_all=True)
    return rows or []


def get_project_code_by_id(project_id: int) -> Optional[Dict[str, Any]]:
    """Fetch a single project code record by primary key."""
    return execute_query(
        """SELECT pc.id, pc.code, pc.name, pc.category, pc.description,
                  pc.project_manager_id,
                  (pm.first_name || ' ' || pm.last_name) AS project_manager_name,
                  pc.is_active, pc.created_at, pc.updated_at
           FROM project_codes pc
           LEFT JOIN employees pm ON pc.project_manager_id = pm.id
           WHERE pc.id = ?;""",
        (project_id,), fetch_one=True
    )


def get_project_code_by_code(code: str) -> Optional[Dict[str, Any]]:
    """Fetch a single project code record by its uppercase unique code."""
    if not code:
        return None
    return execute_query(
        """SELECT pc.id, pc.code, pc.name, pc.category, pc.description,
                  pc.project_manager_id,
                  (pm.first_name || ' ' || pm.last_name) AS project_manager_name,
                  pc.is_active, pc.created_at, pc.updated_at
           FROM project_codes pc
           LEFT JOIN employees pm ON pc.project_manager_id = pm.id
           WHERE UPPER(pc.code) = ?;""",
        (code.strip().upper(),), fetch_one=True
    )


def get_eligible_project_managers() -> List[Dict[str, Any]]:
    """Return active employees who hold Manager or Admin roles to serve as Project Managers."""
    rows = execute_query(
        """SELECT e.id, e.employee_id AS emp_code, e.first_name, e.last_name, e.designation, u.role
           FROM employees e
           JOIN users u ON e.id = u.employee_id
           WHERE e.employment_status = 'Active'
             AND u.is_active = 1
             AND u.role IN ('Manager', 'Admin')
           ORDER BY e.first_name ASC, e.last_name ASC;""",
        fetch_all=True
    )
    return rows or []


def get_project_code_usage_count(code: str) -> int:
    """Return how many leave applications are linked to this project code (primary or secondary)."""
    if not code:
        return 0
    c = code.strip().upper()
    row = execute_query(
        "SELECT COUNT(*) AS cnt FROM leave_applications WHERE UPPER(project_code) = ? OR UPPER(secondary_project_code) = ?;",
        (c, c), fetch_one=True
    )
    return row["cnt"] if row else 0


def create_project_code(
    code: str,
    name: str,
    category: str = "Project",
    description: Optional[str] = None,
    is_active: bool = True,
    actor_user: Optional[Dict[str, Any]] = None,
    project_manager_id: Optional[int] = None
) -> Tuple[bool, Optional[int], str]:
    """
    Create a new predefined project code in the system.
    Requires Administrator access rights.
    """
    if actor_user and not is_admin(actor_user):
        return False, None, "Unauthorized: Only Administrators can create project codes."

    code_clean = (code or "").strip().upper()
    name_clean = (name or "").strip()
    category_clean = (category or "Project").strip()
    desc_clean = (description or "").strip()

    if not code_clean:
        return False, None, "Project Code cannot be empty."
    if len(code_clean) < 2 or len(code_clean) > 30:
        return False, None, "Project Code must be between 2 and 30 characters."
    if not name_clean:
        return False, None, "Project Name is required."
    if category_clean not in ("Internal Office", "Project", "Internal Office & Project"):
        category_clean = "Project"

    # Check for duplicate
    existing = get_project_code_by_code(code_clean)
    if existing:
        return False, None, f"Project Code '{code_clean}' already exists."

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            INSERT INTO project_codes (code, name, category, description, project_manager_id, is_active)
            VALUES (?, ?, ?, ?, ?, ?);
        """, (code_clean, name_clean, category_clean, desc_clean, project_manager_id, 1 if is_active else 0))
        new_id = cursor.lastrowid

        if actor_user:
            log_audit_event(
                actor_user["user_id"], actor_user["username"], "PROJECT_CODE_CREATED",
                "ProjectCode", str(new_id),
                f"Created project code '{code_clean}' ({name_clean}, category={category_clean}, pm_id={project_manager_id})",
                conn=conn
            )

    logger.info(f"Project code '{code_clean}' created successfully with ID {new_id}.")
    return True, new_id, f"Project Code '{code_clean}' created successfully."


def update_project_code(
    project_id: int,
    code: str,
    name: str,
    category: str = "Project",
    description: Optional[str] = None,
    is_active: bool = True,
    actor_user: Optional[Dict[str, Any]] = None,
    project_manager_id: Optional[int] = None
) -> Tuple[bool, str]:
    """
    Update an existing predefined project code.
    Requires Administrator access rights.
    """
    if actor_user and not is_admin(actor_user):
        return False, "Unauthorized: Only Administrators can update project codes."

    existing = get_project_code_by_id(project_id)
    if not existing:
        return False, "Project code not found."

    code_clean = (code or "").strip().upper()
    name_clean = (name or "").strip()
    category_clean = (category or "Project").strip()
    desc_clean = (description or "").strip()

    if not code_clean:
        return False, "Project Code cannot be empty."
    if not name_clean:
        return False, "Project Name is required."

    # Prevent renaming DI-0001 or DI-0002 code value to something else to preserve system integrity
    if existing["code"] in ("DI-0001", "DI-0002") and code_clean != existing["code"]:
        return False, f"Standard system code '{existing['code']}' cannot be renamed."

    # Prevent deactivating DI-0001 as it is the core internal office default
    if existing["code"] == "DI-0001" and not is_active:
        return False, "Standard system code 'DI-0001' (Internal Office) cannot be deactivated."

    # Check duplicate code if code was changed
    if code_clean != existing["code"]:
        dup = get_project_code_by_code(code_clean)
        if dup and dup["id"] != project_id:
            return False, f"Project Code '{code_clean}' is already in use by another record."

    now_iso = datetime.now().isoformat()
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("""
            UPDATE project_codes
            SET code = ?, name = ?, category = ?, description = ?, project_manager_id = ?, is_active = ?, updated_at = ?
            WHERE id = ?;
        """, (code_clean, name_clean, category_clean, desc_clean, project_manager_id, 1 if is_active else 0, now_iso, project_id))

        if actor_user:
            log_audit_event(
                actor_user["user_id"], actor_user["username"], "PROJECT_CODE_UPDATED",
                "ProjectCode", str(project_id),
                f"Updated project code '{code_clean}' ({name_clean}, pm_id={project_manager_id}, active={is_active})",
                conn=conn
            )

    logger.info(f"Project code ID {project_id} updated successfully.")
    return True, f"Project Code '{code_clean}' updated successfully."


def delete_project_code(project_id: int, actor_user: Optional[Dict[str, Any]] = None) -> Tuple[bool, str]:
    """
    Delete or deactivate a project code.
    If the project code has been used in leave applications, it cannot be deleted (must deactivate).
    """
    if actor_user and not is_admin(actor_user):
        return False, "Unauthorized: Only Administrators can delete project codes."

    existing = get_project_code_by_id(project_id)
    if not existing:
        return False, "Project code not found."

    code = existing["code"]
    if code in ("DI-0001", "DI-0002"):
        return False, f"Core system project code '{code}' cannot be deleted."

    usage = get_project_code_usage_count(code)
    if usage > 0:
        return False, (
            f"Cannot delete Project Code '{code}' because it is linked to {usage} leave application(s). "
            f"You can deactivate it instead so it is no longer available for future submissions."
        )

    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM project_codes WHERE id = ?;", (project_id,))

        if actor_user:
            log_audit_event(
                actor_user["user_id"], actor_user["username"], "PROJECT_CODE_DELETED",
                "ProjectCode", str(project_id),
                f"Deleted project code '{code}' ({existing['name']})",
                conn=conn
            )

    logger.info(f"Project code '{code}' (ID {project_id}) deleted successfully.")
    return True, f"Project Code '{code}' deleted successfully."
