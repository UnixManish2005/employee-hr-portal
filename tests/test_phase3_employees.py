"""Phase 3 tests: employee records, IDs, validation, exits, self-service and photos (FR-2.1 to FR-2.8)."""
import datetime
import io
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from PIL import Image

from accounts.models import Role
from core.models import IdentifierSequence
from departments.models import Department
from employees import services
from employees.models import Employee, EmploymentStatus

from .helpers import (
    PASSWORD,
    make_department,
    make_employee,
    make_employee_record,
    make_hr,
    make_super_admin,
)

User = get_user_model()
MEDIA_ROOT = tempfile.mkdtemp(prefix="hrportal-test-media-")


def png_upload(name="photo.png", size=(1200, 900)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "teal").save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


def employee_post_data(department, **overrides):
    data = {
        "first_name": "Ishaan", "last_name": "Menon", "email": "ishaan.menon@example.com", "username": "",
        "department": department.pk, "designation": department.designations.first().pk,
        "reporting_manager": "", "joining_date": "2025-01-06", "employment_type": "FULL_TIME",
        "employment_status": "ACTIVE", "exit_date": "",
        "date_of_birth": "1998-02-20", "gender": "MALE", "phone": "9123456789",
        "address": "21, Lotus Lane, Pune", "emergency_contact_name": "", "emergency_contact_phone": "",
    }
    data.update(overrides)
    return data


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class EmployeeCreateTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.hr = make_hr()
        self.client.force_login(self.hr)
        self.department = make_department()

    def test_create_employee_creates_login_and_id(self):
        """Valid form → Employee + User (role EMPLOYEE, temp password), ID EMP0001."""
        response = self.client.post(reverse("employees:create"), employee_post_data(self.department))
        employee = Employee.objects.get()
        self.assertEqual(employee.employee_id, "EMP0001")
        self.assertEqual(employee.user.role, Role.EMPLOYEE)
        self.assertEqual(employee.user.username, "ishaan.menon")  # generated
        self.assertTrue(employee.user.must_change_password)
        self.assertRedirects(response, reverse("employees:credentials", args=[employee.pk]), fetch_redirect_response=False)
        password = self.client.get(response.url).context["temporary_password"]
        self.assertTrue(employee.user.check_password(password))
        # shown once only
        self.assertRedirects(self.client.get(response.url), reverse("employees:detail", args=[employee.pk]))

    def test_ids_are_sequential_and_never_reused(self):
        first = make_employee_record("Asha", "Verma", department=self.department)
        second = make_employee_record("Ravi", "Iyer", department=self.department)
        self.assertEqual((first.employee_id, second.employee_id), ("EMP0001", "EMP0002"))
        services.delete_employee(second, acting_user=self.hr)
        third = make_employee_record("Meera", "Das", department=self.department)
        self.assertEqual(third.employee_id, "EMP0003")

    def test_sequence_seeds_from_existing_ids(self):
        """If records exist without a counter (e.g. imported), numbering continues after the highest."""
        make_employee_record("Asha", "Verma", department=self.department)
        Employee.objects.update(employee_id="EMP0041")
        IdentifierSequence.objects.all().delete()
        self.assertEqual(make_employee_record("Ravi", "Iyer", department=self.department).employee_id, "EMP0042")


    def test_custom_username_used_and_duplicate_rejected(self):
        self.client.post(reverse("employees:create"), employee_post_data(self.department, username="ishaan.m"))
        self.assertTrue(User.objects.filter(username="ishaan.m").exists())
        response = self.client.post(reverse("employees:create"), employee_post_data(
            self.department, username="ishaan.m", email="other@example.com"))
        self.assertContains(response, "already taken")

    def test_duplicate_email_rejected(self):
        make_employee(email="ishaan.menon@example.com")
        response = self.client.post(reverse("employees:create"), employee_post_data(self.department))
        self.assertContains(response, "already uses this email")
        self.assertEqual(Employee.objects.count(), 0)

    def test_required_fields(self):
        response = self.client.post(reverse("employees:create"), employee_post_data(
            self.department, first_name="", email="", phone="", date_of_birth=""))
        errors = response.context["form"].errors
        for field in ("first_name", "email", "phone", "date_of_birth"):
            self.assertIn(field, errors)

    def test_designation_must_match_department(self):
        other = make_department("Finance", "FIN", titles=("Accountant",))
        response = self.client.post(reverse("employees:create"), employee_post_data(
            self.department, designation=other.designations.first().pk))
        self.assertIn("designation", response.context["form"].errors)

    def test_minimum_age_on_joining(self):
        response = self.client.post(reverse("employees:create"), employee_post_data(
            self.department, date_of_birth="2008-01-01", joining_date="2025-01-06"))
        self.assertIn("at least 18", str(response.context["form"].errors["date_of_birth"]))

    def test_future_birth_date_and_far_future_joining_rejected(self):
        future = (datetime.date.today() + datetime.timedelta(days=400)).isoformat()
        response = self.client.post(reverse("employees:create"), employee_post_data(
            self.department, date_of_birth=future, joining_date=future))
        errors = response.context["form"].errors
        self.assertIn("date_of_birth", errors)
        self.assertIn("joining_date", errors)

    def test_invalid_phone_rejected(self):
        response = self.client.post(reverse("employees:create"), employee_post_data(self.department, phone="12-34"))
        self.assertIn("phone", response.context["form"].errors)

    def test_on_notice_requires_exit_date(self):
        response = self.client.post(reverse("employees:create"), employee_post_data(
            self.department, employment_status="ON_NOTICE"))
        self.assertIn("exit_date", response.context["form"].errors)

    def test_exited_status_not_selectable_on_form(self):
        response = self.client.post(reverse("employees:create"), employee_post_data(
            self.department, employment_status="RESIGNED"))
        self.assertIn("employment_status", response.context["form"].errors)

    def test_photo_is_resized_and_reencoded(self):
        response = self.client.post(reverse("employees:create"), {
            **employee_post_data(self.department), "profile_image": png_upload(),
        })
        self.assertEqual(response.status_code, 302)
        employee = Employee.objects.get()
        self.assertTrue(employee.profile_image.name.startswith("profiles/"))
        self.assertTrue(employee.profile_image.name.endswith(".jpg"))
        with Image.open(employee.profile_image.path) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertLessEqual(max(image.size), services.PHOTO_MAX_PIXELS)

    def test_fake_photo_rejected(self):
        response = self.client.post(reverse("employees:create"), {
            **employee_post_data(self.department),
            "profile_image": SimpleUploadedFile("x.jpg", b"not an image", content_type="image/jpeg"),
        })
        self.assertIn("profile_image", response.context["form"].errors)
        self.assertEqual(Employee.objects.count(), 0)

    def test_link_existing_hr_admin_account(self):
        response = self.client.post(reverse("employees:create"), employee_post_data(
            self.department, link_user=self.hr.pk, first_name="", last_name="", email=""))
        employee = Employee.objects.get()
        self.assertEqual(employee.user, self.hr)
        self.assertEqual(self.hr.role, Role.HR_ADMIN)  # role unchanged
        self.assertRedirects(response, reverse("employees:detail", args=[employee.pk]), fetch_redirect_response=False)

    def test_linking_employee_role_account_refused(self):
        with self.assertRaises(services.EmployeeRuleError):
            employee = Employee(department=self.department, designation=self.department.designations.first(),
                                joining_date=datetime.date(2025, 1, 1), date_of_birth=datetime.date(1990, 1, 1),
                                gender="MALE", phone="9876543210")
            services.onboard_employee(employee=employee, existing_user=make_employee())


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class EmployeeUpdateTests(TestCase):
    def setUp(self):
        self.hr = make_hr()
        self.client.force_login(self.hr)
        self.department = make_department()
        self.employee = make_employee_record(department=self.department)

    def _post(self, **overrides):
        data = employee_post_data(
            self.department, first_name="Asha", last_name="Verma", email="asha.verma@example.com",
            joining_date="2024-04-01", date_of_birth="1995-06-15", gender="FEMALE",
        )
        data.pop("username")
        data.update(overrides)
        return self.client.post(reverse("employees:update", args=[self.employee.pk]), data)

    def test_edit_updates_employee_and_login(self):
        response = self._post(last_name="Varma", email="asha.varma@example.com", phone="9000000001")
        self.assertRedirects(response, reverse("employees:detail", args=[self.employee.pk]))
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.phone, "9000000001")
        self.assertEqual(self.employee.user.last_name, "Varma")
        self.assertEqual(self.employee.user.email, "asha.varma@example.com")
        self.assertEqual(self.employee.employee_id, "EMP0001")  # ID never changes

    def test_reporting_manager_cannot_be_self_or_create_a_loop(self):
        manager = make_employee_record("Ravi", "Iyer", department=self.department, reporting_manager=self.employee)
        response = self._post(reporting_manager=self.employee.pk)
        self.assertIn("reporting_manager", response.context["form"].errors)  # self is not even a choice
        response = self._post(reporting_manager=manager.pk)  # Ravi reports to Asha; Asha → Ravi is a loop
        self.assertIn("already reports", str(response.context["form"].errors["reporting_manager"]))

    def test_hr_cannot_change_login_details_of_super_admin(self):
        """Account-takeover guard: HR can edit an admin's job details but not their email."""
        super_admin = make_super_admin()
        record = make_employee_record("Kavya", "Rao", department=self.department, user=super_admin)
        data = employee_post_data(self.department, first_name="X", last_name="Y", email="attacker@example.com",
                                  joining_date="2024-04-01", phone="9111111111")
        data.pop("username")
        response = self.client.post(reverse("employees:update", args=[record.pk]), data)
        self.assertEqual(response.status_code, 302)
        super_admin.refresh_from_db()
        record.refresh_from_db()
        self.assertEqual(super_admin.email, "superadmin@example.com")  # unchanged
        self.assertEqual(record.phone, "9111111111")  # job/contact change still saved

    def test_photo_replacement_deletes_old_file(self):
        self._post(profile_image=png_upload("one.png"))
        self.employee.refresh_from_db()
        old_name = self.employee.profile_image.name
        storage = self.employee.profile_image.storage
        with self.captureOnCommitCallbacks(execute=True):
            self._post(profile_image=png_upload("two.png"))
        self.employee.refresh_from_db()
        self.assertNotEqual(self.employee.profile_image.name, old_name)
        self.assertFalse(storage.exists(old_name))


class EmployeeExitTests(TestCase):
    def setUp(self):
        self.hr = make_hr()
        self.client.force_login(self.hr)
        self.department = make_department()
        self.employee = make_employee_record(department=self.department)
        self.department.head = self.employee
        self.department.save()
        self.report = make_employee_record("Ravi", "Iyer", department=self.department, reporting_manager=self.employee)

    def test_end_employment(self):
        """Exit → status and date saved, login disabled, head and manager links cleared, record kept."""
        response = self.client.post(reverse("employees:exit", args=[self.employee.pk]), {
            "status": "RESIGNED", "exit_date": "2025-06-30",
        }, follow=True)
        self.assertContains(response, "now has no reporting manager")
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.employment_status, EmploymentStatus.RESIGNED)
        self.assertFalse(self.employee.user.is_active)
        self.department.refresh_from_db()
        self.report.refresh_from_db()
        self.assertIsNone(self.department.head)
        self.assertIsNone(self.report.reporting_manager)

        other = self.client_class()
        other.post(reverse("accounts:login"), {"username": "asha.verma", "password": "anything"})
        self.assertNotIn("_auth_user_id", other.session)

    def test_exit_date_before_joining_rejected(self):
        self.client.post(reverse("employees:exit", args=[self.employee.pk]), {"status": "TERMINATED", "exit_date": "2020-01-01"})
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.employment_status, EmploymentStatus.ACTIVE)

    def test_former_employee_cannot_be_edited_until_rehired(self):
        services.end_employment(self.employee, status="RESIGNED", exit_date=datetime.date(2025, 6, 30), acting_user=self.hr)
        response = self.client.get(reverse("employees:update", args=[self.employee.pk]))
        self.assertRedirects(response, reverse("employees:detail", args=[self.employee.pk]))
        self.client.post(reverse("employees:rehire", args=[self.employee.pk]))
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.employment_status, EmploymentStatus.ACTIVE)
        self.assertIsNone(self.employee.exit_date)
        self.assertTrue(self.employee.user.is_active)

    def test_cannot_end_own_employment(self):
        own = make_employee_record("Neha", "Kulkarni", department=self.department, user=self.hr)
        with self.assertRaisesMessage(services.EmployeeRuleError, "your own"):
            services.end_employment(own, status="RESIGNED", exit_date=datetime.date(2025, 6, 30), acting_user=self.hr)

    def test_hr_cannot_end_super_admin_employment(self):
        record = make_employee_record("Kavya", "Rao", department=self.department, user=make_super_admin())
        self.client.post(reverse("employees:exit", args=[record.pk]), {"status": "TERMINATED", "exit_date": "2025-06-30"})
        record.refresh_from_db()
        self.assertEqual(record.employment_status, EmploymentStatus.ACTIVE)
        self.assertTrue(record.user.is_active)

    def test_delete_record_removes_employee_and_login(self):
        user_id = self.report.user_id
        response = self.client.post(reverse("employees:delete", args=[self.report.pk]))
        self.assertRedirects(response, reverse("employees:list"))
        self.assertFalse(Employee.objects.filter(pk=self.report.pk).exists())
        self.assertFalse(User.objects.filter(pk=user_id).exists())

    def test_delete_keeps_administrator_login(self):
        super_admin = make_super_admin()
        record = make_employee_record("Kavya", "Rao", department=self.department, user=super_admin)
        services.delete_employee(record, acting_user=make_super_admin("root2", email="root2@example.com"))
        self.assertTrue(User.objects.filter(pk=super_admin.pk).exists())

    def test_hr_resets_employee_password_but_not_admins(self):
        response = self.client.post(reverse("employees:reset_password", args=[self.report.pk]))
        password = self.client.get(response.url).context["temporary_password"]
        self.report.user.refresh_from_db()
        self.assertTrue(self.report.user.check_password(password))
        admin_record = make_employee_record("Kavya", "Rao", department=self.department, user=make_super_admin())
        with self.assertRaises(services.EmployeeRuleError):
            services.reset_employee_password(admin_record, acting_user=self.hr)


class EmployeeListTests(TestCase):
    def setUp(self):
        self.client.force_login(make_hr())
        self.eng = make_department()
        self.fin = make_department("Finance", "FIN", titles=("Accountant",))
        self.asha = make_employee_record("Asha", "Verma", department=self.eng)
        self.ravi = make_employee_record("Ravi", "Iyer", department=self.fin, employment_type="CONTRACT")
        self.meera = make_employee_record("Meera", "Das", department=self.eng)
        self.meera.employment_status = EmploymentStatus.RESIGNED
        self.meera.exit_date = datetime.date(2025, 1, 31)
        self.meera.save()

    def names(self, **params):
        response = self.client.get(reverse("employees:list"), params)
        return sorted(e.user.first_name for e in response.context["employees"])

    def test_default_shows_current_employees(self):
        self.assertEqual(self.names(), ["Asha", "Ravi"])

    def test_status_filters(self):
        self.assertEqual(self.names(status="exited"), ["Meera"])
        self.assertEqual(self.names(status="all"), ["Asha", "Meera", "Ravi"])

    def test_search_by_name_id_and_email(self):
        self.assertEqual(self.names(q="verma"), ["Asha"])
        self.assertEqual(self.names(q=self.ravi.employee_id), ["Ravi"])
        self.assertEqual(self.names(q="ravi.iyer@"), ["Ravi"])

    def test_department_and_type_filters(self):
        self.assertEqual(self.names(department=self.fin.pk), ["Ravi"])
        self.assertEqual(self.names(type="CONTRACT"), ["Ravi"])

    def test_pagination(self):
        for i in range(20):
            make_employee_record(f"Test{i:02d}", "Person", department=self.eng)
        response = self.client.get(reverse("employees:list"))
        self.assertEqual(len(response.context["employees"]), 15)
        self.assertTrue(response.context["is_paginated"])

    def test_list_query_count_does_not_grow_with_rows(self):
        """select_related keeps the query count fixed however many rows are shown (no N+1)."""
        def count_queries():
            with CaptureQueriesContext(connection) as ctx:
                self.client.get(reverse("employees:list"))
            return len(ctx.captured_queries)

        self.client.get(reverse("employees:list"))  # warm-up: creates the settings row once
        few = count_queries()
        for i in range(10):
            make_employee_record(f"Extra{i}", "Person", department=self.eng)
        self.assertEqual(count_queries(), few)


@override_settings(MEDIA_ROOT=MEDIA_ROOT)
class SelfServiceAndAccessTests(TestCase):
    def setUp(self):
        self.department = make_department()
        self.employee = make_employee_record(department=self.department)
        self.other = make_employee_record("Ravi", "Iyer", department=self.department)
        self.client.force_login(self.employee.user)

    def test_employee_cannot_reach_hr_employee_pages(self):
        urls = [reverse("employees:list"), reverse("employees:create"),
                reverse("employees:detail", args=[self.other.pk]),
                reverse("employees:update", args=[self.other.pk])]
        for url in urls:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        for name in ("exit", "rehire", "delete", "reset_password"):
            self.assertEqual(self.client.post(reverse(f"employees:{name}", args=[self.other.pk])).status_code, 403, name)

    def test_profile_page_shows_own_record(self):
        response = self.client.get(reverse("accounts:profile"))
        self.assertContains(response, self.employee.employee_id)
        self.assertContains(response, "Edit contact details")

    def test_self_service_changes_only_permitted_fields(self):
        """Posting department, salary-type or name fields is ignored; only contact fields change."""
        response = self.client.post(reverse("employees:my_profile_edit"), {
            "phone": "9000000002", "address": "New address", "emergency_contact_name": "Ravi Verma",
            "emergency_contact_phone": "9000000003",
            "department": make_department("Finance", "FIN").pk, "employment_status": "TERMINATED",
            "first_name": "Hacker",
        })
        self.assertRedirects(response, reverse("accounts:profile"))
        self.employee.refresh_from_db()
        self.assertEqual(self.employee.phone, "9000000002")
        self.assertEqual(self.employee.department, self.department)
        self.assertEqual(self.employee.employment_status, EmploymentStatus.ACTIVE)
        self.assertEqual(self.employee.user.first_name, "Asha")

    def test_self_service_photo_upload_and_serving(self):
        self.client.post(reverse("employees:my_profile_edit"), {
            "phone": "9876543210", "profile_image": png_upload(),
        })
        self.employee.refresh_from_db()
        self.assertTrue(self.employee.profile_image)
        response = self.client.get(reverse("employees:photo", args=[self.employee.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/jpeg")
        self.assertIn("private", response["Cache-Control"])

    def test_photos_of_others_are_private(self):
        self.other.profile_image.save("p.jpg", services.process_profile_image(png_upload()), save=True)
        self.assertEqual(self.client.get(reverse("employees:photo", args=[self.other.pk])).status_code, 403)
        hr = make_hr()
        self.client.force_login(hr)
        self.assertEqual(self.client.get(reverse("employees:photo", args=[self.other.pk])).status_code, 200)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("employees:photo", args=[self.other.pk])).status_code, 302)

    def test_media_folder_is_not_publicly_served(self):
        self.other.profile_image.save("p.jpg", services.process_profile_image(png_upload()), save=True)
        self.assertEqual(self.client.get("/media/" + self.other.profile_image.name).status_code, 404)

    def test_user_without_record_redirected_from_self_edit(self):
        self.client.force_login(make_hr())
        response = self.client.get(reverse("employees:my_profile_edit"))
        self.assertRedirects(response, reverse("accounts:profile"))


class DashboardAndSeedTests(TestCase):
    def test_hr_dashboard_shows_workforce_figures(self):
        department = make_department()
        make_employee_record(department=department)
        self.client.force_login(make_hr())
        response = self.client.get(reverse("dashboard:hr"))
        self.assertEqual(response.context["workforce"]["current"], 1)
        # The department chart reads its figures from the API since Phase 8
        chart = self.client.get(reverse("api:departments")).json()
        self.assertEqual(chart["labels"], [department.name])
        self.assertEqual(chart["series"][0]["data"], [1])

    def test_employee_dashboard_shows_own_record(self):
        employee = make_employee_record()
        self.client.force_login(employee.user)
        response = self.client.get(reverse("dashboard:employee"))
        self.assertContains(response, employee.employee_id)

    @override_settings(DEBUG=True)
    def test_seed_command_is_repeatable(self):
        out = io.StringIO()
        call_command("seed_demo_data", employees=8, password=PASSWORD, stdout=out)
        call_command("seed_demo_data", employees=8, password=PASSWORD, stdout=io.StringIO())
        self.assertEqual(Department.objects.count(), 5)
        self.assertEqual(Employee.objects.filter(user__role=Role.EMPLOYEE).count(), 8)
        self.assertEqual(Employee.objects.filter(user__role=Role.HR_ADMIN).count(), 2)
        for department in Department.objects.all():
            if department.employees.exists():
                self.assertIsNotNone(department.head)
        self.assertTrue(all(u.email.endswith("@example.com") for u in User.objects.all()))

    def test_seed_command_refuses_in_production(self):
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            call_command("seed_demo_data", stdout=io.StringIO())  # tests run with DEBUG=False


class IdentifierSequenceTransactionTests(TransactionTestCase):
    """TransactionTestCase: unlike TestCase, tests here do not run inside a transaction."""

    def test_next_value_requires_transaction(self):
        with self.assertRaises(RuntimeError):
            IdentifierSequence.next_value("outside")

    def test_next_value_increments(self):
        from django.db import transaction

        with transaction.atomic():
            values = [IdentifierSequence.next_value("demo") for _ in range(3)]
        self.assertEqual(values, [1, 2, 3])


class TenureTests(TestCase):
    def test_tenure_text(self):
        employee = Employee(joining_date=datetime.date(2023, 1, 15))
        employee.exit_date = datetime.date(2025, 4, 14)
        self.assertEqual(employee.tenure, "2 yrs 2 mos")
        employee.exit_date = datetime.date(2023, 2, 1)
        self.assertEqual(employee.tenure, "Less than a month")
        employee.exit_date = datetime.date(2024, 1, 15)
        self.assertEqual(employee.tenure, "1 yr")
