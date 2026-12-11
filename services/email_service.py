"""
Diaas Leave Management - Email Notification Service
Provides transactional email notifications for leave events, escalations,
and reminders with SMTP delivery, templating, and audit logging.
"""

import os
import html as html_lib
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple
from database.connection import get_db_connection, execute_query
from config import logger


EMAIL_TEMPLATE_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    "LEAVE_APPLICATION_SUBMITTED": {
        "label": "Successful Leave Application (Manager / HR / Admin)",
        "description": "Sent to Reporting Manager, HR, and Administrators when an employee submits a leave application.",
        "placeholders": [
            "{application_no}", "{applicant_name}", "{applicant_code}",
            "{recipient_name}", "{role_title}", "{leave_type}", "{leave_source}",
            "{start_date}", "{end_date}", "{duration}", "{reason}", "{portal_url}"
        ],
        "default_subject": "New Leave Application: {application_no} - {applicant_name} ({leave_type})",
        "default_headline": "New Leave Request Submitted by {applicant_name}",
        "default_badge": "LEAVE APPLICATION",
        "default_body": (
            "A new leave application {application_no} has been submitted by {applicant_name} "
            "and is currently pending review.\n\n"
            "Please review the application details below and log in to the Diaas portal to approve or reject the request."
        ),
    },
    "APPROVER_REMINDER_2_DAYS": {
        "label": "Approver Reminder (Pending Leave Escalation)",
        "description": "Automated follow-back reminder sent to approvers prior to leave start date if still pending.",
        "placeholders": [
            "{application_no}", "{applicant_name}", "{applicant_code}", "{approver_name}",
            "{leave_type}", "{start_date}", "{end_date}", "{total_days}", "{reason}", "{portal_url}"
        ],
        "default_subject": "URGENT REMINDER: Pending Leave Approval for {applicant_name} (Starts in 2 Days - {start_date})",
        "default_headline": "Action Required: Unapproved Leave Starting in 2 Days ({start_date})",
        "default_badge": "2-DAY ESCALATION REMINDER",
        "default_body": (
            "This is an automated escalation reminder regarding leave application {application_no} "
            "for {applicant_name} ({applicant_code}).\n\n"
            "The requested leave is scheduled to begin in 2 days ({start_date}) and is still in Pending status.\n\n"
            "Please take immediate action to approve or reject this request to ensure team continuity and notify the employee."
        ),
    },
    "REQUESTEE_REMINDER_1_DAY": {
        "label": "Employee Reminder (Upcoming Leave Handover)",
        "description": "Friendly reminder sent to employees prior to their approved leave start date.",
        "placeholders": [
            "{application_no}", "{employee_name}", "{start_date}", "{manager_name}", "{portal_url}"
        ],
        "default_subject": "Upcoming Leave Reminder: Please Contact Your Manager Before Tomorrow ({start_date})",
        "default_headline": "Leave Starting Tomorrow: Connect with {manager_name}",
        "default_badge": "1-DAY HANDOVER REMINDER",
        "default_body": (
            "This is a friendly reminder that your approved leave ({application_no}) is scheduled to begin tomorrow, {start_date}.\n\n"
            "As per Diaas organizational policy, please make sure to contact your manager ({manager_name}) today "
            "to hand over pending tasks, update out-of-office status, and confirm work coverage.\n\n"
            "We wish you a restful time off!"
        ),
    },
    "LEAVE_APPROVED": {
        "label": "Leave Application Approved",
        "description": "Sent to the employee when their leave application is approved.",
        "placeholders": [
            "{application_no}", "{employee_name}", "{leave_type}",
            "{start_date}", "{end_date}", "{total_days}", "{approver_name}", "{comments}", "{portal_url}"
        ],
        "default_subject": "Leave Approved: {application_no} ({start_date} to {end_date})",
        "default_headline": "Your Leave Application Has Been Approved",
        "default_badge": "LEAVE APPROVED",
        "default_body": (
            "Good news! Your leave application {application_no} ({leave_type}) from {start_date} to {end_date} "
            "({total_days} working day(s)) has been approved by {approver_name}.\n\n"
            "Remarks: {comments}"
        ),
    },
    "LEAVE_REJECTED": {
        "label": "Leave Application Rejected",
        "description": "Sent to the employee when their leave application is rejected.",
        "placeholders": [
            "{application_no}", "{employee_name}", "{leave_type}",
            "{start_date}", "{end_date}", "{total_days}", "{approver_name}", "{comments}", "{portal_url}"
        ],
        "default_subject": "Leave Update: {application_no} Was Not Approved",
        "default_headline": "Leave Application Update ({application_no})",
        "default_badge": "LEAVE REJECTED",
        "default_body": (
            "Your leave application {application_no} ({leave_type}) from {start_date} to {end_date} "
            "was not approved by {approver_name}.\n\n"
            "Reason: {comments}\n\n"
            "Please contact your reporting manager or HR if you have any questions."
        ),
    },
    "TEST_EMAIL": {
        "label": "SMTP Test Notification",
        "description": "Sample email dispatched from System Settings to verify SMTP connectivity.",
        "placeholders": ["{recipient_name}", "{portal_url}"],
        "default_subject": "Diaas Leave Management - SMTP Mail Server Test Notification",
        "default_headline": "SMTP Server Configuration Verified",
        "default_badge": "SMTP DIAGNOSTIC TEST",
        "default_body": (
            "This is an automated sample test email sent from your Diaas Leave Management installation.\n\n"
            "Your transactional SMTP email configuration is active and functional. When employees apply for leave, "
            "approvers make decisions, or reminders trigger, emails will be delivered automatically using these settings."
        ),
    },
}


class _SafeFormatDict(dict):
    """Preserve unknown {placeholder} tokens instead of raising KeyError."""
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def _render_template_text(template_str: str, context: Dict[str, Any]) -> str:
    """Safely interpolate template placeholders with context values."""
    if not template_str:
        return ""
    safe_ctx = _SafeFormatDict({k: ("" if v is None else str(v)) for k, v in context.items()})
    return template_str.format_map(safe_ctx)


def _body_to_html_paragraphs(body_text: str) -> List[str]:
    """Convert plain-text template body (blank-line separated) into escaped HTML paragraphs."""
    blocks = [b.strip() for b in body_text.split("\n\n") if b.strip()]
    return [html_lib.escape(b).replace("\n", "<br>") for b in blocks]


def get_email_template(template_type: str) -> Dict[str, str]:
    """Load an email template from system_settings, falling back to built-in defaults."""
    defn = EMAIL_TEMPLATE_DEFINITIONS.get(template_type, {})
    prefix = f"email_template_{template_type.lower()}"
    return {
        "subject": get_email_setting(f"{prefix}_subject", defn.get("default_subject", "")),
        "headline": get_email_setting(f"{prefix}_headline", defn.get("default_headline", "")),
        "badge": get_email_setting(f"{prefix}_badge", defn.get("default_badge", "NOTIFICATION")),
        "body": get_email_setting(f"{prefix}_body", defn.get("default_body", "")),
    }


def save_email_template(
    template_type: str,
    subject: str,
    headline: str,
    badge: str,
    body: str,
    current_user: Dict[str, Any]
) -> Tuple[bool, str]:
    """Persist custom email template fields into system_settings."""
    if template_type not in EMAIL_TEMPLATE_DEFINITIONS:
        return False, f"Unknown email template type: {template_type}"
    if not subject.strip() or not body.strip():
        return False, "Subject and Email Body cannot be empty."

    from services.settings_service import bulk_update_settings
    prefix = f"email_template_{template_type.lower()}"
    updates = {
        f"{prefix}_subject": subject.strip(),
        f"{prefix}_headline": headline.strip() or EMAIL_TEMPLATE_DEFINITIONS[template_type]["default_headline"],
        f"{prefix}_badge": badge.strip() or EMAIL_TEMPLATE_DEFINITIONS[template_type]["default_badge"],
        f"{prefix}_body": body.strip(),
    }
    return bulk_update_settings(updates, current_user)


def reset_email_template(template_type: str, current_user: Dict[str, Any]) -> Tuple[bool, str]:
    """Reset an email template back to its built-in default values."""
    if template_type not in EMAIL_TEMPLATE_DEFINITIONS:
        return False, f"Unknown email template type: {template_type}"
    defn = EMAIL_TEMPLATE_DEFINITIONS[template_type]
    return save_email_template(
        template_type,
        defn["default_subject"],
        defn["default_headline"],
        defn["default_badge"],
        defn["default_body"],
        current_user,
    )


def get_email_setting(key: str, default: str = "") -> str:
    """Retrieve an email configuration setting from system_settings, falling back to environment variables."""
    try:
        row = execute_query("SELECT value FROM system_settings WHERE key = ?;", (key,), fetch_one=True)
        if row and row["value"] is not None and str(row["value"]).strip():
            return str(row["value"]).strip()
    except Exception:
        pass
    env_val = os.getenv(key.upper())
    if env_val is not None and str(env_val).strip():
        return str(env_val).strip()
    return default


def get_portal_url() -> str:
    """Retrieve portal base URL for email action buttons and links."""
    url = get_email_setting("portal_url", "")
    if not url:
        url = os.getenv("PORTAL_URL", "")
    if not url:
        url = get_email_setting("entra_redirect_uri", "")
    if not url:
        url = os.getenv("ENTRA_REDIRECT_URI", "")
    if not url:
        url = "http://localhost:8501"

    url = url.strip()
    if url and not url.startswith("http://") and not url.startswith("https://"):
        url = f"http://{url}"
    return url.rstrip("/")


def log_email_attempt(
    recipient_email: str,
    recipient_name: Optional[str],
    subject: str,
    body_html: str,
    body_text: str,
    event_type: str,
    reference_id: Optional[str] = None,
    status: str = "Sent",
    error_message: Optional[str] = None
) -> int:
    """Record an outgoing email in the email_logs audit table."""
    query = """
        INSERT INTO email_logs 
        (recipient_email, recipient_name, subject, body_html, body_text, event_type, reference_id, status, error_message, sent_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP);
    """
    params = (recipient_email, recipient_name, subject, body_html, body_text, event_type, reference_id, status, error_message)
    try:
        with get_db_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            conn.commit()
            return cursor.lastrowid
    except Exception as e:
        logger.error(f"Failed to log email attempt to {recipient_email}: {e}")
        return 0


def send_email(
    to_email: str,
    recipient_name: Optional[str],
    subject: str,
    body_html: str,
    body_text: str,
    event_type: str,
    reference_id: Optional[str] = None,
    force_live: bool = False
) -> Tuple[bool, str]:
    """
    Dispatch an email notification.
    If smtp_mock_mode is True or SMTP is unconfigured/fails, logs the simulated email
    into email_logs and succeeds gracefully without interrupting business transactions.
    If force_live is True, attempts real SMTP network connection regardless of mock_mode.
    """
    smtp_enabled = get_email_setting("smtp_enabled", "True").lower() in ("true", "1", "yes")
    mock_mode = get_email_setting("smtp_mock_mode", "True").lower() in ("true", "1", "yes")
    
    if not smtp_enabled and not force_live:
        log_email_attempt(to_email, recipient_name, subject, body_html, body_text, event_type, reference_id, "Disabled", "SMTP is disabled in system settings")
        return True, "Email skipped (SMTP disabled)."

    from_email = get_email_setting("smtp_from_email", "notifications@diaas.com")
    from_name = get_email_setting("smtp_from_name", "Diaas Leave Management")
    host = get_email_setting("smtp_host", "smtp.gmail.com")
    port_str = get_email_setting("smtp_port", "587")
    port = int(port_str) if str(port_str).isdigit() else 587
    user = get_email_setting("smtp_user", "")
    password = get_email_setting("smtp_password", "")

    is_local_host = host.lower() in ("localhost", "127.0.0.1", "0.0.0.0")

    # In Mock / Dev mode (unless force_live is requested)
    if not force_live and (mock_mode or (not is_local_host and (not user or not password))):
        status_label = "Sent (Simulated)" if mock_mode else "Logged (Mock)"
        log_email_attempt(to_email, recipient_name, subject, body_html, body_text, event_type, reference_id, status_label, None)
        logger.info(f"[{status_label}] Email to {to_email} | Subject: '{subject}' | Ref: {reference_id}")
        return True, f"Email logged successfully ({status_label})."

    # For non-local hosts, username and password are required for live delivery
    if not is_local_host and (not user or not password):
        err = f"SMTP Username or Password is missing for {host}. For Gmail, please generate and provide a 16-character App Password."
        log_email_attempt(to_email, recipient_name, subject, body_html, body_text, event_type, reference_id, "Failed (Logged)", err)
        return False, err

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = f"{from_name} <{from_email}>"
        msg["To"] = f"{recipient_name} <{to_email}>" if recipient_name else to_email

        msg.attach(MIMEText(body_text, "plain"))
        msg.attach(MIMEText(body_html, "html"))

        # Connect based on port (465 = SSL, 587/25 = STARTTLS / plain)
        if port == 465:
            server = smtplib.SMTP_SSL(host, port, timeout=12)
        else:
            server = smtplib.SMTP(host, port, timeout=12)
            try:
                if server.has_extn("starttls"):
                    server.starttls()
            except Exception as tls_err:
                logger.debug(f"STARTTLS negotiation on {host}:{port}: {tls_err}")

        # Authenticate if credentials are provided
        if user and password:
            server.login(user, password)

        server.sendmail(from_email, [to_email], msg.as_string())
        server.quit()

        status_tag = "Sent (Live)" if force_live else "Sent"
        log_email_attempt(to_email, recipient_name, subject, body_html, body_text, event_type, reference_id, status_tag, None)
        logger.info(f"[{status_tag}] Email dispatched to {to_email} | Subject: '{subject}'")
        return True, f"Email successfully dispatched via SMTP to {to_email} ({host}:{port})!"
    except smtplib.SMTPAuthenticationError as e:
        err = f"SMTP Authentication Failed (535): Invalid username or password for {host}. Note: Gmail requires a 16-character App Password (not your standard Google account password)."
        logger.warning(f"SMTP auth error for {to_email}: {err}")
        log_email_attempt(to_email, recipient_name, subject, body_html, body_text, event_type, reference_id, "Failed (Auth)", err)
        return False, err
    except (ConnectionRefusedError, OSError) as e:
        err = f"Could not connect to {host}:{port} (Connection Refused). Ensure your mail server is running and accessible."
        logger.warning(f"Connection refused for {host}:{port}: {err}")
        log_email_attempt(to_email, recipient_name, subject, body_html, body_text, event_type, reference_id, "Failed (Refused)", err)
        return False, err
    except Exception as e:
        err = f"SMTP dispatch failed: {str(e)}"
        logger.warning(f"Failed to send email to {to_email}: {err}")
        log_email_attempt(to_email, recipient_name, subject, body_html, body_text, event_type, reference_id, "Failed (Logged)", err)
        return False, err


def send_test_email(
    to_email: str,
    recipient_name: Optional[str] = "Administrator",
    force_live: bool = False
) -> Tuple[bool, str]:
    """
    Send a sample test email to verify SMTP mail server connectivity,
    credentials, TLS handshake, and corporate HTML template rendering.
    """
    if not to_email or "@" not in to_email:
        return False, "Invalid recipient email address provided."

    host = get_email_setting("smtp_host", "smtp.gmail.com")
    port = get_email_setting("smtp_port", "587")
    from_email = get_email_setting("smtp_from_email", "notifications@diaas.com")
    mock_mode = get_email_setting("smtp_mock_mode", "True").lower() in ("true", "1", "yes")

    portal_url = get_portal_url()
    tpl = get_email_template("TEST_EMAIL")
    ctx = {"recipient_name": recipient_name or "Administrator", "portal_url": portal_url}
    subject = _render_template_text(tpl["subject"], ctx)
    headline = _render_template_text(tpl["headline"], ctx)
    badge = _render_template_text(tpl["badge"], ctx)
    rendered_body = _render_template_text(tpl["body"], ctx)
    greeting = f"Hello {recipient_name or 'Administrator'}"

    paragraphs = _body_to_html_paragraphs(rendered_body)
    paragraphs.append(
        f"<strong>Delivery Mode:</strong> {'Live SMTP Delivery' if (force_live or not mock_mode) else 'Simulated / Mock Mode (Saved to Database)'}."
    )

    meta_table = {
        "Test Status": "SUCCESSFUL",
        "Mail Server Host": f"{host}:{port}",
        "Sender Address": from_email,
        "Recipient Address": to_email,
        "Timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }

    body_text = (
        f"Hello {recipient_name or 'Administrator'},\n\n"
        f"{rendered_body}\n\n"
        f"Host: {host}:{port}\n"
        f"Sender: {from_email}\n"
        f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n"
        "Best regards,\nDiaas Leave Management System"
    )

    body_html = format_diaas_email_html(
        headline=headline,
        greeting=greeting,
        content_paragraphs=paragraphs,
        meta_table=meta_table,
        action_url=portal_url,
        action_label="Open Diaas Leave Portal",
        badge_text=badge
    )

    return send_email(
        to_email=to_email,
        recipient_name=recipient_name,
        subject=subject,
        body_html=body_html,
        body_text=body_text,
        event_type="SMTP_TEST_EMAIL",
        reference_id="TEST-SMTP",
        force_live=force_live
    )


def format_diaas_email_html(
    headline: str,
    greeting: str,
    content_paragraphs: List[str],
    meta_table: Dict[str, str],
    action_url: Optional[str] = None,
    action_label: str = "Open Diaas Portal",
    badge_text: str = "NOTIFICATION"
) -> str:
    """Generate a responsive corporate HTML email template styled with Diaas branding."""
    meta_rows = ""
    for k, v in meta_table.items():
        meta_rows += f"""
        <tr>
            <td style="padding: 8px 12px; font-weight: 600; color: #475569; background-color: #F8FAFC; border: 1px solid #E2E8F0; width: 35%;">{k}</td>
            <td style="padding: 8px 12px; color: #0F172A; border: 1px solid #E2E8F0;">{v}</td>
        </tr>
        """

    paragraphs_html = "".join([f"<p style='color: #334155; line-height: 1.6; margin: 0 0 12px 0;'>{p}</p>" for p in content_paragraphs])

    action_btn_html = ""
    if action_url:
        action_btn_html = f"""
        <table role="presentation" border="0" cellpadding="0" cellspacing="0" style="margin: 28px auto 20px auto;">
            <tr>
                <td align="center" bgcolor="#1E3A8A" style="background-color: #1E3A8A; border-radius: 8px;">
                    <a href="{action_url}" target="_blank" style="background-color: #1E3A8A; color: #FFFFFF; padding: 13px 32px; text-decoration: none; border-radius: 8px; font-weight: 700; font-size: 14px; display: inline-block; letter-spacing: 0.02em; border: 1px solid #1E3A8A; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;">{action_label} &rarr;</a>
                </td>
            </tr>
        </table>
        """

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; background-color: #F1F5F9; margin: 0; padding: 24px; }}
  .container {{ max-width: 620px; margin: 0 auto; background: #FFFFFF; border-radius: 8px; overflow: hidden; border: 1px solid #E2E8F0; box-shadow: 0 4px 6px -1px rgba(0, 0, 0, 0.05); }}
  .header {{ background-color: #0F172A; padding: 24px 32px; color: #FFFFFF; }}
  .logo {{ font-size: 20px; font-weight: 700; color: #FFFFFF; letter-spacing: -0.5px; }}
  .logo span {{ color: #F97316; }}
  .badge {{ background-color: rgba(37, 99, 235, 0.2); color: #93C5FD; font-size: 11px; padding: 3px 8px; border-radius: 4px; text-transform: uppercase; letter-spacing: 0.5px; font-weight: 600; display: inline-block; margin-top: 6px; }}
  .body {{ padding: 32px; }}
  .footer {{ background-color: #F8FAFC; padding: 16px 32px; text-align: center; font-size: 12px; color: #64748B; border-top: 1px solid #E2E8F0; }}
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <div class="logo">Diaas <span>Leave Management</span></div>
    <div class="badge">{badge_text}</div>
    <h2 style="margin: 12px 0 0 0; font-size: 18px; color: #FFFFFF; font-weight: 600;">{headline}</h2>
  </div>
  <div class="body">
    <p style="font-size: 15px; font-weight: 600; color: #0F172A; margin: 0 0 16px 0;">{greeting},</p>
    {paragraphs_html}
    <table style="width: 100%; border-collapse: collapse; margin: 20px 0; font-size: 13px;">
      {meta_rows}
    </table>
    {action_btn_html}
  </div>
  <div class="footer">
    This is an automated notification from Diaas Leave Management System. Please do not reply directly to this email.
  </div>
</div>
</body>
</html>"""


# =============================================================================
# Event-Specific Notification Dispatchers
# =============================================================================

def send_leave_submission_emails(
    application_no: str,
    employee_id: int,
    leave_source: str,
    project_code: Optional[str],
    leave_type_name: str,
    start_date: str,
    end_date: str,
    total_days: float,
    is_hourly: bool,
    hours_requested: Optional[float],
    reason: str,
    approver_emp_id: Optional[int],
    secondary_project_code: Optional[str] = None,
    requires_pm_pre_approval: bool = False
) -> List[Dict[str, Any]]:
    """
    Requirement 1: Email notification for leave application to the Project Manager / Reporting Manager, HR, and Admin.
    Deduplicates recipients so a user who holds multiple roles receives only one email.
    """
    # 0. Check dynamic submission email configuration
    if get_email_setting("notify_on_submit_enabled", "True").lower() not in ("true", "1", "yes"):
        logger.info(f"Submission email notifications disabled in system settings; skipping for {application_no}.")
        return []

    notify_mgr = get_email_setting("notify_submit_manager", "True").lower() in ("true", "1", "yes")
    notify_hr = get_email_setting("notify_submit_hr", "True").lower() in ("true", "1", "yes")
    notify_admin = get_email_setting("notify_submit_admin", "True").lower() in ("true", "1", "yes")
    extra_emails_raw = get_email_setting("notify_submit_extra_emails", "")

    # 1. Fetch applicant info
    emp = execute_query(
        """SELECT e.id, e.employee_id, e.first_name, e.last_name, e.email, e.designation,
                  e.employee_category, e.reporting_manager_id, d.name AS department_name
           FROM employees e
           LEFT JOIN departments d ON e.department_id = d.id
           WHERE e.id = ?;""",
        (employee_id,), fetch_one=True
    )
    if not emp:
        return []

    applicant_name = f"{emp['first_name']} {emp['last_name']}"
    applicant_code = emp["employee_id"]
    category = emp.get("employee_category", "Full-Time")
    dept_name = emp.get("department_name", "General")

    # Format Duration String
    if is_hourly and hours_requested:
        duration_str = f"{hours_requested:.1f} Hours ({total_days:.2f} working days equivalent)"
    else:
        duration_str = f"{total_days:.1f} working day(s)"

    # Format Source String
    if project_code == "DI-0001" and not secondary_project_code:
        source_str = "Internal Office (DI-0001)"
    elif project_code == "DI-0002" or leave_source == "Internal Office & Project":
        source_str = f"Internal Office & Project ({project_code or 'DI-0002'}) [Dual Assignment]"
    elif project_code:
        source_str = f"Project ({project_code})"
    else:
        source_str = "Internal Office (DI-0001)"

    meta_table = {
        "Application No": application_no,
        "Employee": f"{applicant_name} ({applicant_code})",
        "Category": category,
        "Department": dept_name,
        "Leave Type": leave_type_name,
        "Primary Project Code": project_code or "DI-0001",
    }
    if secondary_project_code:
        meta_table["Secondary Project Code"] = secondary_project_code
    meta_table["Leave Source"] = source_str
    meta_table["Dates"] = f"{start_date} to {end_date}" if start_date != end_date else start_date
    meta_table["Duration"] = duration_str
    meta_table["Reason"] = reason

    # 2. Collect unique recipients based on dynamic settings: Reporting Manager, HR, Admin, Extra
    # Map: email -> (name, role_title)
    recipients: Dict[str, Tuple[str, str]] = {}

    # A1. Reporting Manager
    if notify_mgr and approver_emp_id:
        mgr = execute_query(
            "SELECT first_name, last_name, email FROM employees WHERE id = ?;",
            (approver_emp_id,), fetch_one=True
        )
        if mgr and mgr.get("email"):
            recipients[mgr["email"].strip().lower()] = (f"{mgr['first_name']} {mgr['last_name']}", "Reporting Manager")

    # A2. Reporting Manager (if different from current approver)
    rep_mgr_id = emp.get("reporting_manager_id")
    if notify_mgr and rep_mgr_id and rep_mgr_id != approver_emp_id:
        rep_mgr = execute_query(
            "SELECT first_name, last_name, email FROM employees WHERE id = ?;",
            (rep_mgr_id,), fetch_one=True
        )
        if rep_mgr and rep_mgr.get("email"):
            recipients[rep_mgr["email"].strip().lower()] = (f"{rep_mgr['first_name']} {rep_mgr['last_name']}", "Reporting Manager")

    # B. HR Team (Employees in Department 'Human Resources')
    if notify_hr:
        hr_staff = execute_query(
            """SELECT e.first_name, e.last_name, e.email 
               FROM employees e
               JOIN departments d ON e.department_id = d.id
               WHERE LOWER(d.name) IN ('human resources', 'hr') AND e.employment_status = 'Active';""",
            fetch_all=True
        )
        for hr in hr_staff:
            if hr.get("email"):
                recipients[hr["email"].strip().lower()] = (f"{hr['first_name']} {hr['last_name']}", "HR Team")

    # C. All Active System Administrators
    if notify_admin:
        admins = execute_query(
            "SELECT username, email FROM users WHERE role = 'Admin' AND is_active = 1;",
            fetch_all=True
        )
        for adm in admins:
            if adm.get("email"):
                recipients[adm["email"].strip().lower()] = (adm["username"].capitalize(), "Administrator")

    # D. Additional Custom Recipients (comma-separated)
    if extra_emails_raw:
        for raw_addr in extra_emails_raw.split(","):
            clean_addr = raw_addr.strip().lower()
            if clean_addr and "@" in clean_addr and clean_addr not in recipients:
                recipients[clean_addr] = (clean_addr.split("@")[0].capitalize(), "Notification Recipient")

    # 3. Dispatch emails to each recipient
    results = []
    portal_url = get_portal_url()
    tpl = get_email_template("LEAVE_APPLICATION_SUBMITTED")

    for email, (name, role_title) in recipients.items():
        ctx = {
            "application_no": application_no,
            "applicant_name": applicant_name,
            "applicant_code": applicant_code,
            "recipient_name": name,
            "role_title": role_title,
            "leave_type": leave_type_name,
            "leave_source": source_str,
            "start_date": start_date,
            "end_date": end_date,
            "duration": duration_str,
            "reason": reason,
            "portal_url": portal_url,
        }
        subject = _render_template_text(tpl["subject"], ctx)
        headline = _render_template_text(tpl["headline"], ctx)
        badge = _render_template_text(tpl["badge"], ctx)
        rendered_body = _render_template_text(tpl["body"], ctx)
        greeting = f"Hello {name} ({role_title})"
        paragraphs = _body_to_html_paragraphs(rendered_body)
        body_text = (
            f"Hello {name} ({role_title}),\n\n"
            f"{rendered_body}\n\n"
            f"Leave Type: {leave_type_name}\n"
            f"Leave Source: {source_str}\n"
            f"Dates: {start_date} to {end_date}\n"
            f"Duration: {duration_str}\n"
            f"Reason: {reason}\n\n"
            f"Open Portal to Review: {portal_url}\n\n"
            f"Please log in to Diaas Leave Management to review."
        )
        body_html = format_diaas_email_html(
            headline=headline,
            greeting=greeting,
            content_paragraphs=paragraphs,
            meta_table=meta_table,
            action_url=portal_url,
            action_label="Open Portal to Review",
            badge_text=badge
        )
        ok, msg = send_email(email, name, subject, body_html, body_text, "LEAVE_APPLICATION_SUBMITTED", application_no)
        results.append({"email": email, "name": name, "role": role_title, "success": ok, "message": msg})

    return results


def send_approver_reminder_email(
    application_no: str,
    approver_email: str,
    approver_name: str,
    applicant_name: str,
    applicant_code: str,
    leave_type_name: str,
    start_date: str,
    end_date: str,
    total_days: float,
    reason: str
) -> Tuple[bool, str]:
    """
    Requirement 2: Send follow back notification to approver 2 days prior to leave start date if unapproved.
    """
    portal_url = get_portal_url()
    tpl = get_email_template("APPROVER_REMINDER_2_DAYS")
    ctx = {
        "application_no": application_no,
        "applicant_name": applicant_name,
        "applicant_code": applicant_code,
        "approver_name": approver_name,
        "leave_type": leave_type_name,
        "start_date": start_date,
        "end_date": end_date,
        "total_days": f"{total_days:.1f}",
        "reason": reason,
        "portal_url": portal_url,
    }
    subject = _render_template_text(tpl["subject"], ctx)
    headline = _render_template_text(tpl["headline"], ctx)
    badge = _render_template_text(tpl["badge"], ctx)
    rendered_body = _render_template_text(tpl["body"], ctx)
    greeting = f"Hello {approver_name}"
    paragraphs = _body_to_html_paragraphs(rendered_body)

    meta_table = {
        "Application No": application_no,
        "Employee": f"{applicant_name} ({applicant_code})",
        "Leave Type": leave_type_name,
        "Start Date": start_date,
        "End Date": end_date,
        "Working Days": f"{total_days:.1f} Day(s)",
        "Current Status": "⏳ Pending Approval",
        "Reason": reason
    }

    body_text = (
        f"Hello {approver_name},\n\n"
        f"{rendered_body}\n\n"
        f"Dates: {start_date} to {end_date} ({total_days:.1f} days)\n"
        f"Reason: {reason}\n\n"
        f"Open Portal to Review: {portal_url}\n\n"
        "Please log in to Diaas Leave Management to approve or reject this application."
    )

    body_html = format_diaas_email_html(
        headline=headline,
        greeting=greeting,
        content_paragraphs=paragraphs,
        meta_table=meta_table,
        action_url=portal_url,
        action_label="Review Pending Application",
        badge_text=badge
    )

    return send_email(approver_email, approver_name, subject, body_html, body_text, "APPROVER_REMINDER_2_DAYS", application_no)


def send_requestee_reminder_email(
    application_no: str,
    employee_email: str,
    employee_name: str,
    start_date: str,
    manager_name: str
) -> Tuple[bool, str]:
    """
    Requirement 2: Send email to requestee 1 day prior to leave start date for approved leave
    reminding them to contact their manager prior to taking leave.
    """
    portal_url = get_portal_url()
    tpl = get_email_template("REQUESTEE_REMINDER_1_DAY")
    ctx = {
        "application_no": application_no,
        "employee_name": employee_name,
        "start_date": start_date,
        "manager_name": manager_name,
        "portal_url": portal_url,
    }
    subject = _render_template_text(tpl["subject"], ctx)
    headline = _render_template_text(tpl["headline"], ctx)
    badge = _render_template_text(tpl["badge"], ctx)
    rendered_body = _render_template_text(tpl["body"], ctx)
    greeting = f"Hello {employee_name}"
    paragraphs = _body_to_html_paragraphs(rendered_body)

    meta_table = {
        "Application No": application_no,
        "Leave Start Date": start_date,
        "Reporting Manager": manager_name,
        "Status": "Approved"
    }

    body_text = (
        f"Hello {employee_name},\n\n"
        f"{rendered_body}\n\n"
        f"Open Portal: {portal_url}\n\n"
        "Best regards,\nDiaas Leave Management"
    )

    body_html = format_diaas_email_html(
        headline=headline,
        greeting=greeting,
        content_paragraphs=paragraphs,
        meta_table=meta_table,
        action_url=portal_url,
        action_label="Open Diaas Portal",
        badge_text=badge
    )

    return send_email(employee_email, employee_name, subject, body_html, body_text, "REQUESTEE_REMINDER_1_DAY", application_no)


def send_leave_decision_email(
    application_no: str,
    employee_email: str,
    employee_name: str,
    leave_type_name: str,
    start_date: str,
    end_date: str,
    total_days: float,
    approver_name: str,
    decision: str,
    comments: str = ""
) -> Tuple[bool, str]:
    """Send approval or rejection notification email to the leave applicant."""
    if not employee_email:
        return False, "Employee email address is missing."

    template_type = "LEAVE_APPROVED" if decision.lower() == "approved" else "LEAVE_REJECTED"
    portal_url = get_portal_url()
    tpl = get_email_template(template_type)
    ctx = {
        "application_no": application_no,
        "employee_name": employee_name,
        "leave_type": leave_type_name,
        "start_date": start_date,
        "end_date": end_date,
        "total_days": f"{total_days:.1f}",
        "approver_name": approver_name,
        "comments": comments or ("Approved." if template_type == "LEAVE_APPROVED" else "Rejected."),
        "portal_url": portal_url,
    }
    subject = _render_template_text(tpl["subject"], ctx)
    headline = _render_template_text(tpl["headline"], ctx)
    badge = _render_template_text(tpl["badge"], ctx)
    rendered_body = _render_template_text(tpl["body"], ctx)
    greeting = f"Hello {employee_name}"
    paragraphs = _body_to_html_paragraphs(rendered_body)

    meta_table = {
        "Application No": application_no,
        "Leave Type": leave_type_name,
        "Dates": f"{start_date} to {end_date}" if start_date != end_date else start_date,
        "Working Days": f"{total_days:.1f} Day(s)",
        "Decision": "Approved" if template_type == "LEAVE_APPROVED" else "Rejected",
        "Reviewed By": approver_name,
        "Remarks": ctx["comments"],
    }

    body_text = (
        f"Hello {employee_name},\n\n"
        f"{rendered_body}\n\n"
        f"Open Portal: {portal_url}\n\n"
        "Best regards,\nDiaas Leave Management"
    )

    body_html = format_diaas_email_html(
        headline=headline,
        greeting=greeting,
        content_paragraphs=paragraphs,
        meta_table=meta_table,
        action_url=portal_url,
        action_label="Open Diaas Portal",
        badge_text=badge
    )

    return send_email(employee_email, employee_name, subject, body_html, body_text, template_type, application_no)


def list_email_logs(limit: int = 50, event_type: Optional[str] = None) -> List[Dict[str, Any]]:
    """Fetch the latest outgoing email logs for administrative inspection."""
    where_sql = ""
    params = []
    if event_type:
        where_sql = "WHERE event_type = ?"
        params.append(event_type)

    query = f"""
        SELECT id, recipient_email, recipient_name, subject, event_type, reference_id, status, error_message, sent_at
        FROM email_logs
        {where_sql}
        ORDER BY sent_at DESC, id DESC
        LIMIT ?;
    """
    params.append(limit)
    return execute_query(query, tuple(params), fetch_all=True)
