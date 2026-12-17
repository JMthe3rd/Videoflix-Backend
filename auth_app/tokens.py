"""Separate activation tokens from one-use password reset tokens."""

from django.contrib.auth.tokens import PasswordResetTokenGenerator


class ActivationTokenGenerator(PasswordResetTokenGenerator):
    """Invalidate activation tokens once the account becomes active."""

    key_salt = "videoflix.account.activation"

    def _make_hash_value(self, user, timestamp):
        """Include active status in the signed account state."""
        return (
            f"{user.pk}{user.password}{timestamp}{user.email}{user.is_active}"
        )


activation_token = ActivationTokenGenerator()
