"""
Phase 9: edge cases found by the coverage report.

These exercise the branches no earlier test reached: the protected photo
download, transparent PNG uploads, rule errors shown as messages, list filters
and "nothing to do" messages in payroll.
"""
import datetime
import io
from decimal import Decimal

from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from employees.models import EmploymentStatus
from payroll import services as payroll_services
from payroll.models import Payroll, PayrollStatus, SalaryStructure

from .helpers import at, frozen, make_department, make_employee_record, make_hr

NOW = at(datetime.date(2026, 3, 11), 10, 0)


def messages_of(response):
    return [str(m) for m in get_messages(response.wsgi_request)]


def transparent_png():
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGBA", (800, 600), (255, 0, 0, 0)).save(buffer, format="PNG")
    return SimpleUploadedFile("me.png", buffer.getvalue(), content_type="image/png")


class EdgeCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.department = make_department()
        cls.asha = make_employee_record("Asha", "Verma", department=cls.department, joining_date=datetime.date(2025, 6, 1))
        cls.kabir = make_employee_record("Kabir", "Nair", department=cls.department, joining_date=datetime.date(2025, 6, 1))
        cls.hr_employee = make_employee_record("Neha", "Kapoor", department=cls.department,
                                               joining_date=datetime.date(2025, 6, 1), user=make_hr("neha.hr"))
        cls.hr = cls.hr_employee.user

    def setUp(self):
        patcher = frozen(NOW)
        patcher.start()
        self.addCleanup(patcher.stop)


# ---------------------------------------------------------------------------
# Employees
# ---------------------------------------------------------------------------
class PhotoTests(EdgeCase):
    def upload_own_photo(self):
        self.client.force_login(self.asha.user)
        response = self.client.post(reverse("employees:my_profile_edit"), {
            "phone": "9876543210", "address": "", "emergency_contact_name": "", "emergency_contact_phone": "",
            "profile_image": transparent_png(),
        })
        self.assertEqual(response.status_code, 302, messages_of(response))
        self.asha.refresh_from_db()

    def test_transparent_png_is_flattened_to_a_small_jpeg(self):
        from PIL import Image

        self.upload_own_photo()
        self.assertTrue(self.asha.profile_image.name.endswith(".jpg"))
        with self.asha.profile_image.open("rb") as handle, Image.open(handle) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertEqual(image.mode, "RGB")
            self.assertLessEqual(max(image.size), 512)
            self.assertEqual(image.getpixel((10, 10)), (255, 255, 255))  # transparent became white, not black

    def test_photo_is_served_privately_to_owner_and_hr_only(self):
        self.upload_own_photo()
        url = reverse("employees:photo", args=[self.asha.pk])
        for user in (self.asha.user, self.hr):
            self.client.force_login(user)
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "image/jpeg")
            self.assertEqual(response["X-Content-Type-Options"], "nosniff")
            self.assertIn("private", response["Cache-Control"])
            # Read the stream so the test client closes the file itself. (Calling response.close()
            # by hand fires request_finished outside the client and drops the test's DB connection.)
            self.assertTrue(b"".join(response.streaming_content).startswith(b"\xff\xd8"))  # JPEG header
        self.client.force_login(self.kabir.user)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_missing_photo_file_gives_404(self):
        self.upload_own_photo()
        self.asha.profile_image.storage.delete(self.asha.profile_image.name)
        self.client.force_login(self.asha.user)
        self.assertEqual(self.client.get(reverse("employees:photo", args=[self.asha.pk])).status_code, 404)

    def test_invalid_self_service_form_shows_errors(self):
        self.client.force_login(self.asha.user)
        response = self.client.post(reverse("employees:my_profile_edit"), {"phone": "12"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Please correct the errors below.", messages_of(response))


class EmployeeRuleMessageTests(EdgeCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.hr)

    def test_rehiring_a_current_employee_is_refused(self):
        response = self.client.post(reverse("employees:rehire", args=[self.kabir.pk]))
        self.assertIn("Kabir Nair is already a current employee.", messages_of(response))

    def test_exit_date_before_joining_is_refused(self):
        response = self.client.post(reverse("employees:exit", args=[self.kabir.pk]),
                                    {"status": EmploymentStatus.RESIGNED, "exit_date": "2025-01-01"})
        self.assertTrue(any("before the joining date" in m for m in messages_of(response)), messages_of(response))
        self.kabir.refresh_from_db()
        self.assertEqual(self.kabir.employment_status, EmploymentStatus.ACTIVE)

    def test_hr_cannot_reset_their_own_password_from_the_employee_page(self):
        response = self.client.post(reverse("employees:reset_password", args=[self.hr_employee.pk]))
        self.assertTrue(any("own password" in m or "super admin" in m for m in messages_of(response)))

    def test_former_employee_cannot_be_edited(self):
        self.client.post(reverse("employees:exit", args=[self.kabir.pk]),
                         {"status": EmploymentStatus.RESIGNED, "exit_date": "2026-03-10"})
        response = self.client.get(reverse("employees:update", args=[self.kabir.pk]))
        self.assertRedirects(response, reverse("employees:detail", args=[self.kabir.pk]))
        self.assertEqual(self.client.post(reverse("employees:update", args=[self.kabir.pk]), {}).status_code, 403)

    def test_invalid_edit_form_shows_errors(self):
        response = self.client.post(reverse("employees:update", args=[self.kabir.pk]), {"phone": "1"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Please correct the errors below.", messages_of(response))

    def test_list_status_filter(self):
        response = self.client.get(reverse("employees:list"), {"status": EmploymentStatus.ACTIVE})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["page_obj"].paginator.count, 3)


# ---------------------------------------------------------------------------
# Payroll
# ---------------------------------------------------------------------------
class PayrollViewEdgeTests(EdgeCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for employee in (cls.asha, cls.kabir):
            SalaryStructure.objects.create(employee=employee, effective_from=employee.joining_date,
                                           basic_salary=Decimal("30000"), provident_fund=Decimal("3600"))

    def setUp(self):
        super().setUp()
        self.client.force_login(self.hr)

    def test_run_needs_a_month(self):
        response = self.client.post(reverse("payroll:run"), {"period": ""})
        self.assertIn("Choose a month to run payroll for.", messages_of(response))

    def test_run_for_a_month_before_anyone_joined(self):
        response = self.client.post(reverse("payroll:run"), {"period": "2024-01"})
        self.assertIn("Nobody was employed in that month.", messages_of(response))

    def test_process_month_without_drafts(self):
        response = self.client.post(reverse("payroll:process_month"), {"month": "2026-02"})
        self.assertIn("There were no drafts to process.", messages_of(response))

    def test_payment_dates_are_validated(self):
        draft = payroll_services.run_payroll(year=2026, month=2, acting_user=self.hr, employee=self.asha)["created"][0]
        payroll_services.process_payroll(draft, acting_user=self.hr)
        response = self.client.post(reverse("payroll:mark_paid", args=[draft.pk]), {"paid_on": "not a date"})
        self.assertIn("Enter a valid payment date.", messages_of(response))
        response = self.client.post(reverse("payroll:mark_month_paid"), {"month": "2026-02", "paid_on": ""})
        self.assertIn("Enter the payment date.", messages_of(response))
        self.assertEqual(Payroll.objects.get(pk=draft.pk).status, PayrollStatus.PROCESSED)

    def test_list_filters(self):
        payroll_services.run_payroll(year=2026, month=2, acting_user=self.hr)
        url = reverse("payroll:list")
        base = {"month": "2026-02"}
        self.assertEqual(len(self.client.get(url, base).context["page_obj"].object_list), 2)
        self.assertEqual(len(self.client.get(url, base | {"status": "PROCESSED"}).context["page_obj"].object_list), 0)
        self.assertEqual(len(self.client.get(url, base | {"q": "Kabir"}).context["page_obj"].object_list), 1)
        other = make_department("Finance", "FIN")
        self.assertEqual(len(self.client.get(url, base | {"department": other.pk}).context["page_obj"].object_list), 0)

    def test_salary_list_filters(self):
        url = reverse("payroll:salaries")
        self.assertEqual(self.client.get(url, {"q": "Asha"}).context["page_obj"].paginator.count, 1)
        missing = self.client.get(url, {"missing": "1"}).context["page_obj"]
        self.assertEqual([row[0] for row in missing.object_list], [self.hr_employee])  # Neha has no structure
        self.assertEqual(self.client.get(url, {"department": self.department.pk}).context["page_obj"].paginator.count, 3)
