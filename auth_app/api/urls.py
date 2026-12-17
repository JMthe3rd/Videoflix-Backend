"""Match the account routes expected by the supplied frontend."""

from django.urls import path

from .views import (
    ActivationView,
    LoginView,
    LogoutView,
    PasswordConfirmView,
    PasswordResetView,
    RefreshView,
    RegistrationView,
)

urlpatterns = [
    path("register/", RegistrationView.as_view()),
    path("activate/<str:uidb64>/<str:token>/", ActivationView.as_view()),
    path("login/", LoginView.as_view()),
    path("logout/", LogoutView.as_view()),
    path("token/refresh/", RefreshView.as_view()),
    path("password_reset/", PasswordResetView.as_view()),
    path(
        "password_confirm/<str:uidb64>/<str:token>/",
        PasswordConfirmView.as_view(),
    ),
]
