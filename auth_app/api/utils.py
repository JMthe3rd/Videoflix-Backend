"""Keep account lookup and password changes outside the views."""

from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework.exceptions import ValidationError

from auth_app.models import LoginSession, User

INVALID_INPUT = "Please check your entries and try again."
INVALID_LINK = {"detail": "Invalid or expired link."}
LINK_ERRORS = (ValueError, TypeError, OverflowError, User.DoesNotExist)


def decode_user(uid):
    """Treat malformed identifiers and missing accounts as invalid links."""
    try:
        user_id = force_str(urlsafe_base64_decode(uid))
        return User.objects.get(pk=user_id)
    except LINK_ERRORS as error:
        raise ValidationError(INVALID_LINK) from error


def check_password(password, user):
    """Apply Django's password rules to registration and password reset."""
    try:
        validate_password(password, user)
    except DjangoValidationError as error:
        raise ValidationError({"password": error.messages}) from error


def reset_password(uid, token, password):
    """Lock the account so concurrent requests cannot reuse a reset token."""
    user = decode_user(uid)
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user.pk)
        if not default_token_generator.check_token(user, token):
            raise ValidationError({"detail": "Invalid or expired link."})
        check_password(password, user)
        user.set_password(password)
        user.save(update_fields=["password"])
        LoginSession.objects.filter(user=user).update(revoked=True)


def activate_user(uid, token, generator):
    """Activate an account once, serializing simultaneous link requests."""
    user = decode_user(uid)
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user.pk)
        if user.is_active or not generator.check_token(user, token):
            raise ValidationError({"detail": "Invalid or expired link."})
        user.is_active = True
        user.save(update_fields=["is_active"])
