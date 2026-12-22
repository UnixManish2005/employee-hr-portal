"""Phase 7: notifications, announcements and reports (PDF / Excel).

The clock is frozen at Wednesday 11 March 2026, 10:00. All names and figures are fictional.
"""
import datetime
import io
from decimal import Decimal

import openpyxl
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from attendance import services as attendance_services
from attendance.models import AttendanceStatus
from employees.models import EmploymentStatus, EmploymentType
from employees.services import end_employment
from leave_management import services as leave_services
from leave_management.models import LeaveStatus, LeaveType
from notifications import selectors, services
from notifications.models import Announcement, Category, Notification
from payroll import services as payroll_services
from payroll.models import SalaryStructure
from reports import services as report_services
from reports.builders import DATE, INT, MONEY, PERCENT, TEXT, Column, Report, display, to_pdf, to_xlsx
from reports.forms import AttendanceForm, DirectoryForm, LeaveForm

from .helpers import PASSWORD, at, frozen, make_department, make_employee_record, make_hr, make_super_admin

D = lambda day, month=3, year=2026: datetime.date(year, month, day)  # noqa: E731
NOW = at(D(11), 10, 0)


class PortalTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.casual = LeaveType.objects.create(name="Casual Leave", code="CL", annual_allocation=Decimal("12"))
        cls.unpaid = LeaveType.objects.create(name="Unpaid Leave", code="UL", annual_allocation=0, is_paid=False)
        cls.engineering = make_department()
        cls.finance = make_department("Finance", "FIN", ("Accountant", "Finance Manager"))
        cls.employee = make_employee_record("Asha", "Verma", department=cls.engineering, joining_date=D(6, 1, 2025))
        cls.colleague = make_employee_record("Kabir", "Nair", department=cls.finance, joining_date=D(6, 1, 2025))
        cls.hr_employee = make_employee_record("Neha", "Kapoor", department=cls.finance, joining_date=D(6, 1, 2025),
                                               user=make_hr("neha.hr"))
        cls.hr = cls.hr_employee.user
        cls.other_hr = make_hr("vikram.hr")
        cls.admin = make_super_admin()
        Notification.objects.all().delete()  # drop the welcome notes from onboarding

    def setUp(self):
        patcher = frozen(NOW)
        patcher.start()
        self.addCleanup(patcher.stop)

    def login(self, user):
        self.client.login(username=user.username, password=PASSWORD)

    def notes(self, user):
        return list(Notification.objects.filter(recipient=user).order_by("id"))

    def apply(self, employee=None, start=D(16), end=D(17), leave_type=None):
        return leave_services.apply_for_leave(employee=employee or self.employee, leave_type=leave_type or self.casual,
                                              start_date=start, end_date=end, reason="Family function at home.")


# ---------------------------------------------------------------------------
# notify() and its safety rules
# ---------------------------------------------------------------------------
class NotifyTests(PortalTestCase):
    def test_creates_one_per_active_recipient_without_duplicates(self):
        self.colleague.user.is_active = False
        self.colleague.user.save()
        count = services.notify([self.employee.user, self.employee.user, self.colleague.user, None],
                                title="Hello", message="Test")
        self.assertEqual(count, 1)
        self.assertEqual(len(self.notes(self.employee.user)), 1)

    def test_accepts_single_user(self):
        services.notify(self.employee.user, title="Hi", message="There", category=Category.PAYROLL, link="/payroll/my/")
        note = self.notes(self.employee.user)[0]
        self.assertEqual((note.category, note.link, note.is_read), (Category.PAYROLL, "/payroll/my/", False))

    def test_external_links_refused(self):
        for link in ("https://example.com/", "//example.com/x", "javascript:alert(1)", "/\\example.com"):
            with self.assertRaises(ValueError, msg=link):
                services.notify(self.employee.user, title="x", message="y", link=link)
        self.assertEqual(self.notes(self.employee.user), [])

    def test_database_rejects_external_link(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Notification.objects.create(recipient=self.employee.user, title="x", message="y", link="http://x.test")

    def test_unread_count_and_recent(self):
        for index in range(7):
            services.notify(self.employee.user, title=f"N{index}", message="m")
        self.assertEqual(selectors.unread_count(self.employee.user), 7)
        self.assertEqual([n.title for n in selectors.recent(self.employee.user)], ["N6", "N5", "N4", "N3", "N2"])

    def test_mark_read_and_all_read(self):
        services.notify(self.employee.user, title="a", message="m")
        services.notify(self.employee.user, title="b", message="m")
        first = self.notes(self.employee.user)[0]
        services.mark_read(first, user=self.employee.user)
        first.refresh_from_db()
        self.assertTrue(first.is_read)
        self.assertEqual(first.read_at, NOW)
        self.assertEqual(services.mark_all_read(self.employee.user), 1)
        self.assertEqual(selectors.unread_count(self.employee.user), 0)

    def test_cannot_mark_someone_elses(self):
        services.notify(self.employee.user, title="a", message="m")
        with self.assertRaises(services.NotificationError):
            services.mark_read(self.notes(self.employee.user)[0], user=self.colleague.user)


# ---------------------------------------------------------------------------
# Events that notify (FR-9.1 to FR-9.4)
# ---------------------------------------------------------------------------
class EventNotificationTests(PortalTestCase):
    def test_leave_request_notifies_hr_not_applicant(self):
        application = self.apply()
        for reviewer in (self.hr, self.other_hr):
            note = self.notes(reviewer)[0]
            self.assertEqual(note.title, "Leave request from Asha Verma")
            self.assertIn("2 days of Casual Leave (16 Mar – 17 Mar 2026)", note.message)
            self.assertEqual(note.link, reverse("leave_management:detail", args=[application.pk]))
            self.assertEqual(note.category, Category.LEAVE)
        self.assertEqual(self.notes(self.employee.user), [])
        self.assertEqual(self.notes(self.admin), [])

    def test_hr_own_request_goes_to_other_hr(self):
        self.apply(self.hr_employee)
        self.assertEqual(self.notes(self.hr), [])
        self.assertEqual(len(self.notes(self.other_hr)), 1)

    def test_falls_back_to_super_admin_when_no_other_hr(self):
        self.other_hr.is_active = False
        self.other_hr.save()
        self.apply(self.hr_employee)
        self.assertEqual(len(self.notes(self.admin)), 1)

    def test_decisions_notify_employee(self):
        approved = leave_services.approve_leave(self.apply(), acting_user=self.hr, remarks="Enjoy")
        rejected = leave_services.reject_leave(self.apply(start=D(23), end=D(23)), acting_user=self.hr,
                                               remarks="Quarter-end close")
        leave_services.revoke_leave(approved, acting_user=self.hr, remarks="Entered twice")
        titles = [(n.title, n.message) for n in self.notes(self.employee.user)]
        self.assertEqual([t for t, _ in titles], ["Leave approved", "Leave rejected", "Approved leave cancelled"])
        self.assertIn("Remarks: Enjoy", titles[0][1])
        self.assertIn("Remarks: Quarter-end close", titles[1][1])
        self.assertEqual(self.notes(self.employee.user)[1].link,
                         reverse("leave_management:detail", args=[rejected.pk]))

    def test_hr_recorded_leave_notifies_employee(self):
        leave_services.record_leave(employee=self.employee, leave_type=self.casual, start_date=D(9), end_date=D(9),
                                    reason="Phoned in sick.", acting_user=self.hr)
        note = self.notes(self.employee.user)[0]
        self.assertEqual(note.title, "Leave recorded")
        self.assertIn("1 day of Casual Leave", note.message)

    def test_cancel_by_employee_sends_nothing_new(self):
        application = self.apply()
        before = Notification.objects.count()
        leave_services.cancel_leave(application, acting_user=self.employee.user)
        self.assertEqual(Notification.objects.count(), before)

    def test_failed_action_leaves_no_notification(self):
        application = self.apply()
        Notification.objects.all().delete()
        with self.assertRaises(leave_services.LeaveError):
            leave_services.reject_leave(application, acting_user=self.hr, remarks="")
        self.assertEqual(Notification.objects.count(), 0)

    def test_attendance_recorded_then_corrected(self):
        kwargs = dict(employee=self.employee, day=D(10), check_in_time=datetime.time(9, 20),
                      check_out_time=datetime.time(18, 0), acting_user=self.hr)
        attendance_services.hr_record_attendance(status=AttendanceStatus.PRESENT, remarks="Forgot to check in",
                                                 **kwargs)
        attendance_services.hr_record_attendance(status=AttendanceStatus.WFH, remarks="Was at home", **kwargs)
        first, second = self.notes(self.employee.user)
        self.assertEqual(first.title, "Attendance recorded by HR")
        self.assertEqual(second.title, "Attendance corrected by HR")
        self.assertIn("Tue 10 Mar 2026 is now Work from home. Remarks: Was at home", second.message)
        self.assertEqual(second.link, reverse("attendance:my") + "?month=2026-03")

    def test_welcome_notification_on_onboarding(self):
        newcomer = make_employee_record("Riya", "Shah", department=self.engineering, joining_date=D(2))
        note = self.notes(newcomer.user)[0]
        self.assertEqual(note.title, "Welcome to the HR portal")
        self.assertIn(newcomer.employee_id, note.message)

    def test_payroll_events_notify_employee(self):
        SalaryStructure.objects.create(employee=self.employee, effective_from=self.employee.joining_date,
                                       basic_salary=Decimal("30000"))
        payroll = payroll_services.run_payroll(year=2026, month=2, acting_user=self.hr,
                                               employee=self.employee)["created"][0]
        self.assertEqual(self.notes(self.employee.user), [])  # drafts are not announced
        payroll = payroll_services.process_payroll(payroll, acting_user=self.hr)
        payroll_services.revert_to_draft(payroll, acting_user=self.hr, reason="Fix bonus")
        payroll = payroll_services.process_payroll(payroll, acting_user=self.hr)
        payroll_services.mark_paid([payroll], paid_on=D(2), acting_user=self.hr)
        notes = self.notes(self.employee.user)
        self.assertEqual([n.title for n in notes],
                         ["Payslip available", "Payslip withdrawn", "Payslip available", "Salary paid"])
        self.assertIn("Net pay: ₹30,000.00", notes[0].message)
        self.assertEqual(notes[0].link, reverse("payroll:detail", args=[payroll.pk]))
        self.assertEqual(notes[1].link, reverse("payroll:my"))
        self.assertIn("paid on 02 Mar 2026", notes[3].message)


# ---------------------------------------------------------------------------
# Announcements (FR-9.5)
# ---------------------------------------------------------------------------
class AnnouncementTests(PortalTestCase):
    def test_to_all_current_employees_except_sender(self):
        end_employment(self.colleague, status=EmploymentStatus.RESIGNED, exit_date=D(6), acting_user=self.hr)
        announcement = services.announce(title="Holiday", message="Office closed on Friday.", acting_user=self.hr)
        self.assertEqual(announcement.audience_label, "All employees")
        self.assertEqual(announcement.recipient_count, 1)
        self.assertEqual(len(self.notes(self.employee.user)), 1)
        self.assertEqual(self.notes(self.hr), [])
        self.assertEqual(self.notes(self.colleague.user), [])  # former employee
        self.assertEqual(self.notes(self.employee.user)[0].announcement, announcement)

    def test_to_one_department(self):
        announcement = services.announce(title="Audit", message="Audit next week.", acting_user=self.admin,
                                         department=self.finance)
        self.assertEqual(announcement.recipient_count, 2)
        self.assertEqual(announcement.audience_label, "Finance department")
        self.assertEqual(self.notes(self.employee.user), [])
        self.assertEqual(self.notes(self.colleague.user)[0].category, Category.ANNOUNCEMENT)

    def test_validation(self):
        with self.assertRaises(services.NotificationError):
            services.announce(title=" ", message="x", acting_user=self.hr)
        with self.assertRaises(services.NotificationError):
            services.announce(title="x", message="y", acting_user=self.employee.user)
        empty = make_department("Legal", "LEG", ("Counsel",))
        with self.assertRaisesMessage(services.NotificationError, "Nobody"):
            services.announce(title="x", message="y", acting_user=self.hr, department=empty)
        self.assertFalse(Announcement.objects.exists())


# ---------------------------------------------------------------------------
# Notification views (FR-9.6)
# ---------------------------------------------------------------------------
class NotificationViewTests(PortalTestCase):
    def setUp(self):
        super().setUp()
        services.notify(self.employee.user, title="Leave approved", message="Yours", category=Category.LEAVE,
                        link="/leave/")
        services.notify(self.employee.user, title="Payslip available", message="Feb", category=Category.PAYROLL)
        services.notify(self.colleague.user, title="Secret note", message="Not for Asha")
        self.mine = self.notes(self.employee.user)
        self.theirs = self.notes(self.colleague.user)[0]

    def test_anonymous_redirected(self):
        response = self.client.get(reverse("notifications:list"))
        self.assertIn(reverse("accounts:login"), response["Location"])

    def test_list_shows_only_own(self):
        self.login(self.employee.user)
        response = self.client.get(reverse("notifications:list"))
        self.assertContains(response, "Payslip available")
        self.assertNotContains(response, "Secret note")
        self.assertContains(response, "2 unread")

    def test_filters(self):
        self.login(self.employee.user)
        services.mark_read(self.mine[0], user=self.employee.user)
        unread = self.client.get(reverse("notifications:list"), {"show": "unread"}).context["notifications"]
        self.assertEqual([n.title for n in unread], ["Payslip available"])
        leave = self.client.get(reverse("notifications:list"), {"category": "LEAVE"}).context["notifications"]
        self.assertEqual([n.title for n in leave], ["Leave approved"])

    def test_top_bar_badge_and_dropdown(self):
        self.login(self.employee.user)
        response = self.client.get(reverse("dashboard:employee"))
        self.assertEqual(response.context["unread_notification_count"], 2)
        self.assertContains(response, "Notifications: 2 unread")
        self.assertContains(response, reverse("notifications:open", args=[self.mine[1].pk]))
        self.assertNotContains(response, "Secret note")

    def test_open_marks_read_and_follows_link(self):
        self.login(self.employee.user)
        response = self.client.get(reverse("notifications:open", args=[self.mine[0].pk]))
        self.assertRedirects(response, "/leave/", fetch_redirect_response=False)
        self.mine[0].refresh_from_db()
        self.assertTrue(self.mine[0].is_read)

    def test_open_without_link_goes_to_list(self):
        self.login(self.employee.user)
        response = self.client.get(reverse("notifications:open", args=[self.mine[1].pk]))
        self.assertRedirects(response, reverse("notifications:list"))

    def test_someone_elses_notification_is_not_found(self):
        self.login(self.employee.user)
        self.assertEqual(self.client.get(reverse("notifications:open", args=[self.theirs.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("notifications:mark_read", args=[self.theirs.pk])).status_code, 404)
        self.theirs.refresh_from_db()
        self.assertFalse(self.theirs.is_read)

    def test_mark_read_and_all_read_views(self):
        self.login(self.employee.user)
        self.client.post(reverse("notifications:mark_read", args=[self.mine[0].pk]))
        self.assertEqual(selectors.unread_count(self.employee.user), 1)
        response = self.client.post(reverse("notifications:mark_all_read"), {"next": "/dashboard/"})
        self.assertRedirects(response, "/dashboard/", fetch_redirect_response=False)
        self.assertEqual(selectors.unread_count(self.employee.user), 0)
        self.assertEqual(selectors.unread_count(self.colleague.user), 1)

    def test_unsafe_next_ignored(self):
        self.login(self.employee.user)
        response = self.client.post(reverse("notifications:mark_all_read"), {"next": "https://example.com/"})
        self.assertRedirects(response, reverse("notifications:list"))

    def test_mark_read_requires_post(self):
        self.login(self.employee.user)
        self.assertEqual(self.client.get(reverse("notifications:mark_all_read")).status_code, 405)

    def test_announce_page_hr_only(self):
        self.login(self.employee.user)
        self.assertEqual(self.client.get(reverse("notifications:announce")).status_code, 403)
        self.assertEqual(self.client.post(reverse("notifications:announce"), {"title": "x", "message": "y"})
                         .status_code, 403)
        self.assertFalse(Announcement.objects.exists())

    def test_announce_view(self):
        self.login(self.hr)
        response = self.client.post(reverse("notifications:announce"),
                                    {"title": "Town hall", "message": "Friday 4 pm", "department": ""}, follow=True)
        self.assertContains(response, "Announcement sent to 2 people.")
        self.assertContains(response, "All employees")

    def test_announce_view_errors(self):
        self.login(self.hr)
        response = self.client.post(reverse("notifications:announce"), {"title": "", "message": ""})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)


# ---------------------------------------------------------------------------
# Report builders
# ---------------------------------------------------------------------------
class BuilderTests(TestCase):
    def sample(self, rows=None):
        return Report(
            slug="sample", title="Sample", filename_suffix="2026-02",
            columns=[Column("name", "Name"), Column("joined", "Joined", DATE), Column("days", "Days", INT),
                     Column("pay", "Pay", MONEY), Column("pct", "Rate", PERCENT)],
            rows=rows if rows is not None else [
                {"name": "=HYPERLINK(\"http://x.test\",\"click\")", "joined": D(2), "days": 3,
                 "pay": Decimal("123456.5"), "pct": Decimal("96.7")},
                {"name": "Kabir Nair", "joined": D(3), "days": 1, "pay": Decimal("100"), "pct": None},
            ],
            totals={"days": 4, "pay": Decimal("123556.50")}, filters=[("Month", "February 2026")],
        )

    def test_display(self):
        self.assertEqual(display(Decimal("123456.5"), MONEY), "1,23,456.50")
        self.assertEqual(display(Decimal("123456.5"), MONEY, currency=True), "₹1,23,456.50")
        self.assertEqual(display(D(2), DATE), "02 Mar 2026")
        self.assertEqual(display(None, PERCENT), "—")
        self.assertEqual(display(Decimal("2.0"), "days"), "2")
        self.assertEqual(display(None, TEXT), "")

    def test_filename(self):
        self.assertEqual(self.sample().filename_base, "sample-2026-02")

    def test_xlsx_types_totals_and_no_formulas(self):
        sheet = openpyxl.load_workbook(io.BytesIO(to_xlsx(self.sample(), "Acme"))).active
        header = next(r for r in range(1, 15) if sheet.cell(r, 1).value == "Name")
        first = header + 1
        self.assertEqual(sheet.cell(first, 1).data_type, "s")  # text, never a formula
        self.assertTrue(sheet.cell(first, 1).value.startswith("=HYPERLINK"))
        self.assertEqual(sheet.cell(first, 3).value, 3)
        self.assertAlmostEqual(sheet.cell(first, 4).value, 123456.5)
        self.assertEqual(sheet.cell(first, 4).number_format, "#,##0.00")
        self.assertEqual(sheet.cell(header, 4).value, "Pay (INR)")
        self.assertEqual(sheet.cell(header + 3, 1).value, "Total")
        self.assertEqual(sheet.cell(header + 3, 3).value, 4)
        self.assertEqual(sheet.freeze_panes, f"A{first}")
        self.assertEqual(sheet.auto_filter.ref, f"A{header}:E{header + 2}")

    def test_pdf_paginates(self):
        rows = [{"name": f"Person {i}", "joined": D(2), "days": i, "pay": Decimal("1000"), "pct": Decimal("90")}
                for i in range(120)]
        pdf = to_pdf(self.sample(rows), "Acme")
        self.assertTrue(pdf.startswith(b"%PDF-"))
        self.assertGreaterEqual(pdf.count(b"/Type /Page\n") + pdf.count(b"/Type /Page "), 2)

    def test_empty_report(self):
        self.assertTrue(to_pdf(self.sample([]), "").startswith(b"%PDF-"))
        sheet = openpyxl.load_workbook(io.BytesIO(to_xlsx(self.sample([]), ""))).active
        values = [c.value for row in sheet.iter_rows() for c in row]
        self.assertIn("No records match these filters.", values)


# ---------------------------------------------------------------------------
# Report data
# ---------------------------------------------------------------------------
class ReportDataTests(PortalTestCase):
    def test_filter_form_defaults_and_validation(self):
        self.assertEqual(AttendanceForm().data, {"month": "2026-02"})
        self.assertEqual(LeaveForm().data, {"start_date": "2026-03-01", "end_date": "2026-03-31"})
        self.assertTrue(DirectoryForm().is_valid())
        self.assertFalse(AttendanceForm({"month": "2026-04"}).is_valid())
        form = LeaveForm({"start_date": "2026-03-10", "end_date": "2026-03-01"})
        self.assertIn("end_date", form.errors)
        self.assertIn("end_date", LeaveForm({"start_date": "2025-01-01", "end_date": "2026-03-01"}).errors)

    def test_directory(self):
        end_employment(self.colleague, status=EmploymentStatus.RESIGNED, exit_date=D(6), acting_user=self.hr)
        current = report_services.employee_directory(status="current")
        self.assertEqual([r["name"] for r in current.rows], ["Asha Verma", self.hr_employee.full_name])
        self.assertNotIn("exit_date", [c.key for c in current.columns])
        former = report_services.employee_directory(status="former")
        self.assertEqual([(r["name"], r["exit_date"]) for r in former.rows], [("Kabir Nair", D(6))])
        everyone = report_services.employee_directory(status="all", department=self.finance)
        self.assertEqual(len(everyone.rows), 2)
        keys = {c.key for c in current.columns}
        self.assertFalse({"address", "date_of_birth", "salary"} & keys)

    def test_directory_type_filter(self):
        self.colleague.employment_type = EmploymentType.CONTRACT
        self.colleague.save()
        result = report_services.employee_directory(status="current", employment_type=EmploymentType.CONTRACT)
        self.assertEqual([r["name"] for r in result.rows], ["Kabir Nair"])

    def test_department_summary(self):
        make_employee_record("Riya", "Shah", department=self.engineering, joining_date=D(2))
        end_employment(self.colleague, status=EmploymentStatus.RESIGNED, exit_date=D(6), acting_user=self.hr)
        result = report_services.department_summary(start_date=D(1), end_date=D(11))
        rows = {r["code"]: r for r in result.rows}
        self.assertEqual((rows["ENG"]["current"], rows["ENG"]["joined"], rows["ENG"]["left"]), (2, 1, 0))
        self.assertEqual((rows["FIN"]["current"], rows["FIN"]["joined"], rows["FIN"]["left"]), (1, 0, 1))
        self.assertEqual(result.totals["current"], 3)
        self.assertEqual(rows["FIN"]["designations"], 2)

    def test_monthly_attendance_matches_attendance_module(self):
        attendance_services.hr_record_attendance(
            employee=self.employee, day=D(2), status=AttendanceStatus.PRESENT, check_in_time=datetime.time(9, 0),
            check_out_time=datetime.time(18, 0), remarks="Recorded", acting_user=self.hr)
        result = report_services.monthly_attendance(month=(2026, 3), department=self.engineering)
        row = result.rows[0]
        summary = attendance_services.monthly_summary(self.employee, 2026, 3)
        self.assertEqual(len(result.rows), 1)
        self.assertEqual((row["present"], row["absent"], row["percentage"]),
                         (1, summary["absent"], summary["attendance_percentage"]))
        self.assertEqual(row["working_days"], 8)  # 2–11 March, today included

    def test_monthly_attendance_skips_people_not_employed(self):
        make_employee_record("Riya", "Shah", department=self.engineering, joining_date=D(1, 4))
        result = report_services.monthly_attendance(month=(2026, 3))
        self.assertNotIn("Riya Shah", [r["name"] for r in result.rows])

    def test_leave_report(self):
        approved = leave_services.approve_leave(self.apply(), acting_user=self.hr)
        self.apply(self.colleague, start=D(30), end=D(2, 4), leave_type=self.unpaid)
        self.apply(start=D(13, 4), end=D(14, 4))  # outside the period
        result = report_services.leave_report(start_date=D(1), end_date=D(31))
        self.assertEqual([r["name"] for r in result.rows], ["Asha Verma", "Kabir Nair"])
        self.assertEqual(result.totals["days"], Decimal("6"))
        self.assertIn(("Approved CL days", "2"), result.summary)
        only_approved = report_services.leave_report(start_date=D(1), end_date=D(31), status=LeaveStatus.APPROVED)
        self.assertEqual(only_approved.rows[0]["reviewed_by"], self.hr.get_full_name())
        self.assertEqual(len(only_approved.rows), 1)
        by_type = report_services.leave_report(start_date=D(1), end_date=D(31), leave_type=self.unpaid)
        self.assertEqual([r["type"] for r in by_type.rows], ["UL"])
        self.assertIsNotNone(approved)

    def test_monthly_payroll(self):
        for employee, basic in ((self.employee, "30000"), (self.colleague, "40000")):
            SalaryStructure.objects.create(employee=employee, effective_from=employee.joining_date,
                                           basic_salary=Decimal(basic))
        created = payroll_services.run_payroll(year=2026, month=2, acting_user=self.hr)["created"]
        payroll_services.process_payroll(created[0], acting_user=self.hr)
        result = report_services.monthly_payroll(month=(2026, 2))
        self.assertEqual(result.totals["net"], Decimal("70000.00"))
        self.assertIn(("Draft", 1), result.summary)
        self.assertIn(("Processed", 1), result.summary)
        self.assertIn(("Net payout (INR)", "70,000.00"), result.summary)
        self.assertIn("provisional", result.note)
        finance = report_services.monthly_payroll(month=(2026, 2), department=self.finance)
        self.assertEqual([r["name"] for r in finance.rows], ["Kabir Nair"])


# ---------------------------------------------------------------------------
# Report views
# ---------------------------------------------------------------------------
class ReportViewTests(PortalTestCase):
    SLUGS = ("employee-directory", "department-summary", "attendance", "leave", "payroll")

    def test_employee_forbidden(self):
        self.login(self.employee.user)
        self.assertEqual(self.client.get(reverse("reports:index")).status_code, 403)
        for slug in self.SLUGS:
            self.assertEqual(self.client.get(reverse("reports:report", args=[slug]) + "?format=xlsx").status_code, 403)

    def test_index_and_previews(self):
        self.login(self.hr)
        self.assertContains(self.client.get(reverse("reports:index")), "Monthly payroll")
        for slug in self.SLUGS:
            response = self.client.get(reverse("reports:report", args=[slug]))
            self.assertEqual(response.status_code, 200, slug)
            self.assertIn("report", response.context, slug)

    def test_downloads(self):
        self.login(self.admin)
        for slug in self.SLUGS:
            pdf = self.client.get(reverse("reports:report", args=[slug]), {"format": "pdf"})
            self.assertEqual(pdf["Content-Type"], "application/pdf", slug)
            self.assertTrue(pdf.content.startswith(b"%PDF-"), slug)
            xlsx = self.client.get(reverse("reports:report", args=[slug]), {"format": "xlsx"})
            self.assertIn("spreadsheetml", xlsx["Content-Type"])
            self.assertEqual(xlsx["Cache-Control"], "private, no-store")
            openpyxl.load_workbook(io.BytesIO(xlsx.content))

    def test_filename_uses_filters(self):
        self.login(self.hr)
        response = self.client.get(reverse("reports:report", args=["attendance"]), {"month": "2026-01",
                                                                                     "format": "xlsx"})
        self.assertEqual(response["Content-Disposition"], 'attachment; filename="attendance-2026-01.xlsx"')

    def test_filters_shown_in_report(self):
        self.login(self.hr)
        response = self.client.get(reverse("reports:report", args=["employee-directory"]),
                                   {"status": "current", "department": self.finance.pk})
        report = response.context["report"]
        self.assertIn(("Department", "Finance"), report.filters)
        self.assertIn(("Employees", "Current employees"), report.filters)
        self.assertEqual(report.generated_by, self.hr.get_full_name())

    def test_invalid_filter(self):
        self.login(self.hr)
        response = self.client.get(reverse("reports:report", args=["attendance"]), {"month": "2027-01"})
        self.assertContains(response, "current month or an earlier one")
        export = self.client.get(reverse("reports:report", args=["attendance"]), {"month": "bad", "format": "pdf"})
        self.assertEqual(export.status_code, 400)

    def test_unknown_report_or_format(self):
        self.login(self.hr)
        self.assertEqual(self.client.get(reverse("reports:report", args=["salaries"])).status_code, 404)
        self.assertEqual(self.client.get(reverse("reports:report", args=["leave"]), {"format": "csv"}).status_code,
                         404)

    def test_menu_highlights_reports(self):
        self.login(self.hr)
        response = self.client.get(reverse("reports:report", args=["leave"]))
        active = [i["label"] for s in response.context["navigation"] for i in s["items"] if i["active"]]
        self.assertEqual(active, ["Reports"])
