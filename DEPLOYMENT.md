# Diaas Leave Management — Production Deployment & Operations Guide

This guide provides instructions for deploying, operating, and maintaining **Diaas Leave Management** in production environments.

---

## 1. Prerequisites & System Requirements

- **Python**: Version 3.10, 3.11, 3.12, 3.13, or 3.14.
- **Operating System**: Linux (Ubuntu 22.04+ / Debian 12+), Windows 10/11 / Windows Server, or macOS.
- **Memory**: Minimum 512 MB RAM (1 GB+ recommended).
- **Disk Storage**: 500 MB for application files and dependencies; additional disk space for database files and automated backups.

---

## 2. Environment Configuration (`.env`)

Create a `.env` file in the project root directory (based on `.env.example`):

```ini
# Application Identity
APP_NAME=Diaas Leave Management
APP_ENV=production
DEBUG=False
PORT=8501

# Storage Paths
DB_PATH=data/leave_management.db
BACKUP_DIR=backups
EXPORTS_DIR=exports
LOG_DIR=logs

# Security & Sessions
SESSION_EXPIRY_HOURS=8
MAX_LOGIN_ATTEMPTS=5
LOCKOUT_DURATION_MINUTES=15
PASSWORD_MIN_LENGTH=8

# Leave Policy Defaults
FINANCIAL_YEAR_START_MONTH=1
WEEKLY_HOLIDAYS=Saturday,Sunday
ALLOW_NEGATIVE_BALANCE=False
ADVANCE_APPLICATION_DAYS=0
MAX_EARNED_LEAVE_CARRY_FORWARD=10
```

---

## 3. Local / Server Bare-Metal Deployment

### Step 1: Clone Repository & Create Virtual Environment
```bash
git clone https://github.com/your-org/leave-management.git
cd leave-management

# Create isolated Python virtual environment
python -m venv .venv

# Activate virtual environment
# Windows:
.\.venv\Scripts\activate
# Linux / macOS:
source .venv/bin/activate
```

Virtual environments are machine-specific. Create `.venv` and install the dependencies on each device; do not copy the `.venv` folder between devices. To repair an existing copied or incompatible Windows environment, run from the project root:

```powershell
py -m venv --clear .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Step 2: Install Dependencies
```bash
pip install --upgrade pip
pip install -r requirements.txt
```

### Step 3: Run Database Schema Initialization & Test Suite
```bash
# Run automated test suite to verify system integrity
pytest tests/
```

### Step 4: Launch Application
```bash
# Windows:
.\.venv\Scripts\python.exe -m streamlit run app.py --server.port=8501 --server.address=0.0.0.0
# Linux / macOS:
streamlit run app.py --server.port=8501 --server.address=0.0.0.0
```

---

## 4. Docker & Docker Compose Deployment (Recommended)

Container deployment ensures environment isolation and persistent storage across restarts.

### Step 1: Build & Start Container Stack
```bash
docker compose up -d --build
```

### Step 2: Verify Container Health
```bash
docker compose ps
docker logs -f diaas_leave_management_app
```

### Step 3: Access Application
Open `http://localhost:8501` in your web browser.

### Persistent Volume Configuration
The `docker-compose.yml` mounts four persistent named volumes:
- `diaas_data`: Houses `data/leave_management.db` and WAL journal files.
- `diaas_backups`: Houses point-in-time `.db` backup snapshots.
- `diaas_logs`: Contains rolling daily audit and error logs.
- `diaas_exports`: Stores generated Excel workbooks.

---

## 5. Cloud Platform Deployment

### A. Streamlit Community Cloud
1. Push the repository to GitHub.
2. In [share.streamlit.io](https://share.streamlit.io), connect your GitHub account.
3. Select your repository, branch (`main`), and main file path (`app.py`).
4. Under **Advanced Settings**, define any custom secrets or environment variables.
5. Deploy.

### B. Railway / Render / Fly.io
1. Add a **Persistent Volume** mounted at `/app/data` and `/app/backups`.
2. Connect the Git repository; Railway/Render will automatically detect `Dockerfile` or `Procfile`.
3. Set environment variable `PORT=8501`.

---

## 6. SQLite WAL Mode & Concurrency Architecture

Diaas Leave Management uses **SQLite Write-Ahead Logging (WAL)**:
- **Concurrent Readers & Writers**: Readers do not block writers, and writers do not block readers.
- **Busy Timeout**: Configured with `PRAGMA busy_timeout = 30000;` (30 seconds) to queue concurrent write transactions smoothly.
- **Re-entrant Connection Reuse**: Nested transactions reuse active connections to eliminate transaction deadlocks.

> [!WARNING]
> In containerized deployments, ensure that only **one application container instance** mounts the SQLite database volume for writes. Never run multiple horizontal container instances against the same SQLite database file over networked filesystems (NFS/SMB).

---

## 7. Disaster Recovery & Database Restoration

### Automated Pre-Import Backups
The system automatically generates a timestamped SQLite snapshot before any employee or holiday Excel import:
```text
backups/backup_20261114_000500_pre_employee_import.db
```

### Restoring from a Backup
If you need to restore the database from a backup:
1. Stop the application server:
   ```bash
   docker compose down
   ```
2. Replace `data/leave_management.db` with your selected snapshot from `backups/`:
   ```bash
   cp backups/backup_YYYYMMDD_HHMMSS_manual.db data/leave_management.db
   ```
3. Remove any lingering WAL/SHM journal files:
   ```bash
   rm -f data/leave_management.db-wal data/leave_management.db-shm
   ```
4. Restart the application:
   ```bash
   docker compose up -d
   ```

---

## 8. Modular PostgreSQL Migration Roadmap

The codebase is built with clean architectural boundaries. When organizational growth exceeds 500+ employees and horizontal scaling becomes necessary:
1. **Connection Manager (`database/connection.py`)**: Replace SQLite connection provider with a SQLAlchemy or `psycopg2` connection pool pointing to `postgresql://user:pass@host:5432/diaas_leave`.
2. **Schema Migration (`database/schema.py`)**: Convert SQLite `AUTOINCREMENT` to PostgreSQL `SERIAL` / `BIGINT GENERATED ALWAYS AS IDENTITY`.
3. **Application & Services**: All service modules (`leave_service`, `approval_service`, `employee_service`) utilize standard ANSI SQL and require zero query changes.
