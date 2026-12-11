-- =============================================================================
-- Diaas Leave Management System - Complete MySQL / MariaDB Schema & Seed Script
-- Compatible with: MySQL 5.7+, MySQL 8.0+, MariaDB 10.3+
-- Character Set: utf8mb4 | Collation: utf8mb4_unicode_ci
-- =============================================================================

CREATE DATABASE IF NOT EXISTS `leave_management` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE `leave_management`;

-- Disable foreign key checks during initialization
SET FOREIGN_KEY_CHECKS = 0;

-- -----------------------------------------------------------------------------
-- 1. Departments Table
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `departments` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `name` VARCHAR(100) NOT NULL UNIQUE,
    `description` VARCHAR(255) NULL,
    `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 2. Employees Table
-- -----------------------------------------------------------------------------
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

-- -----------------------------------------------------------------------------
-- 3. Users Table (Authentication, Roles & SSO Mapping)
-- -----------------------------------------------------------------------------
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

-- -----------------------------------------------------------------------------
-- 4. Leave Types Configuration Table
-- -----------------------------------------------------------------------------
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

-- -----------------------------------------------------------------------------
-- 5. Leave Balances Ledger Table
-- -----------------------------------------------------------------------------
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

-- -----------------------------------------------------------------------------
-- 6. Leave Applications Table
-- -----------------------------------------------------------------------------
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

-- -----------------------------------------------------------------------------
-- 7. Approval History Audit Table
-- -----------------------------------------------------------------------------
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

-- -----------------------------------------------------------------------------
-- 8. Company Holidays Table
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `company_holidays` (
    `id` INT AUTO_INCREMENT PRIMARY KEY,
    `holiday_date` DATE NOT NULL UNIQUE,
    `name` VARCHAR(100) NOT NULL,
    `is_restricted_holiday` TINYINT(1) NOT NULL DEFAULT 0,
    `description` VARCHAR(255) NULL,
    `created_at` DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 9. System Settings Table
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS `system_settings` (
    `key` VARCHAR(100) PRIMARY KEY,
    `value` TEXT NULL,
    `description` VARCHAR(255) NULL,
    `updated_at` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- 10. Audit Logs Table
-- -----------------------------------------------------------------------------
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

-- -----------------------------------------------------------------------------
-- 11. In-App Notifications Table
-- -----------------------------------------------------------------------------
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

-- -----------------------------------------------------------------------------
-- 12. Outgoing Email Logs Table
-- -----------------------------------------------------------------------------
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

-- -----------------------------------------------------------------------------
-- 13. External Users Directory Table (Dual Authentication & FlexiPay Sync)
-- -----------------------------------------------------------------------------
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

-- Re-enable foreign keys
SET FOREIGN_KEY_CHECKS = 1;

-- -----------------------------------------------------------------------------
-- Performance & Search Indexes
-- -----------------------------------------------------------------------------
CREATE INDEX `idx_employees_dept` ON `employees` (`department_id`);
CREATE INDEX `idx_employees_mgr` ON `employees` (`reporting_manager_id`);
CREATE INDEX `idx_users_username` ON `users` (`username`);
CREATE INDEX `idx_users_email` ON `users` (`email`);
CREATE INDEX `idx_leave_apps_emp` ON `leave_applications` (`employee_id`);
CREATE INDEX `idx_leave_apps_status` ON `leave_applications` (`status`);
CREATE INDEX `idx_leave_balances_lookup` ON `leave_balances` (`employee_id`, `financial_year`);
CREATE INDEX `idx_approval_history_app` ON `approval_history` (`application_id`);
CREATE INDEX `idx_audit_logs_timestamp` ON `audit_logs` (`created_at`);
CREATE INDEX `idx_notifications_recipient` ON `notifications` (`recipient_user_id`, `is_read`);
CREATE INDEX `idx_email_logs_event` ON `email_logs` (`event_type`, `reference_id`);
CREATE INDEX `idx_ext_users_email` ON `external_users` (`email`);
CREATE INDEX `idx_ext_users_empid` ON `external_users` (`employee_id`);


-- =============================================================================
-- SEED INITIAL DATA
-- =============================================================================

-- 1. Standard Departments
INSERT IGNORE INTO `departments` (`name`, `description`) VALUES
('Human Resources', 'People operations and HR management'),
('Engineering', 'Software development, architecture, and IT systems'),
('Product & Design', 'Product management, UI/UX design'),
('Finance & Accounts', 'Financial planning, accounting, and payroll'),
('Operations', 'General organizational and facilities operations'),
('Sales & Marketing', 'Business growth, sales, and branding');

-- 2. Default Leave Types
INSERT IGNORE INTO `leave_types` (`code`, `name`, `default_days`, `is_paid`, `is_carry_forward`, `max_carry_forward_days`, `description`) VALUES
('CL', 'Casual Leave', 12.00, 1, 0, 0.00, 'Short notice, general purpose leave'),
('SL', 'Sick Leave', 10.00, 1, 0, 0.00, 'Medical and health related absence'),
('EL', 'Earned Leave', 15.00, 1, 1, 10.00, 'Annual leave accrued over service period; carry forward allowed'),
('LWP', 'Leave Without Pay', 0.00, 0, 0, 0.00, 'Non-paid leave when paid entitlements are exhausted');

-- 3. Core System Settings
INSERT IGNORE INTO `system_settings` (`key`, `value`, `description`) VALUES
('organization_name', 'Diaas', 'Organization / Company Name'),
('financial_year_start_month', '1', '1 for Jan-Dec, 4 for Apr-Mar'),
('weekly_holidays', 'Saturday,Sunday', 'Comma-separated list of weekly off days'),
('advance_application_days', '0', 'Minimum days of advance notice required for leave'),
('pl_cl_advance_notice_working_days', '3', 'Advance notice in working days required for PL/CL leave requests'),
('contractor_daily_working_hours', '9', 'Standard working hours per day for contractors'),
('contractor_max_leave_days', '3', 'Maximum consecutive working days allowed per contractor leave request'),
('smtp_enabled', 'True', 'Enable or disable email dispatching'),
('smtp_mock_mode', 'True', 'Simulate sending emails and log to email_logs table without network connection'),
('smtp_host', 'smtp.gmail.com', 'SMTP Mail Server Host'),
('smtp_port', '587', 'SMTP Mail Server Port'),
('smtp_user', 'notifications@diaas.com', 'SMTP Username / Account'),
('smtp_password', '', 'SMTP Password or App Password'),
('smtp_from_email', 'notifications@diaas.com', 'Default Sender Email Address'),
('smtp_from_name', 'Diaas Leave Management', 'Default Sender Display Name'),
('allow_negative_balance', 'False', 'Allow paid leave balance to go negative'),
('entra_sso_enabled', 'True', 'Enable or disable Microsoft Entra ID (Azure AD) OIDC Single Sign-On'),
('entra_tenant_id', 'common', 'Microsoft Entra ID Tenant ID (or common/organizations)'),
('entra_client_id', '', 'Microsoft Entra ID Application (Client) ID'),
('entra_client_secret', '', 'Microsoft Entra ID Client Secret'),
('entra_redirect_uri', 'http://localhost:8501', 'Microsoft Entra ID OAuth Redirect URI'),
('entra_auto_provision', 'True', 'Auto-provision new local employee accounts upon initial Entra ID SSO login'),
('entra_default_role', 'Employee', 'Default user role for newly auto-provisioned Entra SSO users (Employee, Manager)');

-- 4. Default Administrator Account (username: admin | password: Admin@123)
-- bcrypt hash for 'Admin@123'
INSERT IGNORE INTO `users` (`username`, `email`, `password_hash`, `role`, `is_active`, `must_change_password`) VALUES
('admin', 'admin@company.com', '$2b$12$e6yR8/4t78r9V3sA9tqT4eJ.MwqnQ8Z0vY7E1a3H3lQvX7Xl8sMbm', 'Admin', 1, 0);

-- 5. Seed Sample External Users (for Dual Authentication verification)
INSERT IGNORE INTO `external_users` (
    `employee_id`, `first_name`, `last_name`, `email`, `phone`, `department`,
    `designation`, `date_of_birth`, `joining_date`, `address`, `reporting_manager`,
    `status`, `role`, `password_hash`, `salt`
) VALUES
(
    'EMP0002', 'David', 'Wilson', 'david.wilson@flexipay.com', '9811223344',
    'Customer Operations', 'Operations Manager', '1985-04-12', '2020-03-01',
    'Flat 402, Green Avenue, Gurugram 122001', NULL, 'ACTIVE', 'Manager',
    SHA2(CONCAT('salt_david_flexi', 'David@123'), 256), 'salt_david_flexi'
),
(
    'EMP0007', 'Devansh', 'Subramanian', 'devansh.subramanian@flexipay.com', '8757957904',
    'Customer Operations', 'Collections Specialist', '1989-09-18', '2022-11-10',
    '15, Sachdeva Road, Panipat 939935', 'david.wilson@flexipay.com', 'ACTIVE', 'Employee',
    SHA2(CONCAT('salt_devansh_flexi', 'Devansh@123'), 256), 'salt_devansh_flexi'
);
