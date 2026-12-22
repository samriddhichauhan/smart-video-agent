"""Authentication: registration, hashing, login, tokens, refresh rotation, logout, revocation."""

import time
import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from sqlalchemy import select

from api import security
from conftest import TEST_JWT_SECRET, register_and_login
from core.exceptions import ConfigurationError
from db.models import RefreshToken, User

PW = "sup3r-secret-pw"


# ---------------------------------------------------------------- registration

def test_register_returns_public_fields_only(client):
    r = client.post("/api/v1/auth/register", json={"email": "New@Example.COM", "password": PW, "display_name": "N"})
    assert r.status_code == 201
    body = r.json()
    assert set(body) == {"id", "email", "display_name", "created_at"}
    assert body["email"] == "new@example.com"  # normalized


def test_password_is_hashed_with_argon2_never_plaintext(client, session_factory):
    client.post("/api/v1/auth/register", json={"email": "h@example.com", "password": PW})
    with session_factory() as db:
        user = db.scalar(select(User).where(User.email == "h@example.com"))
    assert user.password_hash.startswith("$argon2id$")
    assert PW not in user.password_hash
    # Same password, different users -> different hashes (salted).
    client.post("/api/v1/auth/register", json={"email": "h2@example.com", "password": PW})
    with session_factory() as db:
        other = db.scalar(select(User).where(User.email == "h2@example.com"))
    assert other.password_hash != user.password_hash


def test_refresh_tokens_stored_only_as_hash(alice, session_factory):
    with session_factory() as db:
        rows = db.scalars(select(RefreshToken)).all()
    assert len(rows) == 1
    assert rows[0].token_hash != alice.tokens["refresh_token"]
    assert rows[0].token_hash == security.hash_refresh_token(alice.tokens["refresh_token"])


def test_duplicate_email_rejected_case_insensitively(client):
    client.post("/api/v1/auth/register", json={"email": "dup@example.com", "password": PW})
    r = client.post("/api/v1/auth/register", json={"email": "DUP@example.com", "password": PW})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "email_taken"


@pytest.mark.parametrize("password,reason", [
    ("short1", "at least 10"),
    ("onlyletterslong", "letter and one digit"),
    ("1234567890123", "letter and one digit"),
    ("aaaaaaaaaa1", "repetitive"),
    ("a1" + "x" * 200, "at most 128"),
])
def test_weak_passwords_rejected(client, password, reason):
    r = client.post("/api/v1/auth/register", json={"email": "w@example.com", "password": password})
    assert r.status_code == 422
    assert reason in r.text


@pytest.mark.parametrize("email", ["not-an-email", "a@", "@b.com", ""])
def test_invalid_email_rejected(client, email):
    assert client.post("/api/v1/auth/register", json={"email": email, "password": PW}).status_code == 422


# ---------------------------------------------------------------- login

def test_login_wrong_password_and_unknown_email_look_identical(client):
    register_and_login(client, "real@example.com")
    wrong = client.post("/api/v1/auth/login", json={"email": "real@example.com", "password": "wrong-pass-1"})
    unknown = client.post("/api/v1/auth/login", json={"email": "ghost@example.com", "password": "wrong-pass-1"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"error": {"code": "not_authenticated", "message": "Invalid email or password."}}


def test_login_is_case_insensitive_on_email(client):
    register_and_login(client, "case@example.com")
    assert client.post("/api/v1/auth/login", json={"email": "CASE@Example.com", "password": PW}).status_code == 200


def test_inactive_user_cannot_log_in_or_use_tokens(alice, session_factory):
    with session_factory() as db:
        db.get(User, uuid.UUID(alice.user["id"])).is_active = False
        db.commit()
    assert alice.client.post("/api/v1/auth/login", json={"email": alice.email, "password": PW}).status_code == 401
    assert alice.get("/api/v1/auth/me").status_code == 401


def test_token_response_shape(alice):
    t = alice.tokens
    assert t["token_type"] == "bearer"
    assert 0 < t["expires_in"] <= 15 * 60
    assert t["access_token"] != t["refresh_token"]


def test_me(alice):
    r = alice.get("/api/v1/auth/me")
    assert r.status_code == 200 and r.json()["email"] == "alice@example.com"


# ---------------------------------------------------------------- access token validation

def _forge(payload, secret=TEST_JWT_SECRET, alg="HS256"):
    base = {"sub": str(uuid.uuid4()), "type": "access", "jti": uuid.uuid4().hex,
            "iss": "ai-video-assistant", "iat": int(time.time()), "exp": int(time.time()) + 600}
    return jwt.encode({**base, **payload}, secret, algorithm=alg)


@pytest.mark.parametrize("header", [
    None, "Bearer", "Bearer garbage", "Basic dXNlcjpwYXNz", "Token abc",
])
def test_bad_authorization_headers(client, header):
    headers = {"Authorization": header} if header else {}
    r = client.get("/api/v1/auth/me", headers=headers)
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == "Bearer"


def test_tampered_and_forged_tokens_rejected(alice):
    me = lambda tok: alice.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code
    access = alice.tokens["access_token"]
    head, payload, sig = access.split(".")
    assert me(f"{head}.{payload}.{sig[:-2]}xx") == 401                      # bad signature
    assert me(_forge({"sub": alice.user["id"]}, secret="x" * 40)) == 401    # wrong key
    assert me(_forge({"sub": alice.user["id"], "exp": int(time.time()) - 5})) == 401  # expired
    assert me(_forge({"sub": alice.user["id"], "iss": "someone-else"})) == 401        # wrong issuer
    assert me(_forge({"sub": alice.user["id"], "type": "refresh"})) == 401  # wrong type
    assert me(_forge({"sub": str(uuid.uuid4())})) == 401                    # unknown user
    unsigned = jwt.encode({"sub": alice.user["id"], "type": "access", "jti": "x", "iss": "ai-video-assistant",
                           "iat": int(time.time()), "exp": int(time.time()) + 60}, None, algorithm="none")
    assert me(unsigned) == 401                                              # alg=none
    assert me(_forge({"sub": alice.user["id"]})) == 200                     # sanity: valid forge works


def test_refresh_token_is_not_an_access_token(alice):
    r = alice.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {alice.tokens['refresh_token']}"})
    assert r.status_code == 401


def test_expired_access_token(alice, set_env):
    set_env(ACCESS_TOKEN_MINUTES="1")
    token, _ = security.create_access_token(uuid.UUID(alice.user["id"]))
    payload = jwt.decode(token, TEST_JWT_SECRET, algorithms=["HS256"], issuer="ai-video-assistant")
    expired = _forge({**payload, "exp": payload["iat"] - 1})
    assert alice.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


# ---------------------------------------------------------------- refresh rotation

def test_refresh_rotates_tokens(alice):
    r = alice.client.post("/api/v1/auth/refresh", json={"refresh_token": alice.tokens["refresh_token"]})
    assert r.status_code == 200
    new = r.json()
    assert new["refresh_token"] != alice.tokens["refresh_token"]
    assert alice.client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new['access_token']}"}).status_code == 200


def test_refresh_token_reuse_revokes_whole_family(alice):
    old = alice.tokens["refresh_token"]
    new = alice.client.post("/api/v1/auth/refresh", json={"refresh_token": old}).json()["refresh_token"]
    # Attacker replays the old (already rotated) token:
    assert alice.client.post("/api/v1/auth/refresh", json={"refresh_token": old}).status_code == 401
    # ...which also kills the legitimate newer token.
    assert alice.client.post("/api/v1/auth/refresh", json={"refresh_token": new}).status_code == 401


def test_refresh_other_sessions_unaffected_by_reuse(client):
    a1 = register_and_login(client, "multi@example.com")
    a2 = client.post("/api/v1/auth/login", json={"email": "multi@example.com", "password": PW}).json()
    old = a1.tokens["refresh_token"]
    client.post("/api/v1/auth/refresh", json={"refresh_token": old})
    client.post("/api/v1/auth/refresh", json={"refresh_token": old})  # reuse -> family 1 revoked
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": a2["refresh_token"]}).status_code == 200


def test_unknown_and_expired_refresh_tokens(alice, session_factory):
    assert alice.client.post("/api/v1/auth/refresh", json={"refresh_token": "x" * 40}).status_code == 401
    with session_factory() as db:
        for row in db.scalars(select(RefreshToken)):
            row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    assert alice.client.post("/api/v1/auth/refresh", json={"refresh_token": alice.tokens["refresh_token"]}).status_code == 401


# ---------------------------------------------------------------- logout / revocation

def test_logout_revokes_access_and_refresh_token(alice):
    assert alice.post("/api/v1/auth/logout", json={"refresh_token": alice.tokens["refresh_token"]}).status_code == 204
    r = alice.get("/api/v1/auth/me")
    assert r.status_code == 401 and "revoked" in r.json()["error"]["message"]
    assert alice.client.post("/api/v1/auth/refresh", json={"refresh_token": alice.tokens["refresh_token"]}).status_code == 401


def test_logout_without_body_revokes_access_token(alice):
    assert alice.post("/api/v1/auth/logout").status_code == 204
    assert alice.get("/api/v1/auth/me").status_code == 401


def test_logout_only_affects_that_session(client):
    s1 = register_and_login(client, "two@example.com")
    tokens2 = client.post("/api/v1/auth/login", json={"email": "two@example.com", "password": PW}).json()
    s1.post("/api/v1/auth/logout", json={"refresh_token": s1.tokens["refresh_token"]})
    h2 = {"Authorization": f"Bearer {tokens2['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=h2).status_code == 200
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": tokens2["refresh_token"]}).status_code == 200


def test_logout_all_revokes_every_session(client):
    s1 = register_and_login(client, "all@example.com")
    tokens2 = client.post("/api/v1/auth/login", json={"email": "all@example.com", "password": PW}).json()
    time.sleep(1.05)  # JWT iat has 1-second resolution
    assert s1.post("/api/v1/auth/logout-all").status_code == 204
    h2 = {"Authorization": f"Bearer {tokens2['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=h2).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": tokens2["refresh_token"]}).status_code == 401
    # Logging in again afterwards works.
    fresh = client.post("/api/v1/auth/login", json={"email": "all@example.com", "password": PW}).json()
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {fresh['access_token']}"}).status_code == 200


def test_purge_expired_tokens(alice, session_factory):
    from api.auth_service import purge_expired_tokens
    alice.post("/api/v1/auth/logout", json={"refresh_token": alice.tokens["refresh_token"]})
    with session_factory() as db:
        assert purge_expired_tokens(db) == 0
        for row in db.scalars(select(RefreshToken)):
            row.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
        db.commit()
        assert purge_expired_tokens(db) == 1


# ---------------------------------------------------------------- secrets / config

def test_jwt_secret_required_in_production(set_env, monkeypatch):
    monkeypatch.delenv("JWT_SECRET_KEY")
    s = set_env(APP_ENV="production")
    with pytest.raises(ConfigurationError):
        security.get_jwt_secret(s)


def test_short_jwt_secret_rejected(set_env):
    with pytest.raises(ConfigurationError, match="at least 32"):
        security.get_jwt_secret(set_env(JWT_SECRET_KEY="too-short"))


def test_dev_without_secret_uses_ephemeral_key(set_env, monkeypatch):
    monkeypatch.delenv("JWT_SECRET_KEY")
    s = set_env(APP_ENV="development")
    assert len(security.get_jwt_secret(s)) >= 32


def test_secrets_not_in_settings_repr(set_env):
    s = set_env(DATABASE_URL="postgresql://u:db-password-123@h/db", JWT_SECRET_KEY="j" * 40)
    assert "db-password-123" not in repr(s) and "j" * 40 not in repr(s)


def test_tokens_and_passwords_never_logged(client, caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    u = register_and_login(client, "log@example.com")
    client.post("/api/v1/auth/refresh", json={"refresh_token": u.tokens["refresh_token"]})
    for secret in (PW, u.tokens["access_token"], u.tokens["refresh_token"]):
        assert secret not in caplog.text
