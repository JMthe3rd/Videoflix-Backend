"""Store accounts and revocable JWT login sessions."""

from uuid import uuid4

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.functions import Lower


class User(AbstractUser):
    """Keep username compatibility with the course admin entrypoint."""

    email = models.EmailField(unique=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("email"), name="unique_user_email_ci"
            ),
        ]


class LoginSession(models.Model):
    """Allow logout to invalidate access and refresh tokens immediately."""

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    expires_at = models.DateTimeField(db_index=True)
    revoked = models.BooleanField(default=False)
