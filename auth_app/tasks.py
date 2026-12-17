"""Send responsive account emails through the background worker."""

from email.mime.image import MIMEImage
from pathlib import Path

import django_rq
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rq import Retry

from .models import User
from .tokens import activation_token

EMAIL_TYPES = {
    "activate": ("Confirm your email", "activate.html", activation_token),
    "reset": (
        "Reset your password",
        "confirm_password.html",
        default_token_generator,
    ),
}


def enqueue_account_email(user_id, kind):
    """Retry transient SMTP failures without blocking the API request."""
    return django_rq.get_queue("default").enqueue(
        send_account_email,
        user_id,
        kind,
        retry=Retry(max=3),
    )


def account_email_context(user, kind):
    """Build a frontend link with the uid and token its JavaScript expects."""
    _, page, generator = EMAIL_TYPES[kind]
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = generator.make_token(user)
    return {
        "user": user,
        "kind": kind,
        "link": (
            f"{settings.FRONTEND_URL}/pages/auth/{page}"
            f"?uid={uid}&token={token}"
        ),
    }


def send_account_email(user_id, kind):
    """Render both text and HTML alternatives for an eligible account."""
    user = User.objects.filter(pk=user_id).first()
    if user is None or (kind == "activate" and user.is_active):
        return
    context = account_email_context(user, kind)
    subject = EMAIL_TYPES[kind][0]
    text = render_to_string("auth_app/account_email.txt", context)
    html = render_to_string("auth_app/account_email.html", context)
    message = EmailMultiAlternatives(subject, text, to=[user.email])
    message.attach_alternative(html, "text/html")
    attach_logo(message)
    message.send()


def attach_logo(message):
    """Embed a PNG logo so mail clients need no external image request."""
    path = Path(__file__).parent / "static" / "auth_app" / "logo.png"
    logo = MIMEImage(path.read_bytes(), _subtype="png")
    logo.add_header("Content-ID", "<videoflix-logo>")
    logo.add_header("Content-Disposition", "inline", filename="logo.png")
    message.mixed_subtype = "related"
    message.attach(logo)
