"""Django REST Framework permission classes matching the portal's roles."""
from rest_framework.permissions import BasePermission

from accounts.models import Role


class IsHROrAdmin(BasePermission):
    message = "Only HR administrators and super admins can access this resource."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.role in (Role.HR_ADMIN, Role.SUPER_ADMIN))


class IsSuperAdmin(BasePermission):
    message = "Only super admins can access this resource."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.role == Role.SUPER_ADMIN)


class HasEmployeeRecord(BasePermission):
    """Self-service APIs: the user must be linked to an employee record (their own data only)."""
    message = "Your account is not linked to an employee record."

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and getattr(user, "employee", None) is not None)
