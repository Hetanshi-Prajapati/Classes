from django.shortcuts import redirect
from django.urls import reverse


class ForcePasswordChangeMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = request.user
        if (
            user.is_authenticated
            and user.must_change_password
            and request.path_info
            not in {
                reverse("password_change"),
                reverse("logout"),
            }
            and not request.path_info.startswith(("/static/", "/media/"))
        ):
            return redirect("password_change")
        return self.get_response(request)
