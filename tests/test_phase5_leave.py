"""Phase 5: leave types, balances, applications, approval workflow and access control.

The clock is frozen at Wednesday 11 March 2026, 10:00. In March 2026 the
weekends are 7-8, 14-15, 21-22 and 28-29.
"""
import datetime
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from attendance import services as attendance_services
from attendance.models import Attendance, AttendanceStatus
from employees.models import EmploymentStatus
from employees.services import end_employment
from leave_management import selectors, services
from leave_management.models import LeaveApplication, LeaveBalance, LeaveStatus, LeaveType

from .helpers import PASSWORD, at, frozen, make_department, make_employee, make_employee_record, make_hr, make_super_admin

D = lambda day, month=3, year=2026: datetime.date(year, month, day)  # noqa: E731
NOW = at(D(11), 10, 0)


class LeaveTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.casual = LeaveType.objects.create(name="Casual Leave", code="CL", annual_allocation=Decimal("12"))
        cls.sick = LeaveType.objects.create(name="Sick Leave", code="SL", annual_allocation=Decimal("10"))
        cls.unpaid = LeaveType.objects.create(name="Unpaid Leave", code="UL", annual_allocation=0, is_paid=False)
        cls.department = make_department()
        cls.employee = make_employee_record("Asha", "Verma", department=cls.department, joining_date=D(6, 1, 2025))
        cls.colleague = make_employee_record("Kabir", "Nair", department=cls.department, joining_date=D(6, 1, 2025))
        cls.hr = make_employee_record("Neha", "Kapoor", department=cls.department, joining_date=D(6, 1, 2025),
                                      user=make_hr("neha.hr")).user
        cls.admin = make_super_admin()

    def setUp(self):
        patcher = frozen(NOW)
        patcher.start()
        self.addCleanup(patcher.stop)

    def apply(self, employee=None, leave_type=None, start=D(16), end=D(17), reason="Family function at home."):
        return services.apply_for_leave(
            employee=employee or self.employee, leave_type=leave_type or self.casual,
            start_date=start, end_date=end, reason=reason,
        )

    def balance(self, employee=None, leave_type=None, year=2026):
        return services.get_balance(employee or self.employee, leave_type or self.casual, year)


# ---------------------------------------------------------------------------
# Counting and allocation
# ---------------------------------------------------------------------------
class CountingTests(LeaveTestCase):
    def test_weekends_not_counted(self):
        self.assertEqual(services.count_leave_days(D(13), D(16)), Decimal("2"))  # Fri–Mon
        self.assertEqual(services.count_leave_days(D(14), D(15)), Decimal("0"))  # Sat–Sun
        self.assertEqual(services.count_leave_days(D(2), D(13)), Decimal("10"))

    def test_prorated_allocation(self):
        p = services.prorated_allocation
        self.assertEqual(p(12, D(20, 6, 2025), 2026), Decimal("12"))   # joined earlier year
        self.assertEqual(p(12, D(1, 7, 2026), 2026), Decimal("6.0"))   # Jul–Dec
        self.assertEqual(p(12, D(20, 7, 2026), 2026), Decimal("5.0"))  # after the 15th: Aug–Dec
        self.assertEqual(p(10, D(20, 7, 2026), 2026), Decimal("4.0"))  # 4.17 rounded down to a half day
        self.assertEqual(p(15, D(10, 10, 2026), 2026), Decimal("3.5"))  # 3.75 -> 3.5
        self.assertEqual(p(12, D(1, 1, 2027), 2026), Decimal("0"))     # not yet joined

    def test_onboarding_creates_prorated_balances_for_paid_types(self):
        newcomer = make_employee_record("Diya", "Shah", department=self.department, joining_date=D(2))
        balances = {b.leave_type.code: b.allocated_days for b in newcomer.leave_balances.all()}
        self.assertEqual(balances, {"CL": Decimal("10.0"), "SL": Decimal("8.0")})  # Mar–Dec = 10 months

    def test_format_days(self):
        self.assertEqual(services.format_days(Decimal("1.0")), "1 day")
        self.assertEqual(services.format_days(Decimal("2.0")), "2 days")
        self.assertEqual(services.format_days(Decimal("0.5")), "0.5 days")


# ---------------------------------------------------------------------------
# Applying
# ---------------------------------------------------------------------------
class ApplyTests(LeaveTestCase):
    def test_valid_request_is_pending_with_working_days(self):
        application = self.apply(start=D(12), end=D(16))  # Thu–Mon
        self.assertEqual(application.status, LeaveStatus.PENDING)
        self.assertEqual(application.total_days, Decimal("3"))
        self.assertEqual(self.balance().used_days, 0)  # nothing deducted until approval

    def test_date_rules(self):
        cases = [
            ((D(17), D(16)), "end date cannot be before"),
            ((D(10), D(10)), "cannot start in the past"),
            ((D(14), D(15)), "fall on a weekend"),
            ((D(28, 12), D(5, 1, 2027)), "one request per calendar year"),
            ((D(15, 3, 2027), D(16, 3, 2027)), "at most one year ahead"),
        ]
        for (start, end), message in cases:
            with self.subTest(message), self.assertRaisesMessage(services.LeaveError, message):
                self.apply(start=start, end=end)
        self.assertFalse(LeaveApplication.objects.exists())

    def test_today_is_allowed(self):
        self.assertEqual(self.apply(start=D(11), end=D(11)).total_days, 1)

    def test_before_joining_and_after_exit(self):
        newcomer = make_employee_record("Diya", "Shah", department=self.department, joining_date=D(23))
        with self.assertRaisesMessage(services.LeaveError, "before the joining date"):
            self.apply(employee=newcomer, start=D(18), end=D(24))
        self.colleague.employment_status = EmploymentStatus.ON_NOTICE
        self.colleague.exit_date = D(20)
        self.colleague.save()
        with self.assertRaisesMessage(services.LeaveError, "after the last working day"):
            self.apply(employee=self.colleague, start=D(19), end=D(23))

    def test_reason_too_short(self):
        with self.assertRaisesMessage(services.LeaveError, "at least 10 characters"):
            self.apply(reason="  short  ")

    def test_inactive_type_refused(self):
        self.sick.is_active = False
        self.sick.save()
        with self.assertRaisesMessage(services.LeaveError, "no longer available"):
            self.apply(leave_type=self.sick)

    def test_no_record_or_former_employee_refused(self):
        with self.assertRaisesMessage(services.LeaveError, "do not have an employee record"):
            services.apply_for_leave(employee=None, leave_type=self.casual, start_date=D(16), end_date=D(16),
                                     reason="Family function at home.")
        self.colleague.employment_status = EmploymentStatus.RESIGNED
        self.colleague.exit_date = D(10)
        self.colleague.save()
        with self.assertRaisesMessage(services.LeaveError, "Only current employees"):
            self.apply(employee=self.colleague)


class OverlapTests(LeaveTestCase):
    def test_overlap_with_pending_refused(self):
        self.apply(start=D(16), end=D(18))
        with self.assertRaisesMessage(services.LeaveError, "overlap a pending Casual Leave request (16 Mar – 18 Mar 2026)"):
            self.apply(leave_type=self.sick, start=D(18), end=D(20))

    def test_overlap_with_approved_refused(self):
        services.approve_leave(self.apply(start=D(16), end=D(18)), acting_user=self.hr)
        with self.assertRaisesMessage(services.LeaveError, "overlap an approved"):
            self.apply(start=D(12), end=D(16))

    def test_adjacent_dates_allowed(self):
        self.apply(start=D(16), end=D(17))
        self.assertIsNotNone(self.apply(start=D(18), end=D(18)))

    def test_rejected_and_cancelled_do_not_block(self):
        rejected = self.apply(start=D(16), end=D(17))
        services.reject_leave(rejected, acting_user=self.hr, remarks="Release week.")
        cancelled = self.apply(start=D(16), end=D(17))
        services.cancel_leave(cancelled, acting_user=self.employee.user)
        self.assertIsNotNone(self.apply(start=D(16), end=D(17)))

    def test_other_employees_dates_do_not_block(self):
        self.apply(start=D(16), end=D(17))
        self.assertIsNotNone(self.apply(employee=self.colleague, start=D(16), end=D(17)))


class BalanceRuleTests(LeaveTestCase):
    def test_more_than_balance_refused(self):
        message = "Not enough Casual Leave balance: 15 days requested, 12 days available"
        with self.assertRaisesMessage(services.LeaveError, message):
            self.apply(start=D(16), end=D(3, 4))  # 15 working days

    def test_pending_requests_count_against_balance(self):
        self.apply(start=D(16), end=D(25))  # 8 days
        with self.assertRaisesMessage(services.LeaveError, "4 days available (8 days already pending)"):
            self.apply(start=D(30), end=D(3, 4))  # 5 days

    def test_unpaid_leave_ignores_balance(self):
        application = self.apply(leave_type=self.unpaid, start=D(16), end=D(10, 4))  # 20 days
        self.assertEqual(application.total_days, 20)

    def test_balance_summary(self):
        services.approve_leave(self.apply(start=D(16), end=D(17)), acting_user=self.hr)
        self.apply(start=D(19), end=D(19))
        self.apply(leave_type=self.unpaid, start=D(23), end=D(24))
        rows = {r["leave_type"].code: r for r in services.balance_summary(self.employee)}
        self.assertEqual((rows["CL"]["allocated"], rows["CL"]["used"], rows["CL"]["pending"], rows["CL"]["available"]),
                         (Decimal("12"), Decimal("2"), Decimal("1"), Decimal("9")))
        self.assertFalse(rows["UL"]["paid"])
        self.assertEqual(rows["UL"]["pending"], Decimal("2"))
        self.assertEqual(list(rows), ["CL", "SL", "UL"])  # paid types first


# ---------------------------------------------------------------------------
# Cancel, approve, reject, revoke
# ---------------------------------------------------------------------------
class WorkflowTests(LeaveTestCase):
    def test_employee_cancels_own_pending(self):
        application = services.cancel_leave(self.apply(), acting_user=self.employee.user)
        self.assertEqual(application.status, LeaveStatus.CANCELLED)

    def test_cannot_cancel_someone_elses_or_approved(self):
        application = self.apply()
        with self.assertRaisesMessage(services.LeaveError, "only cancel your own"):
            services.cancel_leave(application, acting_user=self.colleague.user)
        services.approve_leave(application, acting_user=self.hr)
        with self.assertRaisesMessage(services.LeaveError, "Only pending requests can be cancelled"):
            services.cancel_leave(application, acting_user=self.employee.user)

    def test_approve_deducts_balance_and_records_reviewer(self):
        application = services.approve_leave(self.apply(start=D(16), end=D(18)), acting_user=self.hr, remarks="OK")
        self.assertEqual(application.status, LeaveStatus.APPROVED)
        self.assertEqual(application.reviewed_by, self.hr)
        self.assertEqual(application.reviewed_at, NOW)
        self.assertEqual(self.balance().used_days, Decimal("3"))

    def test_approve_unpaid_leaves_balances_alone(self):
        services.approve_leave(self.apply(leave_type=self.unpaid), acting_user=self.hr)
        self.assertFalse(LeaveBalance.objects.filter(employee=self.employee, used_days__gt=0).exists())

    def test_cannot_review_twice(self):
        application = services.approve_leave(self.apply(), acting_user=self.hr)
        with self.assertRaisesMessage(services.LeaveError, "already approved"):
            services.approve_leave(application, acting_user=self.hr)
        with self.assertRaisesMessage(services.LeaveError, "already approved"):
            services.reject_leave(application, acting_user=self.hr, remarks="No")
        self.assertEqual(self.balance().used_days, Decimal("2"))

    def test_reject_needs_remarks_and_keeps_balance(self):
        application = self.apply()
        with self.assertRaisesMessage(services.LeaveError, "reason for rejecting"):
            services.reject_leave(application, acting_user=self.hr, remarks=" ")
        application = services.reject_leave(application, acting_user=self.hr, remarks="Release week.")
        self.assertEqual(application.status, LeaveStatus.REJECTED)
        self.assertEqual(self.balance().used_days, 0)

    def test_hr_cannot_review_own_request_but_super_admin_can(self):
        own = self.apply(employee=self.hr.employee)
        with self.assertRaisesMessage(services.LeaveError, "cannot review your own leave"):
            services.approve_leave(own, acting_user=self.hr)
        self.assertEqual(services.approve_leave(own, acting_user=self.admin).status, LeaveStatus.APPROVED)

    def test_employee_cannot_review(self):
        with self.assertRaisesMessage(services.LeaveError, "Only HR administrators"):
            services.approve_leave(self.apply(), acting_user=self.colleague.user)

    def test_approval_rechecks_balance(self):
        application = self.apply(start=D(16), end=D(20))  # 5 days
        LeaveBalance.objects.filter(pk=self.balance().pk).update(allocated_days=Decimal("4"))
        with self.assertRaisesMessage(services.LeaveError, "4 days remaining"):
            services.approve_leave(application, acting_user=self.hr)
        application.refresh_from_db()
        self.assertEqual(application.status, LeaveStatus.PENDING)

    def test_approval_refused_if_attendance_recorded_meanwhile(self):
        application = self.apply(start=D(11), end=D(12))
        Attendance.objects.create(employee=self.employee, date=D(11), status=AttendanceStatus.PRESENT,
                                  check_in=at(D(11), 9))
        with self.assertRaisesMessage(services.LeaveError, "Attendance is recorded on 11 Mar 2026"):
            services.approve_leave(application, acting_user=self.hr)

    def test_revoke_restores_balance(self):
        application = services.approve_leave(self.apply(start=D(16), end=D(18)), acting_user=self.hr)
        with self.assertRaisesMessage(services.LeaveError, "reason for revoking"):
            services.revoke_leave(application, acting_user=self.hr, remarks="")
        application = services.revoke_leave(application, acting_user=self.hr, remarks="Trip postponed.")
        self.assertEqual(application.status, LeaveStatus.CANCELLED)
        self.assertEqual(self.balance().used_days, 0)
        with self.assertRaisesMessage(services.LeaveError, "Only approved leave"):
            services.revoke_leave(application, acting_user=self.hr, remarks="Again")


class RecordLeaveTests(LeaveTestCase):
    def record(self, **overrides):
        values = dict(employee=self.employee, leave_type=self.sick, start_date=D(2), end_date=D(3),
                      reason="Phoned in sick with fever.", acting_user=self.hr)
        values.update(overrides)
        return services.record_leave(**values)

    def test_hr_records_past_leave_approved_immediately(self):
        application = self.record()
        self.assertEqual(application.status, LeaveStatus.APPROVED)
        self.assertEqual(application.reviewed_by, self.hr)
        self.assertEqual(self.balance(leave_type=self.sick).used_days, Decimal("2"))

    def test_record_still_checks_rules(self):
        self.record()
        with self.assertRaisesMessage(services.LeaveError, "overlap"):
            self.record(start_date=D(3), end_date=D(4))
        with self.assertRaisesMessage(services.LeaveError, "Not enough Sick Leave balance"):
            self.record(start_date=D(16), end_date=D(27))
        Attendance.objects.create(employee=self.employee, date=D(5), status=AttendanceStatus.PRESENT,
                                  check_in=at(D(5), 9))
        with self.assertRaisesMessage(services.LeaveError, "Attendance is recorded on 05 Mar 2026"):
            self.record(start_date=D(5), end_date=D(6))

    def test_hr_cannot_record_own_and_employee_cannot_record(self):
        with self.assertRaisesMessage(services.LeaveError, "cannot record your own leave"):
            self.record(employee=self.hr.employee)
        with self.assertRaisesMessage(services.LeaveError, "Only HR administrators"):
            self.record(acting_user=self.colleague.user)
        self.assertEqual(self.record(employee=self.hr.employee, acting_user=self.admin).status, LeaveStatus.APPROVED)


class AdjustAllocationTests(LeaveTestCase):
    def test_adjust_within_limits(self):
        services.approve_leave(self.apply(start=D(16), end=D(18)), acting_user=self.hr)  # 3 used
        self.apply(start=D(23), end=D(24))  # 2 pending
        with self.assertRaisesMessage(services.LeaveError, "already used or pending (5 days)"):
            services.adjust_allocation(self.balance(), allocated_days=Decimal("4.5"), acting_user=self.hr)
        balance = services.adjust_allocation(self.balance(), allocated_days=Decimal("15"), acting_user=self.hr)
        self.assertEqual(balance.allocated_days, Decimal("15"))

    def test_hr_cannot_adjust_own(self):
        with self.assertRaisesMessage(services.LeaveError, "your own leave balance"):
            services.adjust_allocation(self.balance(employee=self.hr.employee), allocated_days=Decimal("30"),
                                       acting_user=self.hr)


class ExitTests(LeaveTestCase):
    def test_ending_employment_closes_open_leave(self):
        before_exit = services.approve_leave(self.apply(start=D(16), end=D(17)), acting_user=self.hr)
        after_exit = services.approve_leave(self.apply(start=D(25), end=D(26)), acting_user=self.hr)
        pending = self.apply(start=D(19), end=D(19))
        self.assertEqual(self.balance().used_days, Decimal("4"))

        end_employment(self.employee, status=EmploymentStatus.RESIGNED, exit_date=D(20), acting_user=self.admin)

        for application in (before_exit, after_exit, pending):
            application.refresh_from_db()
        self.assertEqual(before_exit.status, LeaveStatus.APPROVED)
        self.assertEqual(after_exit.status, LeaveStatus.CANCELLED)
        self.assertEqual(pending.status, LeaveStatus.CANCELLED)
        self.assertIn("employment ended", pending.review_remarks)
        self.assertEqual(self.balance().used_days, Decimal("2"))


# ---------------------------------------------------------------------------
# Database constraints
# ---------------------------------------------------------------------------
class ConstraintTests(LeaveTestCase):
    def test_used_cannot_exceed_allocated(self):
        balance = self.balance()
        balance.used_days = Decimal("13")
        with self.assertRaises(IntegrityError), transaction.atomic():
            balance.save()

    def test_one_balance_per_type_per_year(self):
        self.balance()
        with self.assertRaises(IntegrityError), transaction.atomic():
            LeaveBalance.objects.create(employee=self.employee, leave_type=self.casual, year=2026)

    def test_application_dates_and_days(self):
        for start, end, days in ((D(17), D(16), 1), (D(16), D(16), 0)):
            with self.subTest(start=start, days=days), self.assertRaises(IntegrityError), transaction.atomic():
                LeaveApplication.objects.create(employee=self.employee, leave_type=self.casual, start_date=start,
                                                end_date=end, total_days=days, reason="Constraint test")

    def test_used_leave_type_cannot_be_deleted(self):
        from django.db.models import ProtectedError

        self.apply()
        with self.assertRaises(ProtectedError):
            self.casual.delete()


# ---------------------------------------------------------------------------
# Attendance integration and selectors
# ---------------------------------------------------------------------------
class AttendanceIntegrationTests(LeaveTestCase):
    def test_monthly_summary_shows_leave_and_excludes_it_from_expected_days(self):
        services.record_leave(employee=self.employee, leave_type=self.sick, start_date=D(5), end_date=D(6),
                              reason="Phoned in sick with fever.", acting_user=self.hr)
        for day in (2, 3, 4, 9, 10):
            Attendance.objects.create(employee=self.employee, date=D(day), status=AttendanceStatus.PRESENT,
                                      check_in=at(D(day), 9), check_out=at(D(day), 18), work_hours=Decimal("9"))
        summary = attendance_services.monthly_summary(self.employee, 2026, 3)
        self.assertEqual(summary["on_leave"], 2)
        self.assertEqual(summary["absent"], 0)
        self.assertEqual(summary["attendance_percentage"], Decimal("100"))  # 5 of 5 expected (8 − 2 leave − today)
        labels = {d["date"]: d["label"] for d in summary["days"]}
        self.assertEqual(labels[D(5)], "On leave")

    def test_daily_overview_counts_on_leave(self):
        services.approve_leave(self.apply(start=D(11), end=D(11)), acting_user=self.hr)
        overview = attendance_services.daily_overview(D(11))
        rows = {r["employee"].pk: r["key"] for r in overview["rows"]}
        self.assertEqual(rows[self.employee.pk], "on_leave")
        self.assertEqual(overview["on_leave"], 1)
        self.assertEqual(overview["not_checked_in"], 2)

    def test_check_in_refused_on_leave_day(self):
        services.approve_leave(self.apply(start=D(11), end=D(11)), acting_user=self.hr)
        with self.assertRaisesMessage(attendance_services.AttendanceError, "on approved leave today"):
            attendance_services.check_in(self.employee, now=at(D(11), 9))

    def test_pending_leave_does_not_block_check_in(self):
        self.apply(start=D(11), end=D(11))
        self.assertIsNotNone(attendance_services.check_in(self.employee, now=at(D(11), 9)))

    def test_hr_cannot_mark_present_on_leave_day(self):
        services.record_leave(employee=self.employee, leave_type=self.sick, start_date=D(5), end_date=D(5),
                              reason="Phoned in sick with fever.", acting_user=self.hr)
        with self.assertRaisesMessage(attendance_services.AttendanceError, "on approved leave on 05 Mar 2026"):
            attendance_services.hr_record_attendance(
                employee=self.employee, day=D(5), status=AttendanceStatus.PRESENT,
                check_in_time=datetime.time(9), check_out_time=None, remarks="Test", acting_user=self.admin,
            )

    def test_selectors(self):
        services.record_leave(employee=self.employee, leave_type=self.unpaid, start_date=D(26), end_date=D(2, 4),
                              reason="Extended personal leave.", acting_user=self.hr)  # Thu 26 Mar – Thu 2 Apr
        self.assertEqual(selectors.unpaid_leave_days(self.employee, D(1), D(31)), Decimal("4"))  # 26, 27, 30, 31
        self.assertEqual(selectors.unpaid_leave_days(self.employee, D(1, 4), D(30, 4)), Decimal("2"))
        self.assertEqual(selectors.approved_leave_dates(self.employee, D(27), D(30)), {D(27), D(30)})
        self.assertEqual(selectors.employees_on_leave(D(30)), {self.employee.pk})
        self.assertEqual(selectors.employees_on_leave(D(28)), set())  # Saturday
        self.assertEqual(selectors.pending_count(), 0)


# ---------------------------------------------------------------------------
# Views and access control
# ---------------------------------------------------------------------------
class EmployeeViewTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.client.login(username=self.employee.user.username, password=PASSWORD)

    def test_my_leave_shows_balances(self):
        response = self.client.get(reverse("leave_management:my"))
        self.assertContains(response, "Casual Leave")
        self.assertContains(response, "of 12 days available")
        self.assertContains(response, "Apply for leave")

    def test_apply_through_the_form(self):
        response = self.client.post(reverse("leave_management:apply"), {
            "leave_type": self.casual.pk, "start_date": "2026-03-16", "end_date": "2026-03-17",
            "reason": "Family function at home.",
        })
        application = LeaveApplication.objects.get()
        self.assertRedirects(response, reverse("leave_management:detail", args=[application.pk]))
        self.assertEqual(application.employee, self.employee)

    def test_apply_errors_shown_on_form(self):
        self.apply(start=D(16), end=D(17))
        response = self.client.post(reverse("leave_management:apply"), {
            "leave_type": self.casual.pk, "start_date": "2026-03-17", "end_date": "2026-03-18",
            "reason": "Family function at home.",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "These dates overlap")
        self.assertEqual(LeaveApplication.objects.count(), 1)

    def test_employee_id_cannot_be_injected(self):
        self.client.post(reverse("leave_management:apply"), {
            "leave_type": self.casual.pk, "start_date": "2026-03-16", "end_date": "2026-03-17",
            "reason": "Family function at home.", "employee": self.colleague.pk,
        })
        self.assertEqual(LeaveApplication.objects.get().employee, self.employee)

    def test_own_detail_and_cancel(self):
        application = self.apply()
        response = self.client.get(reverse("leave_management:detail", args=[application.pk]))
        self.assertContains(response, "Cancel request")
        self.assertNotContains(response, "Approve")
        self.client.post(reverse("leave_management:cancel", args=[application.pk]))
        application.refresh_from_db()
        self.assertEqual(application.status, LeaveStatus.CANCELLED)

    def test_cannot_see_or_cancel_colleagues_request(self):
        other = self.apply(employee=self.colleague)
        self.assertEqual(self.client.get(reverse("leave_management:detail", args=[other.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse("leave_management:cancel", args=[other.pk])).status_code, 403)
        other.refresh_from_db()
        self.assertEqual(other.status, LeaveStatus.PENDING)

    def test_my_leave_lists_only_own_requests(self):
        self.apply(employee=self.colleague, reason="Colleague private reason text.")
        response = self.client.get(reverse("leave_management:my"))
        self.assertEqual(list(response.context["applications"]), [])

    def test_hr_pages_forbidden(self):
        application = self.apply(employee=self.colleague)
        balance = self.balance(employee=self.colleague)
        for url in (reverse("leave_management:review_list"), reverse("leave_management:record"),
                    reverse("leave_management:type_list"), reverse("leave_management:type_create"),
                    reverse("leave_management:employee_balances", args=[self.colleague.pk])):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.assertEqual(self.client.post(reverse("leave_management:review", args=[application.pk]),
                                          {"decision": "approve"}).status_code, 403)
        self.assertEqual(self.client.post(reverse("leave_management:adjust_balance", args=[balance.pk]),
                                          {"allocated_days": "30"}).status_code, 403)
        application.refresh_from_db()
        balance.refresh_from_db()
        self.assertEqual((application.status, balance.allocated_days), (LeaveStatus.PENDING, Decimal("12")))

    def test_dashboard_and_navigation(self):
        response = self.client.get(reverse("dashboard:employee"))
        self.assertContains(response, "My leave 2026")
        application = self.apply()
        for url in (reverse("leave_management:apply"), reverse("leave_management:detail", args=[application.pk])):
            response = self.client.get(url)
            active = [i["label"] for s in response.context["navigation"] for i in s["items"] if i["active"]]
            self.assertEqual(active, ["My Leave"], url)

    def test_user_without_employee_record(self):
        make_employee("rohan")
        self.client.login(username="rohan", password=PASSWORD)
        self.assertContains(self.client.get(reverse("leave_management:my")), "do not have an employee record")
        self.assertRedirects(self.client.get(reverse("leave_management:apply")), reverse("leave_management:my"))


class HRViewTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.client.login(username="neha.hr", password=PASSWORD)

    def test_review_list_defaults_to_pending(self):
        pending = self.apply()
        services.reject_leave(self.apply(employee=self.colleague), acting_user=self.admin, remarks="No")
        response = self.client.get(reverse("leave_management:review_list"))
        self.assertEqual(list(response.context["applications"]), [pending])
        response = self.client.get(reverse("leave_management:review_list"), {"status": "all"})
        self.assertEqual(len(response.context["applications"]), 2)
        response = self.client.get(reverse("leave_management:review_list"), {"status": "all", "q": "kabir"})
        self.assertEqual(len(response.context["applications"]), 1)

    def test_approve_and_reject_through_views(self):
        first, second = self.apply(start=D(16), end=D(17)), self.apply(employee=self.colleague)
        response = self.client.post(reverse("leave_management:review", args=[first.pk]), {"decision": "approve"})
        self.assertRedirects(response, f"{reverse('leave_management:review_list')}?status=PENDING")
        self.assertEqual(self.balance().used_days, Decimal("2"))
        response = self.client.post(reverse("leave_management:review", args=[second.pk]),
                                    {"decision": "reject", "remarks": ""}, follow=True)
        self.assertContains(response, "Please give a reason.")
        second.refresh_from_db()
        self.assertEqual(second.status, LeaveStatus.PENDING)

    def test_detail_shows_balances_and_buttons(self):
        response = self.client.get(reverse("leave_management:detail", args=[self.apply().pk]))
        self.assertContains(response, "Approve")
        self.assertContains(response, "Balances 2026")

    def test_own_request_has_no_review_buttons(self):
        own = self.apply(employee=self.hr.employee)
        response = self.client.get(reverse("leave_management:detail", args=[own.pk]))
        self.assertNotContains(response, 'value="approve"')
        self.assertContains(response, "Another HR administrator")
        self.client.post(reverse("leave_management:review", args=[own.pk]), {"decision": "approve"})
        own.refresh_from_db()
        self.assertEqual(own.status, LeaveStatus.PENDING)

    def test_record_leave_view(self):
        response = self.client.post(reverse("leave_management:record"), {
            "employee": self.employee.pk, "leave_type": self.sick.pk, "start_date": "2026-03-02",
            "end_date": "2026-03-02", "reason": "Phoned in sick with fever.",
        })
        application = LeaveApplication.objects.get()
        self.assertRedirects(response, reverse("leave_management:detail", args=[application.pk]))
        self.assertEqual(application.status, LeaveStatus.APPROVED)

    def test_adjust_balance_view(self):
        balance = self.balance()
        self.client.post(reverse("leave_management:adjust_balance", args=[balance.pk]), {"allocated_days": "14.5"})
        balance.refresh_from_db()
        self.assertEqual(balance.allocated_days, Decimal("14.5"))
        response = self.client.post(reverse("leave_management:adjust_balance", args=[balance.pk]),
                                    {"allocated_days": "3.3"}, follow=True)
        self.assertContains(response, "whole or half days")

    def test_employee_balances_page(self):
        response = self.client.get(reverse("leave_management:employee_balances", args=[self.employee.pk]))
        self.assertContains(response, "Balances 2026")
        self.assertContains(response, 'name="allocated_days"')
        own = self.client.get(reverse("leave_management:employee_balances", args=[self.hr.employee.pk]))
        self.assertNotContains(own, 'name="allocated_days"')

    def test_hr_dashboard_shows_pending_leave(self):
        self.apply()
        response = self.client.get(reverse("dashboard:hr"))
        self.assertContains(response, "1 pending")
        self.assertEqual(response.context["leave"]["pending_count"], 1)


class LeaveTypeViewTests(LeaveTestCase):
    def setUp(self):
        super().setUp()
        self.client.login(username="neha.hr", password=PASSWORD)

    def post(self, url, **data):
        values = {"name": "Earned Leave", "code": "el", "annual_allocation": "15", "is_paid": "on",
                  "is_active": "on", "description": ""}
        values.update(data)
        return self.client.post(url, {k: v for k, v in values.items() if v is not None})

    def test_create(self):
        self.assertRedirects(self.post(reverse("leave_management:type_create")), reverse("leave_management:type_list"))
        self.assertEqual(LeaveType.objects.get(name="Earned Leave").code, "EL")

    def test_validation(self):
        url = reverse("leave_management:type_create")
        cases = [
            ({"name": "casual leave"}, "name", "already exists"),
            ({"is_paid": None, "annual_allocation": "5"}, "annual_allocation", "Unpaid leave has no allocation"),
            ({"annual_allocation": "0"}, "annual_allocation", "allocation above 0"),
            ({"annual_allocation": "7.3"}, "annual_allocation", "whole or half days"),
            ({"code": "E L"}, "code", "letters and digits"),
        ]
        for data, field, message in cases:
            with self.subTest(data):
                response = self.post(url, **data)
                self.assertEqual(response.status_code, 200)
                self.assertIn(message, " ".join(response.context["form"].errors[field]))

    def test_paid_flag_locked_once_used(self):
        self.apply()
        response = self.post(reverse("leave_management:type_update", args=[self.casual.pk]),
                             name="Casual Leave", code="CL", annual_allocation="0", is_paid=None)
        self.assertIn("cannot change", " ".join(response.context["form"].errors["is_paid"]))

    def test_delete_only_when_unused(self):
        self.apply()
        self.client.post(reverse("leave_management:type_delete", args=[self.casual.pk]))
        self.assertTrue(LeaveType.objects.filter(pk=self.casual.pk).exists())
        self.client.post(reverse("leave_management:type_delete", args=[self.sick.pk]))
        self.assertFalse(LeaveType.objects.filter(pk=self.sick.pk).exists())

    def test_navigation_highlights_leave_requests(self):
        response = self.client.get(reverse("leave_management:type_list"))
        active = [i["label"] for s in response.context["navigation"] for i in s["items"] if i["active"]]
        self.assertEqual(active, ["Leave Requests"])
