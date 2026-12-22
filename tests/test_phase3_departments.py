"""Phase 3 tests: department and designation management (FR-3.1 to FR-3.4)."""
from django.test import TestCase
from django.urls import reverse

from departments.models import Department, Designation
from employees.models import EmploymentStatus

from .helpers import make_department, make_employee, make_employee_record, make_hr


class DepartmentCRUDTests(TestCase):
    def setUp(self):
        self.client.force_login(make_hr())

    def test_create_department(self):
        """Valid name and code → department saved with code in capitals."""
        response = self.client.post(reverse("departments:create"), {
            "name": "Finance", "code": "fin", "description": "Money matters", "is_active": "on",
        })
        department = Department.objects.get(name="Finance")
        self.assertEqual(department.code, "FIN")
        self.assertRedirects(response, reverse("departments:detail", args=[department.pk]))

    def test_duplicate_name_rejected_case_insensitively(self):
        make_department("Finance", "FIN")
        response = self.client.post(reverse("departments:create"), {"name": "finance", "code": "FN2"})
        self.assertContains(response, "already exists")
        self.assertEqual(Department.objects.count(), 1)

    def test_duplicate_code_rejected(self):
        make_department("Finance", "FIN")
        response = self.client.post(reverse("departments:create"), {"name": "Fintech", "code": "fin"})
        self.assertContains(response, "already used")

    def test_invalid_code_rejected(self):
        response = self.client.post(reverse("departments:create"), {"name": "Legal", "code": "L E G"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Department.objects.filter(name="Legal").exists())

    def test_edit_department_and_assign_head(self):
        department = make_department()
        employee = make_employee_record(department=department)
        response = self.client.post(reverse("departments:update", args=[department.pk]), {
            "name": "Engineering & IT", "code": "ENG", "head": employee.pk, "is_active": "on",
        })
        self.assertRedirects(response, reverse("departments:detail", args=[department.pk]))
        department.refresh_from_db()
        self.assertEqual(department.name, "Engineering & IT")
        self.assertEqual(department.head, employee)

    def test_head_must_belong_to_department(self):
        department = make_department()
        outsider = make_employee_record("Ravi", "Iyer")  # in a different department
        response = self.client.post(reverse("departments:update", args=[department.pk]), {
            "name": "Engineering", "code": "ENG", "head": outsider.pk, "is_active": "on",
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn("head", response.context["form"].errors)

    def test_delete_empty_department(self):
        department = Department.objects.create(name="Legal", code="LEG")
        response = self.client.post(reverse("departments:delete", args=[department.pk]))
        self.assertRedirects(response, reverse("departments:list"))
        self.assertFalse(Department.objects.filter(pk=department.pk).exists())

    def test_delete_refused_when_department_has_designations(self):
        department = make_department()
        response = self.client.post(reverse("departments:delete", args=[department.pk]), follow=True)
        self.assertContains(response, "cannot be deleted")
        self.assertTrue(Department.objects.filter(pk=department.pk).exists())

    def test_delete_refused_when_department_has_employees(self):
        employee = make_employee_record()
        response = self.client.post(reverse("departments:delete", args=[employee.department_id]), follow=True)
        self.assertContains(response, "1 employee record")

    def test_delete_requires_post(self):
        department = Department.objects.create(name="Legal", code="LEG")
        self.assertEqual(self.client.get(reverse("departments:delete", args=[department.pk])).status_code, 405)

    def test_list_shows_headcount_of_current_employees_only(self):
        department = make_department()
        make_employee_record("Asha", "Verma", department=department)
        leaver = make_employee_record("Ravi", "Iyer", department=department)
        leaver.employment_status = EmploymentStatus.RESIGNED
        leaver.save()
        response = self.client.get(reverse("departments:list"))
        row = [d for d in response.context["departments"] if d.pk == department.pk][0]
        self.assertEqual(row.headcount, 1)
        self.assertEqual(row.designation_count, 2)

    def test_list_search(self):
        make_department("Finance", "FIN", titles=())
        make_department("Operations", "OPS", titles=())
        response = self.client.get(reverse("departments:list"), {"q": "ops"})
        self.assertEqual([d.code for d in response.context["departments"]], ["OPS"])


class DesignationTests(TestCase):
    def setUp(self):
        self.client.force_login(make_hr())
        self.department = make_department()

    def test_add_designation_from_modal(self):
        response = self.client.post(reverse("departments:designation_create", args=[self.department.pk]), {
            "title": "Tech Lead", "level": 3, "is_active": "on",
        })
        self.assertRedirects(response, reverse("departments:detail", args=[self.department.pk]))
        self.assertTrue(self.department.designations.filter(title="Tech Lead").exists())

    def test_duplicate_title_in_same_department_rejected_and_modal_reopens(self):
        response = self.client.post(reverse("departments:designation_create", args=[self.department.pk]), {
            "title": "software engineer", "level": 1,
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["open_designation_modal"])
        self.assertContains(response, "already has a designation")

    def test_same_title_allowed_in_another_department(self):
        other = make_department("Operations", "OPS", titles=())
        self.client.post(reverse("departments:designation_create", args=[other.pk]), {
            "title": "Software Engineer", "level": 1, "is_active": "on",
        })
        self.assertEqual(Designation.objects.filter(title="Software Engineer").count(), 2)

    def test_edit_designation(self):
        designation = self.department.designations.first()
        self.client.post(reverse("departments:designation_update", args=[designation.pk]), {
            "title": "Software Developer", "level": 2, "is_active": "on",
        })
        designation.refresh_from_db()
        self.assertEqual(designation.title, "Software Developer")

    def test_delete_unused_designation(self):
        designation = self.department.designations.last()
        self.client.post(reverse("departments:designation_delete", args=[designation.pk]))
        self.assertFalse(Designation.objects.filter(pk=designation.pk).exists())

    def test_delete_designation_in_use_refused(self):
        employee = make_employee_record(department=self.department)
        response = self.client.post(reverse("departments:designation_delete", args=[employee.designation_id]), follow=True)
        self.assertContains(response, "cannot be deleted")


class DepartmentAccessTests(TestCase):
    def test_employee_cannot_reach_department_pages(self):
        department = make_department()
        self.client.force_login(make_employee())
        for url in (reverse("departments:list"), reverse("departments:create"),
                    reverse("departments:detail", args=[department.pk]),
                    reverse("departments:update", args=[department.pk])):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post(reverse("departments:delete", args=[department.pk])).status_code, 403)
        self.assertTrue(Department.objects.filter(pk=department.pk).exists())
