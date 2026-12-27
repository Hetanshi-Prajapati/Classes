from django.contrib.auth import views as auth_views
from django.urls import reverse_lazy

from .forms import FacultyPasswordChangeForm


class SignInView(auth_views.LoginView):
    template_name = "registration/login.html"
    redirect_authenticated_user = True


class SignOutView(auth_views.LogoutView):
    pass


class ForcedPasswordChangeView(auth_views.PasswordChangeView):
    form_class = FacultyPasswordChangeForm
    template_name = "registration/password_change_form.html"
    success_url = reverse_lazy("password_change_done")


class PasswordChangeCompleteView(auth_views.PasswordChangeDoneView):
    template_name = "registration/password_change_done.html"
