"""Authenticate HttpOnly cookies and reject untrusted browser writes."""

from django.conf import settings
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS
from rest_framework_simplejwt.authentication import JWTAuthentication

from .sessions import require_session


def check_request_origin(request):
    """Protect cookie writes while keeping the course frontend compatible."""
    if request.method in SAFE_METHODS:
        return
    origin = request.headers.get("Origin")
    own_origin = request.build_absolute_uri("/").rstrip("/")
    if origin and origin not in [own_origin, *settings.CORS_ALLOWED_ORIGINS]:
        raise PermissionDenied("This request origin is not allowed.")
    if not origin and request.headers.get("Sec-Fetch-Site") == "cross-site":
        raise PermissionDenied("This request origin is not allowed.")
    if request.content_type != "application/json":
        raise PermissionDenied("Use application/json for API writes.")


class CookieJWTAuthentication(JWTAuthentication):
    """Accept access cookies only when the associated session is active."""

    def authenticate(self, request):
        """Validate token type, expiry, user and revocation state."""
        raw_token = request.COOKIES.get("access_token")
        if not raw_token:
            return None
        check_request_origin(request)
        token = self.get_validated_token(raw_token)
        user = self.get_user(token)
        require_session(token, user)
        return user, token
