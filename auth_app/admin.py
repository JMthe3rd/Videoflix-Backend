"""Manage accounts and retry activation emails from the Django admin."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User
from .tasks import enqueue_account_email


@admin.register(User)
class AccountAdmin(UserAdmin):
    """Keep standard account administration and offer activation recovery."""

    actions = ["resend_activation"]

    @admin.action(description="Resend activation emails for inactive accounts")
    def resend_activation(self, request, queryset):
        """Recover accounts after a temporary mail or queue failure."""
        for user in queryset.filter(is_active=False):
            enqueue_account_email(user.pk, "activate")
        self.message_user(request, "Activation emails queued.")
