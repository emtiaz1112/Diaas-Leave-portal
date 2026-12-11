# Diaas Leave Management

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![Framework: Streamlit](https://img.shields.io/badge/framework-Streamlit-red.svg)](https://streamlit.io/)
[![Database: SQLite WAL](https://img.shields.io/badge/database-SQLite%20WAL-success.svg)](https://www.sqlite.org/wal.html)
[![SSO: Microsoft Entra ID OIDC](https://img.shields.io/badge/SSO-Microsoft%20Entra%20ID%20OIDC-0078D4.svg)](services/entra_sso_service.py)
[![Security: bcrypt & SHA-256/512](https://img.shields.io/badge/security-bcrypt%20%26%20salted%20SHA--256%2F512-blueviolet.svg)](services/auth_service.py)
[![Tests: 102 Tests](https://img.shields.io/badge/tests-102%20tests-brightgreen.svg)](tests/)

A complete, professional, web-based Office Leave Management System built with Python, Streamlit, SQLite (WAL mode), Pandas, OpenPyXL, and Plotly.

---

## 🌟 Key Capabilities & Feature Matrix

| Feature Domain | Administrator / HR | Manager | Employee |
|---|:---:|:---:|:---:|
| **Authentication & Role-Based Access Control** | Full Control | Team Level | Self-Service |
| **Microsoft Entra ID (Azure AD) OIDC SSO** | Full Config & Auto-Provision | Work Account SSO | Work Account SSO |
| **External DB Dual Authentication (MySQL/MariaDB)** | Salted SHA-256/512 | Auto-Sync Profile | Auto-Sync Profile |
| **Employee Lifecycle Management** | Add, Edit, Deactivate, Import | Team View | Profile View |
| **Leave Application (Full / Half-Day / Hourly)** | Apply on Behalf | Apply Self | Apply Self |
| **Project-Based Leave & Predefined Project Codes** | Manage Codes (`DI-0001` + Client) | PM Pre-Approval | Dual Project Selection |
| **Contractor Hourly Leave & Caps (Max 3 Working Days / 27h)** | Policy Config | Pre-Approval & Review | Hourly Requests |
| **Pro-Rated Joining Leave Allotment (1 PL & 1 CL / Month)** | Auto-Calculated | Team View | Auto-Allotted |
| **Working Day Calculator (Excludes Weekends & Holidays)** | Configurable | Automatic | Automatic |
| **Multi-Tier Leave Approval & Escalation Workflow** | Global, Flow Config & Overrides | PM Pre-Approval & Direct Reports | Track Status |
| **SMTP Email Notifications & 2-Day/1-Day Reminders** | Dynamic SMTP & Triggers | Submission & Escalation Alerts | Decision & 1-Day Reminder |
| **Dynamic Leave Types (`EL`, `PL`, `CL`, `PH`, `HD`, `UL`)** | Add, Edit, Remove | — | Apply Eligible Types |
| **Cancellation Review & Balance Restoration** | Global | Direct Reports | Self Request |
| **Leave Balance Tracking & Manual Adjustments** | Adjust (+/-) & Quotas | Team Matrix | Personal Quota |
| **Year-End Carry Forward (EL Rollover)** | Automated Execution | — | View Balance |
| **Holiday Calendar Management** | Add, Edit, Excel Import | View | View |
| **Role-Specific Dashboards (Plotly)** | Executive Analytics | Team Analytics | Personal Quota |
| **Interactive Monthly Leave Calendar (Gantt)** | Organization-wide | Team Scoped | Personal Scoped |
| **9-Sheet Master Excel Export (`Office_Leave_Management.xlsx`)** | Full Generator | — | — |
| **Specialized Analytical Reports (Excel)** | All 6 Reports | Team Reports | Personal History |
| **Online Database Snapshots & Recovery** | Automated & Manual | — | — |
| **In-App Notification Center** | Global Alerts | Team Alerts | Personal Alerts |
| **Immutable System Audit Logs** | Full Viewer & Export | — | — |
| **System Settings & Policy Controls** | Full Control | — | — |

---

## 🏛️ Technology Stack

- **Frontend / Presentation**: Streamlit (Corporate Navy `#0F172A` & Electric Blue `#2563EB` Theme with Diaas Branding & Glassmorphism)
- **Single Sign-On (SSO)**: Microsoft Entra ID (Azure AD) OpenID Connect (v2.0) with `state` (CSRF) & `nonce` validation, RS256 JWKS ID token verification, Microsoft Graph API, and auto-onboarding
- **Email & Escalations**: Dynamic SMTP email notifications (submission alerts, 2-day unapproved approver escalations, 1-day approved leave handover reminders)
- **Backend & Logic**: Python 3 (Cleanly decoupled service layer)
- **Database**: SQLite 3 with Write-Ahead Logging (`PRAGMA journal_mode=WAL`) & 30s busy timeout
- **Spreadsheet Integration**: Pandas & OpenPyXL (9-worksheet formatted master workbook & validated imports)
- **Data Visualizations**: Plotly Express & Graph Objects (Interactive Gantt calendars, donut breakdowns, trends)
- **Security & Authentication**: Salted `bcrypt` password hashing, brute-force lockout (5 attempts = 15-min lock), configurable session expiry & `Secure` cookie flag in production/HTTPS
- **Testing**: `pytest` (102 automated unit, integration, and security tests)

---

## 📁 Repository Architecture

```text
d:\Leave_Management\
├── app.py                      # Main entrypoint, session manager, OIDC callback & router
├── config.py                   # Centralized application, security, and policy configuration
├── setup_database.py           # CLI DB initializer (reads DB_PASSWORD from env or getpass prompt)
├── requirements.txt            # Python dependencies
├── Dockerfile                  # Production container image definition
├── docker-compose.yml          # Container stack with persistent storage volumes
├── Procfile & runtime.txt      # PaaS cloud deployment configuration
├── USER_MANUAL.md              # Complete role-based operational user guide
├── DEPLOYMENT.md              # Production deployment, WAL concurrency, and recovery runbook
├── README.md                   # Project overview & documentation
│
├── database/                   # Database Layer
│   ├── connection.py           # SQLite WAL connection manager with re-entrant connection reuse
│   ├── schema.py               # 12 Relational tables DDL schema & initial seeds
│   └── migrations/             # Migration scripts
│
├── services/                   # Business Logic Layer (Decoupled from UI)
│   ├── auth_service.py         # bcrypt hashing, brute-force defense, RBAC, hardened session cookies
│   ├── employee_service.py     # Employee CRUD, auto-user provisioning, circular manager check
│   ├── leave_service.py        # Applications lifecycle, overlap checks, notice days, quotas
│   ├── leave_calculator.py     # Working day deduction engine (excluding weekends & holidays)
│   ├── approval_service.py     # Multi-tier & PM pre-approvals, atomic balance deduction/restoration
│   ├── balance_service.py      # Balance calculation engine, pro-rated joining quotas, carry forward
│   ├── project_service.py      # Predefined project codes (DI-0001 + client projects)
│   ├── holiday_service.py      # Holiday CRUD, corporate seeding, Excel import/export
│   ├── excel_service.py        # 9-sheet master workbook generator & specialized reports
│   ├── backup_service.py       # Online non-blocking SQLite database backups & recovery
│   ├── entra_sso_service.py    # Microsoft Entra ID OIDC SSO (state/nonce, JWKS RS256, Graph API)
│   ├── external_auth_service.py# External MySQL/MariaDB salted SHA-256/512 auth & directory sync
│   ├── email_service.py        # Dynamic SMTP notifications & corporate HTML email templates
│   ├── reminder_service.py     # Automated 2-day approver escalation & 1-day handover reminders
│   ├── notification_service.py # Transactional in-app notification queue & event dispatchers
│   ├── settings_service.py     # Dynamic system settings, leave types & approval flow config
│   └── ui_components.py        # Diaas corporate UI theme, glassmorphism cards & header controls
│
├── modules/                    # Streamlit UI Presentation Modules
│   ├── dashboard.py            # Role-specific executive, team, and employee dashboards
│   ├── employees.py            # Employee directory, forms, and Excel import/export
│   ├── project_management.py   # Admin/HR project code management (DI-0001 & client projects)
│   ├── leave_application.py    # Self-service leave form with live calculation breakdown
│   ├── leave_approval.py       # PM pre-approvals, final approvals, cancellations, admin overrides
│   ├── leave_balance.py        # Personal cards, team matrix, adjustments, carry forward
│   ├── leave_calendar.py       # Interactive monthly Gantt chart and daily absence ledger
│   ├── holidays.py             # Public holiday calendar and countdown
│   ├── reports.py              # Master workbook export, analytical reports, database snapshots
│   ├── notifications.py        # In-app notification center with unread badge & bulk read
│   ├── audit_logs.py           # Immutable audit log viewer with search & Excel export
│   └── settings.py             # Org defaults, leave types, SMTP, approval flow & security settings
│
├── data/                       # Persistent database storage (leave_management.db)
├── backups/                    # Point-in-time database snapshots (.db backups)
├── exports/                    # Generated Excel reports and workbooks
├── logs/                       # Rolling application & audit logs
└── tests/                      # Automated Test Suite (102 Tests)
    ├── test_phase1.py          # Environment, config, and dependency verification
    ├── test_database.py        # Database schema, foreign keys, and WAL mode
    ├── test_auth.py            # Authentication, bcrypt hashing, brute-force lockout
    ├── test_entra_sso.py       # Microsoft Entra ID OIDC SSO, claims verification, and auto-provisioning
    ├── test_employees.py       # Employee CRUD, circular manager checks, Excel import
    ├── test_leave_calculator.py# Working day calculation, holiday/weekend exclusion
    ├── test_leave_workflow.py  # Leave submission, overlap checks, quota validation
    ├── test_approval_workflow.py # Approvals, rejections, balance deduction/restoration
    ├── test_leave_balance.py   # Balance formula, manual adjustments, carry forward
    ├── test_holidays.py        # Holiday CRUD, Excel integration, dynamic calculator
    ├── test_dashboard_calendar.py # Role-scoped metrics, aggregations, calendar scoping
    ├── test_excel.py           # 9-sheet master workbook and sanitized Users sheet
    ├── test_external_auth.py   # Salted SHA-256/512 external database verification & directory sync
    ├── test_new_leave_features.py # Contractor hourly limits, email escalation reminders
    ├── test_notifications_audit.py # In-app alerts, audit logging, and settings updates
    └── test_security.py        # SQL injection resistance, brute-force defense, RBAC
```

---

## 🚀 Quick Start Guide

### 1. Clone & Set Up Local Environment
```bash
git clone https://github.com/your-org/leave-management.git
cd leave-management

# Create and activate virtual environment
python -m venv .venv

# Windows:
.\.venv\Scripts\activate
# Linux / macOS:
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

Virtual environments are machine-specific; do not copy `.venv` between devices. Create it and install dependencies on each device. If an existing environment was copied or has incompatible compiled packages, recreate it from the project root:

```powershell
py -m venv --clear .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. Run Automated Verification Tests
```bash
pytest tests/
```
Runs the **102 automated tests** across `tests/`.

### 3. Start the Application
```bash
# Windows:
.\.venv\Scripts\python.exe -m streamlit run app.py
# Linux / macOS:
streamlit run app.py
```
Open `http://localhost:8501` in your web browser.

---

## 🔑 Default Administrator Credentials

| Username | Password | Role | Permissions |
|---|---|---|---|
| `admin` | `Admin@123` | Administrator | Full Organizational Control |

> [!IMPORTANT]
> Immediately change the default administrator password upon initial sign-in via the **Change Password** expander in the sidebar.

---

## 🐳 Docker Deployment

To launch Diaas Leave Management with persistent volume mounts:
```bash
docker compose up -d --build
```
Access the application at `http://localhost:8501`. Persistent data is preserved in `diaas_data` and backups in `diaas_backups`.

For cloud deployment options, see [DEPLOYMENT.md](DEPLOYMENT.md).  
For the complete operational guide across all roles, see [USER_MANUAL.md](USER_MANUAL.md).
