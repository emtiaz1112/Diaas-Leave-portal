"""
Diaas Leave Management - Database Backup Service
Provides secure, non-blocking online database backups using SQLite's backup API,
ensuring consistent snapshots in WAL mode before imports and administrative actions.
"""

import os
import shutil
import sqlite3
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple
from database.connection import get_db_connection
from services.auth_service import log_audit_event
from config import app_config, db_config, logger


def get_backup_dir() -> str:
    """Ensure the backups directory exists and return its path."""
    backup_path = str(db_config.DB_BACKUP_DIR)
    os.makedirs(backup_path, exist_ok=True)
    return backup_path


def create_database_backup(
    reason: str = "manual",
    current_user: Optional[Dict[str, Any]] = None
) -> Tuple[bool, Optional[str], str]:
    """
    Perform an online SQLite database backup to a timestamped file.
    Uses SQLite's online backup API so active readers/writers in WAL mode
    do not cause corruption or locking.

    Returns:
        (success: bool, backup_filepath: Optional[str], message: str)
    """
    try:
        backup_dir = get_backup_dir()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_reason = "".join(c for c in reason if c.isalnum() or c in ("_", "-")).strip() or "snapshot"
        backup_filename = f"backup_{timestamp}_{safe_reason}.db"
        backup_filepath = os.path.join(backup_dir, backup_filename)

        source_db_path = str(db_config.DB_PATH)
        if not os.path.exists(source_db_path):
            return False, None, f"Source database file '{source_db_path}' does not exist."

        # Use SQLite Online Backup API
        src_conn = sqlite3.connect(source_db_path, timeout=30.0)
        dst_conn = sqlite3.connect(backup_filepath)
        with dst_conn:
            src_conn.backup(dst_conn, pages=100, sleep=0.01)
        dst_conn.close()
        src_conn.close()

        # Audit log the backup event
        if current_user:
            log_audit_event(
                current_user.get("user_id"),
                current_user.get("username", "admin"),
                "DATABASE_BACKUP",
                "Database",
                backup_filename,
                new_state=f"Reason: {reason}, File: {backup_filename}"
            )

        file_size_kb = os.path.getsize(backup_filepath) / 1024.0
        msg = f"Backup created successfully: {backup_filename} ({file_size_kb:.1f} KB)"
        logger.info(msg)
        return True, backup_filepath, msg

    except Exception as e:
        err_msg = f"Failed to create database backup: {str(e)}"
        logger.error(err_msg, exc_info=True)
        return False, None, err_msg


def list_backups() -> List[Dict[str, Any]]:
    """
    Scan the backups directory and return sorted metadata for all existing backups.
    """
    backup_dir = get_backup_dir()
    backups = []

    if not os.path.exists(backup_dir):
        return backups

    for fname in os.listdir(backup_dir):
        if fname.endswith(".db"):
            fpath = os.path.join(backup_dir, fname)
            try:
                stat = os.stat(fpath)
                dt = datetime.fromtimestamp(stat.st_mtime)
                size_kb = stat.st_size / 1024.0
                backups.append({
                    "filename": fname,
                    "filepath": fpath,
                    "size_kb": round(size_kb, 1),
                    "size_display": f"{size_kb:.1f} KB" if size_kb < 1024 else f"{size_kb/1024.0:.2f} MB",
                    "created_at": dt.strftime("%Y-%m-%d %H:%M:%S"),
                    "timestamp": stat.st_mtime
                })
            except Exception:
                continue

    # Sort descending by timestamp (newest first)
    backups.sort(key=lambda x: x["timestamp"], reverse=True)
    return backups


def get_backup_file_bytes(filename: str) -> Optional[bytes]:
    """Read and return raw bytes of a backup file for downloading."""
    backup_dir = get_backup_dir()
    safe_filename = os.path.basename(filename)
    fpath = os.path.join(backup_dir, safe_filename)

    if os.path.exists(fpath) and os.path.isfile(fpath):
        with open(fpath, "rb") as f:
            return f.read()
    return None


def cleanup_old_backups(keep_count: int = 15) -> int:
    """Delete oldest backups beyond keep_count to preserve disk space."""
    backups = list_backups()
    deleted = 0
    if len(backups) > keep_count:
        for b in backups[keep_count:]:
            try:
                os.remove(b["filepath"])
                deleted += 1
            except Exception:
                pass
    return deleted
