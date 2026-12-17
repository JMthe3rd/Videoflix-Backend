"""Build authentication responses and apply consistent cookie handling."""

from rest_framework.exceptions import APIException
from rest_framework.response import Response

from .sessions import (
    clear_token_cookies,
    create_session_token,
    read_refresh,
    revoke_session,
    set_token_cookie,
)

LOGOUT_MESSAGE = (
    "Logout successful! All tokens will be deleted. "
    "Refresh token is no longer valid."
)


def login_response(user):
    """Start a session and return the documented public account fields."""
    refresh = create_session_token(user)
    profile = {"id": user.pk, "username": user.email}
    response = Response({"detail": "Login successful", "user": profile})
    set_token_cookie(response, "access", refresh.access_token)
    set_token_cookie(response, "refresh", refresh)
    return response


def logout_response(request):
    """Clear cookies even if a refresh token is missing or already revoked."""
    try:
        revoke_session(read_refresh(request))
        response = Response({"detail": LOGOUT_MESSAGE})
    except APIException as error:
        response = Response(
            error.detail
            if isinstance(error.detail, dict)
            else {"detail": error.detail},
            status=error.status_code,
        )
    return clear_token_cookies(response)
