"""
Custom user model for the HR Portal.

Defined in Phase 1, before the first migration, because Django does not support
swapping AUTH_USER_MODEL after the database has been created.

The User row holds only login identity and role. HR data (department,
designation, salary and so on) lives in employees.Employee, linked one-to-one.
"""
from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models


class Role(models.TextChoices):
    SUPER_ADMIN = "SUPER_ADMIN", "Super Admin"
    HR_ADMIN = "HR_ADMIN", "HR Administrator"
    EMPLOYEE = "EMPLOYEE", "Employee"


class CustomUserManager(UserManager):
    """Gives superusers created with `createsuperuser` the Super Admin role."""

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        extra_fields.setdefault("role", Role.SUPER_ADMIN)
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    email = models.EmailField("email address", unique=True)
    role = models.CharField(
        max_length=20, choices=Role.choices, default=Role.EMPLOYEE, db_index=True
    )
    must_change_password = models.BooleanField(
        default=False,
        help_text="Set when HR creates the account so the employee picks a new password at first login.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = CustomUserManager()

    REQUIRED_FIELDS = ["email"]

    class Meta:
        ordering = ["username"]
        verbose_name = "user"
        verbose_name_plural = "users"

    def __str__(self):
        return f"{self.get_full_name() or self.username} ({self.get_role_display()})"

    # Role helpers used by templates, decorators and permission classes
    @property
    def is_super_admin(self):
        return self.role == Role.SUPER_ADMIN

    @property
    def is_hr_admin(self):
        return self.role == Role.HR_ADMIN

    @property
    def is_employee(self):
        return self.role == Role.EMPLOYEE

    @property
    def is_hr_or_admin(self):
        """True for anyone allowed into HR functions."""
        return self.role in (Role.SUPER_ADMIN, Role.HR_ADMIN)
