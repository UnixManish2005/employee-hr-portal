"""
Phase 2 tests: role-based access control, dashboards, navigation, HR
administrator management and system settings (FR-1.5, FR-1.6, FR-7, NFR-1).
"""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase
from django.urls import reverse

from accounts.models import Role
from core.models import SystemSetting
from core.navigation import build_navigation
from core.permissions import IsHROrAdmin, IsSuperAdmin

from .helpers import PASSWORD, make_employee, make_hr, make_super_admin

User = get_user_model()


class DashboardRoutingTests(TestCase):
    def test_each_role_lands_on_its_own_dashboard(self):
        """/dashboard/ redirects by role: SA → admin, HR → hr, Employee → me."""
        cases = [
            (make_super_admin(), "dashboard:super_admin"),
            (make_hr(), "dashboard:hr"),
            (make_employee(), "dashboard:employee"),
        ]
        for user, expected in cases:
            self.client.force_login(user)
            response = self.client.get(reverse("dashboard:home"))
            self.assertRedirects(response, reverse(expected))

    def test_root_url_goes_to_dashboard(self):
        self.client.force_login(make_employee())
        response = self.client.get("/", follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "dashboard/employee.html")

    def test_anonymous_user_sent_to_login(self):
        response = self.client.get(reverse("dashboard:home"))
        self.assertRedirects(response, reverse("accounts:login") + "?next=" + reverse("dashboard:home"))


class RoleAccessMatrixTests(TestCase):
    """Each protected URL is checked for every role. Expected codes follow the permission matrix."""

    def setUp(self):
        self.super_admin = make_super_admin()
        self.hr = make_hr()
        self.employee = make_employee()
        self.other_hr = make_hr("otherhr")

    def _status(self, user, url, method="get"):
        self.client.force_login(user)
        return getattr(self.client, method)(url).status_code

    def test_super_admin_only_pages(self):
        urls = [
            reverse("dashboard:super_admin"),
            reverse("accounts:hr_admin_list"),
            reverse("accounts:hr_admin_create"),
            reverse("accounts:hr_admin_update", args=[self.other_hr.pk]),
            reverse("core:system_settings"),
        ]
        for url in urls:
            self.assertEqual(self._status(self.super_admin, url), 200, url)
            self.assertEqual(self._status(self.hr, url), 403, url)
            self.assertEqual(self._status(self.employee, url), 403, url)

    def test_super_admin_only_actions(self):
        for name in ("accounts:hr_admin_toggle", "accounts:hr_admin_reset_password"):
            url = reverse(name, args=[self.other_hr.pk])
            self.assertEqual(self._status(self.hr, url, "post"), 403, url)
            self.assertEqual(self._status(self.employee, url, "post"), 403, url)

    def test_hr_dashboard(self):
        url = reverse("dashboard:hr")
        self.assertEqual(self._status(self.super_admin, url), 200)
        self.assertEqual(self._status(self.hr, url), 200)
        self.assertEqual(self._status(self.employee, url), 403)

    def test_pages_for_every_logged_in_user(self):
        for url in (reverse("dashboard:employee"), reverse("accounts:profile"), reverse("accounts:password_change")):
            for user in (self.super_admin, self.hr, self.employee):
                self.assertEqual(self._status(user, url), 200, (url, user.role))

    def test_403_page_uses_portal_template(self):
        self.client.force_login(self.employee)
        response = self.client.get(reverse("core:system_settings"))
        self.assertTemplateUsed(response, "403.html")
        self.assertContains(response, "Access denied", status_code=403)

    def test_only_superusers_reach_django_admin(self):
        self.assertEqual(self._status(self.super_admin, reverse("admin:index")), 200)
        self.assertEqual(self._status(self.hr, reverse("admin:index")), 302)  # sent to admin login
        self.assertEqual(self._status(self.employee, reverse("admin:index")), 302)

    def test_hr_admin_views_do_not_expose_other_roles(self):
        """Super Admin's HR-admin screens refuse non-HR accounts (404), so they cannot edit employees or themselves there."""
        for target in (self.employee, self.super_admin):
            self.assertEqual(self._status(self.super_admin, reverse("accounts:hr_admin_update", args=[target.pk])), 404)


class NavigationTests(TestCase):
    def labels(self, user):
        return {item["label"] for group in build_navigation(user) for item in group["items"]}

    def test_employee_sees_no_hr_or_admin_links(self):
        labels = self.labels(make_employee())
        self.assertIn("Dashboard", labels)
        self.assertIn("My Profile", labels)
        for hidden in ("HR Administrators", "System Settings", "Django Admin"):
            self.assertNotIn(hidden, labels)

    def test_hr_sees_no_super_admin_links(self):
        labels = self.labels(make_hr())
        self.assertNotIn("HR Administrators", labels)
        self.assertNotIn("System Settings", labels)

    def test_super_admin_sees_administration(self):
        labels = self.labels(make_super_admin())
        self.assertTrue({"HR Administrators", "System Settings", "Django Admin"} <= labels)

    def test_links_to_unbuilt_modules_are_hidden(self):
        """A menu item whose URL does not exist (a module not built yet) is skipped instead of breaking the page."""
        from unittest import mock

        from core import navigation

        future = [{"section": "Later", "items": [
            {"label": "Future module", "icon": "stars", "url": "future:index", "roles": navigation.ALL},
        ]}]
        with mock.patch.object(navigation, "NAVIGATION", navigation.NAVIGATION + future):
            labels = self.labels(make_super_admin())
        self.assertNotIn("Future module", labels)
        self.assertIn("Reports", labels)

    def test_sidebar_rendered_for_employee_has_no_admin_link(self):
        self.client.force_login(make_employee())
        response = self.client.get(reverse("dashboard:employee"))
        self.assertNotContains(response, reverse("accounts:hr_admin_list"))
        self.assertNotContains(response, reverse("core:system_settings"))


class HRAdminManagementTests(TestCase):
    def setUp(self):
        self.super_admin = make_super_admin()
        self.client.force_login(self.super_admin)

    def _create(self, **overrides):
        data = {"username": "priya.hr", "first_name": "Priya", "last_name": "Nair", "email": "priya.hr@example.com"}
        data.update(overrides)
        return self.client.post(reverse("accounts:hr_admin_create"), data)

    def test_create_hr_admin_shows_temporary_password_once(self):
        response = self._create()
        user = User.objects.get(username="priya.hr")
        self.assertEqual(user.role, Role.HR_ADMIN)
        self.assertTrue(user.must_change_password)
        self.assertFalse(user.is_staff)  # no Django admin access
        self.assertRedirects(
            response, reverse("accounts:hr_admin_credentials", args=[user.pk]), fetch_redirect_response=False
        )

        page = self.client.get(response.url)
        temp_password = page.context["temporary_password"]
        self.assertTrue(user.check_password(temp_password))

        # A second visit no longer shows it
        second = self.client.get(response.url)
        self.assertRedirects(second, reverse("accounts:hr_admin_list"))

    def test_new_hr_admin_can_log_in_and_must_change_password(self):
        response = self._create()
        user = User.objects.get(username="priya.hr")
        temp_password = self.client.get(response.url).context["temporary_password"]
        self.client.logout()
        self.client.post(reverse("accounts:login"), {"username": "priya.hr", "password": temp_password})
        response = self.client.get(reverse("dashboard:home"))
        self.assertRedirects(response, reverse("accounts:password_change"), fetch_redirect_response=False)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_duplicate_email_rejected(self):
        make_employee("existing", email="taken@example.com")
        response = self._create(email="TAKEN@example.com")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already exists")
        self.assertFalse(User.objects.filter(username="priya.hr").exists())

    def test_duplicate_username_rejected(self):
        make_employee("priya.hr", email="another@example.com")
        response = self._create()
        self.assertContains(response, "already taken")

    def test_invalid_username_rejected(self):
        response = self._create(username="bad name!")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(email="priya.hr@example.com").exists())

    def test_required_fields(self):
        response = self._create(first_name="", email="")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(User.objects.filter(role=Role.HR_ADMIN).count(), 0)

    def test_edit_hr_admin(self):
        hr = make_hr()
        response = self.client.post(reverse("accounts:hr_admin_update", args=[hr.pk]), {
            "first_name": "Updated", "last_name": "Name", "email": "updated@example.com", "is_active": "on",
        })
        self.assertRedirects(response, reverse("accounts:hr_admin_list"))
        hr.refresh_from_db()
        self.assertEqual(hr.first_name, "Updated")
        self.assertEqual(hr.email, "updated@example.com")

    def test_deactivate_blocks_login_and_reactivate_restores(self):
        hr = make_hr()
        self.client.post(reverse("accounts:hr_admin_toggle", args=[hr.pk]))
        hr.refresh_from_db()
        self.assertFalse(hr.is_active)

        other = self.client_class()
        other.post(reverse("accounts:login"), {"username": hr.username, "password": PASSWORD})
        self.assertNotIn("_auth_user_id", other.session)

        self.client.post(reverse("accounts:hr_admin_toggle", args=[hr.pk]))
        hr.refresh_from_db()
        self.assertTrue(hr.is_active)

    def test_toggle_requires_post(self):
        hr = make_hr()
        response = self.client.get(reverse("accounts:hr_admin_toggle", args=[hr.pk]))
        self.assertEqual(response.status_code, 405)

    def test_reset_password_issues_new_temporary_password(self):
        hr = make_hr()
        response = self.client.post(reverse("accounts:hr_admin_reset_password", args=[hr.pk]))
        temp_password = self.client.get(response.url).context["temporary_password"]
        hr.refresh_from_db()
        self.assertTrue(hr.check_password(temp_password))
        self.assertFalse(hr.check_password(PASSWORD))
        self.assertTrue(hr.must_change_password)

    def test_list_search_and_filter(self):
        make_hr("meera", first_name="Meera")
        make_hr("arjun", first_name="Arjun", is_active=False)
        response = self.client.get(reverse("accounts:hr_admin_list"), {"q": "meera"})
        self.assertEqual([u.username for u in response.context["hr_admins"]], ["meera"])
        response = self.client.get(reverse("accounts:hr_admin_list"), {"status": "inactive"})
        self.assertEqual([u.username for u in response.context["hr_admins"]], ["arjun"])


class SystemSettingTests(TestCase):
    def test_load_creates_single_row_with_defaults(self):
        settings_row = SystemSetting.load()
        self.assertEqual(settings_row.pk, 1)
        self.assertEqual(SystemSetting.load().pk, 1)
        self.assertEqual(SystemSetting.objects.count(), 1)

    def test_settings_row_cannot_be_deleted(self):
        SystemSetting.load().delete()
        self.assertEqual(SystemSetting.objects.count(), 1)

    def test_super_admin_updates_settings(self):
        self.client.force_login(make_super_admin())
        response = self.client.post(reverse("core:system_settings"), {
            "company_name": "Demo Industries", "company_address": "12 Example Road",
            "office_start_time": "10:00", "late_grace_minutes": 10,
            "half_day_hours": "5.0", "deduct_unpaid_leave": "on",
        })
        self.assertRedirects(response, reverse("core:system_settings"))
        row = SystemSetting.load()
        self.assertEqual(row.company_name, "Demo Industries")
        self.assertEqual(row.half_day_hours, Decimal("5.0"))
        self.assertEqual(row.office_start_time.hour, 10)

    def test_invalid_settings_rejected(self):
        self.client.force_login(make_super_admin())
        response = self.client.post(reverse("core:system_settings"), {
            "company_name": "  ", "office_start_time": "25:99",
            "late_grace_minutes": 999, "half_day_hours": "20",
        })
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        for field in ("company_name", "office_start_time", "late_grace_minutes", "half_day_hours"):
            self.assertIn(field, form.errors)


class APIPermissionTests(TestCase):
    """DRF permission classes used by the Phase 8 chart APIs."""

    def _request(self, user):
        request = RequestFactory().get("/api/")
        request.user = user
        return request

    def test_is_hr_or_admin(self):
        permission = IsHROrAdmin()
        self.assertTrue(permission.has_permission(self._request(make_super_admin()), None))
        self.assertTrue(permission.has_permission(self._request(make_hr()), None))
        self.assertFalse(permission.has_permission(self._request(make_employee()), None))

    def test_is_super_admin(self):
        permission = IsSuperAdmin()
        self.assertTrue(permission.has_permission(self._request(make_super_admin()), None))
        self.assertFalse(permission.has_permission(self._request(make_hr()), None))
