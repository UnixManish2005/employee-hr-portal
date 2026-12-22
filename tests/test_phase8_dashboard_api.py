"""
Phase 8 tests: dashboard chart data, the DRF chart APIs and the chart cards.

The clock is frozen at Wednesday 11 March 2026, 10:00. Attendance tracking
"begins" with the first record on Monday 2 February 2026.
"""
import datetime
from decimal import Decimal

from django.conf import settings
from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse

from attendance.models import Attendance, AttendanceStatus
from attendance.services import monthly_summary
from dashboard import selectors
from leave_management.models import LeaveApplication, LeaveStatus, LeaveType
from payroll import services as payroll_services
from payroll.models import SalaryStructure

from .helpers import PASSWORD, at, frozen, make_department, make_employee_record, make_hr, make_super_admin

D = lambda day, month=2, year=2026: datetime.date(year, month, day)  # noqa: E731
NOW = at(D(11, 3), 10, 0)
SIX_MONTHS = ["Oct 2025", "Nov 2025", "Dec 2025", "Jan 2026", "Feb 2026", "Mar 2026"]
STRUCTURE = {
    "basic_salary": Decimal("30000"), "house_rent_allowance": Decimal("12000"),
    "transport_allowance": Decimal("1600"), "medical_allowance": Decimal("1250"),
    "provident_fund": Decimal("3600"), "other_deductions": Decimal("200"),
}  # gross 44,850 · deductions 3,800 · net 41,050


class DashboardDataCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.department = make_department()
        cls.asha = make_employee_record("Asha", "Verma", department=cls.department, joining_date=D(1, 6, 2025))
        cls.kabir = make_employee_record("Kabir", "Nair", department=cls.department, joining_date=D(2, 3))
        cls.hr = make_hr("neha.hr")
        cls.admin = make_super_admin()
        casual = LeaveType.objects.create(name="Casual Leave", code="CL", annual_allocation=Decimal("12"))

        def mark(employee, day, status):
            Attendance.objects.create(employee=employee, date=day, status=status)

        # Asha, February: 20 working days, 2 on approved leave, so 18 expected.
        # Attended 1 + 1 + 1 + 0.5 + 1 (Saturday) = 4.5, so 25.0 %.
        mark(cls.asha, D(2), AttendanceStatus.PRESENT)
        mark(cls.asha, D(3), AttendanceStatus.LATE)
        mark(cls.asha, D(4), AttendanceStatus.WFH)
        mark(cls.asha, D(5), AttendanceStatus.HALF_DAY)
        mark(cls.asha, D(6), AttendanceStatus.ABSENT)
        mark(cls.asha, D(7), AttendanceStatus.PRESENT)  # Saturday
        LeaveApplication.objects.create(
            employee=cls.asha, leave_type=casual, start_date=D(9), end_date=D(10), total_days=Decimal("2"),
            reason="Family function in the home town.", status=LeaveStatus.APPROVED,
        )
        # March up to today (Wed 11th, not yet recorded): 7 expected days.
        for day in (2, 3, 4, 5, 6, 9):  # Asha misses Tue 10th: 6 / 7
            mark(cls.asha, D(day, 3), AttendanceStatus.PRESENT)
        for day in (2, 3, 4, 5, 6, 9, 10):  # Kabir joined 2 March: 7 / 7
            mark(cls.kabir, D(day, 3), AttendanceStatus.PRESENT)

    def setUp(self):
        patcher = frozen(NOW)
        patcher.start()
        self.addCleanup(patcher.stop)

    def login(self, user):
        self.client.login(username=user.username, password=PASSWORD)


# ---------------------------------------------------------------------------
# Selectors
# ---------------------------------------------------------------------------
class MonthHelperTests(TestCase):
    def test_recent_months_cross_the_year_boundary(self):
        self.assertEqual(selectors.recent_months(4, D(15, 2)), [(2025, 11), (2025, 12), (2026, 1), (2026, 2)])
        self.assertEqual(selectors.month_label(2026, 1), "Jan 2026")

    def test_without_any_attendance_every_month_is_empty(self):
        with frozen(NOW):
            data = selectors.attendance_rate_trend(6)
        self.assertEqual(data["labels"], SIX_MONTHS)
        self.assertEqual(data["rates"], [None] * 6)
        self.assertIsNone(data["tracking_start"])


class AttendanceTrendTests(DashboardDataCase):
    def test_employee_trend_matches_the_attendance_module(self):
        data = selectors.attendance_rate_trend(6, employee=self.asha)
        self.assertEqual(data["rates"][-2:], [25.0, 85.7])
        self.assertEqual(Decimal(str(data["rates"][-2])), monthly_summary(self.asha, 2026, 2)["attendance_percentage"])
        self.assertEqual(Decimal(str(data["rates"][-1])), monthly_summary(self.asha, 2026, 3)["attendance_percentage"])
        self.assertEqual(Decimal(str(selectors.attendance_rate_trend(6, employee=self.kabir)["rates"][-1])),
                         monthly_summary(self.kabir, 2026, 3)["attendance_percentage"])

    def test_months_before_tracking_began_are_gaps_not_zero(self):
        data = selectors.attendance_rate_trend(6)
        self.assertEqual(data["rates"][:4], [None, None, None, None])
        self.assertEqual(data["tracking_start"], D(2))

    def test_company_rate_pools_everyone(self):
        data = selectors.attendance_rate_trend(6)
        self.assertEqual(data["rates"][-2], 25.0)  # Kabir had not joined in February
        self.assertEqual(data["rates"][-1], 92.9)  # (6 + 7) / (7 + 7)

    def test_month_before_joining_is_a_gap(self):
        self.assertIsNone(selectors.attendance_rate_trend(6, employee=self.kabir)["rates"][-2])

    def test_leave_today_is_not_subtracted_twice(self):
        # Regression (found in Phase 8): today on approved leave was taken out both as
        # leave and as "not checked in yet", so 6 of 7 days showed as 100 %.
        LeaveApplication.objects.create(
            employee=self.asha, leave_type=LeaveType.objects.get(code="CL"), start_date=D(11, 3), end_date=D(11, 3),
            total_days=Decimal("1"), reason="Doctor's appointment in the morning.", status=LeaveStatus.APPROVED,
        )
        self.assertEqual(monthly_summary(self.asha, 2026, 3)["attendance_percentage"], Decimal("85.7"))
        self.assertEqual(selectors.attendance_rate_trend(6, employee=self.asha)["rates"][-1], 85.7)

    def test_former_employee_counts_only_while_employed(self):
        Attendance.objects.filter(employee=self.asha, date__month=3).delete()
        self.asha.exit_date = D(1, 3)
        self.asha.save(update_fields=["exit_date"])
        self.assertEqual(selectors.attendance_rate_trend(6)["rates"][-1], 100.0)  # only Kabir in March


class PayrollTrendTests(DashboardDataCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.colleague = make_employee_record("Ravi", "Shah", department=cls.department, joining_date=D(1, 6, 2025))
        for employee in (cls.asha, cls.colleague):
            SalaryStructure.objects.create(employee=employee, effective_from=employee.joining_date, **STRUCTURE)

    def draft(self, employee, month):
        with frozen(NOW):
            return payroll_services.run_payroll(year=2026, month=month, acting_user=self.hr, employee=employee)["created"][0]

    def test_only_issued_payroll_is_counted(self):
        january = payroll_services.process_payroll(self.draft(self.asha, 1), acting_user=self.hr)
        payroll_services.mark_paid([january], paid_on=D(31, 1), acting_user=self.hr)
        payroll_services.process_payroll(self.draft(self.asha, 2), acting_user=self.hr)
        payroll_services.process_payroll(self.draft(self.colleague, 2), acting_user=self.hr)
        self.draft(self.colleague, 1)  # draft: left out

        data = selectors.payroll_trend(6)
        self.assertEqual(data["labels"], SIX_MONTHS)
        self.assertEqual(data["net"], [None, None, None, 41050.0, 82100.0, None])
        self.assertEqual(data["deductions"], [None, None, None, 3800.0, 7600.0, None])
        self.assertEqual(data["people"], [0, 0, 0, 1, 2, 0])

    def test_employee_scope(self):
        payroll_services.process_payroll(self.draft(self.asha, 2), acting_user=self.hr)
        payroll_services.process_payroll(self.draft(self.colleague, 2), acting_user=self.hr)
        self.assertEqual(selectors.payroll_trend(6, employee=self.asha)["net"][-2], 41050.0)

    def test_twelve_months(self):
        self.assertEqual(len(selectors.payroll_trend(12)["labels"]), 12)


# ---------------------------------------------------------------------------
# APIs
# ---------------------------------------------------------------------------
HR_APIS = ("api:attendance_trend", "api:payroll_trend", "api:departments")
MY_APIS = ("api:my_attendance_trend", "api:my_pay_history")


class APIAccessTests(DashboardDataCase):
    def test_anonymous_is_refused(self):
        for name in HR_APIS + MY_APIS:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_employee_cannot_read_company_figures(self):
        self.login(self.asha.user)
        for name in HR_APIS:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 403, name)
            self.assertIn("HR administrators", response.json()["detail"])

    def test_hr_and_super_admin_can(self):
        for user in (self.hr, self.admin):
            self.login(user)
            for name in HR_APIS:
                self.assertEqual(self.client.get(reverse(name)).status_code, 200, (user, name))

    def test_self_service_needs_an_employee_record(self):
        self.login(self.admin)  # super admin without an employee record
        for name in MY_APIS:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 403, name)
            self.assertIn("not linked to an employee record", response.json()["detail"])

    def test_self_service_returns_only_own_figures(self):
        self.login(self.kabir.user)
        data = self.client.get(reverse("api:my_attendance_trend")).json()
        self.assertEqual(data["series"][0]["data"][-2:], [None, 100.0])  # Kabir's, not Asha's 25 % / 85.7 %

    def test_self_service_ignores_an_employee_parameter(self):
        self.login(self.kabir.user)
        data = self.client.get(reverse("api:my_attendance_trend"), {"employee": self.asha.pk}).json()
        self.assertEqual(data["series"][0]["data"][-1], 100.0)

    def test_write_methods_are_not_allowed(self):
        self.login(self.hr)
        self.assertEqual(self.client.post(reverse("api:payroll_trend")).status_code, 405)


class APIResponseTests(DashboardDataCase):
    def test_shape_and_default_period(self):
        self.login(self.hr)
        data = self.client.get(reverse("api:attendance_trend")).json()
        self.assertEqual(set(data) - {"note"}, {"title", "unit", "labels", "series"})
        self.assertEqual(data["unit"], "percent")
        self.assertEqual(data["labels"], SIX_MONTHS)
        self.assertEqual(data["series"], [{"key": "rate", "label": "Attendance rate",
                                           "data": [None, None, None, None, 25.0, 92.9]}])

    def test_note_explains_when_tracking_began(self):
        self.login(self.hr)
        self.assertIn("tracking began on 02 Feb 2026", self.client.get(reverse("api:attendance_trend")).json()["note"])
        Attendance.objects.create(employee=self.asha, date=D(1, 9, 2025), status=AttendanceStatus.PRESENT)
        self.assertNotIn("tracking began", self.client.get(reverse("api:attendance_trend")).json()["note"])

    def test_months_parameter(self):
        self.login(self.hr)
        self.assertEqual(len(self.client.get(reverse("api:payroll_trend"), {"months": 12}).json()["labels"]), 12)
        for bad in ("2", "13", "abc"):
            response = self.client.get(reverse("api:payroll_trend"), {"months": bad})
            self.assertEqual(response.status_code, 400, bad)
            self.assertIn("months", response.json())

    def test_payroll_series(self):
        self.login(self.hr)
        data = self.client.get(reverse("api:payroll_trend")).json()
        self.assertEqual(data["unit"], "inr")
        self.assertEqual([s["key"] for s in data["series"]], ["net", "deductions"])
        self.assertEqual(data["people"], [0] * 6)

    def test_department_headcount(self):
        make_employee_record("Meera", "Iyer", department=make_department("Finance", "FIN"))
        self.login(self.hr)
        data = self.client.get(reverse("api:departments")).json()
        self.assertEqual(data["labels"], ["Engineering", "Finance"])
        self.assertEqual(data["series"][0]["data"], [2, 1])
        self.assertEqual(data["unit"], "people")


# ---------------------------------------------------------------------------
# Dashboard pages
# ---------------------------------------------------------------------------
class DashboardChartTests(DashboardDataCase):
    def test_hr_dashboard_has_three_charts(self):
        self.login(self.hr)
        response = self.client.get(reverse("dashboard:hr"))
        for name in HR_APIS:
            self.assertContains(response, f'data-src="{reverse(name)}"')
        self.assertContains(response, "data-chart-range")
        self.assertContains(response, "View as table", count=3)
        self.assertContains(response, "vendor/chartjs/chart.umd.min.js")
        self.assertContains(response, "js/charts.js")

    def test_super_admin_dashboard_has_the_charts(self):
        self.login(self.admin)
        response = self.client.get(reverse("dashboard:super_admin"))
        for name in HR_APIS:
            self.assertContains(response, f'data-src="{reverse(name)}"')

    def test_employee_dashboard_has_only_own_charts(self):
        self.login(self.asha.user)
        response = self.client.get(reverse("dashboard:employee"))
        for name in MY_APIS:
            self.assertContains(response, f'data-src="{reverse(name)}"')
        for name in HR_APIS:
            self.assertNotContains(response, reverse(name))

    def test_employee_dashboard_without_record_has_no_charts(self):
        user = make_hr("no.record")
        user.role = "EMPLOYEE"
        user.save()
        self.login(user)
        response = self.client.get(reverse("dashboard:employee"))
        self.assertNotContains(response, "data-chart=")

    def test_chart_library_is_served_locally(self):
        self.assertIsNotNone(finders.find("vendor/chartjs/chart.umd.min.js"))
        self.assertIsNotNone(finders.find("js/charts.js"))
        self.assertTrue(settings.STATIC_URL.startswith("/"))
