"""Queue activation mail only after new inactive accounts are committed."""

from functools import partial

from django.db import transaction
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import User
from .tasks import enqueue_account_email


@receiver(post_save, sender=User)
def send_activation_on_registration(
    sender, instance, created, raw=False, **kwargs
):
    """Skip fixtures, active administrators and updates to existing users."""
    if created and not raw and not instance.is_active:
        transaction.on_commit(
            partial(enqueue_account_email, instance.pk, "activate")
        )
