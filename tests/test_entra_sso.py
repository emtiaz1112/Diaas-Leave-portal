"""
Verification Tests for Microsoft Entra ID (Azure AD) OIDC Single Sign-On.
Tests configuration retrieval, authorization URL construction, JWT decoding,
user lookup, automated employee onboarding / auto-provisioning, and simulation.
"""

import pytest
from datetime import date
from database.schema import setup_database
from database.connection import execute_query
from services.entra_sso_service import (
    get_entra_sso_config,
    build_entra_auth_url,
    decode_jwt_payload_unverified,
    process_entra_authenticated_user,
    simulate_entra_sso_login,
    verify_entra_connection as check_entra_connection
)
from services.settings_service import update_setting
from config import db_config, policy_config


@pytest.fixture(autouse=True)
def setup_sso_test_db(tmp_path):
    """Isolate database for Entra SSO verification."""
    test_db = tmp_path / "test_entra_sso.db"
    setup_database(test_db)
    orig_path = db_config.DB_PATH
    object.__setattr__(db_config, "DB_PATH", test_db)
    yield
    object.__setattr__(db_config, "DB_PATH", orig_path)


@pytest.fixture
def admin_user():
    return {"user_id": 1, "username": "admin", "role": policy_config.ROLE_ADMIN}


def test_entra_sso_config_retrieval():
    """Verify default Entra SSO settings are retrieved correctly."""
    cfg = get_entra_sso_config()
    assert cfg["enabled"] is True
    assert cfg["tenant_id"] == "common"
    assert "oauth2/v2.0/authorize" in cfg["auth_endpoint"]
    assert "oauth2/v2.0/token" in cfg["token_endpoint"]
    assert cfg["auto_provision"] is True
    assert cfg["default_role"] == "Employee"


def test_build_entra_auth_url():
    """Verify construction of Microsoft Entra ID authorization redirect URL."""
    url = build_entra_auth_url(state="test_csrf_token_123")
    assert "https://login.microsoftonline.com/common/oauth2/v2.0/authorize" in url
    assert "response_type=code" in url
    assert "prompt=select_account" in url
    assert "state=test_csrf_token_123" in url


def test_jwt_payload_decoding():
    """Verify safe JWT payload extraction without signature validation."""
    # Header: {"alg":"none"} -> eyJhbGciOiJub25lIn0
    # Payload: {"name":"John Doe","email":"john@contoso.com","oid":"12345"}
    # -> eyJuYW1lIjoiSm9obiBEb2UiLCJlbWFpbCI6ImpvaG5AY29udG9zby5jb20iLCJvaWQiOiIxMjM0NSJ9
    mock_token = "eyJhbGciOiJub25lIn0.eyJuYW1lIjoiSm9obiBEb2UiLCJlbWFpbCI6ImpvaG5AY29udG9zby5jb20iLCJvaWQiOiIxMjM0NSJ9."
    payload = decode_jwt_payload_unverified(mock_token)
    assert payload.get("name") == "John Doe"
    assert payload.get("email") == "john@contoso.com"
    assert payload.get("oid") == "12345"


def test_process_entra_existing_user():
    """Verify existing user signing in via Entra ID has their session and audit log updated."""
    # admin@company.com is seeded by default
    claims = {
        "email": "admin@company.com",
        "name": "System Administrator",
        "oid": "azure-oid-admin-999"
    }
    ok, user_dict, msg = process_entra_authenticated_user(claims)
    assert ok is True
    assert user_dict is not None
    assert user_dict["email"] == "admin@company.com"

    # Verify users table was updated
    row = execute_query("SELECT auth_provider, entra_oid FROM users WHERE email = 'admin@company.com';", fetch_one=True)
    assert row["auth_provider"] == "entra_sso"
    assert row["entra_oid"] == "azure-oid-admin-999"


def test_process_entra_auto_provision_new_user():
    """Verify new user without existing account is automatically provisioned with employee profile & quotas."""
    claims = {
        "mail": "clara.oswald@microsoft.com",
        "displayName": "Clara Oswald",
        "givenName": "Clara",
        "surname": "Oswald",
        "jobTitle": "Lead DevOps Architect",
        "department": "Platform Engineering",
        "id": "azure-oid-clara-001"
    }
    ok, user_dict, msg = process_entra_authenticated_user(claims)
    assert ok is True
    assert user_dict is not None
    assert user_dict["email"] == "clara.oswald@microsoft.com"
    assert user_dict["role"] == "Employee"

    # Verify employee record created
    emp = execute_query("SELECT * FROM employees WHERE email = 'clara.oswald@microsoft.com';", fetch_one=True)
    assert emp is not None
    assert emp["first_name"] == "Clara"
    assert emp["last_name"] == "Oswald"
    assert emp["designation"] == "Lead DevOps Architect"

    # Verify department created
    dept = execute_query("SELECT * FROM departments WHERE id = ?;", (emp["department_id"],), fetch_one=True)
    assert dept["name"] == "Platform Engineering"

    # Verify leave balances initialized
    balances = execute_query("SELECT * FROM leave_balances WHERE employee_id = ?;", (emp["id"],), fetch_all=True)
    assert len(balances) >= 3  # CL, SL, EL initialized


def test_process_entra_auto_provision_disabled(admin_user):
    """Verify error is returned when user does not exist and auto-provisioning is turned off."""
    update_setting("entra_auto_provision", "False", admin_user)

    claims = {
        "mail": "stranger@external.com",
        "name": "Unknown User",
        "id": "azure-oid-stranger"
    }
    ok, user_dict, msg = process_entra_authenticated_user(claims)
    assert ok is False
    assert user_dict is None
    assert "Auto-provisioning is disabled" in msg


def test_simulate_entra_sso_login():
    """Verify interactive sandbox simulation provisions or logs in successfully."""
    ok, user_dict, msg = simulate_entra_sso_login(
        email="alex.turner@diaas.onmicrosoft.com",
        name="Alex Turner",
        role="Manager",
        department="Operations",
        job_title="Operations Director"
    )
    assert ok is True
    assert user_dict["email"] == "alex.turner@diaas.onmicrosoft.com"
    assert user_dict["role"] == "Manager"


def test_verify_entra_connection_empty_tenant():
    """Verify validation when tenant ID is missing."""
    ok, msg = check_entra_connection("", "client-id")
    assert ok is False
    assert "Tenant ID cannot be empty" in msg


def test_oidc_state_nonce_and_jwks_verification():
    """Verify OIDC state/nonce binding, JWKS RS256 ID token verification, and cookie attrs."""
    import base64
    import hashlib
    import json
    import time
    from services.entra_sso_service import (
        create_oidc_state_token,
        verify_oidc_state_token,
        verify_entra_id_token,
    )
    from services.auth_service import _build_session_cookie_attrs
    from config import app_config, security_config

    # 1. URL includes state & nonce
    url = build_entra_auth_url(state="s123", nonce="n456")
    assert "state=s123" in url
    assert "nonce=n456" in url

    # 2. Signed OIDC state token verification
    st_tok = create_oidc_state_token("s123", "n456")
    ok, nonce, _ = verify_oidc_state_token(st_tok, "s123")
    assert ok is True and nonce == "n456"
    ok_bad, _, _ = verify_oidc_state_token(st_tok, "wrong_state")
    assert ok_bad is False

    # 3. RS256 JWKS signature & claims verification (512-bit RSA test key)
    p = 2**256 - 189
    q = 2**256 - 357
    n = p * q
    e = 65537
    d = pow(e, -1, (p - 1) * (q - 1))
    k = (n.bit_length() + 7) // 8

    def _b64u(b: bytes) -> str:
        return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")

    jwk = {
        "kty": "RSA",
        "kid": "test-kid-1",
        "n": _b64u(n.to_bytes(k, "big")),
        "e": _b64u(e.to_bytes((e.bit_length() + 7) // 8, "big")),
    }
    header_b64 = _b64u(json.dumps({"alg": "RS256", "kid": "test-kid-1"}).encode("utf-8"))
    claims = {
        "iss": "https://login.microsoftonline.com/tenant-1/v2.0",
        "aud": "",
        "exp": int(time.time()) + 300,
        "nonce": "n456",
        "email": "admin@company.com",
    }
    payload_b64 = _b64u(json.dumps(claims).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    t = bytes.fromhex("3031300d060960864801650304020105000420") + hashlib.sha256(signing_input).digest()
    em = b"\x00\x01" + (b"\xff" * (k - len(t) - 3)) + b"\x00" + t
    sig = pow(int.from_bytes(em, "big"), d, n).to_bytes(k, "big")
    id_token = f"{header_b64}.{payload_b64}.{_b64u(sig)}"

    v_ok, v_claims, v_msg = verify_entra_id_token(id_token, expected_nonce="n456", jwks_override=[jwk])
    assert v_ok is True, v_msg
    assert v_claims["email"] == "admin@company.com"

    # Nonce mismatch fails
    bad_nonce_ok, _, _ = verify_entra_id_token(id_token, expected_nonce="wrong", jwks_override=[jwk])
    assert bad_nonce_ok is False

    # Tampered signature fails
    tampered = f"{header_b64}.{payload_b64}.{_b64u(b'bad' + sig[3:])}"
    bad_sig_ok, _, _ = verify_entra_id_token(tampered, expected_nonce="n456", jwks_override=[jwk])
    assert bad_sig_ok is False

    # 4. Cookie attributes reflect SESSION_EXPIRY_HOURS & Secure in production
    expected_age = int(security_config.SESSION_EXPIRY_HOURS * 3600)
    attrs_dev = _build_session_cookie_attrs(expected_age)
    assert f"max-age={expected_age}" in attrs_dev
    orig_env = app_config.APP_ENV
    object.__setattr__(app_config, "APP_ENV", "production")
    try:
        attrs_prod = _build_session_cookie_attrs(expected_age)
        assert "; Secure" in attrs_prod
    finally:
        object.__setattr__(app_config, "APP_ENV", orig_env)
