"""
Office Leave Management System - Database Connection Manager
Provides thread-safe SQLite connections with WAL mode, busy timeout,
foreign key enforcement, and transaction context managers.
"""

import sqlite3
import os
from contextlib import contextmanager
from typing import Generator, Any, List, Tuple, Optional, Dict
from pathlib import Path
from config import db_config, logger


def get_raw_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """
    Creates and configures a SQLite connection with WAL mode and foreign key constraints.
    """
    path = db_path or db_config.DB_PATH
    # Ensure parent directory exists
    path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(
        str(path),
        timeout=db_config.SQLITE_TIMEOUT_SECONDS,
        check_same_thread=False
    )
    conn.row_factory = sqlite3.Row

    cursor = conn.cursor()
    # Configure SQLite for high concurrency and safety
    if db_config.SQLITE_WAL_MODE:
        cursor.execute("PRAGMA journal_mode = WAL;")
    cursor.execute(f"PRAGMA busy_timeout = {db_config.SQLITE_TIMEOUT_SECONDS * 1000};")
    cursor.execute("PRAGMA foreign_keys = ON;")
    cursor.execute("PRAGMA synchronous = NORMAL;")
    cursor.close()

    return conn


@contextmanager
def get_db_connection(db_path: Optional[Path] = None) -> Generator[sqlite3.Connection, None, None]:
    """
    Context manager yielding a SQLite connection.
    Automatically commits on normal completion or rolls back upon exception.
    """
    conn = get_raw_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception as e:
        conn.rollback()
        logger.error(f"Database transaction error: {str(e)}", exc_info=True)
        raise e
    finally:
        conn.close()


@contextmanager
def get_db_cursor(db_path: Optional[Path] = None) -> Generator[sqlite3.Cursor, None, None]:
    """
    Context manager yielding a database cursor with automatic transaction handling.
    """
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        try:
            yield cursor
        finally:
            cursor.close()


def execute_query(
    query: str,
    params: Tuple[Any, ...] = (),
    fetch_one: bool = False,
    fetch_all: bool = False,
    commit: bool = False,
    db_path: Optional[Path] = None
) -> Any:
    """
    Execute a parameterized SQL query safely.
    
    Args:
        query: Parameterized SQL string (using ? placeholders)
        params: Tuple of values matching placeholders
        fetch_one: Return a single dict or None
        fetch_all: Return a list of dicts
        commit: If True, executes within a commit block and returns lastrowid
        db_path: Optional custom database path (e.g. for testing)
    """
    with get_db_connection(db_path) as conn:
        cursor = conn.cursor()
        cursor.execute(query, params)
        
        if commit:
            return cursor.lastrowid
        if fetch_one:
            row = cursor.fetchone()
            return dict(row) if row else None
        if fetch_all:
            rows = cursor.fetchall()
            return [dict(row) for row in rows]
        
        return cursor.rowcount
