"""
Diaas Leave Management - Microsoft Entra ID (Azure AD) OIDC SSO Service
Implements OpenID Connect Single Sign-On, token exchange, Microsoft Graph
profile synchronization, role mapping, and automated employee onboarding.
"""

import json
import hmac
import hashlib
import time
import base64
import urllib.parse
from datetime import datetime, date
from typing import Optional, Dict, Any, Tuple, List
import requests

from database.connection import get_db_connection, execute_query
from services.auth_service import hash_password, log_audit_event
from config import entra_oidc_config, policy_config, security_config, logger


def get_entra_sso_config() -> Dict[str, Any]:
    """
    Retrieve active Microsoft Entra ID configuration from database settings,
    falling back to environment variables in config.py.
    """
    def _get_setting(key: str, fallback: str) -> str:
        try:
            row = execute_query("SELECT value FROM system_settings WHERE key = ?;", (key,), fetch_one=True)
            if row and row["value"] is not None and str(row["value"]).strip():
                return str(row["value"]).strip()
        except Exception:
            pass
        return fallback

    enabled_str = _get_setting("entra_sso_enabled", str(entra_oidc_config.ENABLED))
    enabled = enabled_str.lower() in ("true", "1", "yes")
    tenant_id = _get_setting("entra_tenant_id", entra_oidc_config.TENANT_ID)
    client_id = _get_setting("entra_client_id", entra_oidc_config.CLIENT_ID)
    client_secret = _get_setting("entra_client_secret", entra_oidc_config.CLIENT_SECRET)
    redirect_uri = _get_setting("entra_redirect_uri", entra_oidc_config.REDIRECT_URI)
    auto_provision_str = _get_setting("entra_auto_provision", str(entra_oidc_config.AUTO_PROVISION))
    auto_provision = auto_provision_str.lower() in ("true", "1", "yes")
    default_role = _get_setting("entra_default_role", entra_oidc_config.DEFAULT_ROLE)
    scopes = _get_setting("entra_scopes", entra_oidc_config.SCOPES)

    auth_endpoint = f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/authorize"
    token_endpoint = f"https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"
    userinfo_endpoint = "https://graph.microsoft.com/v1.0/me"

    return {
        "enabled": enabled,
        "tenant_id": tenant_id,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "auto_provision": auto_provision,
        "default_role": default_role,
        "auth_endpoint": auth_endpoint,
        "token_endpoint": token_endpoint,
        "userinfo_endpoint": userinfo_endpoint,
        "scopes": scopes
    }


def build_entra_auth_url(state: Optional[str] = None, nonce: Optional[str] = None) -> str:
    """
    Build the Microsoft Entra ID authorization redirect URL for OpenID Connect code grant flow.
    """
    cfg = get_entra_sso_config()
    client_id = cfg["client_id"]
    redirect_uri = cfg["redirect_uri"]
    scopes = cfg["scopes"]
    auth_endpoint = cfg["auth_endpoint"]

    params = {
        "client_id": client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "response_mode": "query",
        "scope": scopes,
        "prompt": "select_account"
    }
    if state:
        params["state"] = state
    if nonce:
        params["nonce"] = nonce

    return f"{auth_endpoint}?{urllib.parse.urlencode(params)}"


def _b64url_decode(val: str) -> bytes:
    """Decode an unpadded base64url string into bytes."""
    padding = len(val) % 4
    if padding:
        val += "=" * (4 - padding)
    return base64.urlsafe_b64decode(val.encode("ascii"))


def create_oidc_state_token(state: str, nonce: str, ttl_seconds: int = 600) -> str:
    """Create a short-lived HMAC-signed token binding OIDC state and nonce."""
    payload = {"s": state, "n": nonce, "exp": int(time.time()) + ttl_seconds}
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64 = base64.urlsafe_b64encode(raw).decode("ascii")
    sig = hmac.new(security_config.SECRET_KEY.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{b64}.{sig}"


def verify_oidc_state_token(token: Optional[str], returned_state: Optional[str]) -> Tuple[bool, Optional[str], str]:
    """Verify signed OIDC state cookie against the callback state query parameter."""
    if not token or "." not in token or not returned_state:
        return False, None, "Missing OIDC state parameter or state cookie."
    try:
        b64, sig = token.rsplit(".", 1)
        expected_sig = hmac.new(
            security_config.SECRET_KEY.encode("utf-8"), b64.encode("ascii"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return False, None, "Invalid OIDC state signature."
        data = json.loads(_b64url_decode(b64).decode("utf-8"))
        if int(time.time()) > int(data.get("exp", 0)):
            return False, None, "OIDC state token has expired."
        if not hmac.compare_digest(str(data.get("s", "")), str(returned_state)):
            return False, None, "OIDC state mismatch (CSRF check failed)."
        return True, str(data.get("n", "")), ""
    except Exception:
        return False, None, "Malformed OIDC state token."


def _fetch_entra_jwks(tenant_id: str) -> List[Dict[str, Any]]:
    """Fetch Microsoft Entra ID public JSON Web Key Set (JWKS)."""
    jwks_url = f"https://login.microsoftonline.com/{tenant_id}/discovery/v2.0/keys"
    resp = requests.get(jwks_url, timeout=10)
    resp.raise_for_status()
    return resp.json().get("keys", [])


def _verify_rs256_signature(signing_input: bytes, signature: bytes, jwk: Dict[str, Any]) -> bool:
    """Verify RSASSA-PKCS1-v1_5 SHA-256 JWT signature against an RSA JWK."""
    if jwk.get("kty") != "RSA" or not jwk.get("n") or not jwk.get("e"):
        return False
    n = int.from_bytes(_b64url_decode(jwk["n"]), "big")
    e = int.from_bytes(_b64url_decode(jwk["e"]), "big")
    k = (n.bit_length() + 7) // 8
    if len(signature) != k or k < 46:
        return False
    em = pow(int.from_bytes(signature, "big"), e, n).to_bytes(k, "big")
    digest = hashlib.sha256(signing_input).digest()
    asn1_sha256_prefix = bytes.fromhex("3031300d060960864801650304020105000420")
    t = asn1_sha256_prefix + digest
    ps = b"\xff" * (k - len(t) - 3)
    expected_em = b"\x00\x01" + ps + b"\x00" + t
    return hmac.compare_digest(em, expected_em)


def verify_entra_id_token(
    token: str,
    expected_nonce: Optional[str] = None,
    jwks_override: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[bool, Dict[str, Any], str]:
    """
    Verify Microsoft Entra ID OIDC ID token signature via JWKS and validate claims
    (exp, nbf, aud, iss, and nonce).
    """
    if not token or token.count(".") != 2:
        return False, {}, "Invalid ID token format."

    header_b64, payload_b64, sig_b64 = token.split(".")
    try:
        header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
        claims = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        signature = _b64url_decode(sig_b64)
    except Exception as e:
        return False, {}, f"Failed to parse ID token: {e}"

    if header.get("alg") != "RS256" or not header.get("kid"):
        return False, {}, "Unsupported or missing JWT signing algorithm/kid."

    cfg = get_entra_sso_config()
    try:
        keys = jwks_override if jwks_override is not None else _fetch_entra_jwks(cfg["tenant_id"])
    except Exception as e:
        return False, {}, f"Failed to fetch Microsoft JWKS keys: {e}"

    matching_jwk = next((k for k in keys if k.get("kid") == header["kid"]), None)
    if not matching_jwk:
        return False, {}, "Signing key (kid) not found in Microsoft JWKS."

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    if not _verify_rs256_signature(signing_input, signature, matching_jwk):
        return False, {}, "ID token signature verification failed."

    now = int(time.time())
    if "exp" not in claims or now > int(claims["exp"]) + 60:
        return False, {}, "ID token has expired."
    if "nbf" in claims and now + 60 < int(claims["nbf"]):
        return False, {}, "ID token is not yet valid (nbf)."

    client_id = cfg.get("client_id", "")
    aud = claims.get("aud")
    if client_id and aud != client_id and (not isinstance(aud, list) or client_id not in aud):
        return False, {}, "ID token audience (aud) mismatch."

    iss = str(claims.get("iss", ""))
    tenant_id = cfg.get("tenant_id", "common")
    if tenant_id in ("common", "organizations", "consumers"):
        if not (iss.startswith("https://login.microsoftonline.com/") and iss.endswith("/v2.0")):
            return False, {}, "ID token issuer (iss) mismatch."
    else:
        expected_iss = f"https://login.microsoftonline.com/{tenant_id}/v2.0"
        if iss != expected_iss:
            return False, {}, "ID token issuer (iss) mismatch."

    if expected_nonce is not None:
        token_nonce = str(claims.get("nonce", ""))
        if not token_nonce or not hmac.compare_digest(token_nonce, expected_nonce):
            return False, {}, "ID token nonce mismatch."

    return True, claims, "ID token verified."


def decode_jwt_payload_unverified(token: str) -> Dict[str, Any]:
    """
    Decode claims payload from a JWT without verifying its signature.
    Deprecated for authentication; use verify_entra_id_token() instead.
    """
    if not token or "." not in token:
        return {}
    parts = token.split(".")
    if len(parts) < 2:
        return {}
    try:
        return json.loads(_b64url_decode(parts[1]).decode("utf-8"))
    except Exception as e:
        logger.warning(f"Failed to decode JWT payload: {e}")
        return {}


def exchange_code_for_tokens(code: str, redirect_uri: Optional[str] = None) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """
    Exchange authorization code for ID token and access token with Microsoft Entra ID.
    """
    cfg = get_entra_sso_config()
    token_url = cfg["token_endpoint"]
    client_id = cfg["client_id"]
    client_secret = cfg["client_secret"]
    redir = redirect_uri or cfg["redirect_uri"]

    if not client_id or not client_secret:
        return False, None, "Entra ID Client ID or Client Secret is not configured."

    data = {
        "client_id": client_id,
        "client_secret": client_secret,
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redir,
        "scope": cfg["scopes"]
    }

    try:
        resp = requests.post(token_url, data=data, timeout=15)
        if resp.status_code != 200:
            err_data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
            err_desc = err_data.get("error_description", resp.text)
            return False, None, f"Entra ID token exchange failed ({resp.status_code}): {err_desc}"

        tokens = resp.json()
        return True, tokens, "Token exchange successful."
    except Exception as e:
        logger.error(f"Entra token exchange exception: {e}")
        return False, None, f"Network or connection error during Entra token exchange: {str(e)}"


def fetch_graph_user_profile(access_token: str) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """
    Fetch rich employee profile details from Microsoft Graph API /v1.0/me.
    """
    cfg = get_entra_sso_config()
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Accept": "application/json"
    }

    try:
        resp = requests.get(cfg["userinfo_endpoint"], headers=headers, timeout=10)
        if resp.status_code != 200:
            return False, None, f"Microsoft Graph request failed with status {resp.status_code}"
        return True, resp.json(), "Graph profile retrieved successfully."
    except Exception as e:
        logger.warning(f"Error fetching Microsoft Graph profile: {e}")
        return False, None, str(e)


def process_entra_authenticated_user(
    claims: Dict[str, Any],
    role_override: Optional[str] = None
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """
    Process claims returned by Entra ID (from id_token and/or Graph).
    Locates an existing user or auto-provisions a new employee and account.
    
    Returns:
        (success: bool, user_dict: Optional[dict], message: str)
    """
    email = claims.get("mail") or claims.get("userPrincipalName") or claims.get("email") or claims.get("preferred_username")
    if not email:
        return False, None, "No email or userPrincipalName found in Entra ID claims."

    email = email.strip().lower()
    entra_oid = claims.get("id") or claims.get("oid") or claims.get("sub") or ""
    display_name = claims.get("displayName") or claims.get("name") or ""
    given_name = claims.get("givenName") or claims.get("given_name") or ""
    surname = claims.get("surname") or claims.get("family_name") or ""
    job_title = claims.get("jobTitle") or "Staff Associate"
    department_name = claims.get("department") or "Engineering"
    phone = claims.get("mobilePhone") or claims.get("businessPhones", [""])[0] if claims.get("businessPhones") else None

    if not given_name and display_name:
        parts = display_name.split(" ", 1)
        given_name = parts[0]
        surname = parts[1] if len(parts) > 1 else ""

    cfg = get_entra_sso_config()

    with get_db_connection() as conn:
        cursor = conn.cursor()

        # 1. Check if user already exists by email, username, or entra_oid
        cursor.execute("""
            SELECT u.id AS user_id, u.employee_id, u.username, u.email, u.role, u.is_active,
                   u.locked_until, u.failed_login_attempts,
                   e.first_name, e.last_name, e.designation, d.name AS department_name
            FROM users u
            LEFT JOIN employees e ON u.employee_id = e.id
            LEFT JOIN departments d ON e.department_id = d.id
            WHERE LOWER(u.email) = ? OR LOWER(u.username) = ? OR (u.entra_oid IS NOT NULL AND u.entra_oid = ?);
        """, (email, email, entra_oid))
        existing_user = cursor.fetchone()

        if existing_user:
            user_data = dict(existing_user)
            if not user_data["is_active"]:
                return False, None, "Your account has been deactivated. Please contact HR."

            # Update login timestamp, entra_oid, and optional role override
            if role_override:
                cursor.execute("""
                    UPDATE users 
                    SET last_login_at = CURRENT_TIMESTAMP,
                        failed_login_attempts = 0,
                        locked_until = NULL,
                        auth_provider = 'entra_sso',
                        entra_oid = COALESCE(?, entra_oid),
                        role = ?
                    WHERE id = ?;
                """, (entra_oid, role_override, user_data["user_id"]))
                user_data["role"] = role_override
            else:
                cursor.execute("""
                    UPDATE users 
                    SET last_login_at = CURRENT_TIMESTAMP,
                        failed_login_attempts = 0,
                        locked_until = NULL,
                        auth_provider = 'entra_sso',
                        entra_oid = COALESCE(?, entra_oid)
                    WHERE id = ?;
                """, (entra_oid, user_data["user_id"]))

            log_audit_event(
                user_id=user_data["user_id"],
                username=user_data["username"],
                action="ENTRA_SSO_LOGIN",
                entity_type="User",
                entity_id=str(user_data["user_id"]),
                new_state=f"Signed in via Microsoft Entra ID OIDC SSO (OID: {entra_oid})",
                conn=conn
            )
            conn.commit()
            return True, user_data, "Signed in successfully via Microsoft Entra ID."

        # 2. Account does not exist - Check auto-provisioning
        if not cfg["auto_provision"]:
            return False, None, f"No Diaas account found for '{email}'. Auto-provisioning is disabled. Please contact your HR administrator."

        # Auto-provision new Employee & User
        # Ensure department exists
        cursor.execute("SELECT id FROM departments WHERE LOWER(name) = LOWER(?);", (department_name,))
        dept_row = cursor.fetchone()
        if dept_row:
            dept_id = dept_row["id"]
        else:
            cursor.execute("INSERT INTO departments (name, description) VALUES (?, ?);", 
                           (department_name, f"Department synchronized via Entra SSO"))
            dept_id = cursor.lastrowid

        # Generate unique employee ID
        cursor.execute("SELECT COUNT(*) AS total FROM employees;")
        emp_count = cursor.fetchone()["total"] + 1
        emp_code = f"EMP_MS_{emp_count:04d}"

        today_str = date.today().isoformat()
        first_name = given_name or "Entra"
        last_name = surname or "User"

        cursor.execute("""
            INSERT INTO employees 
            (employee_id, first_name, last_name, email, phone, department_id, designation, 
             joining_date, employment_status, account_status, employee_category)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'Active', 'Active', 'Full-Time');
        """, (emp_code, first_name, last_name, email, phone, dept_id, job_title, today_str))
        new_emp_id = cursor.lastrowid

        # Provision user account
        dummy_hash = hash_password(f"ENTRA_OIDC_{entra_oid}_{datetime.now().isoformat()}")
        assigned_role = role_override or cfg["default_role"]
        if assigned_role not in (policy_config.ROLE_ADMIN, policy_config.ROLE_MANAGER, policy_config.ROLE_EMPLOYEE):
            assigned_role = policy_config.ROLE_EMPLOYEE

        cursor.execute("""
            INSERT INTO users 
            (employee_id, username, email, password_hash, role, is_active, auth_provider, entra_oid, last_login_at)
            VALUES (?, ?, ?, ?, ?, 1, 'entra_sso', ?, CURRENT_TIMESTAMP);
        """, (new_emp_id, email, email, dummy_hash, assigned_role, entra_oid))
        new_user_id = cursor.lastrowid

        # Seed leave balances for current year (prorated from joining month for PL/CL)
        from services.balance_service import calculate_prorated_allocation
        current_year = date.today().year
        cursor.execute("SELECT id, code, default_days FROM leave_types WHERE is_active = 1;")
        active_types = cursor.fetchall()
        for lt in active_types:
            alloc = calculate_prorated_allocation(lt["code"], lt["default_days"], today_str, current_year)
            cursor.execute("""
                INSERT OR IGNORE INTO leave_balances 
                (employee_id, leave_type_id, financial_year, opening_balance, annual_allocation, adjustments, carried_forward, used_paid_days)
                VALUES (?, ?, ?, 0.0, ?, 0.0, 0.0, 0.0);
            """, (new_emp_id, lt["id"], current_year, alloc))

        # Record audit log
        log_audit_event(
            user_id=new_user_id,
            username=email,
            action="ENTRA_SSO_AUTO_PROVISION",
            entity_type="User",
            entity_id=str(new_user_id),
            new_state=f"Auto-provisioned user via Microsoft Entra ID (Emp: {emp_code}, Role: {assigned_role})",
            conn=conn
        )

        # Welcome notification
        from services.notification_service import create_notification
        create_notification(
            recipient_user_id=new_user_id,
            title="Welcome to Diaas Leave Management",
            message="Your account was automatically provisioned via Microsoft Entra ID Single Sign-On.",
            link="Dashboard",
            conn=conn
        )

        conn.commit()

        # Retrieve full provisioned profile
        cursor.execute("""
            SELECT u.id AS user_id, u.employee_id, u.username, u.email, u.role, u.is_active,
                   e.first_name, e.last_name, e.designation, d.name AS department_name
            FROM users u
            JOIN employees e ON u.employee_id = e.id
            JOIN departments d ON e.department_id = d.id
            WHERE u.id = ?;
        """, (new_user_id,))
        full_user = dict(cursor.fetchone())

        return True, full_user, f"Welcome to Diaas! Your account has been provisioned via Microsoft Entra ID."


def simulate_entra_sso_login(
    email: str = "sarah.chen@microsoft.onmicrosoft.com",
    name: str = "Sarah Chen",
    role: str = "Employee",
    department: str = "Cloud Engineering",
    job_title: str = "Senior Cloud Architect"
) -> Tuple[bool, Optional[Dict[str, Any]], str]:
    """
    Simulates a Microsoft Entra ID OIDC SSO response with authentic Azure claims.
    Enables instant interactive testing and demonstration without live tenant credentials.
    """
    mock_oid = f"entra-oid-{abs(hash(email)) % 10000000:08d}"
    parts = name.split(" ", 1)
    given = parts[0]
    family = parts[1] if len(parts) > 1 else "User"

    simulated_claims = {
        "sub": mock_oid,
        "oid": mock_oid,
        "name": name,
        "displayName": name,
        "givenName": given,
        "surname": family,
        "mail": email,
        "userPrincipalName": email,
        "jobTitle": job_title,
        "department": department,
        "tid": "72f988bf-86f1-41af-91ab-2d7cd011db47",
        "ver": "2.0"
    }

    # If the user already exists, update their role if simulating an explicit role test
    with get_db_connection() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM users WHERE LOWER(email) = LOWER(?);", (email,))
        row = cursor.fetchone()
        if row and role:
            cursor.execute("UPDATE users SET role = ? WHERE id = ?;", (role, row["id"]))
            conn.commit()

    return process_entra_authenticated_user(simulated_claims, role_override=role)


def verify_entra_connection(tenant_id: str, client_id: str) -> Tuple[bool, str]:
    """
    Verify network connectivity to Microsoft Entra ID by validating its OpenID configuration.
    """
    if not tenant_id:
        return False, "Tenant ID cannot be empty."

    discovery_url = f"https://login.microsoftonline.com/{tenant_id}/v2.0/.well-known/openid-configuration"
    try:
        resp = requests.get(discovery_url, timeout=8)
        if resp.status_code == 200:
            data = resp.json()
            auth_ep = data.get("authorization_endpoint", "Found")
            return True, f"Successfully connected to Microsoft Entra ID Discovery! Authority validated for tenant: {tenant_id}"
        else:
            return False, f"Microsoft Entra ID responded with status code {resp.status_code}."
    except Exception as e:
        return False, f"Could not reach Microsoft Entra ID endpoints: {str(e)}"


# Backward compatible alias
test_entra_connection = verify_entra_connection
