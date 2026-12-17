"""Expose account registration, activation and cookie authentication."""

from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from auth_app.models import User
from auth_app.tasks import enqueue_account_email
from auth_app.tokens import activation_token

from .authentication import check_request_origin
from .responses import login_response, logout_response
from .serializers import (
    LoginSerializer,
    PasswordConfirmSerializer,
    PasswordResetSerializer,
    RegistrationSerializer,
)
from .sessions import (
    clear_token_cookies,
    read_refresh,
    set_token_cookie,
)
from .utils import activate_user, reset_password


class PublicAuthView(APIView):
    """Ignore expired access cookies when users log in or renew a session."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def initial(self, request, *args, **kwargs):
        """Apply origin checks to every public API write."""
        super().initial(request, *args, **kwargs)
        check_request_origin(request)

    def get_authenticate_header(self, request):
        """Return 401 for invalid credentials and refresh tokens."""
        return "Bearer"


class RegistrationView(PublicAuthView):
    """Register an inactive account and trigger its activation email."""

    def post(self, request):
        """Validate registration data and return public account information."""
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            {"user": {"id": user.pk, "email": user.email}}, status=201
        )


class ActivationView(PublicAuthView):
    """Activate a registered account using its emailed link."""

    def get(self, request, uidb64, token):
        """Consume a valid activation token."""
        activate_user(uidb64, token, activation_token)
        return Response({"message": "Account successfully activated."})


class LoginView(PublicAuthView):
    """Start a revocable JWT session after email/password verification."""

    def post(self, request):
        """Set access and refresh cookies without returning their values."""
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        return login_response(user)


class LogoutView(PublicAuthView):
    """Revoke both tokens even if the access cookie has already expired."""

    def post(self, request):
        """Clear cookies on successful logout and invalid refresh cookies."""
        return logout_response(request)


class RefreshView(PublicAuthView):
    """Renew only the access cookie using a valid refresh cookie."""

    def post(self, request):
        """Keep the existing refresh expiry and session revocation state."""
        access = read_refresh(request).access_token
        response = Response(
            {"detail": "Token refreshed", "access": str(access)}
        )
        set_token_cookie(response, "access", access)
        return response


class PasswordResetView(PublicAuthView):
    """Send reset mail while returning the same result for unknown emails."""

    def post(self, request):
        """Queue a reset email only for eligible active accounts."""
        serializer = PasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(
            email__iexact=serializer.validated_data["email"],
            is_active=True,
        ).first()
        if user is not None:
            enqueue_account_email(user.pk, "reset")
        return Response(
            {"detail": "An email has been sent to reset your password."}
        )


class PasswordConfirmView(PublicAuthView):
    """Consume a password reset link and revoke existing login sessions."""

    def post(self, request, uidb64, token):
        """Validate the password pair before changing the stored hash."""
        serializer = PasswordConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reset_password(
            uidb64, token, serializer.validated_data["new_password"]
        )
        response = Response(
            {"detail": "Your Password has been successfully reset."}
        )
        return clear_token_cookies(response)
