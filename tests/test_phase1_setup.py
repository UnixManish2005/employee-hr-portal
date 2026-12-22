"""
Phase 1 tests: the project boots, the custom user model works, and the
health-check endpoint responds.

Run with:  python manage.py test tests
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse

from accounts.models import Role


class ProjectConfigurationTests(TestCase):
    def test_custom_user_model_is_active(self):
        self.assertEqual(settings.AUTH_USER_MODEL, "accounts.User")

    def test_all_project_apps_installed(self):
        for app in [
            "accounts", "employees", "departments", "attendance",
            "leave_management", "payroll", "reports", "notifications", "dashboard",
        ]:
            self.assertIn(app, settings.INSTALLED_APPS)

    def test_health_check(self):
        response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertEqual(response.json()["database"], "ok")

    def test_health_check_reports_a_database_outage(self):
        from unittest import mock

        from django.db import OperationalError

        down = mock.patch("django.db.backends.utils.CursorWrapper.execute", side_effect=OperationalError("down"))
        with down, self.assertLogs("django.request", "ERROR"):
            response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "error", "database": "unavailable",
                                           "app": "Employee Management & HR Portal"})


class UserModelTests(TestCase):
    def setUp(self):
        self.User = get_user_model()

    def test_new_user_defaults_to_employee_role(self):
        user = self.User.objects.create_user("emp1", "emp1@example.com", "Str0ng!Pass")
        self.assertEqual(user.role, Role.EMPLOYEE)
        self.assertTrue(user.is_employee)
        self.assertFalse(user.is_hr_or_admin)

    def test_password_is_hashed_not_plain_text(self):
        user = self.User.objects.create_user("emp2", "emp2@example.com", "Str0ng!Pass")
        self.assertNotEqual(user.password, "Str0ng!Pass")
        self.assertTrue(user.password.startswith(("pbkdf2_", "argon2", "bcrypt", "scrypt")))
        self.assertTrue(user.check_password("Str0ng!Pass"))

    def test_superuser_gets_super_admin_role(self):
        admin = self.User.objects.create_superuser("root", "root@example.com", "Str0ng!Pass")
        self.assertEqual(admin.role, Role.SUPER_ADMIN)
        self.assertTrue(admin.is_super_admin)
        self.assertTrue(admin.is_hr_or_admin)

    def test_hr_admin_role_helpers(self):
        hr = self.User.objects.create_user(
            "hr1", "hr1@example.com", "Str0ng!Pass", role=Role.HR_ADMIN
        )
        self.assertTrue(hr.is_hr_admin)
        self.assertTrue(hr.is_hr_or_admin)
        self.assertFalse(hr.is_super_admin)

    def test_email_must_be_unique(self):
        self.User.objects.create_user("a", "same@example.com", "Str0ng!Pass")
        with self.assertRaises(IntegrityError):
            self.User.objects.create_user("b", "same@example.com", "Str0ng!Pass")
