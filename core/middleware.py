"""Custom middleware."""
from django.shortcuts import redirect
from django.urls import Resolver404, resolve


class ForcePasswordChangeMiddleware:
    """
    Accounts created by HR carry a temporary password and must_change_password=True.
    Until the user picks a new password, every page except the ones below
    redirects to the password-change form.
    """

    ALLOWED_VIEW_NAMES = {
        "accounts:password_change",
        "accounts:logout",
        "accounts:login",
    }
    ALLOWED_PATH_PREFIXES = ("/static/", "/media/", "/health/")

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and user.must_change_password:
            if not self._is_allowed(request.path_info):
                # The password-change page itself explains why the user was sent there.
                return redirect("accounts:password_change")
        return self.get_response(request)

    def _is_allowed(self, path):
        if path.startswith(self.ALLOWED_PATH_PREFIXES):
            return True
        try:
            return resolve(path).view_name in self.ALLOWED_VIEW_NAMES
        except Resolver404:
            return True  # let Django return its normal 404 page
