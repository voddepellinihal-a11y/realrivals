"""Regression tests for Phase A of the security remediation (findings 1-6).

These tests describe the required behaviour first. They are expected to fail
against the unfixed code.
"""
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

from fastapi import HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from fastapi import FastAPI

from app.core.config import settings
from app.db import seed_private_users
from app.modules.auth import router as auth_router
from app.modules.auth.security import hash_token


def fake_request(host: str = "198.51.100.7"):
    return Request({"type": "http", "client": (host, 1234), "headers": []})


def cookie_value(response: Response, name: str):
    for header in response.headers.getlist("set-cookie"):
        if header.startswith(f"{name}="):
            return header.split(";", 1)[0].split("=", 1)[1]
    return None


def fake_user():
    user = MagicMock()
    user.id = uuid.uuid4()
    user.email = "rival1@realliferivals.com"
    user.username = "rival1"
    user.password_hash = "hash"
    user.email_verified = True
    user.profile_setup_complete = False
    user.is_active = True
    return user


class Finding1PasswordResetLeak(unittest.TestCase):
    def test_unknown_account_returns_generic_message_without_token(self):
        db = MagicMock()
        db.execute.return_value.scalar_one_or_none.return_value = None
        body = auth_router.forgot_password(
            auth_router.schemas.ForgotPasswordRequest(email="nobody@example.com"),
            fake_request(), db,
        )
        self.assertEqual(set(body), {"message"})
        self.assertNotIn("reset_token", body)
        self.assertNotIn("verification_token", body)

    def test_existing_and_unknown_accounts_get_identical_response(self):
        unknown_db = MagicMock()
        unknown_db.execute.return_value.scalar_one_or_none.return_value = None
        known_db = MagicMock()
        known_db.execute.return_value.scalar_one_or_none.return_value = fake_user()
        with patch("app.services.email.send_password_reset_email", return_value=False):
            known = auth_router.forgot_password(
                auth_router.schemas.ForgotPasswordRequest(email="rival1@realliferivals.com"),
                fake_request(), known_db,
            )
        unknown = auth_router.forgot_password(
            auth_router.schemas.ForgotPasswordRequest(email="nobody@example.com"),
            fake_request("198.51.100.8"), unknown_db,
        )
        self.assertEqual(known, unknown)

    def test_smtp_failure_never_returns_the_token(self):
        db = MagicMock()
        db.execute.return_value.scalar_one_or_none.return_value = fake_user()
        with patch("app.services.email.send_password_reset_email", return_value=False):
            body = auth_router.forgot_password(
                auth_router.schemas.ForgotPasswordRequest(email="rival1@realliferivals.com"),
                fake_request(), db,
            )
        self.assertNotIn("reset_token", body)
        self.assertNotIn("verification_token", body)
        self.assertFalse(any("token" in str(value).lower() for value in body.values()))

    def test_smtp_exception_is_handled_safely(self):
        db = MagicMock()
        db.execute.return_value.scalar_one_or_none.return_value = fake_user()
        with patch("app.services.email.send_password_reset_email", side_effect=RuntimeError("smtp")):
            body = auth_router.forgot_password(
                auth_router.schemas.ForgotPasswordRequest(email="rival1@realliferivals.com"),
                fake_request(), db,
            )
        self.assertFalse(any("token" in str(value).lower() for value in body.values()))

    def test_resend_verification_never_returns_the_token(self):
        db = MagicMock()
        db.execute.return_value.scalar_one_or_none.return_value = fake_user()
        with patch("app.services.email.send_verification_email", return_value=False):
            body = auth_router.resend_verification(
                auth_router.schemas.ResendVerificationRequest(email="rival1@realliferivals.com"),
                fake_request(), db,
            )
        self.assertNotIn("verification_token", body)

    def test_expired_and_reused_reset_tokens_are_rejected(self):
        for used_at, expires_at in (
            (None, datetime.now(timezone.utc) - timedelta(minutes=1)),
            (datetime.now(timezone.utc), datetime.now(timezone.utc) + timedelta(minutes=5)),
        ):
            token = MagicMock()
            token.used_at = used_at
            token.expires_at = expires_at
            token.user_id = uuid.uuid4()
            db = MagicMock()
            db.execute.return_value.scalars.return_value.first.return_value = token
            with self.assertRaises(HTTPException):
                auth_router.reset_password(
                    auth_router.schemas.ResetPasswordRequest(token="x" * 20, password="Password123!"),
                    db,
                )

    def test_reset_requests_are_rate_limited(self):
        db = MagicMock()
        db.execute.return_value.scalar_one_or_none.return_value = fake_user()
        with patch("app.services.email.send_password_reset_email", return_value=False):
            for _ in range(5):
                auth_router.forgot_password(
                    auth_router.schemas.ForgotPasswordRequest(email="flood@example.com"),
                    fake_request("198.51.100.99"), db,
                )
            with self.assertRaises(HTTPException) as caught:
                auth_router.forgot_password(
                    auth_router.schemas.ForgotPasswordRequest(email="flood@example.com"),
                    fake_request("198.51.100.99"), db,
                )
            self.assertEqual(caught.exception.status_code, 429)


class Finding2SeededPasswords(unittest.TestCase):
    def test_no_hardcoded_password_constants_remain(self):
        self.assertFalse(hasattr(seed_private_users, "DEV_RIVAL1_PASSWORD"))
        self.assertFalse(hasattr(seed_private_users, "DEV_RIVAL2_PASSWORD"))

    def test_missing_environment_passwords_do_not_invent_defaults(self):
        with patch.dict("os.environ", {}, clear=True), \
             patch.object(seed_private_users.settings, "ENVIRONMENT", "development"):
            self.assertEqual(seed_private_users.account_passwords(), ("", ""))

    def test_environment_passwords_are_used(self):
        env = {"RIVAL1_PASSWORD": "from-env-one", "RIVAL2_PASSWORD": "from-env-two"}
        with patch.dict("os.environ", env, clear=True), \
             patch.object(seed_private_users.settings, "ENVIRONMENT", "development"):
            self.assertEqual(seed_private_users.account_passwords(), ("from-env-one", "from-env-two"))

    def test_existing_account_is_not_overwritten_during_boot(self):
        env = {"RIVAL1_PASSWORD": "from-env-one", "RIVAL2_PASSWORD": "from-env-two"}
        existing = fake_user()
        db = MagicMock()
        db.execute.return_value.scalar_one_or_none.return_value = existing
        with patch.dict("os.environ", env, clear=True), \
             patch.object(seed_private_users.settings, "ENVIRONMENT", "production"), \
             patch.object(seed_private_users, "SessionLocal", return_value=db):
            seed_private_users.seed_private_users()
        db.add.assert_not_called()


class Finding3Onboarding(unittest.TestCase):
    def test_completed_onboarding_cannot_be_repeated(self):
        user = fake_user()
        user.profile_setup_complete = True
        with self.assertRaises(HTTPException) as caught:
            auth_router.complete_onboarding(
                auth_router.schemas.OnboardingRequest(
                    full_name="A B", username="someone", new_password="Password123!",
                    timezone="UTC",
                ),
                user, MagicMock(),
            )
        self.assertEqual(caught.exception.status_code, 409)

    def test_authenticated_password_change_requires_current_password(self):
        change_password = getattr(auth_router, "change_password", None)
        self.assertIsNotNone(change_password)
        user = fake_user()
        with patch.object(auth_router.security, "verify_password", return_value=False):
            with self.assertRaises(HTTPException):
                change_password(
                    auth_router.schemas.ChangePasswordRequest(
                        current_password="wrong", new_password="Password123!"
                    ),
                    user, MagicMock(), Response(),
                )

    def test_authenticated_password_change_revokes_sessions(self):
        change_password = getattr(auth_router, "change_password", None)
        self.assertIsNotNone(change_password)
        user = fake_user()
        db = MagicMock()
        with patch.object(auth_router.security, "verify_password", return_value=True):
            change_password(
                auth_router.schemas.ChangePasswordRequest(
                    current_password="correct", new_password="Password123!"
                ),
                user, db, Response(),
            )
        self.assertTrue(any("revoke" in str(call).lower() or "update" in str(call).lower()
                            for call in db.execute.call_args_list))


class Finding4SessionTokens(unittest.TestCase):
    def test_session_returns_the_raw_token_that_was_hashed(self):
        db = MagicMock()
        result = auth_router._create_session(db, uuid.uuid4())
        session, raw_token = result
        self.assertEqual(session.refresh_token_hash, hash_token(raw_token))

    def test_login_cookie_matches_the_stored_session_hash(self):
        user = fake_user()
        db = MagicMock()
        db.execute.return_value.scalar_one_or_none.return_value = user
        response = Response()
        with patch.object(auth_router.security, "verify_password", return_value=True):
            auth_router.login(auth_router.schemas.LoginRequest(
                email=user.email, password="Password123!"
            ), response, db)
        saved = [call.args[0] for call in db.add.call_args_list][0]
        cookie = cookie_value(response, "refresh_token")
        self.assertIsNotNone(cookie)
        self.assertEqual(saved.refresh_token_hash, hash_token(cookie))

    def test_logout_revokes_the_active_session(self):
        session = MagicMock()
        session.revoked_at = None
        db = MagicMock()
        db.execute.return_value.scalars.return_value.first.return_value = session
        raw = "raw-refresh-token"
        auth_router.logout(Response(), raw, db)
        self.assertIsNotNone(session.revoked_at)

    def test_refresh_rotates_and_rejects_the_old_token(self):
        old = MagicMock()
        old.id = uuid.uuid4()
        old.user_id = uuid.uuid4()
        old.revoked_at = None
        old.expires_at = datetime.now(timezone.utc) + timedelta(days=1)
        lookup = MagicMock()
        lookup.scalars.return_value.first.return_value = old
        claimed = MagicMock()
        claimed.rowcount = 1
        db = MagicMock()
        db.execute.side_effect = [lookup, claimed]
        response = Response()
        with patch.object(auth_router, "_create_session", return_value=(MagicMock(expires_at=datetime.now(timezone.utc) + timedelta(days=7)), "new-token")):
            auth_router.refresh(response, "old-token", db)
        rotation = str(db.execute.call_args_list[1].args[0].compile())
        self.assertIn("UPDATE AUTH_SESSIONS", rotation.upper())
        self.assertIn("REVOKED_AT", rotation.upper())
        self.assertEqual(cookie_value(response, "refresh_token"), "new-token")


class Finding5Cors(unittest.TestCase):
    def test_wildcard_origins_are_rejected(self):
        with patch.object(settings, "CORS_ORIGINS", "*"):
            with self.assertRaises(ValueError):
                _ = settings.cors_origins

    def test_allowlist_is_used_with_credentials(self):
        with patch.object(settings, "CORS_ORIGINS", "https://app.example.com"), \
             patch.object(settings, "FRONTEND_URL", ""):
            origins = settings.cors_origins
        self.assertEqual(origins, ["https://app.example.com"])
        app = FastAPI()
        app.add_middleware(CORSMiddleware, allow_origins=origins,
                           allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
        client = TestClient(app)

        @app.get("/ping")
        def ping():
            return {"ok": True}

        allowed = client.get("/ping", headers={"Origin": "https://app.example.com"})
        denied = client.get("/ping", headers={"Origin": "https://evil.example.com"})
        self.assertEqual(allowed.headers.get("access-control-allow-origin"),
                         "https://app.example.com")
        self.assertNotIn("access-control-allow-origin", denied.headers)


class Finding6ProofUrlValidation(unittest.TestCase):
    def test_only_safe_schemes_and_valid_image_data_urls_are_allowed(self):
        from app.modules.submission.validation import validate_proof_url

        self.assertEqual(validate_proof_url("https://example.com/a.png", "link"),
                         "https://example.com/a.png")
        self.assertEqual(validate_proof_url("http://example.com", "link"), "http://example.com")
        image = "data:image/png;base64,iVBORw0KGgo="
        self.assertEqual(validate_proof_url(image, "photo"), image)
        for bad in ("javascript:alert(1)", "vbscript:msgbox", "data:text/html,<script>",
                    "not a url", "https://"):
            with self.assertRaises(HTTPException):
                validate_proof_url(bad, "link")


if __name__ == "__main__":
    unittest.main()
