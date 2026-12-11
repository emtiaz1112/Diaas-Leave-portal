"""
Generate high-resolution diagrams, workflows, and UI visualizations for the
Diaas Leave Management System Project Report (.docx).
"""

import os
import shutil
from pathlib import Path
import matplotlib
os.environ["MPLCONFIGDIR"] = "d:/Leave_Management/.mpl_cache"
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from PIL import Image

ASSETS_DIR = Path("d:/Leave_Management/report_assets")
ASSETS_DIR.mkdir(parents=True, exist_ok=True)

# Copy uploaded screenshot into report assets
USER_SCREENSHOT = Path("C:/Users/emtia/.gemini/antigravity/brain/652fc371-cc94-464f-8194-22c1e72d1974/.user_uploaded/media_1794599551584_6c898f41.png")
if USER_SCREENSHOT.exists():
    shutil.copy(USER_SCREENSHOT, ASSETS_DIR / "login_screenshot.png")
    print("Copied user login screenshot successfully.")

# Palette
C_PRIMARY = "#1E3A5F"
C_BLUE = "#1E88E5"
C_TEAL = "#26C6DA"
C_LIGHT_BG = "#F8FBFD"
C_CARD_BG = "#FFFFFF"
C_BORDER = "#B0BEC5"
C_GREEN = "#2E7D32"
C_AMBER = "#E65100"
C_TEXT = "#212529"
C_MUTED = "#546E7A"


# ─────────────────────────────────────────────────────────────────────────────
# 1. SYSTEM ARCHITECTURE DIAGRAM (3-Tier Layered Architecture)
# ─────────────────────────────────────────────────────────────────────────────
def draw_architecture():
    fig, ax = plt.subplots(figsize=(11, 7), dpi=220)
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 7)
    ax.axis("off")

    # Title
    ax.text(5.5, 6.7, "DIAAS LEAVE MANAGEMENT SYSTEM — LAYERED ARCHITECTURE",
            ha="center", va="center", fontsize=13, fontweight="bold", color=C_PRIMARY)

    # 1. Presentation Tier
    p_box = patches.FancyBboxPatch((0.5, 4.8), 10, 1.4, boxstyle="round,pad=0.1,rounding_size=0.15",
                                   facecolor="#E3F2FD", edgecolor=C_BLUE, linewidth=1.8)
    ax.add_patch(p_box)
    ax.text(0.7, 5.95, "PRESENTATION TIER (Streamlit UI & Role-Based Navigation)",
            fontsize=10.5, fontweight="bold", color=C_PRIMARY)

    sub_modules = [
        ("Dashboard (KPIs & Cards)", 0.8, 5.0, 2.1),
        ("Apply & My Leaves", 3.1, 5.0, 2.0),
        ("Approvals & Calendar", 5.3, 5.0, 2.2),
        ("Employee Management", 7.7, 5.0, 2.6),
    ]
    for title, x, y, w in sub_modules:
        sb = patches.FancyBboxPatch((x, y), w, 0.7, boxstyle="round,pad=0.05,rounding_size=0.08",
                                   facecolor="#FFFFFF", edgecolor=C_TEAL, linewidth=1.2)
        ax.add_patch(sb)
        ax.text(x + w/2, y + 0.35, title, ha="center", va="center", fontsize=8.5, fontweight="bold", color=C_PRIMARY)

    # Arrow 1 down
    ax.annotate("", xy=(5.5, 4.3), xytext=(5.5, 4.8),
                arrowprops=dict(arrowstyle="->", color=C_BLUE, lw=2))

    # 2. Service & Business Logic Tier
    s_box = patches.FancyBboxPatch((0.5, 2.2), 10, 2.0, boxstyle="round,pad=0.1,rounding_size=0.15",
                                   facecolor="#F1F8E9", edgecolor=C_GREEN, linewidth=1.8)
    ax.add_patch(s_box)
    ax.text(0.7, 3.95, "BUSINESS LOGIC & APPLICATION SERVICES TIER",
            fontsize=10.5, fontweight="bold", color="#1B5E20")

    services = [
        ("Auth & RBAC Service\n(services/auth_service.py)", 0.8, 3.1, 2.8),
        ("Leave Lifecycle Service\n(services/leave_service.py)", 3.8, 3.1, 3.0),
        ("Approval & Balance Engine\n(services/approval_service.py)", 7.0, 3.1, 3.3),
        ("External Auth & Sync Pipeline\n(services/external_auth_service.py)", 0.8, 2.3, 3.6),
        ("Excel & Master Reports\n(services/excel_service.py)", 4.6, 2.3, 2.8),
        ("Audit & Backups\n(services/backup_service.py)", 7.6, 2.3, 2.7),
    ]
    for title, x, y, w in services:
        sb = patches.FancyBboxPatch((x, y), w, 0.65, boxstyle="round,pad=0.05,rounding_size=0.08",
                                   facecolor="#FFFFFF", edgecolor="#81C784", linewidth=1.2)
        ax.add_patch(sb)
        ax.text(x + w/2, y + 0.32, title, ha="center", va="center", fontsize=7.8, fontweight="bold", color="#1B5E20")

    # Arrow 2 down
    ax.annotate("", xy=(3.0, 1.7), xytext=(3.0, 2.2),
                arrowprops=dict(arrowstyle="->", color=C_GREEN, lw=2))
    ax.annotate("", xy=(8.0, 1.7), xytext=(8.0, 2.2),
                arrowprops=dict(arrowstyle="->", color=C_GREEN, lw=2))

    # 3. Data & Storage Tier
    d_box1 = patches.FancyBboxPatch((0.5, 0.4), 4.7, 1.25, boxstyle="round,pad=0.1,rounding_size=0.12",
                                    facecolor="#FFF3E0", edgecolor="#FF9800", linewidth=1.8)
    ax.add_patch(d_box1)
    ax.text(2.85, 1.35, "LOCAL SQLite WAL DATABASE", ha="center", fontsize=9.5, fontweight="bold", color="#E65100")
    ax.text(2.85, 0.95, "data/leave_management.db (12 Relational Tables)\nWrite-Ahead Logging · 30s Busy Timeout · Zero Deadlocks",
            ha="center", fontsize=7.5, color=C_TEXT)

    d_box2 = patches.FancyBboxPatch((5.8, 0.4), 4.7, 1.25, boxstyle="round,pad=0.1,rounding_size=0.12",
                                    facecolor="#EDE7F6", edgecolor="#7E57C2", linewidth=1.8)
    ax.add_patch(d_box2)
    ax.text(8.15, 1.35, "EXTERNAL MySQL / MariaDB (HR SSO)", ha="center", fontsize=9.5, fontweight="bold", color="#4527A0")
    ax.text(8.15, 0.95, "flexipay_db.external_users (Option A: Salted SHA-256)\nPure-Python PyMySQL · Bulk Two-Pass Sync · Suffix/Prefix Salt",
            ha="center", fontsize=7.5, color=C_TEXT)

    out_file = ASSETS_DIR / "arch_diagram.png"
    plt.tight_layout()
    plt.savefig(out_file, bbox_inches="tight")
    plt.close()
    print("Generated:", out_file)


# ─────────────────────────────────────────────────────────────────────────────
# 2. LEAVE REQUEST LIFECYCLE WORKFLOW (State Machine)
# ─────────────────────────────────────────────────────────────────────────────
def draw_leave_workflow():
    fig, ax = plt.subplots(figsize=(11, 4.5), dpi=220)
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 4.5)
    ax.axis("off")

    ax.text(5.5, 4.15, "LEAVE APPLICATION LIFECYCLE & MULTI-TIER APPROVAL WORKFLOW",
            ha="center", va="center", fontsize=12, fontweight="bold", color=C_PRIMARY)

    nodes = [
        ("Employee Submits\nLeave Request", 0.6, 2.5, 1.8, "#E3F2FD", C_BLUE),
        ("Validation &\nOverlap Check", 2.8, 2.5, 1.8, "#FFF9C4", "#FBC02D"),
        ("Pending Approval\n(Manager / Admin)", 5.0, 2.5, 2.0, "#FFE082", "#FFA000"),
        ("APPROVED\n(Balance Deducted)", 8.2, 3.1, 2.2, "#C8E6C9", C_GREEN),
        ("REJECTED\n(Remarks Stored)", 8.2, 1.7, 2.2, "#FFCDD2", "#D32F2F"),
    ]

    for label, x, y, w, bg, border in nodes:
        box = patches.FancyBboxPatch((x, y-0.45), w, 0.9, boxstyle="round,pad=0.08,rounding_size=0.1",
                                     facecolor=bg, edgecolor=border, linewidth=1.6)
        ax.add_patch(box)
        ax.text(x + w/2, y, label, ha="center", va="center", fontsize=8.2, fontweight="bold", color=C_PRIMARY)

    # Arrows
    ax.annotate("", xy=(2.8, 2.5), xytext=(2.4, 2.5), arrowprops=dict(arrowstyle="->", color=C_BLUE, lw=1.8))
    ax.annotate("", xy=(5.0, 2.5), xytext=(4.6, 2.5), arrowprops=dict(arrowstyle="->", color=C_BLUE, lw=1.8))
    ax.annotate("", xy=(8.2, 3.1), xytext=(7.0, 2.7), arrowprops=dict(arrowstyle="->", color=C_GREEN, lw=1.8))
    ax.annotate("", xy=(8.2, 1.7), xytext=(7.0, 2.3), arrowprops=dict(arrowstyle="->", color="#D32F2F", lw=1.8))

    # Cancellation loop
    cancel_box = patches.FancyBboxPatch((5.0, 0.4), 2.2, 0.8, boxstyle="round,pad=0.08,rounding_size=0.1",
                                        facecolor="#EDE7F6", edgecolor="#7E57C2", linewidth=1.5)
    ax.add_patch(cancel_box)
    ax.text(6.1, 0.8, "Cancellation Requested\n& Balance Restored", ha="center", va="center",
            fontsize=8.0, fontweight="bold", color="#4527A0")

    # Connect Approved -> Cancelled
    ax.annotate("", xy=(7.2, 0.8), xytext=(9.3, 2.65), arrowprops=dict(arrowstyle="->", color="#7E57C2", lw=1.5, ls="--"))
    ax.text(8.5, 1.4, "Cancel Request", fontsize=7.2, color="#7E57C2", style="italic")

    out_file = ASSETS_DIR / "leave_workflow.png"
    plt.tight_layout()
    plt.savefig(out_file, bbox_inches="tight")
    plt.close()
    print("Generated:", out_file)


# ─────────────────────────────────────────────────────────────────────────────
# 3. DUAL AUTHENTICATION DECISION PIPELINE (External MySQL vs Local SQLite)
# ─────────────────────────────────────────────────────────────────────────────
def draw_dual_auth():
    fig, ax = plt.subplots(figsize=(11, 5.2), dpi=220)
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 5.2)
    ax.axis("off")

    ax.text(5.5, 4.85, "DUAL AUTHENTICATION & SINGLE SIGN-ON (SSO) PIPELINE",
            ha="center", va="center", fontsize=12, fontweight="bold", color=C_PRIMARY)

    # 1. Login Trigger
    b0 = patches.FancyBboxPatch((0.4, 2.1), 1.8, 1.0, boxstyle="round,pad=0.08,rounding_size=0.1",
                                facecolor="#E3F2FD", edgecolor=C_BLUE, linewidth=1.6)
    ax.add_patch(b0)
    ax.text(1.3, 2.6, "User Enters\nUsername & Password", ha="center", va="center", fontsize=8.0, fontweight="bold", color=C_PRIMARY)

    # 2. Decision: External Enabled?
    d1 = patches.Polygon([[3.4, 2.6], [4.3, 3.4], [5.2, 2.6], [4.3, 1.8]], closed=True,
                         facecolor="#FFF9C4", edgecolor="#FBC02D", linewidth=1.6)
    ax.add_patch(d1)
    ax.text(4.3, 2.6, "External\nAuth\nEnabled?", ha="center", va="center", fontsize=7.5, fontweight="bold", color="#F57F17")

    # Arrow b0 -> d1
    ax.annotate("", xy=(3.4, 2.6), xytext=(2.2, 2.6), arrowprops=dict(arrowstyle="->", color=C_BLUE, lw=1.8))

    # Path YES (Up) -> External MySQL
    ax.annotate("", xy=(6.0, 3.8), xytext=(4.3, 3.4), arrowprops=dict(arrowstyle="->", color=C_GREEN, lw=1.6))
    ax.text(4.9, 3.7, "YES", fontsize=8.0, fontweight="bold", color=C_GREEN)

    b_ext = patches.FancyBboxPatch((6.0, 3.2), 2.4, 1.2, boxstyle="round,pad=0.08,rounding_size=0.1",
                                   facecolor="#E8F5E9", edgecolor=C_GREEN, linewidth=1.6)
    ax.add_patch(b_ext)
    ax.text(7.2, 3.8, "Query MySQL (flexipay_db)\nVerify Salted SHA-256", ha="center", va="center",
            fontsize=8.0, fontweight="bold", color=C_GREEN)
    ax.text(7.2, 3.45, "SHA2(CONCAT(salt, pass), 256)", ha="center", va="center", fontsize=7.2, style="italic", color="#2E7D32")

    # External Success -> Sync & Login
    b_success = patches.FancyBboxPatch((9.0, 3.3), 1.7, 1.0, boxstyle="round,pad=0.08,rounding_size=0.1",
                                       facecolor="#C8E6C9", edgecolor="#388E3C", linewidth=1.8)
    ax.add_patch(b_success)
    ax.text(9.85, 3.8, "LOGIN SUCCESS\n(External SSO)", ha="center", va="center", fontsize=8.0, fontweight="bold", color="#1B5E20")

    ax.annotate("", xy=(9.0, 3.8), xytext=(8.4, 3.8), arrowprops=dict(arrowstyle="->", color=C_GREEN, lw=1.8))
    ax.text(8.5, 4.0, "Match", fontsize=7.5, fontweight="bold", color=C_GREEN)

    # Path NO or Fallback -> Local SQLite
    ax.annotate("", xy=(6.0, 1.4), xytext=(4.3, 1.8), arrowprops=dict(arrowstyle="->", color="#C2185B", lw=1.6))
    ax.text(4.7, 1.4, "NO / Fallback", fontsize=7.5, fontweight="bold", color="#C2185B")

    b_loc = patches.FancyBboxPatch((6.0, 0.8), 2.4, 1.2, boxstyle="round,pad=0.08,rounding_size=0.1",
                                   facecolor="#FCE4EC", edgecolor="#C2185B", linewidth=1.6)
    ax.add_patch(b_loc)
    ax.text(7.2, 1.4, "Query SQLite (Local DB)\nVerify bcrypt Hash", ha="center", va="center",
            fontsize=8.0, fontweight="bold", color="#880E4F")
    ax.text(7.2, 1.05, "Brute-force check: 5 tries -> 15m lock", ha="center", va="center", fontsize=7.0, color="#880E4F")

    # Local Success
    b_loc_ok = patches.FancyBboxPatch((9.0, 0.9), 1.7, 1.0, boxstyle="round,pad=0.08,rounding_size=0.1",
                                      facecolor="#F8BBD0", edgecolor="#880E4F", linewidth=1.8)
    ax.add_patch(b_loc_ok)
    ax.text(9.85, 1.4, "LOGIN SUCCESS\n(Local Admin/Staff)", ha="center", va="center", fontsize=8.0, fontweight="bold", color="#880E4F")

    ax.annotate("", xy=(9.0, 1.4), xytext=(8.4, 1.4), arrowprops=dict(arrowstyle="->", color="#C2185B", lw=1.8))
    ax.text(8.5, 1.6, "Match", fontsize=7.5, fontweight="bold", color="#C2185B")

    # External failure fallback arrow
    ax.annotate("", xy=(7.2, 2.0), xytext=(7.2, 3.2), arrowprops=dict(arrowstyle="->", color="#E65100", lw=1.4, ls="--"))
    ax.text(7.3, 2.6, "User not in MySQL\nor Host offline", fontsize=7.0, color="#E65100", style="italic")

    out_file = ASSETS_DIR / "dual_auth_flow.png"
    plt.tight_layout()
    plt.savefig(out_file, bbox_inches="tight")
    plt.close()
    print("Generated:", out_file)


# ─────────────────────────────────────────────────────────────────────────────
# 4. TWO-PASS DIRECTORY SYNC WORKFLOW
# ─────────────────────────────────────────────────────────────────────────────
def draw_two_pass_sync():
    fig, ax = plt.subplots(figsize=(11, 4.2), dpi=220)
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 4.2)
    ax.axis("off")

    ax.text(5.5, 3.9, "TWO-PASS BULK DIRECTORY SYNCHRONIZATION WORKFLOW",
            ha="center", va="center", fontsize=12, fontweight="bold", color=C_PRIMARY)

    steps = [
        ("Step 0: Pre-Backup\nAuto snapshot taken to\nbackups/pre_sync_*.db", 0.5, 1.8, 2.1, "#FFF3E0", "#FF9800"),
        ("Pass 1: Profiles & Accounts\nInsert/Update Employees,\nUsers, Departments & Leave Quotas", 3.0, 1.8, 2.8, "#E3F2FD", C_BLUE),
        ("Pass 2: Hierarchy Linking\nResolve reporting_manager\nby email/emp_code foreign keys", 6.2, 1.8, 2.6, "#E8F5E9", C_GREEN),
        ("Audit & Completion\nRecord immutable log\nBULK_EXTERNAL_USER_SYNC", 9.1, 1.8, 1.6, "#EDE7F6", "#7E57C2"),
    ]

    for label, x, y, w, bg, border in steps:
        box = patches.FancyBboxPatch((x, y-0.6), w, 1.2, boxstyle="round,pad=0.08,rounding_size=0.1",
                                     facecolor=bg, edgecolor=border, linewidth=1.6)
        ax.add_patch(box)
        ax.text(x + w/2, y, label, ha="center", va="center", fontsize=7.8, fontweight="bold", color=C_PRIMARY)

    ax.annotate("", xy=(3.0, 1.8), xytext=(2.6, 1.8), arrowprops=dict(arrowstyle="->", color=C_BLUE, lw=1.8))
    ax.annotate("", xy=(6.2, 1.8), xytext=(5.8, 1.8), arrowprops=dict(arrowstyle="->", color=C_BLUE, lw=1.8))
    ax.annotate("", xy=(9.1, 1.8), xytext=(8.8, 1.8), arrowprops=dict(arrowstyle="->", color=C_BLUE, lw=1.8))

    # Notes under
    ax.text(5.5, 0.45, "Solves circular foreign key deadlocks: Pass 1 guarantees all employee rows exist before Pass 2 links managers.",
            ha="center", fontsize=8.2, style="italic", color=C_MUTED)

    out_file = ASSETS_DIR / "two_pass_sync_flow.png"
    plt.tight_layout()
    plt.savefig(out_file, bbox_inches="tight")
    plt.close()
    print("Generated:", out_file)


# ─────────────────────────────────────────────────────────────────────────────
# 5. ENTITY-RELATIONSHIP MAP (12 Tables)
# ─────────────────────────────────────────────────────────────────────────────
def draw_erd():
    fig, ax = plt.subplots(figsize=(11, 7.5), dpi=220)
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 7.5)
    ax.axis("off")

    ax.text(5.5, 7.15, "DIAAS LEAVE MANAGEMENT SYSTEM — ENTITY-RELATIONSHIP DIAGRAM (12 TABLES)",
            ha="center", va="center", fontsize=12, fontweight="bold", color=C_PRIMARY)

    # Core tables
    tables = [
        ("users\n• id (PK)\n• employee_id (FK)\n• username, email\n• password_hash\n• role, is_active", 0.6, 4.8, 2.0, 1.8, "#E3F2FD", C_BLUE),
        ("employees\n• id (PK)\n• employee_id (code)\n• department_id (FK)\n• reporting_manager_id (FK)\n• first_name, last_name\n• account_status", 3.2, 4.8, 2.4, 1.8, "#E8F5E9", C_GREEN),
        ("departments\n• id (PK)\n• name (code/text)\n• description\n• created_at", 6.2, 5.2, 1.9, 1.4, "#F3E5F5", "#8E24AA"),
        ("leave_types\n• id (PK)\n• code (CL, SL, EL)\n• name\n• default_days\n• is_active", 8.6, 5.2, 1.9, 1.4, "#FFF3E0", "#FB8C00"),

        ("leave_applications\n• id (PK)\n• employee_id (FK)\n• leave_type_id (FK)\n• start_date, end_date\n• total_days, status\n• reason", 3.2, 2.3, 2.4, 1.9, "#FFF9C4", "#FDD835"),
        ("leave_balances\n• id (PK)\n• employee_id (FK)\n• leave_type_id (FK)\n• financial_year\n• annual_allocation\n• used_paid_days", 6.2, 2.3, 2.0, 1.9, "#E0F2F1", "#00897B"),
        ("approval_history\n• id (PK)\n• application_id (FK)\n• approver_user_id (FK)\n• action, remarks\n• created_at", 0.6, 2.3, 2.0, 1.9, "#FFEBEE", "#E53935"),

        ("leave_adjustments\n• id (PK)\n• employee_id (FK)\n• leave_type_id (FK)\n• adjustment_days\n• reason", 8.6, 2.3, 1.9, 1.9, "#ECEFF1", "#607D8B"),

        ("audit_logs\n• id (PK)\n• user_id (FK), username\n• action, entity_type\n• ip_address, created_at", 0.6, 0.4, 2.3, 1.3, "#F5F5F5", "#9E9E9E"),
        ("notifications\n• id (PK)\n• recipient_user_id (FK)\n• title, message, is_read\n• created_at", 3.3, 0.4, 2.2, 1.3, "#F5F5F5", "#9E9E9E"),
        ("public_holidays\n• id (PK)\n• holiday_date, name\n• is_recurring", 6.0, 0.4, 2.1, 1.3, "#F5F5F5", "#9E9E9E"),
        ("system_settings\n• key (PK)\n• value, description\n• updated_at", 8.5, 0.4, 2.0, 1.3, "#F5F5F5", "#9E9E9E"),
    ]

    for label, x, y, w, h, bg, border in tables:
        box = patches.FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.06,rounding_size=0.08",
                                     facecolor=bg, edgecolor=border, linewidth=1.5)
        ax.add_patch(box)
        ax.text(x + 0.1, y + h - 0.25, label.split("\n")[0], fontsize=8.5, fontweight="bold", color=C_PRIMARY)
        ax.text(x + 0.1, y + (h - 0.4)/2, "\n".join(label.split("\n")[1:]), fontsize=7.0, color=C_TEXT)

    # Relationship connectors
    ax.annotate("", xy=(3.2, 5.7), xytext=(2.6, 5.7), arrowprops=dict(arrowstyle="<->", color=C_PRIMARY, lw=1.2))
    ax.annotate("", xy=(5.6, 5.7), xytext=(6.2, 5.7), arrowprops=dict(arrowstyle="<->", color=C_PRIMARY, lw=1.2))
    ax.annotate("", xy=(4.4, 4.8), xytext=(4.4, 4.2), arrowprops=dict(arrowstyle="<->", color=C_PRIMARY, lw=1.2))
    ax.annotate("", xy=(5.6, 3.2), xytext=(6.2, 3.2), arrowprops=dict(arrowstyle="<->", color=C_PRIMARY, lw=1.2))
    ax.annotate("", xy=(2.6, 3.2), xytext=(3.2, 3.2), arrowprops=dict(arrowstyle="<->", color=C_PRIMARY, lw=1.2))
    ax.annotate("", xy=(8.2, 3.2), xytext=(8.6, 3.2), arrowprops=dict(arrowstyle="<->", color=C_PRIMARY, lw=1.2))

    out_file = ASSETS_DIR / "erd_diagram.png"
    plt.tight_layout()
    plt.savefig(out_file, bbox_inches="tight")
    plt.close()
    print("Generated:", out_file)


# ─────────────────────────────────────────────────────────────────────────────
# 6. EMPLOYEE DASHBOARD UI MOCKUP (Devansh Subramanian)
# ─────────────────────────────────────────────────────────────────────────────
def draw_employee_dashboard():
    fig, ax = plt.subplots(figsize=(11, 6.5), dpi=220)
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 6.5)
    ax.axis("off")

    # App Header
    h_box = patches.Rectangle((0, 5.8), 11, 0.7, facecolor=C_PRIMARY, edgecolor="none")
    ax.add_patch(h_box)
    ax.text(0.5, 6.15, "Diaas Leave Management  |  Employee Portal", fontsize=11, fontweight="bold", color="#FFFFFF")
    ax.text(10.5, 6.15, "User: Devansh Subramanian (Collections Specialist)  |  Sign Out", ha="right", fontsize=8.5, color="#E0E0E0")

    # Sidebar representation
    sb = patches.Rectangle((0, 0), 2.2, 5.8, facecolor="#F0F4F8", edgecolor="#CFD8DC")
    ax.add_patch(sb)
    sidebar_items = ["> Dashboard", "Apply Leave", "My Leave History", "Leave Calendar", "Notifications (2)"]
    for i, it in enumerate(sidebar_items):
        bg = "#E3F2FD" if i == 0 else "#FFFFFF"
        b = patches.Rectangle((0.15, 5.1 - i*0.65), 1.9, 0.5, facecolor=bg, edgecolor="#90CAF9", linewidth=0.8)
        ax.add_patch(b)
        ax.text(0.3, 5.35 - i*0.65, it, fontsize=8.2, fontweight="bold" if i == 0 else "normal", color=C_PRIMARY)

    # Greeting card
    g_card = patches.FancyBboxPatch((2.5, 4.8), 8.1, 0.8, boxstyle="round,pad=0.08,rounding_size=0.1",
                                    facecolor="#E8F5E9", edgecolor=C_GREEN, linewidth=1.2)
    ax.add_patch(g_card)
    ax.text(2.8, 5.3, "Welcome back, Devansh!", fontsize=11, fontweight="bold", color="#1B5E20")
    ax.text(2.8, 4.98, "Department: Customer Operations  ·  Reporting Manager: David Wilson (david.wilson@flexipay.com)  ·  Status: Active",
            fontsize=8.0, color="#2E7D32")

    # Leave Quota Cards
    quotas = [
        ("Casual Leave (CL)", "10.0", "12.0 Total · 2.0 Used", "#1E88E5", "#E3F2FD"),
        ("Sick Leave (SL)", "10.0", "10.0 Total · 0.0 Used", "#43A047", "#E8F5E9"),
        ("Earned Leave (EL)", "15.0", "15.0 Total · 0.0 Used", "#FB8C00", "#FFF3E0"),
        ("Leave Without Pay", "0.0", "Non-paid absences", "#757575", "#F5F5F5"),
    ]
    for i, (title, rem, sub, border, bg) in enumerate(quotas):
        x = 2.5 + i * 2.05
        q_card = patches.FancyBboxPatch((x, 3.2), 1.95, 1.4, boxstyle="round,pad=0.08,rounding_size=0.1",
                                        facecolor=bg, edgecolor=border, linewidth=1.5)
        ax.add_patch(q_card)
        ax.text(x + 0.97, 4.25, title, ha="center", fontsize=8.0, fontweight="bold", color=C_PRIMARY)
        ax.text(x + 0.97, 3.75, rem, ha="center", fontsize=20, fontweight="bold", color=border)
        ax.text(x + 0.97, 3.38, sub, ha="center", fontsize=6.8, color=C_MUTED)

    # Recent Leave Table
    t_box = patches.FancyBboxPatch((2.5, 0.4), 8.1, 2.6, boxstyle="round,pad=0.08,rounding_size=0.1",
                                   facecolor="#FFFFFF", edgecolor="#CFD8DC", linewidth=1.2)
    ax.add_patch(t_box)
    ax.text(2.8, 2.7, "Recent Leave Applications", fontsize=9.5, fontweight="bold", color=C_PRIMARY)

    headers = ["Type", "Dates", "Days", "Reason", "Status", "Manager Decision"]
    hx = [2.8, 3.8, 5.4, 6.2, 7.8, 9.2]
    for j, h in enumerate(headers):
        ax.text(hx[j], 2.4, h, fontsize=7.8, fontweight="bold", color=C_MUTED)

    # Rows
    rows = [
        ("Casual Leave", "Nov 20 - Nov 21, 2026", "2.0", "Personal trip", "APPROVED", "Approved by David Wilson"),
        ("Sick Leave", "Oct 12 - Oct 12, 2026", "1.0", "Fever/Medical", "APPROVED", "Approved by David Wilson"),
        ("Casual Leave", "Dec 24 - Dec 26, 2026", "3.0", "Year-end vacation", "PENDING", "Awaiting review"),
    ]
    for i, r in enumerate(rows):
        y = 1.95 - i * 0.45
        status_color = C_GREEN if r[4] == "APPROVED" else "#F57F17"
        for j, val in enumerate(r):
            col = status_color if j == 4 else C_TEXT
            weight = "bold" if j in (0, 4) else "normal"
            ax.text(hx[j], y, val, fontsize=7.5, color=col, fontweight=weight)

    out_file = ASSETS_DIR / "dashboard_mockup.png"
    plt.tight_layout()
    plt.savefig(out_file, bbox_inches="tight")
    plt.close()
    print("Generated:", out_file)


# ─────────────────────────────────────────────────────────────────────────────
# 7. MANAGER APPROVAL PANEL MOCKUP (David Wilson)
# ─────────────────────────────────────────────────────────────────────────────
def draw_manager_approval():
    fig, ax = plt.subplots(figsize=(11, 5.5), dpi=220)
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 5.5)
    ax.axis("off")

    # Header
    h_box = patches.Rectangle((0, 4.8), 11, 0.7, facecolor=C_PRIMARY, edgecolor="none")
    ax.add_patch(h_box)
    ax.text(0.5, 5.15, "Diaas Leave Management  |  Manager Console", fontsize=11, fontweight="bold", color="#FFFFFF")
    ax.text(10.5, 5.15, "User: David Wilson (Operations Manager)  |  Role: Manager", ha="right", fontsize=8.5, color="#E0E0E0")

    # Sub banner
    ax.text(0.6, 4.3, "Pending Leave Approvals (Direct Subordinates)", fontsize=11, fontweight="bold", color=C_PRIMARY)
    ax.text(0.6, 4.0, "Review, approve, or reject leave applications submitted by your team.", fontsize=8.0, color=C_MUTED)

    # Request card
    req_box = patches.FancyBboxPatch((0.6, 1.2), 9.8, 2.5, boxstyle="round,pad=0.08,rounding_size=0.1",
                                     facecolor="#FFFFFF", edgecolor="#FFA000", linewidth=1.5)
    ax.add_patch(req_box)

    # Applicant details
    ax.text(0.9, 3.25, "Applicant: Devansh Subramanian  (EMP0007)", fontsize=10, fontweight="bold", color=C_PRIMARY)
    ax.text(0.9, 2.9, "Department: Customer Operations  ·  Designation: Collections Specialist  ·  Email: devansh.subramanian@flexipay.com",
            fontsize=8.0, color=C_MUTED)

    details = [
        ("Leave Type:", "Casual Leave (CL)"),
        ("Dates:", "Dec 24, 2026 → Dec 26, 2026 (3 working days)"),
        ("Current Balance:", "10.0 Days Remaining"),
        ("Reason for Leave:", "Attending family function out of town"),
    ]
    for i, (k, v) in enumerate(details):
        y = 2.45 - i * 0.32
        ax.text(0.9, y, k, fontsize=8.0, fontweight="bold", color=C_PRIMARY)
        ax.text(2.6, y, v, fontsize=8.0, color=C_TEXT)

    # Action buttons
    btn_approve = patches.FancyBboxPatch((7.6, 1.5), 1.3, 0.55, boxstyle="round,pad=0.05,rounding_size=0.08",
                                         facecolor=C_GREEN, edgecolor="none")
    ax.add_patch(btn_approve)
    ax.text(8.25, 1.77, "✔ APPROVE", ha="center", va="center", fontsize=8.2, fontweight="bold", color="#FFFFFF")

    btn_reject = patches.FancyBboxPatch((9.0, 1.5), 1.2, 0.55, boxstyle="round,pad=0.05,rounding_size=0.08",
                                        facecolor="#D32F2F", edgecolor="none")
    ax.add_patch(btn_reject)
    ax.text(9.6, 1.77, "✖ REJECT", ha="center", va="center", fontsize=8.2, fontweight="bold", color="#FFFFFF")

    # Remarks input representation
    ax.text(0.9, 0.65, "Manager Remarks (optional for approve, mandatory for reject):", fontsize=7.8, fontweight="bold", color=C_PRIMARY)
    rmk_box = patches.FancyBboxPatch((0.9, 0.2), 9.2, 0.38, boxstyle="round,pad=0.05,rounding_size=0.06",
                                     facecolor="#FAFAFA", edgecolor="#CFD8DC")
    ax.add_patch(rmk_box)
    ax.text(1.1, 0.39, "Approved. Have a great vacation!", fontsize=7.8, color="#455A64", style="italic")

    out_file = ASSETS_DIR / "manager_approval_mockup.png"
    plt.tight_layout()
    plt.savefig(out_file, bbox_inches="tight")
    plt.close()
    print("Generated:", out_file)


# ─────────────────────────────────────────────────────────────────────────────
# 8. EXTERNAL DB AUTH SETTINGS PANEL MOCKUP
# ─────────────────────────────────────────────────────────────────────────────
def draw_settings_panel():
    fig, ax = plt.subplots(figsize=(11, 6.2), dpi=220)
    ax.set_xlim(0, 11)
    ax.set_ylim(0, 6.2)
    ax.axis("off")

    ax.text(5.5, 5.85, "SYSTEM SETTINGS — EXTERNAL DATABASE AUTHENTICATION TAB",
            ha="center", va="center", fontsize=11.5, fontweight="bold", color=C_PRIMARY)

    # Main Card
    card = patches.FancyBboxPatch((0.5, 0.4), 10, 5.2, boxstyle="round,pad=0.08,rounding_size=0.12",
                                  facecolor="#FFFFFF", edgecolor="#90CAF9", linewidth=1.5)
    ax.add_patch(card)

    # Toggle
    tog = patches.FancyBboxPatch((0.9, 4.9), 4.0, 0.45, boxstyle="round,pad=0.05,rounding_size=0.08",
                                 facecolor="#E8F5E9", edgecolor=C_GREEN, linewidth=1.2)
    ax.add_patch(tog)
    ax.text(1.1, 5.12, "[X] Enable External Database Authentication", fontsize=8.8, fontweight="bold", color=C_GREEN)

    # Grid of inputs
    fields = [
        ("Database Host", "localhost", 0.9, 4.1, 2.8),
        ("Database Port", "3306", 4.0, 4.1, 1.5),
        ("Database Name", "flexipay_db", 5.8, 4.1, 2.2),
        ("Database User", "root", 8.3, 4.1, 1.8),

        ("User Table Name", "external_users", 0.9, 3.2, 2.8),
        ("Username Column", "email", 4.0, 3.2, 2.0),
        ("Password Column", "password_hash", 6.3, 3.2, 2.0),
        ("Salt Column", "salt", 8.6, 3.2, 1.5),

        ("Hash Algorithm", "sha256", 0.9, 2.3, 2.0),
        ("Salt Placement", "prefix (salt + password)", 3.2, 2.3, 3.5),
        ("Manager Column", "reporting_manager", 7.0, 2.3, 3.1),

        ("Phone Column", "phone", 0.9, 1.4, 2.0),
        ("Designation Column", "designation", 3.2, 1.4, 2.2),
        ("Joining Date Column", "joining_date", 5.7, 1.4, 2.2),
        ("Status Column", "status", 8.2, 1.4, 1.9),
    ]

    for label, val, x, y, w in fields:
        ax.text(x, y + 0.42, label, fontsize=7.2, fontweight="bold", color=C_MUTED)
        b = patches.FancyBboxPatch((x, y), w, 0.35, boxstyle="round,pad=0.04,rounding_size=0.05",
                                   facecolor="#F7FAFE", edgecolor="#CFD8DC")
        ax.add_patch(b)
        ax.text(x + 0.1, y + 0.17, val, fontsize=7.5, fontweight="bold", color=C_PRIMARY)

    # Action buttons
    btn_test = patches.FancyBboxPatch((0.9, 0.6), 4.3, 0.5, boxstyle="round,pad=0.05,rounding_size=0.08",
                                      facecolor="#E3F2FD", edgecolor=C_BLUE, linewidth=1.2)
    ax.add_patch(btn_test)
    ax.text(3.05, 0.85, "Test External DB Connection", ha="center", va="center", fontsize=8.2, fontweight="bold", color=C_BLUE)

    btn_sync = patches.FancyBboxPatch((5.8, 0.6), 4.3, 0.5, boxstyle="round,pad=0.05,rounding_size=0.08",
                                      facecolor=C_BLUE, edgecolor="none")
    ax.add_patch(btn_sync)
    ax.text(7.95, 0.85, "Sync All Users from External DB Now", ha="center", va="center", fontsize=8.2, fontweight="bold", color="#FFFFFF")

    out_file = ASSETS_DIR / "external_db_ui_mockup.png"
    plt.tight_layout()
    plt.savefig(out_file, bbox_inches="tight")
    plt.close()
    print("Generated:", out_file)


# Run all generators
if __name__ == "__main__":
    print("Generating report assets...")
    draw_architecture()
    draw_leave_workflow()
    draw_dual_auth()
    draw_two_pass_sync()
    draw_erd()
    draw_employee_dashboard()
    draw_manager_approval()
    draw_settings_panel()
    print("✅ All assets generated successfully in:", ASSETS_DIR)
