"""Verify registration, activation, cookies, revocation and password resets."""

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.db import IntegrityError, transaction
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.test import APIClient
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken
from rest_framework_simplejwt.tokens import AccessToken

from auth_app.models import LoginSession, User
from auth_app.tasks import send_account_email
from auth_app.tokens import activation_token

from .base import PASSWORD, BackendTestCase


class RegistrationTests(BackendTestCase):
    """Verify account validation and email-gated activation."""

    def payload(self, **values):
        """Return a valid registration payload with optional replacements."""
        return {
            "email": "NEW@example.com",
            "password": PASSWORD,
            "confirmed_password": PASSWORD,
            **values,
        }

    def test_registration_hashes_password_and_queues_after_commit(self):
        """Persist an inactive account and never expose its activation
        secret.
        """
        with self.captureOnCommitCallbacks(execute=True):
            response = self.post("/api/register/", self.payload())
        self.assert_status(response, 201)
        user = User.objects.get(email="new@example.com")
        self.assertFalse(user.is_active)
        self.assertTrue(user.check_password(PASSWORD))
        self.assertNotEqual(user.password, PASSWORD)
        self.mail_queue.assert_called_once_with(user.pk, "activate")
        self.assertNotIn("token", response.data)

    def test_registration_does_not_enqueue_before_commit(self):
        """Keep queue work outside transactions that might still roll back."""
        with self.captureOnCommitCallbacks() as callbacks:
            self.post("/api/register/", self.payload())
            self.mail_queue.assert_not_called()
        self.assertEqual(len(callbacks), 1)

    def test_duplicate_email_is_case_insensitive(self):
        """Use a generic error for already registered addresses."""
        self.account(email="new@example.com")
        response = self.post("/api/register/", self.payload())
        self.assert_status(response, 400)
        self.assertNotIn("exists", str(response.data))
        self.assertEqual(User.objects.count(), 1)

    def test_database_enforces_case_insensitive_email_uniqueness(self):
        """Prevent concurrent registrations from bypassing serializer
        checks.
        """
        self.account(email="new@example.com")
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(username="other", email="NEW@example.com")

    def test_invalid_registration_payloads(self):
        """Reject mismatched, weak, missing and malformed inputs."""
        for values in [
            {"confirmed_password": "different"},
            {"email": "bad"},
            {"password": "123", "confirmed_password": "123"},
        ]:
            response = self.post("/api/register/", self.payload(**values))
            self.assert_status(response, 400)
        response = self.post("/api/register/", {})
        self.assert_status(response, 400)
        self.assertEqual(User.objects.count(), 0)

    def test_activation_is_single_use_and_does_not_accept_reset_token(self):
        """Activate exactly once and keep token purposes separate."""
        user = self.account(active=False)
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        reset = default_token_generator.make_token(user)
        prefix = f"/api/activate/{uid}/"
        self.assert_status(self.client.get(f"{prefix}{reset}/"), 400)
        token = activation_token.make_token(user)
        self.assert_status(self.client.get(f"{prefix}{token}/"), 200)
        self.assert_status(self.client.get(f"{prefix}{token}/"), 400)
        user.refresh_from_db()
        self.assertTrue(user.is_active)

    def test_invalid_and_expired_activation_links(self):
        """Return a controlled error for malformed or timed-out links."""
        user = self.account(active=False)
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = activation_token.make_token(user)
        with self.settings(PASSWORD_RESET_TIMEOUT=-1):
            response = self.client.get(f"/api/activate/{uid}/{token}/")
        self.assert_status(response, 400)
        self.assert_status(self.client.get("/api/activate/invalid/bad/"), 400)

    def test_superuser_creation_matches_unmodified_entrypoint(self):
        """Keep the username/email/password admin startup contract intact."""
        with self.captureOnCommitCallbacks(execute=True):
            user = User.objects.create_superuser(
                username="admin", email="admin@example.com", password=PASSWORD
            )
        self.assertTrue(user.is_active and user.is_staff and user.is_superuser)
        self.mail_queue.assert_not_called()


class SessionTests(BackendTestCase):
    """Verify signed cookies and immediate session revocation."""

    def test_login_sets_http_only_cookies_and_expected_user(self):
        """Return public account fields and protect authentication cookies."""
        response = self.login()
        self.assert_status(response)
        profile = response.data["user"]
        self.assertEqual(profile["username"], "viewer@example.com")
        self.assertNotIn("password", str(response.data))
        for name in ["access_token", "refresh_token"]:
            self.check_cookie(response.cookies[name])

    def check_cookie(self, cookie):
        """Assert the host-only cookie flags expected by the local frontend."""
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertEqual(cookie["path"], "/")
        self.assertFalse(cookie["domain"])

    def test_login_failures_are_indistinguishable(self):
        """Hide whether an email, password or activation state was wrong."""
        self.account(active=False)
        data = {"email": "viewer@example.com", "password": PASSWORD}
        inactive = self.post("/api/login/", data)
        data["email"] = "missing@example.com"
        missing = self.post("/api/login/", data)
        self.assert_status(inactive, 401)
        self.assertEqual(missing.data, inactive.data)

    def test_logout_revokes_copied_access_and_refresh_tokens(self):
        """A copied cookie pair must stop working immediately after logout."""
        self.login()
        copied = APIClient()
        copied.cookies = self.client.cookies.copy()
        self.assert_status(self.post("/api/logout/", {}), 200)
        self.assert_status(copied.get("/api/video/"), 401)
        self.assert_status(
            copied.post("/api/token/refresh/", {}, format="json"), 401
        )
        self.assertEqual(BlacklistedToken.objects.count(), 1)
        self.assertTrue(LoginSession.objects.get().revoked)

    def test_refresh_and_logout_work_with_expired_access(self):
        """Refresh-cookie endpoints must ignore a stale access cookie."""
        self.login()
        self.client.cookies["access_token"] = "expired"
        response = self.post("/api/token/refresh/", {})
        self.assert_status(response, 200)
        self.assert_status(self.client.get("/api/video/"), 200)
        self.client.cookies["access_token"] = "expired"
        self.assert_status(self.post("/api/logout/", {}), 200)

    def test_missing_and_invalid_refresh_cookies(self):
        """Follow the documented 400/401 distinction."""
        self.assert_status(self.post("/api/token/refresh/", {}), 400)
        self.client.cookies["refresh_token"] = "invalid"
        self.assert_status(self.post("/api/token/refresh/", {}), 401)
        response = self.post("/api/logout/", {})
        self.assert_status(response, 401)
        self.assertEqual(response.cookies["access_token"]["max-age"], 0)
        self.assertEqual(response.cookies["refresh_token"]["max-age"], 0)

    def test_token_types_are_not_interchangeable(self):
        """Reject refresh tokens used as access cookies and vice versa."""
        self.login()
        refresh = self.client.cookies["refresh_token"].value
        access = self.client.cookies["access_token"].value
        self.client.cookies["access_token"] = refresh
        self.assert_status(self.client.get("/api/video/"), 401)
        self.client.cookies["refresh_token"] = access
        self.assert_status(self.post("/api/token/refresh/", {}), 401)

    def test_inactive_accounts_and_expired_sessions_are_rejected(self):
        """Validate database state on every protected request."""
        user = self.account()
        self.login(user)
        user.is_active = False
        user.save()
        self.assert_status(self.client.get("/api/video/"), 401)
        user.is_active = True
        user.save()
        LoginSession.objects.update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assert_status(self.client.get("/api/video/"), 401)

    def test_invalid_session_claim_returns_401(self):
        """Malformed session identifiers must never cause a server error."""
        user = self.account()
        token = AccessToken.for_user(user)
        token["sid"] = "malformed"
        self.client.cookies["access_token"] = str(token)
        self.assert_status(self.client.get("/api/video/"), 401)

    def test_untrusted_origins_and_simple_form_posts_are_rejected(self):
        """Protect cookie writes without requiring frontend CSRF changes."""
        self.login()
        response = self.post(
            "/api/logout/", {}, HTTP_ORIGIN="https://evil.example"
        )
        self.assert_status(response, 403)
        response = self.client.post("/api/logout/", {}, format="multipart")
        self.assert_status(response, 403)
        response = self.post(
            "/api/logout/", {}, HTTP_SEC_FETCH_SITE="cross-site"
        )
        self.assert_status(response, 403)

    def test_cors_preflight_allows_frontend_credentials(self):
        """Allow the supplied local frontend to include HttpOnly cookies."""
        response = self.client.options(
            "/api/login/",
            HTTP_ORIGIN="http://127.0.0.1:5500",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type",
        )
        self.assertEqual(
            response["Access-Control-Allow-Origin"], "http://127.0.0.1:5500"
        )
        self.assertEqual(response["Access-Control-Allow-Credentials"], "true")

    def test_secure_cookie_configuration(self):
        """Honor explicit HTTPS cookie configuration."""
        with self.settings(COOKIE_SECURE=True):
            response = self.login()
        self.assertTrue(response.cookies["access_token"]["secure"])
        self.assertTrue(response.cookies["refresh_token"]["secure"])


class PasswordTests(BackendTestCase):
    """Verify private reset requests and one-use password changes."""

    def reset_url(self, user):
        """Generate a real Django reset token and frontend-compatible uid."""
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        return f"/api/password_confirm/{uid}/{token}/"

    def test_reset_request_hides_account_existence(self):
        """Only send eligible emails while returning an identical response."""
        user = self.account()
        with patch("auth_app.api.views.enqueue_account_email") as queue:
            known = self.post("/api/password_reset/", {"email": user.email})
            unknown = self.post(
                "/api/password_reset/", {"email": "none@example.com"}
            )
        self.assert_status(known, 200)
        self.assertEqual(known.data, unknown.data)
        queue.assert_called_once_with(user.pk, "reset")

    def test_password_change_is_hashed_single_use_and_revokes_sessions(self):
        """Invalidate old passwords, login sessions and the consumed link."""
        user = self.account()
        self.login(user)
        url = self.reset_url(user)
        data = self.new_password_data()
        self.assert_status(self.post(url, data))
        user.refresh_from_db()
        self.assertTrue(user.check_password(data["new_password"]))
        self.assertFalse(user.check_password(PASSWORD))
        self.assertTrue(LoginSession.objects.get().revoked)
        self.assert_status(self.post(url, data), 400)

    def new_password_data(self):
        """Return a matching replacement password pair."""
        return {
            "new_password": PASSWORD + "new",
            "confirm_password": PASSWORD + "new",
        }

    def test_weak_mismatched_and_expired_reset_attempts(self):
        """Keep the old password on every invalid password reset."""
        user = self.account()
        url = self.reset_url(user)
        for data in [
            {"new_password": "123", "confirm_password": "123"},
            {"new_password": PASSWORD, "confirm_password": "different"},
        ]:
            self.assert_status(self.post(url, data), 400)
        with self.settings(PASSWORD_RESET_TIMEOUT=-1):
            data = {"new_password": PASSWORD, "confirm_password": PASSWORD}
            self.assert_status(self.post(url, data), 400)
        user.refresh_from_db()
        self.assertTrue(user.check_password(PASSWORD))

    def test_emails_include_frontend_links_and_both_alternatives(self):
        """Send both designs with working frontend links and inline logos."""
        user = self.account(active=False)
        send_account_email(user.pk, "activate")
        send_account_email(user.pk, "reset")
        self.assertEqual(len(mail.outbox), 2)
        self.check_email_links()
        self.check_email_logo(mail.outbox[0])

    def check_email_links(self):
        """Verify reset lifetime and the two frontend destinations."""
        self.assertIn("/pages/auth/activate.html?uid=", mail.outbox[0].body)
        self.assertIn(
            "/pages/auth/confirm_password.html?uid=", mail.outbox[1].body
        )
        self.assertIn("24 hours", mail.outbox[1].body)

    def check_email_logo(self, message):
        """Require HTML plus an embedded logo attachment."""
        self.assertIn("cid:videoflix-logo", message.alternatives[0].content)
        self.assertEqual(
            message.attachments[0]["Content-ID"], "<videoflix-logo>"
        )

    def test_stale_activation_email_jobs_are_skipped(self):
        """Do not send activation mail for active or deleted accounts."""
        user = self.account()
        send_account_email(user.pk, "activate")
        send_account_email(9999, "activate")
        self.assertEqual(len(mail.outbox), 0)
