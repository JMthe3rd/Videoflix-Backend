"""Manage database-backed JWT revocation and host-only cookies."""

from datetime import datetime, timezone
from uuid import UUID

from django.conf import settings
from django.utils import timezone as django_timezone
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from auth_app.models import LoginSession, User


def require_session(token, user):
    """Reject copied tokens after logout, expiry or account deactivation."""
    session_id = session_identifier(token)
    session = LoginSession.objects.filter(
        pk=session_id,
        user=user,
        revoked=False,
        expires_at__gt=django_timezone.now(),
        user__is_active=True,
    ).first()
    if session is None:
        raise AuthenticationFailed("Session has expired.")
    return session


def session_identifier(token):
    """Parse the session claim without exposing malformed UUID errors."""
    try:
        return UUID(str(token.get("sid", "")))
    except (ValueError, TypeError) as error:
        raise AuthenticationFailed("Invalid session.") from error


def create_session_token(user):
    """Issue a refresh token linked to one revocable login session."""
    token = RefreshToken.for_user(user)
    session = LoginSession.objects.create(
        user=user,
        expires_at=datetime.fromtimestamp(token["exp"], timezone.utc),
    )
    token["sid"] = str(session.pk)
    return token


def read_refresh(request):
    """Read the refresh cookie even when the access token has expired."""
    raw_token = request.COOKIES.get("refresh_token")
    if not raw_token:
        raise ValidationError({"detail": "Refresh token is required."})
    try:
        token = RefreshToken(raw_token)
        user = User.objects.get(pk=token["user_id"], is_active=True)
    except (TokenError, User.DoesNotExist, KeyError, ValueError) as error:
        raise AuthenticationFailed("Invalid refresh token.") from error
    require_session(token, user)
    return token


def set_token_cookie(response, kind, token):
    """Set identical paths and flags for all authentication cookies."""
    lifetime = settings.SIMPLE_JWT[f"{kind.upper()}_TOKEN_LIFETIME"]
    response.set_cookie(
        f"{kind}_token",
        str(token),
        max_age=int(lifetime.total_seconds()),
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="Lax",
        path="/",
    )


def clear_token_cookies(response):
    """Remove both host-only authentication cookies."""
    for name in ("access_token", "refresh_token"):
        response.delete_cookie(name, path="/", samesite="Lax")
    return response


def revoke_session(token):
    """Blacklist the refresh token and revoke its matching access tokens."""
    token.blacklist()
    LoginSession.objects.filter(pk=token["sid"]).update(revoked=True)
