"""
Helper script to generate Salted SHA-256 (Option A: Prefix Salt) credentials and SQL insert statements.

Usage:
    python scripts/generate_sha256_user.py --help
    python scripts/generate_sha256_user.py --emp EMP0008 --name "Aarav Sharma" --email "aarav.sharma@flexipay.com" --password "Aarav@123"
"""

import hashlib
import secrets
import argparse
import sys


def generate_salted_sha256(password: str, salt: str = None) -> tuple:
    if not salt:
        salt = secrets.token_hex(16)  # 32-character random hex salt
    # Option A: Prefix salt (salt + password)
    combined = salt + password
    hashed = hashlib.sha256(combined.encode("utf-8")).hexdigest()
    return hashed, salt


def main():
    parser = argparse.ArgumentParser(description="Generate Salted SHA-256 user credentials for FlexiPay external DB.")
    parser.add_argument("--emp", default="EMP0008", help="Employee ID (e.g. EMP0008)")
    parser.add_argument("--first", default="Aarav", help="First name")
    parser.add_argument("--last", default="Sharma", help="Last name")
    parser.add_argument("--email", default="aarav.sharma@flexipay.com", help="Email address")
    parser.add_argument("--phone", default="9876543210", help="Phone number")
    parser.add_argument("--dept", default="Customer Operations", help="Department")
    parser.add_argument("--desig", default="Operations Associate", help="Designation")
    parser.add_argument("--dob", default="1992-05-15", help="Date of Birth (YYYY-MM-DD)")
    parser.add_argument("--join", default="2023-01-10", help="Joining Date (YYYY-MM-DD)")
    parser.add_argument("--addr", default="22, MG Road, Bengaluru 560001", help="Address")
    parser.add_argument("--manager", default="david.wilson@flexipay.com", help="Reporting Manager Email")
    parser.add_argument("--role", default="Employee", help="Role (Employee, Manager, Admin)")
    parser.add_argument("--password", required=True, help="Plaintext password")

    args = parser.parse_args()

    password_hash, salt = generate_salted_sha256(args.password)

    print("\n" + "=" * 70)
    print("FLEXIPAY EXTERNAL USER CREDENTIALS (OPTION A: SALTED SHA-256)")
    print("=" * 70)
    print(f"Employee ID:      {args.emp}")
    print(f"Name:             {args.first} {args.last}")
    print(f"Email / Username: {args.email}")
    print(f"Plaintext Pass:   {args.password}")
    print(f"Generated Salt:   {salt}")
    print(f"SHA-256 Hash:     {password_hash}")
    print("=" * 70)
    print("\n-- Copy-Paste MySQL INSERT Statement:")
    sql = f"""INSERT INTO external_users (
    employee_id, first_name, last_name, email, phone,
    department, designation, date_of_birth, joining_date,
    address, reporting_manager, status, role,
    password_hash, salt
) VALUES (
    '{args.emp}', '{args.first}', '{args.last}', '{args.email}', '{args.phone}',
    '{args.dept}', '{args.desig}', '{args.dob}', '{args.join}',
    '{args.addr}', '{args.manager}', 'ACTIVE', '{args.role}',
    '{password_hash}', '{salt}'
);"""
    print(sql)
    print("\n")


if __name__ == "__main__":
    main()
