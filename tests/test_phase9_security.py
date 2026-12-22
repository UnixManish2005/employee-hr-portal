"""
Phase 9: security and permission audit.

The access matrix below names, for EVERY URL in the project, who may use it.
A test fails if a URL is added without being classified, so the audit cannot
silently go out of date. Each role then requests every URL (GET and POST),
aimed at somebody else's records, and the database must be unchanged after
every refused request.

Also covered: CSRF on every form, XSS escaping, open redirects, upload attacks,
password storage, query counts (no N+1) and the error pages.
"""
import datetime
import io
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import URLPattern, URLResolver, get_resolver, reverse

from attendance.models import Attendance, AttendanceStatus
from core.models import SystemSetting
from core.validators import validate_image_file
from departments.models import Department, Designation
from employees.models import Employee
from leave_management import services as leave_services
from leave_management.models import LeaveApplication, LeaveBalance, LeaveStatus, LeaveType
from notifications.models import Announcement, Notification
from payroll import services as payroll_services
from payroll.models import Payroll, SalaryStructure

from .helpers import PASSWORD, at, frozen, make_department, make_employee_record, make_hr, make_super_admin

User = get_user_model()
NOW = at(datetime.date(2026, 3, 11), 10, 0)

# ---------------------------------------------------------------------------
# The access matrix
# ---------------------------------------------------------------------------
PUBLIC = "public"            # no login needed
LOGIN = "login"              # any signed-in user (own data only)
OWN = "own"                  # any signed-in user, but only for their own object (HR may see all)
SELF = "self"                # only the owner, HR included (notifications are private)
HR = "hr"                    # HR administrators and super admins
SUPER_ADMIN = "super_admin"  # super admins only

ACCESS = {
    "health": PUBLIC, "root": PUBLIC,
    "accounts:login": PUBLIC, "accounts:password_reset": PUBLIC, "accounts:password_reset_done": PUBLIC,
    "accounts:password_reset_confirm": PUBLIC, "accounts:password_reset_complete": PUBLIC,
    "accounts:logout": LOGIN, "accounts:password_change": LOGIN, "accounts:profile": LOGIN,
    "accounts:hr_admin_list": SUPER_ADMIN, "accounts:hr_admin_create": SUPER_ADMIN,
    "accounts:hr_admin_update": SUPER_ADMIN, "accounts:hr_admin_credentials": SUPER_ADMIN,
    "accounts:hr_admin_toggle": SUPER_ADMIN, "accounts:hr_admin_reset_password": SUPER_ADMIN,
    "dashboard:home": LOGIN, "dashboard:employee": LOGIN,
    "dashboard:hr": HR, "dashboard:super_admin": SUPER_ADMIN,
    "core:system_settings": SUPER_ADMIN,
    "employees:list": HR, "employees:create": HR, "employees:detail": HR, "employees:update": HR,
    "employees:credentials": HR, "employees:exit": HR, "employees:rehire": HR, "employees:delete": HR,
    "employees:reset_password": HR, "employees:photo": OWN, "employees:my_profile_edit": LOGIN,
    "departments:list": HR, "departments:create": HR, "departments:detail": HR, "departments:update": HR,
    "departments:delete": HR, "departments:designation_create": HR, "departments:designation_update": HR,
    "departments:designation_delete": HR,
    "attendance:my": LOGIN, "attendance:check_in": LOGIN, "attendance:check_out": LOGIN,
    "attendance:monitor": HR, "attendance:record": HR, "attendance:employee_history": HR,
    "leave_management:my": LOGIN, "leave_management:apply": LOGIN,
    "leave_management:detail": OWN, "leave_management:cancel": OWN,
    "leave_management:review": HR, "leave_management:review_list": HR, "leave_management:record": HR,
    "leave_management:employee_balances": HR, "leave_management:adjust_balance": HR,
    "leave_management:type_list": HR, "leave_management:type_create": HR,
    "leave_management:type_update": HR, "leave_management:type_delete": HR,
    "payroll:list": HR, "payroll:run": HR, "payroll:process_month": HR, "payroll:mark_month_paid": HR,
    "payroll:detail": HR, "payroll:update_draft": HR, "payroll:recalculate": HR, "payroll:process": HR,
    "payroll:revert": HR, "payroll:mark_paid": HR, "payroll:delete": HR, "payroll:regenerate": HR,
    "payroll:payslip": OWN, "payroll:salaries": HR, "payroll:salary_history": HR,
    "payroll:salary_create": HR, "payroll:salary_update": HR, "payroll:my": LOGIN,
    "reports:index": HR, "reports:report": HR,
    "notifications:list": LOGIN, "notifications:open": SELF, "notifications:mark_read": SELF,
    "notifications:mark_all_read": LOGIN, "notifications:announce": HR,
    "api:attendance_trend": HR, "api:payroll_trend": HR, "api:departments": HR,
    "api:my_attendance_trend": LOGIN, "api:my_pay_history": LOGIN,
}

# Views that change data (most accept POST only). A GET to any of these must change nothing.
STATE_CHANGING = {
    "departments:designation_create", "leave_management:review", "leave_management:adjust_balance",
    "payroll:run", "payroll:update_draft",
    "accounts:logout", "accounts:hr_admin_toggle", "accounts:hr_admin_reset_password",
    "employees:exit", "employees:rehire", "employees:delete", "employees:reset_password",
    "departments:delete", "departments:designation_delete",
    "attendance:check_in", "attendance:check_out",
    "leave_management:cancel", "leave_management:type_delete",
    "payroll:process_month", "payroll:mark_month_paid", "payroll:recalculate", "payroll:process",
    "payroll:revert", "payroll:mark_paid", "payroll:delete", "payroll:regenerate",
    "notifications:mark_read", "notifications:mark_all_read",
}


def all_url_names():
    def walk(patterns, namespace=None):
        for pattern in patterns:
            if isinstance(pattern, URLResolver):
                if pattern.namespace == "admin":
                    continue  # Django admin: its own login and staff checks
                yield from walk(pattern.url_patterns, pattern.namespace or namespace)
            elif isinstance(pattern, URLPattern) and pattern.name:
                yield f"{namespace}:{pattern.name}" if namespace else pattern.name
    return set(walk(get_resolver().url_patterns))


class SecurityFixture(TestCase):
    """Two employees (Asha is the one we act as; Kabir's records are the targets), HR, super admin."""

    @classmethod
    def setUpTestData(cls):
        cls.department = make_department()
        cls.asha = make_employee_record("Asha", "Verma", department=cls.department, joining_date=datetime.date(2025, 6, 1))
        cls.kabir = make_employee_record("Kabir", "Nair", department=cls.department, joining_date=datetime.date(2025, 6, 1))
        cls.hr = make_hr("neha.hr")
        cls.other_hr = make_hr("vikram.hr")
        cls.admin = make_super_admin()
        cls.casual = LeaveType.objects.create(name="Casual Leave", code="CL", annual_allocation=Decimal("12"))
        SystemSetting.load()  # created lazily on the first page view; create it now so snapshots compare like with like
        with frozen(NOW):
            leave_services.ensure_balances(cls.kabir, 2026)
            cls.kabir_leave = LeaveApplication.objects.create(
                employee=cls.kabir, leave_type=cls.casual, start_date=datetime.date(2026, 3, 23),
                end_date=datetime.date(2026, 3, 24), total_days=Decimal("2"),
                reason="Sister's wedding in the home town.", status=LeaveStatus.PENDING,
            )
            cls.kabir_structure = SalaryStructure.objects.create(
                employee=cls.kabir, effective_from=cls.kabir.joining_date, basic_salary=Decimal("30000"),
                house_rent_allowance=Decimal("12000"), provident_fund=Decimal("3600"),
            )
            cls.kabir_payroll = payroll_services.run_payroll(
                year=2026, month=2, acting_user=cls.hr, employee=cls.kabir)["created"][0]
        cls.kabir_balance = LeaveBalance.objects.get(employee=cls.kabir, leave_type=cls.casual, year=2026)
        cls.kabir_notification = Notification.objects.filter(recipient=cls.kabir.user).first()

    def setUp(self):
        patcher = frozen(NOW)
        patcher.start()
        self.addCleanup(patcher.stop)

    # Every URL, filled in with Kabir's (or the other HR admin's) objects.
    def url(self, name):
        pk = {
            "accounts": self.other_hr.pk,
            "employees": self.kabir.pk,
            "departments": self.department.pk,
            "attendance": self.kabir.pk,
            "notifications": self.kabir_notification.pk,
        }
        special = {
            "departments:designation_update": self.department.designations.first().pk,
            "departments:designation_delete": self.department.designations.first().pk,
            "leave_management:detail": self.kabir_leave.pk, "leave_management:cancel": self.kabir_leave.pk,
            "leave_management:review": self.kabir_leave.pk,
            "leave_management:employee_balances": self.kabir.pk,
            "leave_management:adjust_balance": self.kabir_balance.pk,
            "leave_management:type_update": self.casual.pk, "leave_management:type_delete": self.casual.pk,
            "payroll:salary_history": self.kabir.pk, "payroll:salary_update": self.kabir_structure.pk,
        }
        pattern = get_resolver().reverse_dict  # noqa: F841 (resolver warm-up)
        app = name.split(":")[0]
        for kwargs in (
            {},
            {"pk": special.get(name, pk.get(app, self.kabir_payroll.pk if app == "payroll" else None))},
            {"employee_pk": self.kabir.pk},
            {"slug": "payroll"},
            {"uidb64": "MQ", "token": "set-password"},
        ):
            if None in kwargs.values():
                continue
            try:
                return reverse(name, kwargs=kwargs)
            except Exception:  # noqa: BLE001 - try the next argument shape
                continue
        raise AssertionError(f"Cannot build a URL for {name}")

    def snapshot(self):
        """Everything a refused request must not change."""
        models = {
            User: ("id", "username", "role", "is_active", "password"),
            Employee: ("id", "employment_status", "exit_date", "department_id", "phone"),
            Department: ("id", "name", "is_active"), Designation: ("id", "title"),
            LeaveType: ("id", "name", "annual_allocation"),
            LeaveBalance: ("id", "allocated_days", "used_days"),
            LeaveApplication: ("id", "status", "reviewed_by_id"),
            Attendance: ("id", "status", "check_in", "check_out"),
            SalaryStructure: ("id", "basic_salary"),
            Payroll: ("id", "status", "net_salary"),
            Notification: ("id", "is_read"), Announcement: ("id",),
            SystemSetting: ("id", "company_name", "office_start_time"),
        }
        return {m.__name__: list(m.objects.order_by("pk").values_list(*fields)) for m, fields in models.items()}


# ---------------------------------------------------------------------------
# 1. The matrix covers every URL
# ---------------------------------------------------------------------------
class AccessMatrixTests(TestCase):
    def test_every_url_is_classified(self):
        missing = all_url_names() - set(ACCESS)
        self.assertFalse(missing, f"Add these URLs to the access matrix in {__name__}: {sorted(missing)}")

    def test_matrix_has_no_stale_entries(self):
        self.assertFalse(set(ACCESS) - all_url_names())


# ---------------------------------------------------------------------------
# 2. Role sweeps
# ---------------------------------------------------------------------------
class AnonymousSweepTests(SecurityFixture):
    def test_everything_but_public_pages_needs_login(self):
        login = reverse("accounts:login")
        before = self.snapshot()
        for name, access in ACCESS.items():
            if access == PUBLIC:
                continue
            for method in ("get", "post"):
                with self.subTest(name=name, method=method):
                    response = getattr(self.client, method)(self.url(name))
                    if name.startswith("api:"):
                        self.assertEqual(response.status_code, 403)
                    elif response.status_code == 405:
                        pass  # wrong method: refused before anything runs
                    else:
                        self.assertEqual(response.status_code, 302)
                        self.assertTrue(response["Location"].startswith(login), response["Location"])
        self.assertEqual(before, self.snapshot())

    def test_public_pages_load(self):
        for name, access in ACCESS.items():
            if access == PUBLIC:
                with self.subTest(name=name):
                    self.assertIn(self.client.get(self.url(name)).status_code, (200, 302))


class EmployeeSweepTests(SecurityFixture):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.asha.user)

    def test_hr_and_admin_pages_are_refused_and_change_nothing(self):
        before = self.snapshot()
        for name, access in ACCESS.items():
            if access not in (HR, SUPER_ADMIN, OWN, SELF):
                continue
            for method in ("get", "post"):
                with self.subTest(name=name, method=method):
                    response = getattr(self.client, method)(self.url(name))
                    # 403 for a role check, 404 when the object is not theirs, 405 for a wrong method
                    self.assertIn(response.status_code, (403, 404, 405))
        self.assertEqual(before, self.snapshot())

    def test_own_pages_work(self):
        own_leave = LeaveApplication.objects.create(
            employee=self.asha, leave_type=self.casual, start_date=datetime.date(2026, 3, 30),
            end_date=datetime.date(2026, 3, 30), total_days=Decimal("1"), reason="Bank work in the morning.",
        )
        for url in (reverse("leave_management:detail", args=[own_leave.pk]), reverse("dashboard:employee"),
                    reverse("attendance:my"), reverse("leave_management:my"), reverse("payroll:my"),
                    reverse("notifications:list"), reverse("api:my_attendance_trend")):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)


class HRSweepTests(SecurityFixture):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.hr)

    def test_super_admin_pages_are_refused(self):
        before = self.snapshot()
        for name, access in ACCESS.items():
            if access == SUPER_ADMIN:
                for method in ("get", "post"):
                    with self.subTest(name=name, method=method):
                        self.assertIn(getattr(self.client, method)(self.url(name)).status_code, (403, 405))
        self.assertEqual(before, self.snapshot())

    def test_hr_pages_open_for_hr(self):
        for name, access in ACCESS.items():
            # (photo: Kabir has none; payslip: a draft payroll has no payslip yet; both give 404)
            if access in (HR, OWN) and name not in STATE_CHANGING and name not in ("employees:photo", "payroll:payslip"):
                with self.subTest(name=name):
                    self.assertIn(self.client.get(self.url(name)).status_code, (200, 302))

    def test_hr_cannot_read_other_peoples_notifications(self):
        for name in ("notifications:open", "notifications:mark_read"):
            self.assertEqual(self.client.get(self.url(name)).status_code, 404 if name.endswith("open") else 405)
            self.assertEqual(self.client.post(self.url(name)).status_code, 404)
        self.kabir_notification.refresh_from_db()
        self.assertFalse(self.kabir_notification.is_read)

    def test_gets_never_change_data(self):
        """Every action view refuses GET (or only shows a confirmation page)."""
        before = self.snapshot()
        for name in STATE_CHANGING - {"accounts:logout"}:
            with self.subTest(name=name):
                self.assertIn(self.client.get(self.url(name)).status_code, (200, 302, 403, 405))
        self.assertEqual(before, self.snapshot())


class SuperAdminSweepTests(SecurityFixture):
    def test_super_admin_reaches_every_admin_and_hr_page(self):
        self.client.force_login(self.admin)
        for name, access in ACCESS.items():
            if access in (HR, SUPER_ADMIN) and name not in STATE_CHANGING:
                with self.subTest(name=name):
                    self.assertIn(self.client.get(self.url(name)).status_code, (200, 302))


# ---------------------------------------------------------------------------
# 3. CSRF
# ---------------------------------------------------------------------------
class CSRFTests(SecurityFixture):
    def test_every_post_without_a_token_is_refused(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.admin)
        before = self.snapshot()
        for name in ACCESS:
            with self.subTest(name=name):
                response = client.post(self.url(name), {"x": "1"})
                self.assertIn(response.status_code, (403, 405))
                if response.status_code == 403 and not name.startswith("api:"):
                    self.assertTemplateUsed(response, "403_csrf.html")
        self.assertEqual(before, self.snapshot())

    def test_login_form_needs_a_token_too(self):
        client = Client(enforce_csrf_checks=True)
        response = client.post(reverse("accounts:login"), {"username": self.hr.username, "password": PASSWORD})
        self.assertEqual(response.status_code, 403)


# ---------------------------------------------------------------------------
# 4. Injection, redirects, uploads, passwords
# ---------------------------------------------------------------------------
SCRIPT = '<script>alert("x")</script>'


class XSSTests(SecurityFixture):
    def test_user_text_is_escaped_where_others_read_it(self):
        self.kabir_leave.reason = f"Family function {SCRIPT}"
        self.kabir_leave.save(update_fields=["reason"])
        Notification.objects.create(recipient=self.hr, title=SCRIPT, message=SCRIPT)
        self.client.force_login(self.hr)
        for url in (reverse("leave_management:review", args=[self.kabir_leave.pk]),
                    reverse("leave_management:review_list"), reverse("notifications:list"), reverse("dashboard:hr")):
            with self.subTest(url=url):
                body = self.client.get(url).content.decode()
                self.assertNotIn(SCRIPT, body)
        self.assertIn("&lt;script&gt;", self.client.get(reverse("notifications:list")).content.decode())

    def test_report_downloads_keep_text_as_text(self):
        self.kabir_leave.reason = '=HYPERLINK("http://example.com","x")'
        self.kabir_leave.save(update_fields=["reason"])
        self.client.force_login(self.hr)
        from openpyxl import load_workbook

        response = self.client.get(reverse("reports:report", args=["leave"]),
                                   {"start_date": "2026-03-01", "end_date": "2026-03-31", "format": "xlsx"})
        sheet = load_workbook(io.BytesIO(response.content)).active
        cells = [c for row in sheet.iter_rows() for c in row if c.value == self.kabir_leave.reason]
        self.assertTrue(cells)
        self.assertEqual(cells[0].data_type, "s")  # stored as text, never a formula


class RedirectTests(SecurityFixture):
    def test_login_ignores_an_outside_next(self):
        response = self.client.post(reverse("accounts:login") + "?next=https://example.com/steal",
                                    {"username": self.hr.username, "password": PASSWORD})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(response["Location"].startswith("http"), response["Location"])

    def test_scheme_relative_next_is_ignored(self):
        response = self.client.post(reverse("accounts:login") + "?next=//example.com/",
                                    {"username": self.hr.username, "password": PASSWORD})
        self.assertNotIn("example.com", response["Location"])


def png_bytes(size=(10, 10), mode="RGB", fmt="PNG"):
    from PIL import Image

    buffer = io.BytesIO()
    Image.new(mode, size).save(buffer, format=fmt)
    return buffer.getvalue()


class UploadTests(TestCase):
    def check(self, name, content):
        validate_image_file(SimpleUploadedFile(name, content))

    def test_real_png_passes(self):
        self.check("photo.png", png_bytes())

    def test_tiff_renamed_to_png_is_refused(self):
        from django.core.exceptions import ValidationError

        with self.assertRaisesMessage(ValidationError, "Only JPG and PNG"):
            self.check("photo.png", png_bytes(mode="I", fmt="TIFF"))

    def test_other_formats_get_the_clear_message(self):
        from django.core.exceptions import ValidationError

        for fmt in ("GIF", "BMP", "WEBP"):
            with self.subTest(fmt=fmt), self.assertRaisesMessage(ValidationError, "Only JPG and PNG"):
                self.check("photo.png", png_bytes(fmt=fmt))

    def test_script_renamed_to_jpg_is_refused(self):
        from django.core.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            self.check("photo.jpg", b"<?php system($_GET['c']); ?>")

    def test_svg_is_refused(self):
        from django.core.exceptions import ValidationError

        with self.assertRaisesMessage(ValidationError, "Only JPG and PNG"):
            self.check("photo.svg", b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>')

    def test_truncated_png_is_refused(self):
        from django.core.exceptions import ValidationError

        whole = png_bytes(size=(64, 64))
        with self.assertRaisesMessage(ValidationError, "not a valid image"):
            self.check("photo.png", whole[: len(whole) // 2])  # valid header, broken body

    def test_decompression_bomb_is_refused(self):
        from django.core.exceptions import ValidationError

        bomb = png_bytes(size=(9000, 9000), mode="1")  # 81 megapixels, a few kilobytes on disk
        self.assertLess(len(bomb), 200_000)
        with self.assertRaisesMessage(ValidationError, "too large"):
            self.check("photo.png", bomb)


class PasswordStorageTests(SecurityFixture):
    def test_passwords_are_hashed(self):
        for user in User.objects.all():
            with self.subTest(user=user.username):
                self.assertNotIn(PASSWORD, user.password)
                self.assertTrue(user.password.startswith(("pbkdf2_sha256$", "argon2", "bcrypt", "md5$")))

    def test_production_uses_a_strong_hasher(self):
        # Tests may use a fast hasher; the configured default for real use must be a slow one.
        from django.contrib.auth.hashers import get_hashers

        names = [h.algorithm for h in get_hashers()]
        self.assertTrue(any(n in names for n in ("pbkdf2_sha256", "argon2", "bcrypt_sha256", "scrypt")))

    def test_password_validators_are_on(self):
        self.assertGreaterEqual(len(settings.AUTH_PASSWORD_VALIDATORS), 4)


class SessionAndCookieTests(TestCase):
    def test_cookies_are_http_only_and_same_site(self):
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertEqual(settings.SESSION_COOKIE_SAMESITE, "Lax")
        self.assertTrue(settings.SESSION_EXPIRE_AT_BROWSER_CLOSE)
        self.assertLessEqual(settings.SESSION_COOKIE_AGE, 12 * 60 * 60)

    def test_clickjacking_and_sniffing_headers(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")

    def test_secret_key_comes_from_the_environment(self):
        source = (settings.BASE_DIR / "config" / "settings" / "base.py").read_text()
        self.assertIn('env("DJANGO_SECRET_KEY"', source)
        self.assertIn(".env", (settings.BASE_DIR / ".gitignore").read_text().split())


# ---------------------------------------------------------------------------
# 5. Performance: page queries do not grow with the number of rows (no N+1)
# ---------------------------------------------------------------------------
class QueryCountTests(TestCase):
    PAGES = ("employees:list", "leave_management:review_list", "payroll:list", "attendance:monitor",
             "notifications:list", "dashboard:hr")

    @classmethod
    def setUpTestData(cls):
        cls.department = make_department()
        cls.hr = make_hr("neha.hr")
        cls.casual = LeaveType.objects.create(name="Casual Leave", code="CL", annual_allocation=Decimal("12"))

    def add_people(self, count, start):
        for i in range(start, start + count):
            employee = make_employee_record(f"Emp{i}", "Test", department=self.department,
                                            joining_date=datetime.date(2025, 6, 1))
            SalaryStructure.objects.create(employee=employee, effective_from=employee.joining_date,
                                           basic_salary=Decimal("30000"))
            LeaveApplication.objects.create(
                employee=employee, leave_type=self.casual, start_date=datetime.date(2026, 3, 16),
                end_date=datetime.date(2026, 3, 16), total_days=Decimal("1"), reason="Personal work at the bank.",
            )
            Attendance.objects.create(employee=employee, date=datetime.date(2026, 3, 11),
                                      status=AttendanceStatus.PRESENT, check_in=NOW)
            Notification.objects.create(recipient=self.hr, title=f"Note {i}", message="Hello")
        with frozen(NOW):
            payroll_services.run_payroll(year=2026, month=2, acting_user=self.hr)

    def queries(self, name):
        with frozen(NOW), CaptureQueriesContext(connection) as ctx:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        return len(ctx)

    def test_queries_do_not_grow_with_rows(self):
        self.client.force_login(self.hr)
        self.add_people(3, 0)
        small = {name: self.queries(name) for name in self.PAGES}
        self.add_people(9, 3)
        large = {name: self.queries(name) for name in self.PAGES}
        for name in self.PAGES:
            with self.subTest(page=name):
                self.assertLessEqual(large[name], small[name] + 2, f"{small[name]} -> {large[name]} queries")


# ---------------------------------------------------------------------------
# 6. Error pages
# ---------------------------------------------------------------------------
@override_settings(DEBUG=False)
class ErrorPageTests(SecurityFixture):
    def test_404_uses_the_portal_page_without_debug_details(self):
        self.client.force_login(self.hr)
        response = self.client.get("/no-such-page/")
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "404.html")
        self.assertNotContains(response, "Traceback", status_code=404)
        self.assertNotContains(response, "URLconf", status_code=404)

    def test_403_uses_the_portal_page(self):
        self.client.force_login(self.asha.user)
        response = self.client.get(reverse("payroll:list"))
        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, "403.html")

    def test_500_page_does_not_leak(self):
        from django.views.defaults import server_error
        from django.test import RequestFactory

        response = server_error(RequestFactory().get("/"))
        self.assertEqual(response.status_code, 500)
        self.assertNotIn(b"Traceback", response.content)
