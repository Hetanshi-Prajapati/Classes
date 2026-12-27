from django.urls import path

from .views import (
    ForcedPasswordChangeView,
    PasswordChangeCompleteView,
    SignInView,
    SignOutView,
)

urlpatterns = [
    path("login/", SignInView.as_view(), name="login"),
    path("logout/", SignOutView.as_view(), name="logout"),
    path("password-change/", ForcedPasswordChangeView.as_view(), name="password_change"),
    path(
        "password-change/done/",
        PasswordChangeCompleteView.as_view(),
        name="password_change_done",
    ),
]
