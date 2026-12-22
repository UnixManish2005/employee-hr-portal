"""Phase 4: attendance rules, summaries, HR corrections and access control.

The clock is frozen at fixed dates so the tests do not depend on the day they
run. 11 March 2026 is a Wednesday; 14-15 March is a weekend.
"""
import datetime
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from attendance import services
from attendance.forms import HRAttendanceForm, parse_day, parse_month
from attendance.models import Attendance, AttendanceStatus
from core.models import SystemSetting
from employees.models import EmploymentStatus

from .helpers import (
    PASSWORD, at, frozen, make_department, make_employee, make_employee_record, make_hr, make_super_admin,
)

WEDNESDAY = datetime.date(2026, 3, 11)


class AttendanceTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        settings_row = SystemSetting.load()
        settings_row.office_start_time = datetime.time(9, 30)
        settings_row.late_grace_minutes = 15
        settings_row.half_day_hours = Decimal("4.50")
        settings_row.save()
        cls.department = make_department()
        cls.employee = make_employee_record("Asha", "Verma", department=cls.department,
                                            joining_date=datetime.date(2025, 1, 6))
        cls.other = make_employee_record("Kabir", "Nair", department=cls.department,
                                         joining_date=datetime.date(2025, 1, 6))

    def record(self, employee, day, status=AttendanceStatus.PRESENT, start=(9, 0), end=(18, 0), **extra):
        check_in = at(day, *start) if start else None
        check_out = at(day, *end) if end else None
        return Attendance.objects.create(
            employee=employee, date=day, status=status, check_in=check_in, check_out=check_out,
            work_hours=services.worked_hours(check_in, check_out), **extra,
        )


# ---------------------------------------------------------------------------
# Check-in / check-out rules
# ---------------------------------------------------------------------------
class CheckInTests(AttendanceTestCase):
    def test_on_time_check_in_is_present(self):
        record = services.check_in(self.employee, now=at(WEDNESDAY, 9, 20))
        self.assertEqual(record.status, AttendanceStatus.PRESENT)
        self.assertEqual(record.date, WEDNESDAY)
        self.assertTrue(record.is_open)

    def test_check_in_inside_grace_period_is_present(self):
        record = services.check_in(self.employee, now=at(WEDNESDAY, 9, 45))
        self.assertEqual(record.status, AttendanceStatus.PRESENT)

    def test_check_in_after_grace_period_is_late(self):
        record = services.check_in(self.employee, now=at(WEDNESDAY, 9, 46))
        self.assertEqual(record.status, AttendanceStatus.LATE)

    def test_wfh_check_in_is_wfh_even_when_late(self):
        record = services.check_in(self.employee, wfh=True, now=at(WEDNESDAY, 11, 0))
        self.assertEqual(record.status, AttendanceStatus.WFH)

    def test_second_check_in_same_day_refused(self):
        services.check_in(self.employee, now=at(WEDNESDAY, 9, 0))
        with self.assertRaisesMessage(services.AttendanceError, "already checked in today at 09:00"):
            services.check_in(self.employee, now=at(WEDNESDAY, 10, 0))
        self.assertEqual(Attendance.objects.filter(employee=self.employee).count(), 1)

    def test_check_in_refused_when_hr_marked_absent(self):
        self.record(self.employee, WEDNESDAY, AttendanceStatus.ABSENT, start=None, end=None)
        with self.assertRaisesMessage(services.AttendanceError, "HR has marked you absent"):
            services.check_in(self.employee, now=at(WEDNESDAY, 9, 0))

    def test_check_in_without_employee_record_refused(self):
        with self.assertRaisesMessage(services.AttendanceError, "do not have an employee record"):
            services.check_in(None, now=at(WEDNESDAY, 9, 0))

    def test_check_in_before_joining_refused(self):
        newcomer = make_employee_record("Diya", "Shah", department=self.department,
                                        joining_date=datetime.date(2026, 3, 16))
        with self.assertRaisesMessage(services.AttendanceError, "joining date"):
            services.check_in(newcomer, now=at(WEDNESDAY, 9, 0))

    def test_exited_employee_cannot_check_in(self):
        self.other.employment_status = EmploymentStatus.RESIGNED
        self.other.exit_date = datetime.date(2026, 2, 27)
        self.other.save()
        with self.assertRaisesMessage(services.AttendanceError, "current employees"):
            services.check_in(self.other, now=at(WEDNESDAY, 9, 0))

    def test_employee_on_notice_can_check_in(self):
        self.other.employment_status = EmploymentStatus.ON_NOTICE
        self.other.save()
        self.assertIsNotNone(services.check_in(self.other, now=at(WEDNESDAY, 9, 0)))


class CheckOutTests(AttendanceTestCase):
    def test_full_day_check_out_keeps_status_and_records_hours(self):
        services.check_in(self.employee, now=at(WEDNESDAY, 9, 50))  # late
        record = services.check_out(self.employee, now=at(WEDNESDAY, 18, 20))
        self.assertEqual(record.status, AttendanceStatus.LATE)
        self.assertEqual(record.work_hours, Decimal("8.50"))
        self.assertFalse(record.is_open)

    def test_short_day_becomes_half_day(self):
        services.check_in(self.employee, now=at(WEDNESDAY, 9, 0))
        record = services.check_out(self.employee, now=at(WEDNESDAY, 13, 15))
        self.assertEqual(record.work_hours, Decimal("4.25"))
        self.assertEqual(record.status, AttendanceStatus.HALF_DAY)

    def test_exactly_threshold_is_not_half_day(self):
        services.check_in(self.employee, now=at(WEDNESDAY, 9, 0))
        record = services.check_out(self.employee, now=at(WEDNESDAY, 13, 30))
        self.assertEqual(record.status, AttendanceStatus.PRESENT)

    def test_check_out_without_check_in_refused(self):
        with self.assertRaisesMessage(services.AttendanceError, "not checked in today"):
            services.check_out(self.employee, now=at(WEDNESDAY, 18, 0))

    def test_check_out_on_hr_absent_record_refused(self):
        self.record(self.employee, WEDNESDAY, AttendanceStatus.ABSENT, start=None, end=None)
        with self.assertRaisesMessage(services.AttendanceError, "not checked in today"):
            services.check_out(self.employee, now=at(WEDNESDAY, 18, 0))

    def test_second_check_out_refused(self):
        services.check_in(self.employee, now=at(WEDNESDAY, 9, 0))
        services.check_out(self.employee, now=at(WEDNESDAY, 18, 0))
        with self.assertRaisesMessage(services.AttendanceError, "already checked out today at 18:00"):
            services.check_out(self.employee, now=at(WEDNESDAY, 19, 0))

    def test_check_out_only_closes_todays_record(self):
        yesterday = WEDNESDAY - datetime.timedelta(days=1)
        self.record(self.employee, yesterday, end=None)  # forgot to check out yesterday
        with self.assertRaisesMessage(services.AttendanceError, "not checked in today"):
            services.check_out(self.employee, now=at(WEDNESDAY, 18, 0))


class WorkedHoursTests(TestCase):
    def test_rounding_and_missing_values(self):
        start = at(WEDNESDAY, 9, 0)
        self.assertEqual(services.worked_hours(start, start + datetime.timedelta(minutes=500)), Decimal("8.33"))
        self.assertEqual(services.worked_hours(start, None), Decimal("0"))
        self.assertEqual(services.worked_hours(None, None), Decimal("0"))


# ---------------------------------------------------------------------------
# Database constraints
# ---------------------------------------------------------------------------
class ConstraintTests(AttendanceTestCase):
    def test_one_record_per_employee_per_day(self):
        self.record(self.employee, WEDNESDAY)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.record(self.employee, WEDNESDAY)

    def test_check_out_must_follow_check_in(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Attendance.objects.create(employee=self.employee, date=WEDNESDAY, status=AttendanceStatus.PRESENT,
                                      check_in=at(WEDNESDAY, 18), check_out=at(WEDNESDAY, 9))

    def test_check_out_requires_check_in(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Attendance.objects.create(employee=self.employee, date=WEDNESDAY, status=AttendanceStatus.PRESENT,
                                      check_out=at(WEDNESDAY, 18))

    def test_work_hours_range(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Attendance.objects.create(employee=self.employee, date=WEDNESDAY, status=AttendanceStatus.PRESENT,
                                      work_hours=Decimal("25"))

    def test_employee_with_attendance_cannot_be_deleted(self):
        from employees.services import EmployeeRuleError, delete_employee

        self.record(self.employee, WEDNESDAY)
        with self.assertRaises(EmployeeRuleError):
            delete_employee(self.employee, acting_user=make_super_admin())


# ---------------------------------------------------------------------------
# HR recording and corrections
# ---------------------------------------------------------------------------
class HRRecordTests(AttendanceTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.hr = make_employee_record("Neha", "Kapoor", department=cls.department,
                                      user=make_hr("neha.hr")).user
        cls.admin = make_super_admin()

    def hr_record(self, **overrides):
        values = dict(employee=self.employee, day=WEDNESDAY, status=AttendanceStatus.PRESENT,
                      check_in_time=datetime.time(9, 10), check_out_time=datetime.time(18, 10),
                      remarks="Forgot to check in; confirmed by manager.", acting_user=self.hr)
        values.update(overrides)
        with frozen(at(WEDNESDAY, 20, 0)):
            return services.hr_record_attendance(**values)

    def test_hr_creates_missing_record(self):
        record, created = self.hr_record()
        self.assertTrue(created)
        self.assertEqual(record.work_hours, Decimal("9.00"))
        self.assertEqual(record.marked_by, self.hr)
        self.assertTrue(record.was_corrected)

    def test_hr_corrects_existing_record(self):
        original = self.record(self.employee, WEDNESDAY, AttendanceStatus.LATE, start=(10, 0), end=None)
        record, created = self.hr_record(status=AttendanceStatus.PRESENT, check_in_time=datetime.time(9, 0),
                                         check_out_time=datetime.time(17, 30))
        self.assertFalse(created)
        self.assertEqual(record.pk, original.pk)
        self.assertEqual(record.status, AttendanceStatus.PRESENT)
        self.assertEqual(record.work_hours, Decimal("8.50"))
        self.assertEqual(Attendance.objects.count(), 1)

    def test_hr_status_choice_is_kept_even_if_hours_are_short(self):
        record, _ = self.hr_record(status=AttendanceStatus.PRESENT, check_out_time=datetime.time(11, 0))
        self.assertEqual(record.status, AttendanceStatus.PRESENT)

    def test_absent_clears_times(self):
        self.record(self.employee, WEDNESDAY)
        record, _ = self.hr_record(status=AttendanceStatus.ABSENT)
        self.assertIsNone(record.check_in)
        self.assertIsNone(record.check_out)
        self.assertEqual(record.work_hours, Decimal("0"))

    def test_remarks_required(self):
        with self.assertRaisesMessage(services.AttendanceError, "remark is required"):
            self.hr_record(remarks="   ")

    def test_future_date_refused(self):
        with self.assertRaisesMessage(services.AttendanceError, "future date"):
            self.hr_record(day=WEDNESDAY + datetime.timedelta(days=1))

    def test_date_outside_employment_refused(self):
        with self.assertRaisesMessage(services.AttendanceError, "was not employed"):
            self.hr_record(day=datetime.date(2024, 12, 2))

    def test_check_in_time_required_unless_absent(self):
        with self.assertRaisesMessage(services.AttendanceError, "check-in time"):
            self.hr_record(check_in_time=None)

    def test_check_out_before_check_in_refused(self):
        with self.assertRaisesMessage(services.AttendanceError, "after check-in"):
            self.hr_record(check_out_time=datetime.time(8, 0))

    def test_hr_cannot_edit_own_attendance(self):
        with self.assertRaisesMessage(services.AttendanceError, "cannot change your own attendance"):
            self.hr_record(employee=self.hr.employee)

    def test_super_admin_can_edit_hr_attendance(self):
        record, _ = self.hr_record(employee=self.hr.employee, acting_user=self.admin)
        self.assertEqual(record.marked_by, self.admin)


class HRAttendanceFormTests(AttendanceTestCase):
    def data(self, **overrides):
        values = {"employee": self.employee.pk, "date": "2026-03-11", "status": AttendanceStatus.PRESENT,
                  "check_in_time": "09:00", "check_out_time": "18:00", "remarks": "Correction"}
        values.update(overrides)
        return values

    def test_valid(self):
        with frozen(at(WEDNESDAY, 20)):
            self.assertTrue(HRAttendanceForm(self.data()).is_valid())

    def test_absent_with_times_rejected(self):
        with frozen(at(WEDNESDAY, 20)):
            form = HRAttendanceForm(self.data(status=AttendanceStatus.ABSENT))
            self.assertFalse(form.is_valid())
        self.assertIn("status", form.errors)

    def test_missing_check_in_rejected(self):
        with frozen(at(WEDNESDAY, 20)):
            form = HRAttendanceForm(self.data(check_in_time=""))
            self.assertFalse(form.is_valid())
        self.assertIn("check_in_time", form.errors)

    def test_check_out_before_check_in_rejected(self):
        with frozen(at(WEDNESDAY, 20)):
            form = HRAttendanceForm(self.data(check_out_time="08:00"))
            self.assertFalse(form.is_valid())
        self.assertIn("check_out_time", form.errors)

    def test_future_date_rejected(self):
        with frozen(at(WEDNESDAY, 20)):
            form = HRAttendanceForm(self.data(date="2026-03-12"))
            self.assertFalse(form.is_valid())
        self.assertIn("date", form.errors)

    def test_parse_helpers_fall_back_on_bad_input(self):
        today = datetime.date(2026, 3, 11)
        self.assertEqual(parse_month("2026-02", today), (2026, 2))
        self.assertEqual(parse_month("garbage", today), (2026, 3))
        self.assertEqual(parse_month("1800-01", today), (2026, 3))
        self.assertEqual(parse_day("2026-03-02", today), datetime.date(2026, 3, 2))
        self.assertEqual(parse_day("not-a-date", today), today)


# ---------------------------------------------------------------------------
# Summaries
# ---------------------------------------------------------------------------
class MonthlySummaryTests(AttendanceTestCase):
    """March 2026 up to Wednesday the 11th: 8 working days (2-6, 9-11)."""

    def summary(self, employee=None, now=None):
        with frozen(now or at(WEDNESDAY, 20)):
            return services.monthly_summary(employee or self.employee, 2026, 3)

    def test_counts_and_percentage(self):
        self.record(self.employee, datetime.date(2026, 3, 2))                                 # present
        self.record(self.employee, datetime.date(2026, 3, 3), AttendanceStatus.LATE)          # late
        self.record(self.employee, datetime.date(2026, 3, 4), AttendanceStatus.WFH)           # wfh
        self.record(self.employee, datetime.date(2026, 3, 5), AttendanceStatus.HALF_DAY, end=(13, 0))
        self.record(self.employee, datetime.date(2026, 3, 6), AttendanceStatus.ABSENT, start=None, end=None)
        self.record(self.employee, datetime.date(2026, 3, 9))
        self.record(self.employee, datetime.date(2026, 3, 10), end=None)                      # missed check-out
        self.record(self.employee, WEDNESDAY)
        s = self.summary()
        self.assertEqual(s["working_days"], 8)
        self.assertEqual((s["present"], s["late"], s["wfh"], s["half_day"], s["absent"]), (4, 1, 1, 1, 1))
        self.assertEqual(s["missed_checkout"], 1)
        # attended = 6 full + 0.5 half = 6.5 of 8 expected
        self.assertEqual(s["attendance_percentage"], Decimal("81.3"))
        self.assertEqual(s["attendance_display"], "81.3%")
        self.assertEqual(s["total_hours"], Decimal("49.00"))  # 5 × 9 h + 4 h half day
        self.assertEqual(s["average_hours"], Decimal("8.17"))

    def test_unrecorded_past_working_days_are_absent_and_weekends_ignored(self):
        self.record(self.employee, datetime.date(2026, 3, 2))
        s = self.summary()
        self.assertEqual(s["absent"], 6)  # 3-6, 9-10 have no record; today (11th) is still pending
        labels = {d["date"]: d["label"] for d in s["days"]}
        self.assertEqual(labels[datetime.date(2026, 3, 7)], "Weekend")
        self.assertEqual(labels[datetime.date(2026, 3, 3)], "Absent")
        self.assertNotIn(datetime.date(2026, 3, 12), labels)  # future days are left out

    def test_today_without_record_is_pending_not_absent(self):
        for day in (2, 3, 4, 5, 6, 9, 10):
            self.record(self.employee, datetime.date(2026, 3, day))
        s = self.summary(now=at(WEDNESDAY, 10, 0))
        self.assertEqual(s["absent"], 0)
        self.assertEqual(s["attendance_percentage"], Decimal("100"))
        self.assertEqual(s["days"][0]["label"], "Not checked in")

    def test_days_before_joining_are_left_out(self):
        newcomer = make_employee_record("Diya", "Shah", department=self.department,
                                        joining_date=datetime.date(2026, 3, 9))
        s = self.summary(newcomer)
        self.assertEqual(s["working_days"], 3)
        self.assertEqual(min(d["date"] for d in s["days"]), datetime.date(2026, 3, 9))

    def test_weekend_work_does_not_exceed_100_percent(self):
        for day in (2, 3, 4, 5, 6, 7, 8, 9, 10, 11):
            self.record(self.employee, datetime.date(2026, 3, day))
        self.assertEqual(self.summary()["attendance_percentage"], Decimal("100"))

    def test_no_expected_days_gives_no_percentage(self):
        newcomer = make_employee_record("Diya", "Shah", department=self.department,
                                        joining_date=WEDNESDAY)
        s = self.summary(newcomer, now=at(WEDNESDAY, 8, 0))
        self.assertIsNone(s["attendance_percentage"])
        self.assertEqual(s["attendance_display"], "—")

    def test_format_percentage(self):
        self.assertEqual(services.format_percentage(Decimal("100.0")), "100%")
        self.assertEqual(services.format_percentage(Decimal("90.0")), "90%")
        self.assertEqual(services.format_percentage(Decimal("0.0")), "0%")
        self.assertEqual(services.format_percentage(Decimal("66.7")), "66.7%")

    def test_days_listed_newest_first(self):
        days = [d["date"] for d in self.summary()["days"]]
        self.assertEqual(days, sorted(days, reverse=True))


class DailyOverviewTests(AttendanceTestCase):
    def test_today_counts(self):
        self.record(self.employee, WEDNESDAY, AttendanceStatus.LATE)
        with frozen(at(WEDNESDAY, 11)):
            overview = services.daily_overview(WEDNESDAY)
        self.assertEqual(overview["total"], 2)
        self.assertEqual((overview["present"], overview["late"], overview["not_checked_in"], overview["absent"]),
                         (1, 1, 1, 0))

    def test_past_day_without_record_counts_absent(self):
        with frozen(at(WEDNESDAY, 11)):
            overview = services.daily_overview(WEDNESDAY - datetime.timedelta(days=1))
        self.assertEqual(overview["absent"], 2)
        self.assertEqual(overview["not_checked_in"], 0)

    def test_weekend_is_not_absent(self):
        with frozen(at(WEDNESDAY, 11)):
            overview = services.daily_overview(datetime.date(2026, 3, 7))
        self.assertFalse(overview["working_day"])
        self.assertEqual(overview["absent"], 0)

    def test_only_people_employed_that_day_are_listed(self):
        make_employee_record("Diya", "Shah", department=self.department, joining_date=datetime.date(2026, 3, 16))
        self.other.employment_status = EmploymentStatus.RESIGNED
        self.other.exit_date = datetime.date(2026, 3, 10)
        self.other.save()
        with frozen(at(WEDNESDAY, 11)):
            on_wednesday = services.daily_overview(WEDNESDAY)
            on_exit_day = services.daily_overview(datetime.date(2026, 3, 10))
        self.assertEqual([r["employee"] for r in on_wednesday["rows"]], [self.employee])
        self.assertEqual(on_exit_day["total"], 2)

    def test_department_filter(self):
        sales = make_department("Sales", "SAL", ("Sales Executive",))
        make_employee_record("Ravi", "Iyer", department=sales)
        with frozen(at(WEDNESDAY, 11)):
            self.assertEqual(services.daily_overview(WEDNESDAY, sales)["total"], 1)


# ---------------------------------------------------------------------------
# Views and access control
# ---------------------------------------------------------------------------
class EmployeeViewTests(AttendanceTestCase):
    def setUp(self):
        self.client.login(username=self.employee.user.username, password=PASSWORD)

    def test_my_attendance_page(self):
        self.record(self.employee, timezone.localdate() - datetime.timedelta(days=1), remarks="Yesterday remark")
        response = self.client.get(reverse("attendance:my"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Check in")
        self.assertContains(response, "Yesterday remark")

    def test_check_in_and_out_through_views(self):
        response = self.client.post(reverse("attendance:check_in"), {"wfh": "on"})
        self.assertRedirects(response, reverse("attendance:my"))
        record = Attendance.objects.get(employee=self.employee)
        self.assertEqual(record.status, AttendanceStatus.WFH)
        response = self.client.get(reverse("attendance:my"))
        self.assertContains(response, "Check out")
        self.client.post(reverse("attendance:check_out"))
        record.refresh_from_db()
        self.assertIsNotNone(record.check_out)

    def test_duplicate_check_in_shows_error(self):
        self.client.post(reverse("attendance:check_in"))
        response = self.client.post(reverse("attendance:check_in"), follow=True)
        self.assertContains(response, "already checked in today")
        self.assertEqual(Attendance.objects.filter(employee=self.employee).count(), 1)

    def test_check_in_requires_post(self):
        self.assertEqual(self.client.get(reverse("attendance:check_in")).status_code, 405)
        self.assertEqual(self.client.get(reverse("attendance:check_out")).status_code, 405)

    def test_next_redirect_is_limited_to_known_pages(self):
        response = self.client.post(reverse("attendance:check_in"), {"next": "https://evil.example.com/"})
        self.assertRedirects(response, reverse("attendance:my"))
        Attendance.objects.all().delete()
        response = self.client.post(reverse("attendance:check_in"), {"next": reverse("dashboard:employee")})
        self.assertRedirects(response, reverse("dashboard:employee"))

    def test_month_page_shows_only_own_records(self):
        yesterday = timezone.localdate() - datetime.timedelta(days=1)
        self.record(self.other, yesterday, remarks="Kabir private remark")
        response = self.client.get(reverse("attendance:my"))
        self.assertNotContains(response, "Kabir private remark")

    def test_employee_blocked_from_hr_pages(self):
        for url in (reverse("attendance:monitor"), reverse("attendance:record"),
                    reverse("attendance:employee_history", args=[self.other.pk])):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        response = self.client.post(reverse("attendance:record"), {
            "employee": self.employee.pk, "date": timezone.localdate().isoformat(),
            "status": AttendanceStatus.PRESENT, "check_in_time": "09:00", "remarks": "self-edit",
        })
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Attendance.objects.exists())

    def test_employee_dashboard_shows_check_in_widget(self):
        response = self.client.get(reverse("dashboard:employee"))
        self.assertContains(response, "Check in")
        self.assertContains(response, "This month")

    def test_user_without_employee_record(self):
        make_employee("rohan")
        self.client.login(username="rohan", password=PASSWORD)
        response = self.client.get(reverse("attendance:my"))
        self.assertContains(response, "do not have an employee record")
        response = self.client.post(reverse("attendance:check_in"), follow=True)
        self.assertContains(response, "do not have an employee record")

    def test_anonymous_redirected_to_login(self):
        self.client.logout()
        response = self.client.get(reverse("attendance:my"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)


class HRViewTests(AttendanceTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.hr = make_hr("neha.hr")

    def setUp(self):
        self.client.login(username="neha.hr", password=PASSWORD)
        self.yesterday = timezone.localdate() - datetime.timedelta(days=1)

    def test_monitor_lists_employees_with_filters(self):
        response = self.client.get(reverse("attendance:monitor"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Asha Verma")
        self.assertContains(response, "Kabir Nair")
        response = self.client.get(reverse("attendance:monitor"), {"q": "kabir"})
        self.assertNotContains(response, "Asha Verma")
        self.assertContains(response, "Kabir Nair")

    def test_monitor_status_filter(self):
        self.record(self.employee, timezone.localdate(), AttendanceStatus.LATE, end=None)
        response = self.client.get(reverse("attendance:monitor"), {"status": AttendanceStatus.LATE})
        self.assertContains(response, "Asha Verma")
        self.assertNotContains(response, "Kabir Nair")
        response = self.client.get(reverse("attendance:monitor"), {"status": "not_checked_in"})
        self.assertNotContains(response, "Asha Verma")
        self.assertContains(response, "Kabir Nair")

    def test_monitor_ignores_bad_and_future_dates(self):
        for value in ("rubbish", "2999-01-01"):
            response = self.client.get(reverse("attendance:monitor"), {"date": value})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.context["day"], timezone.localdate())

    def test_record_form_prefills_existing_record(self):
        self.record(self.employee, self.yesterday, AttendanceStatus.LATE, start=(10, 5), end=(18, 0),
                    remarks="Traffic")
        response = self.client.get(reverse("attendance:record"),
                                   {"employee": self.employee.pk, "date": self.yesterday.isoformat()})
        self.assertEqual(response.status_code, 200)
        form = response.context["form"]
        self.assertEqual(form.initial["status"], AttendanceStatus.LATE)
        self.assertEqual(form.initial["check_in_time"], datetime.time(10, 5))
        self.assertContains(response, "Correct attendance")

    def test_record_post_creates_record(self):
        response = self.client.post(reverse("attendance:record"), {
            "employee": self.employee.pk, "date": self.yesterday.isoformat(), "status": AttendanceStatus.PRESENT,
            "check_in_time": "09:05", "check_out_time": "17:35", "remarks": "Biometric device was down.",
        })
        self.assertRedirects(response, f"{reverse('attendance:monitor')}?date={self.yesterday.isoformat()}")
        record = Attendance.objects.get(employee=self.employee, date=self.yesterday)
        self.assertEqual(record.marked_by, self.hr)
        self.assertEqual(record.work_hours, Decimal("8.50"))

    def test_record_post_shows_service_errors(self):
        joined = timezone.localdate() - datetime.timedelta(days=3)
        newcomer = make_employee_record("Diya", "Shah", department=self.department, joining_date=joined)
        response = self.client.post(reverse("attendance:record"), {
            "employee": newcomer.pk, "date": (joined - datetime.timedelta(days=1)).isoformat(),
            "status": AttendanceStatus.ABSENT, "remarks": "Test",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "was not employed")
        self.assertFalse(Attendance.objects.exists())

    def test_employee_history_page(self):
        self.record(self.employee, self.yesterday, remarks="History remark")
        response = self.client.get(reverse("attendance:employee_history", args=[self.employee.pk]),
                                   {"month": self.yesterday.strftime("%Y-%m")})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "History remark")
        self.assertContains(response, "Correct")

    def test_hr_dashboard_shows_attendance_today(self):
        response = self.client.get(reverse("dashboard:hr"))
        self.assertContains(response, "Attendance today")
        self.assertEqual(response.context["attendance_today"]["total"], 2)
        self.assertNotIn("rows", response.context["attendance_today"])

    def test_super_admin_dashboard_shows_attendance_today(self):
        make_super_admin()
        self.client.login(username="superadmin", password=PASSWORD)
        self.assertContains(self.client.get(reverse("dashboard:super_admin")), "Attendance today")


class NavigationTests(AttendanceTestCase):
    """The HR 'Attendance' and personal 'My Attendance' items share an app; only one may be active."""

    @staticmethod
    def active_labels(response):
        return [item["label"] for section in response.context["navigation"]
                for item in section["items"] if item["active"]]

    def test_only_one_attendance_item_active(self):
        make_employee_record("Neha", "Kapoor", department=self.department, user=make_hr("neha.hr"))
        self.client.login(username="neha.hr", password=PASSWORD)
        cases = {
            reverse("attendance:monitor"): ["Attendance"],
            reverse("attendance:record"): ["Attendance"],
            reverse("attendance:employee_history", args=[self.employee.pk]): ["Attendance"],
            reverse("attendance:my"): ["My Attendance"],
            reverse("employees:detail", args=[self.employee.pk]): ["Employees"],
        }
        for url, expected in cases.items():
            self.assertEqual(self.active_labels(self.client.get(url)), expected, url)

    def test_employee_sees_my_attendance_but_not_hr_item(self):
        self.client.login(username=self.employee.user.username, password=PASSWORD)
        response = self.client.get(reverse("attendance:my"))
        labels = [item["label"] for section in response.context["navigation"] for item in section["items"]]
        self.assertIn("My Attendance", labels)
        self.assertNotIn("Attendance", labels)
        self.assertEqual(self.active_labels(response), ["My Attendance"])
