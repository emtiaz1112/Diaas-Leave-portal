# Diaas Leave Management System — User & Administrator Manual

Welcome to **Diaas Leave Management**, a web-based leave management platform built with Python, Streamlit, SQLite (WAL mode), Pandas, OpenPyXL, and Plotly.

---

## Table of Contents
1. [System Architecture & Roles Overview](#1-system-architecture--roles-overview)
2. [Getting Started & Authentication](#2-getting-started--authentication)
3. [Administrator / HR User Guide](#3-administrator--hr-user-guide)
4. [Manager User Guide](#4-manager-user-guide)
5. [Employee Self-Service Guide](#5-employee-self-service-guide)
6. [Excel Integration & Data Templates](#6-excel-integration--data-templates)
7. [Security, Lockout & Privacy Guarantees](#7-security-lockout--privacy-guarantees)

---

## 1. System Architecture & Roles Overview

Diaas Leave Management supports an organization of ~50+ employees with three distinct access tiers:

| Role | Primary Responsibilities | Scope of Access |
|---|---|---|
| **Administrator / HR** | Full organizational control, employee CRUD, leave policies, public holidays, approvals, overrides, Excel 9-sheet exports, audit logs, system settings, database backups. | Organization-wide |
| **Manager** | Reviewing and approving/rejecting team leaves with remarks, team calendar, team balance matrix, personal leaves. | Direct Reports + Own Records |
| **Employee** | Self-service leave applications (full/half-day), balance tracking, cancellation requests, company holidays, personal profile. | Strictly Own Records |

---

## 2. Getting Started & Authentication

### 2.1 Accessing the Application
Open a modern web browser (Google Chrome, Mozilla Firefox, Microsoft Edge, or Safari) and navigate to the application URL:
```text
http://localhost:8501   (Local or Container)
https://your-domain.com (Production)
```

### 2.2 Default Administrator Credentials
On first database initialization, a default administrator account is provisioned:
- **Username**: `admin`
- **Password**: `Admin@123`
- **Role**: `Admin`

> [!IMPORTANT]
> Immediately change the default administrator password upon initial sign-in using the **Change Password** expander in the sidebar.

### 2.3 Account Lockout Protection
To protect against brute-force password guessing, the system enforces strict protection:
- **Maximum Failed Attempts**: 5 consecutive failed logins.
- **Lockout Duration**: 15 minutes.
- **Administrative Unlock**: An Administrator can reset a locked employee's password via Employee Management, immediately unlocking the account.

---

## 3. Administrator / HR User Guide

### 3.1 Employee Management (`Employee Management`)
- **Directory Tab**: View all employees with search, department filtering, and status filtering (`Active` / `Inactive`).
- **Add Employee Tab**: Create new employee profiles. Automatically provisions:
  1. Relational employee record.
  2. Login user account with salted bcrypt credentials.
  3. Annual leave balance ledger for the current financial year across all active leave types.
- **Edit Employee Tab**: Update contact information, department, designation, and reporting manager hierarchy (protected by circular manager detection).
- **Deactivation**: Deactivate employees who leave the organization. The system preserves all historical leave applications and balances without data loss.

### 3.2 Leave Approval & Decision Overrides (`Approvals & Overrides`)
- **Direct Application**: Apply leave directly on behalf of any employee (with optional administrative balance override).
- **Pending Requests**: Review organization-wide pending leave requests.
- **Administrative Overrides**: Change an application's status (e.g. from `Rejected` to `Approved` or vice-versa) with a required reason. Balance adjustments and approval history entries are recorded immutably.

### 3.3 Leave Balance Management (`Leave Balances`)
- **Organization Matrix**: View remaining, allocated, and used balances across all staff.
- **Manual Balance Adjustments**: Credit (+) or debit (-) an employee's leave balance with a mandatory reason. Every adjustment creates an immutable entry in the `leave_adjustments` ledger.
- **Custom Annual Allocations**: Assign custom annual leave quotas for specific staff members.
- **Year-End Carry Forward**: Roll over unused Earned Leave (EL) up to the policy limit (default: 10 days) to the next financial year.

### 3.4 Public Holiday Management (`Holiday Calendar`)
- Configure organization public holidays for any financial year.
- Exclude Saturdays and Sundays automatically.
- Import holiday schedules directly from Excel with duplicate date prevention.

### 3.5 Reports & Excel Integration (`Reports & Excel`)
- **Master Workbook (`Office_Leave_Management.xlsx`)**: One-click generation of the full 9-sheet master workbook.
- **Specialized Reports**:
  - Monthly Leave Report
  - Annual Leave Utilization Report
  - Department-wise Leave Analysis
  - Employee-wise Leave History
  - Pending Applications Queue
  - Leave Balances Summary
- **Database Snapshots**: Create non-blocking online SQLite database backups before major imports or fiscal closeouts.

### 3.6 Audit Logs & System Settings (`Audit Logs` & `System Settings`)
- **Audit Logs**: Filterable chronological ledger of all user logins, logouts, employee creations, leave approvals, quota adjustments, and settings updates.
- **System Settings**: Adjust organizational policies including advance application notice days, negative balance permissions, and financial year cycles.

---

## 4. Manager User Guide

### 4.1 Team Dashboard (`Dashboard`)
- Overview cards: Direct reports count, team members on leave today, pending approvals count, and upcoming absences.
- Team Leave Utilization Chart: Stacked visual display of leave usage across team members.

### 4.2 Team Approvals (`Pending Approvals`)
- Review pending leave applications submitted by direct reports.
- **Approve**: Click "Approve" with optional remarks. The employee's leave balance is deducted automatically.
- **Reject**: Click "Reject" with mandatory rejection remarks explaining why the request was declined.
- Review cancellation requests submitted by team members.

### 4.3 Team Calendar (`Team Leave Calendar`)
- Interactive Plotly Gantt chart showing team absence spans.
- Daily absence ledger showing team coverage.

---

## 5. Employee Self-Service Guide

### 5.1 Personal Dashboard (`Dashboard`)
- Quota metrics: Remaining Paid Leave, Used Leaves, Pending Requests, Upcoming Leaves.
- Interactive stacked bar chart displaying personal quota utilization by leave type.
- Recent application status tracker.

### 5.2 Applying for Leave (`Apply for Leave`)
1. Select **Leave Type** (Casual Leave, Sick Leave, Earned Leave, Leave Without Pay).
2. Choose **Start Date** and **End Date**.
3. Select **Full Day** or **Half Day** (First Half / Second Half).
4. Review the **Live Working Day Deduction**: The calculator dynamically excludes Saturdays, Sundays, and configured public holidays.
5. Enter **Reason for Leave**.
6. Submit: The system validates against overlapping dates, advance notice policies, and available quotas.

### 5.3 Managing Submitted Applications (`My Applications`)
- **Cancel Pending Application**: Cancel a request that has not yet been reviewed by the manager.
- **Request Cancellation of Approved Leave**: If an approved leave cannot be taken, submit a cancellation request. Once approved by the manager or administrator, your leave balance is restored.

---

## 6. Excel Integration & Data Templates

### 6.1 Master Workbook Specification (`Office_Leave_Management.xlsx`)
The generated master workbook contains 9 formatted worksheets:
1. `Employees`: Full employee directory.
2. `Leave_Applications`: Complete applications ledger.
3. `Leave_Balances`: Opening, allocated, adjusted, carried, used, and remaining balances.
4. `Holidays`: Configured public holidays.
5. `Departments`: Organizational business units.
6. `Approval_History`: Comprehensive decision audit trail.
7. `Leave_Adjustments`: Manual balance adjustment transactions.
8. `Users`: Sanitized user account roster (**passwords and hashes strictly excluded**).
9. `Settings`: System configuration parameters.

### 6.2 Employee Import Excel Template
Prepare an Excel file (`.xlsx`) with the following headers:
| Employee ID | First Name | Last Name | Email | Department | Designation | Joining Date |
|---|---|---|---|---|---|---|
| EMP010 | Bruce | Wayne | bruce@diaas.com | Engineering | Senior Architect | 2026-01-15 |

---

## 7. Security, Lockout & Privacy Guarantees

1. **Password Hashing**: Salted multi-round `bcrypt` hashing. Raw passwords are never stored or logged.
2. **Backend Permission Verification**: Permissions are strictly enforced at the database and service layer; manipulating client-side state cannot bypass access controls.
3. **Cross-Team Privacy**: Employees and managers cannot view confidential pending leaves or remarks belonging to staff outside their reporting hierarchy.
4. **Data Isolation**: Backups and exports strictly sanitize all session credentials and password hashes.

---

## 8. External Database Authentication (MySQL / MariaDB)

Diaas Leave Management supports **Dual Authentication** with your existing company database:
- **Primary**: Authenticates against your external MySQL/MariaDB database verifying **salted SHA-256 or SHA-512** passwords.
- **Auto-Sync**: When a staff member logs in successfully for the first time, Diaas automatically provisions their employee profile, department, user record, and initializes annual leave quotas for the current year.
- **Local Fallback**: If the external database is temporarily unreachable or when local administrators (`admin`) log in, Diaas seamlessly authenticates against local accounts.

### Configuring External Auth
You can configure external authentication in two ways:
1. **Via UI**: Navigate to **System Settings** -> **🔌 External DB Auth** tab, enter connection details and column mappings, click **Test External DB Connection**, and save.
2. **Via `.env`**: Set `EXTERNAL_AUTH_ENABLED=True`, provide host, port, credentials, table, and column mappings.

