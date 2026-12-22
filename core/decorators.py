"""
Role-based access control for function-based views.

Usage:
    @role_required(Role.HR_ADMIN, Role.SUPER_ADMIN)
    def payroll_run(request): ...

Anonymous users are sent to the login page; logged-in users with the wrong
role get HTTP 403 (templates/403.html).
"""
from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied

from accounts.models import Role


def role_required(*roles):
    if not roles:
        raise ValueError("role_required needs at least one role.")

    def decorator(view_func):
        @wraps(view_func)
        def _wrapped(request, *args, **kwargs):
            user = request.user
            if not user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if user.role not in roles:
                raise PermissionDenied("You do not have permission to access this page.")
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


hr_required = role_required(Role.HR_ADMIN, Role.SUPER_ADMIN)
super_admin_required = role_required(Role.SUPER_ADMIN)
