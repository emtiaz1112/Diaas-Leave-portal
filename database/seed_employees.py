"""
Seed sample employees and reporting hierarchies for Diaas Leave Management.
"""

from database.schema import setup_database
from database.connection import execute_query
from services.employee_service import create_employee
from config import policy_config, logger

def seed_sample_organization():
    setup_database()
    admin_user = {"user_id": 1, "username": "admin", "role": policy_config.ROLE_ADMIN}

    # Department lookup
    depts = execute_query("SELECT id, name FROM departments;", fetch_all=True)
    dept_map = {d["name"]: d["id"] for d in depts}

    # Check if sample employees already exist
    existing = execute_query("SELECT COUNT(*) as count FROM employees;", fetch_one=True)
    if existing and existing["count"] > 0:
        print(f"Employees already present ({existing['count']} records). Skipping sample seed.")
        return

    print("Seeding sample employees and managers...")

    # 1. Managers
    managers = [
        {
            "employee_id": "EMP001",
            "first_name": "Marcus",
            "last_name": "Vance",
            "email": "marcus.vance@diaas.com",
            "phone": "+1 555-0101",
            "department_id": dept_map.get("Engineering"),
            "designation": "Engineering Director",
            "joining_date": "2023-03-01",
            "role": policy_config.ROLE_MANAGER,
            "password": "Manager@123",
            "reporting_manager_id": None
        },
        {
            "employee_id": "EMP002",
            "first_name": "Elena",
            "last_name": "Reyes",
            "email": "elena.reyes@diaas.com",
            "phone": "+1 555-0102",
            "department_id": dept_map.get("Human Resources"),
            "designation": "HR Manager",
            "joining_date": "2023-05-15",
            "role": policy_config.ROLE_MANAGER,
            "password": "Manager@123",
            "reporting_manager_id": None
        },
        {
            "employee_id": "EMP003",
            "first_name": "David",
            "last_name": "Kim",
            "email": "david.kim@diaas.com",
            "phone": "+1 555-0103",
            "department_id": dept_map.get("Product & Design"),
            "designation": "Head of Product",
            "joining_date": "2023-08-01",
            "role": policy_config.ROLE_MANAGER,
            "password": "Manager@123",
            "reporting_manager_id": None
        }
    ]

    mgr_ids = {}
    for m in managers:
        ok, emp_id, msg = create_employee(m, admin_user)
        if ok:
            mgr_ids[m["employee_id"]] = emp_id
            print(f"Created manager {m['first_name']} {m['last_name']} (ID: {emp_id})")

    # 2. Team Members
    staff = [
        {
            "employee_id": "EMP004",
            "first_name": "Amina",
            "last_name": "Diallo",
            "email": "amina.diallo@diaas.com",
            "phone": "+1 555-0104",
            "department_id": dept_map.get("Engineering"),
            "designation": "Senior Backend Engineer",
            "joining_date": "2024-01-10",
            "role": policy_config.ROLE_EMPLOYEE,
            "password": "Employee@123",
            "reporting_manager_id": mgr_ids.get("EMP001")
        },
        {
            "employee_id": "EMP005",
            "first_name": "Lucas",
            "last_name": "Silva",
            "email": "lucas.silva@diaas.com",
            "phone": "+1 555-0105",
            "department_id": dept_map.get("Engineering"),
            "designation": "Frontend Developer",
            "joining_date": "2024-04-01",
            "role": policy_config.ROLE_EMPLOYEE,
            "password": "Employee@123",
            "reporting_manager_id": mgr_ids.get("EMP001")
        },
        {
            "employee_id": "EMP006",
            "first_name": "Rachel",
            "last_name": "Green",
            "email": "rachel.green@diaas.com",
            "phone": "+1 555-0106",
            "department_id": dept_map.get("Human Resources"),
            "designation": "Talent Acquisition Specialist",
            "joining_date": "2024-02-15",
            "role": policy_config.ROLE_EMPLOYEE,
            "password": "Employee@123",
            "reporting_manager_id": mgr_ids.get("EMP002")
        },
        {
            "employee_id": "EMP007",
            "first_name": "Priya",
            "last_name": "Sharma",
            "email": "priya.sharma@diaas.com",
            "phone": "+1 555-0107",
            "department_id": dept_map.get("Product & Design"),
            "designation": "UI/UX Designer",
            "joining_date": "2024-06-01",
            "role": policy_config.ROLE_EMPLOYEE,
            "password": "Employee@123",
            "reporting_manager_id": mgr_ids.get("EMP003")
        },
        {
            "employee_id": "EMP008",
            "first_name": "James",
            "last_name": "Wilson",
            "email": "james.wilson@diaas.com",
            "phone": "+1 555-0108",
            "department_id": dept_map.get("Finance & Accounts"),
            "designation": "Financial Analyst",
            "joining_date": "2024-03-20",
            "role": policy_config.ROLE_EMPLOYEE,
            "password": "Employee@123",
            "reporting_manager_id": None
        },
        {
            "employee_id": "EMP009",
            "first_name": "Alex",
            "last_name": "Contractor",
            "email": "alex.contractor@diaas.com",
            "phone": "+1 555-0109",
            "department_id": dept_map.get("Engineering"),
            "designation": "Contract Software Engineer",
            "joining_date": "2024-05-01",
            "role": policy_config.ROLE_EMPLOYEE,
            "password": "Contractor@123",
            "reporting_manager_id": mgr_ids.get("EMP001"),
            "employee_category": "Contractor"
        }
    ]

    for s in staff:
        ok, emp_id, msg = create_employee(s, admin_user)
        if ok:
            print(f"Created staff {s['first_name']} {s['last_name']} (ID: {emp_id})")

    print("Organization seed completed successfully!")

if __name__ == "__main__":
    seed_sample_organization()
