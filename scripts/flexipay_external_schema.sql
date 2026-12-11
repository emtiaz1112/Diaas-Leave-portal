-- =============================================================================
-- FlexiPay External User Authentication & Directory Schema (Option A: Salted SHA-256)
-- System: Diaas Leave Management External Integration
-- Hashing Scheme: SHA-256 with Prefix Salt: SHA2(CONCAT(salt, password), 256)
-- =============================================================================

CREATE DATABASE IF NOT EXISTS flexipay_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE flexipay_db;

DROP TABLE IF EXISTS external_users;

CREATE TABLE external_users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    employee_id VARCHAR(30) NOT NULL UNIQUE COMMENT 'Unique employee code (e.g. EMP0007)',
    first_name VARCHAR(50) NOT NULL,
    last_name VARCHAR(50) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE COMMENT 'Used as login username/email in Diaas',
    phone VARCHAR(25) NULL,
    department VARCHAR(100) NOT NULL,
    designation VARCHAR(100) NOT NULL,
    date_of_birth DATE NULL,
    joining_date DATE NOT NULL,
    address VARCHAR(255) NULL,
    reporting_manager VARCHAR(150) NULL COMMENT 'Manager email address (e.g. david.wilson@flexipay.com)',
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE' COMMENT 'ACTIVE / INACTIVE',
    
    -- Option A: Salted SHA-256 Credentials
    password_hash VARCHAR(64) NOT NULL COMMENT '64-character hex-encoded SHA-256 hash',
    salt VARCHAR(64) NOT NULL COMMENT 'Cryptographic salt',
    role VARCHAR(20) NOT NULL DEFAULT 'Employee' COMMENT 'Admin / Manager / Employee',
    
    -- High Performance Indexes
    INDEX idx_auth_email (email),
    INDEX idx_auth_emp_id (employee_id),
    INDEX idx_rep_mgr (reporting_manager)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- =============================================================================
-- Seed Data: Sample Employees & Managers
-- =============================================================================

-- User 1: David Wilson (Operations Manager)
-- Plaintext Password: David@123
-- Salt: salt_david_flexi
-- Formula: SHA2(CONCAT('salt_david_flexi', 'David@123'), 256)
INSERT INTO external_users (
    employee_id, first_name, last_name, email, phone,
    department, designation, date_of_birth, joining_date,
    address, reporting_manager, status, role,
    password_hash, salt
) VALUES (
    'EMP0002',
    'David',
    'Wilson',
    'david.wilson@flexipay.com',
    '9811223344',
    'Customer Operations',
    'Operations Manager',
    '1985-04-12',
    '2020-03-01',
    'Flat 402, Green Avenue, Gurugram 122001',
    NULL,
    'ACTIVE',
    'Manager',
    SHA2(CONCAT('salt_david_flexi', 'David@123'), 256),
    'salt_david_flexi'
);

-- User 2: Devansh Subramanian (Collections Specialist - reports to David Wilson)
-- Plaintext Password: Devansh@123
-- Salt: salt_devansh_flexi
-- Formula: SHA2(CONCAT('salt_devansh_flexi', 'Devansh@123'), 256)
INSERT INTO external_users (
    employee_id, first_name, last_name, email, phone,
    department, designation, date_of_birth, joining_date,
    address, reporting_manager, status, role,
    password_hash, salt
) VALUES (
    'EMP0007',
    'Devansh',
    'Subramanian',
    'devansh.subramanian@flexipay.com',
    '8757957904',
    'Customer Operations',
    'Collections Specialist',
    '1989-09-18',
    '2022-11-10',
    '15, Sachdeva Road, Panipat 939935',
    'david.wilson@flexipay.com',
    'ACTIVE',
    'Employee',
    SHA2(CONCAT('salt_devansh_flexi', 'Devansh@123'), 256),
    'salt_devansh_flexi'
);
