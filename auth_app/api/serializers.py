"""Validate frontend account payloads and keep credentials private."""

from uuid import uuid4

from django.contrib.auth.hashers import make_password
from django.db import IntegrityError, transaction
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed

from auth_app.models import User

from .utils import INVALID_INPUT, check_password


class RegistrationSerializer(serializers.Serializer):
    """Create an inactive account with a case-insensitively unique email."""

    email = serializers.EmailField(max_length=254)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    confirmed_password = serializers.CharField(
        write_only=True, trim_whitespace=False
    )

    def validate(self, attrs):
        """Reject duplicate emails and mismatching passwords generically."""
        attrs["email"] = attrs["email"].lower()
        duplicate = User.objects.filter(email__iexact=attrs["email"]).exists()
        if duplicate or attrs["password"] != attrs["confirmed_password"]:
            raise serializers.ValidationError(INVALID_INPUT)
        check_password(attrs["password"], User(email=attrs["email"]))
        return attrs

    def create(self, validated_data):
        """Hash the password and preserve database-level uniqueness."""
        validated_data.pop("confirmed_password")
        try:
            with transaction.atomic():
                return User.objects.create_user(
                    username=uuid4().hex,
                    is_active=False,
                    **validated_data,
                )
        except IntegrityError as error:
            raise serializers.ValidationError(INVALID_INPUT) from error


class LoginSerializer(serializers.Serializer):
    """Authenticate by email without disclosing account existence."""

    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        """Perform password hashing even when the account does not exist."""
        user = User.objects.filter(email__iexact=attrs["email"]).first()
        if user is None:
            make_password(attrs["password"])
            raise AuthenticationFailed("Invalid email or password.")
        valid = user.check_password(attrs["password"])
        if not valid or not user.is_active:
            raise AuthenticationFailed("Invalid email or password.")
        return {"user": user}


class PasswordResetSerializer(serializers.Serializer):
    """Accept an email address without exposing account membership."""

    email = serializers.EmailField()


class PasswordConfirmSerializer(serializers.Serializer):
    """Require matching new passwords without stripping whitespace."""

    new_password = serializers.CharField(
        write_only=True, trim_whitespace=False
    )
    confirm_password = serializers.CharField(
        write_only=True, trim_whitespace=False
    )

    def validate(self, attrs):
        """Require identical password values."""
        if attrs["new_password"] != attrs["confirm_password"]:
            raise serializers.ValidationError(INVALID_INPUT)
        return attrs
