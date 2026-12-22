"""Phase 6: salary structures, payroll calculation and life cycle, payslips and access control.

The clock is frozen at Wednesday 11 March 2026, 10:00.
February 2026 has 20 working days (1 Feb is a Sunday); January 2026 has 22.
All names and amounts are fictional.
"""
import datetime
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from core.models import SystemSetting
from core.money import amount_in_words, format_inr
from employees.models import EmploymentStatus
from employees.services import end_employment
from leave_management.models import LeaveApplication, LeaveStatus, LeaveType
from payroll import services
from payroll.models import Payroll, PayrollStatus, Payslip, SalaryStructure

from .helpers import PASSWORD, at, frozen, make_department, make_employee_record, make_hr, make_super_admin

D = lambda day, month=2, year=2026: datetime.date(year, month, day)  # noqa: E731
NOW = at(D(11, 3), 10, 0)

STANDARD = {
    "basic_salary": Decimal("30000"), "house_rent_allowance": Decimal("12000"),
    "transport_allowance": Decimal("1600"), "medical_allowance": Decimal("1250"),
    "provident_fund": Decimal("3600"), "other_deductions": Decimal("200"),
}
# Allowances 14,850 · gross 44,850 · fixed deductions 3,800 · net 41,050


class PayrollTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.unpaid = LeaveType.objects.create(name="Unpaid Leave", code="UL", annual_allocation=0, is_paid=False)
        cls.casual = LeaveType.objects.create(name="Casual Leave", code="CL", annual_allocation=Decimal("12"))
        cls.department = make_department()
        cls.employee = make_employee_record("Asha", "Verma", department=cls.department, joining_date=D(6, 1, 2025))
        cls.colleague = make_employee_record("Kabir", "Nair", department=cls.department, joining_date=D(6, 1, 2025))
        cls.hr_employee = make_employee_record("Neha", "Kapoor", department=cls.department,
                                               joining_date=D(6, 1, 2025), user=make_hr("neha.hr"))
        cls.hr = cls.hr_employee.user
        cls.other_hr = make_hr("vikram.hr")
        cls.admin = make_super_admin()
        cls.structure = cls.make_structure(cls.employee)
        cls.make_structure(cls.colleague, basic_salary=Decimal("40000"))

    @staticmethod
    def make_structure(employee, effective_from=None, **amounts):
        figures = {**STANDARD, **amounts}
        return SalaryStructure.objects.create(
            employee=employee, effective_from=effective_from or employee.joining_date, **figures,
        )

    def setUp(self):
        patcher = frozen(NOW)
        patcher.start()
        self.addCleanup(patcher.stop)

    def unpaid_leave(self, employee, start, end, status=LeaveStatus.APPROVED, leave_type=None):
        return LeaveApplication.objects.create(
            employee=employee, leave_type=leave_type or self.unpaid, start_date=start, end_date=end,
            total_days=Decimal(max(1, (end - start).days + 1)), reason="Personal work out of town.", status=status,
        )

    def draft(self, employee=None, year=2026, month=2):
        result = services.run_payroll(year=year, month=month, acting_user=self.hr, employee=employee or self.employee)
        self.assertEqual(len(result["created"]), 1, result["skipped"])
        return result["created"][0]

    def processed(self, employee=None, **kwargs):
        return services.process_payroll(self.draft(employee, **kwargs), acting_user=self.hr)

    def login(self, user):
        self.client.login(username=user.username, password=PASSWORD)


# ---------------------------------------------------------------------------
# Money helpers
# ---------------------------------------------------------------------------
class MoneyFormatTests(TestCase):
    def test_indian_grouping(self):
        self.assertEqual(format_inr(Decimal("1234567.5")), "12,34,567.50")
        self.assertEqual(format_inr(Decimal("999")), "999.00")
        self.assertEqual(format_inr(Decimal("100000")), "1,00,000.00")
        self.assertEqual(format_inr(Decimal("-4500"), symbol="₹"), "-₹4,500.00")

    def test_rounds_half_up(self):
        self.assertEqual(format_inr(Decimal("0.005")), "0.01")

    def test_amount_in_words(self):
        self.assertEqual(amount_in_words(Decimal("41050")), "Rupees Forty-One Thousand Fifty Only")
        self.assertEqual(amount_in_words(Decimal("125000.50")),
                         "Rupees One Lakh Twenty-Five Thousand and Fifty Paise Only")
        self.assertEqual(amount_in_words(Decimal("0")), "Rupees Zero Only")
        self.assertEqual(amount_in_words(Decimal("20000000")), "Rupees Two Crore Only")


# ---------------------------------------------------------------------------
# Salary structures
# ---------------------------------------------------------------------------
class SalaryStructureTests(PayrollTestCase):
    def test_totals(self):
        self.assertEqual(self.structure.total_allowances, Decimal("14850"))
        self.assertEqual(self.structure.gross_salary, Decimal("44850"))
        self.assertEqual(self.structure.fixed_deductions, Decimal("3800"))
        self.assertEqual(self.structure.expected_net, Decimal("41050"))

    def test_structure_for_month_uses_latest_started_by_month_end(self):
        raise_ = self.make_structure(self.employee, effective_from=D(15), basic_salary=Decimal("33000"))
        self.assertEqual(services.structure_for(self.employee, 2026, 1), self.structure)
        self.assertEqual(services.structure_for(self.employee, 2026, 2), raise_)  # started mid-February

    def test_inactive_and_future_structures_ignored(self):
        self.make_structure(self.employee, effective_from=D(1), basic_salary=Decimal("50000"), is_active=False)
        self.make_structure(self.employee, effective_from=D(1, 4), basic_salary=Decimal("60000"))
        self.assertEqual(services.structure_for(self.employee, 2026, 2), self.structure)
        self.assertEqual(services.current_structure(self.employee), self.structure)

    def test_no_structure_before_joining(self):
        newcomer = make_employee_record("Riya", "Shah", department=self.department, joining_date=D(2, 3))
        self.assertIsNone(services.structure_for(newcomer, 2026, 2))

    def test_unique_per_effective_date(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_structure(self.employee)

    def test_database_rejects_zero_basic(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_structure(self.employee, effective_from=D(1, 4), basic_salary=Decimal("0"))

    def test_database_rejects_negative_component(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_structure(self.employee, effective_from=D(1, 4), tax_deduction=Decimal("-1"))

    def test_hr_saves_structure(self):
        structure = SalaryStructure(employee=self.colleague, effective_from=D(1, 4), **STANDARD)
        services.save_structure(structure, acting_user=self.hr)
        self.assertEqual(structure.created_by, self.hr)

    def test_cannot_start_before_joining(self):
        structure = SalaryStructure(employee=self.colleague, effective_from=D(1, 12, 2024), **STANDARD)
        with self.assertRaisesMessage(services.PayrollError, "before the joining date"):
            services.save_structure(structure, acting_user=self.hr)

    def test_duplicate_date_reported_clearly(self):
        structure = SalaryStructure(employee=self.employee, effective_from=self.structure.effective_from, **STANDARD)
        with self.assertRaisesMessage(services.PayrollError, "already exists"):
            services.save_structure(structure, acting_user=self.hr)

    def test_deductions_cannot_exceed_gross(self):
        structure = SalaryStructure(employee=self.colleague, effective_from=D(1, 4),
                                    **{**STANDARD, "tax_deduction": Decimal("50000")})
        with self.assertRaisesMessage(services.PayrollError, "larger than basic salary"):
            services.save_structure(structure, acting_user=self.hr)

    def test_hr_cannot_change_own_salary(self):
        structure = SalaryStructure(employee=self.hr_employee, effective_from=D(1, 4), **STANDARD)
        with self.assertRaisesMessage(services.PayrollError, "your own salary"):
            services.save_structure(structure, acting_user=self.hr)

    def test_hr_cannot_change_other_hr_salary(self):
        structure = SalaryStructure(employee=self.hr_employee, effective_from=D(1, 4), **STANDARD)
        with self.assertRaisesMessage(services.PayrollError, "super admin"):
            services.save_structure(structure, acting_user=self.other_hr)

    def test_super_admin_can_change_hr_salary(self):
        structure = SalaryStructure(employee=self.hr_employee, effective_from=D(1, 4), **STANDARD)
        services.save_structure(structure, acting_user=self.admin)
        self.assertIsNotNone(structure.pk)

    def test_employee_cannot_save_structure(self):
        structure = SalaryStructure(employee=self.colleague, effective_from=D(1, 4), **STANDARD)
        with self.assertRaises(services.PayrollError):
            services.save_structure(structure, acting_user=self.employee.user)

    def test_structure_used_by_processed_payroll_is_locked(self):
        self.processed()
        self.structure.basic_salary = Decimal("99999")
        with self.assertRaisesMessage(services.PayrollError, "cannot be changed"):
            services.save_structure(self.structure, acting_user=self.hr)

    def test_structure_used_only_by_draft_can_be_edited(self):
        self.draft()
        self.structure.basic_salary = Decimal("31000")
        services.save_structure(self.structure, acting_user=self.hr)


# ---------------------------------------------------------------------------
# Calculation
# ---------------------------------------------------------------------------
class CalculationTests(PayrollTestCase):
    def test_full_month(self):
        figures = services.calculate(self.employee, self.structure, 2026, 2)
        self.assertEqual(figures["working_days"], 20)
        self.assertEqual(figures["employed_days"], 20)
        self.assertEqual(figures["paid_days"], Decimal("20"))
        self.assertEqual(figures["basic_salary"], Decimal("30000.00"))
        self.assertEqual(figures["total_allowances"], Decimal("14850.00"))
        self.assertEqual(figures["total_deductions"], Decimal("3800.00"))
        self.assertEqual(figures["net_salary"], Decimal("41050.00"))

    def test_net_formula_with_bonus(self):
        figures = services.calculate(self.employee, self.structure, 2026, 2, bonus=Decimal("5000"))
        self.assertEqual(figures["net_salary"],
                         figures["basic_salary"] + figures["total_allowances"] + figures["bonus"]
                         - figures["total_deductions"])
        self.assertEqual(figures["net_salary"], Decimal("46050.00"))
        self.assertIn(["Bonus", "5000.00"], figures["breakdown"]["earnings"])

    def test_working_days_in_january(self):
        self.assertEqual(services.calculate(self.employee, self.structure, 2026, 1)["working_days"], 22)

    def test_unpaid_leave_deduction(self):
        self.unpaid_leave(self.employee, D(9), D(10))  # Mon–Tue
        figures = services.calculate(self.employee, self.structure, 2026, 2)
        self.assertEqual(figures["unpaid_leave_days"], Decimal("2"))
        self.assertEqual(figures["paid_days"], Decimal("18"))
        self.assertEqual(figures["unpaid_leave_deduction"], Decimal("4485.00"))  # 44,850 ÷ 20 × 2
        self.assertEqual(figures["total_deductions"], Decimal("8285.00"))
        self.assertEqual(figures["net_salary"], Decimal("36565.00"))
        self.assertIn(["Unpaid leave (2 days)", "4485.00"], figures["breakdown"]["deductions"])

    def test_unpaid_leave_over_weekend_counts_working_days_only(self):
        self.unpaid_leave(self.employee, D(13), D(16))  # Fri–Mon
        self.assertEqual(services.calculate(self.employee, self.structure, 2026, 2)["unpaid_leave_days"], Decimal("2"))

    def test_unpaid_leave_spanning_months_only_counts_this_month(self):
        self.unpaid_leave(self.employee, D(26), D(3, 3))  # Thu 26 Feb – Tue 3 Mar
        self.assertEqual(services.calculate(self.employee, self.structure, 2026, 2)["unpaid_leave_days"], Decimal("2"))

    def test_paid_pending_and_rejected_leave_not_deducted(self):
        self.unpaid_leave(self.employee, D(9), D(9), leave_type=self.casual)
        self.unpaid_leave(self.employee, D(10), D(10), status=LeaveStatus.PENDING)
        self.unpaid_leave(self.employee, D(11), D(11), status=LeaveStatus.REJECTED)
        figures = services.calculate(self.employee, self.structure, 2026, 2)
        self.assertEqual(figures["unpaid_leave_days"], Decimal("0"))
        self.assertEqual(figures["net_salary"], Decimal("41050.00"))

    def test_unpaid_leave_deduction_can_be_switched_off(self):
        settings_row = SystemSetting.load()
        settings_row.deduct_unpaid_leave = False
        settings_row.save()
        self.unpaid_leave(self.employee, D(9), D(10))
        figures = services.calculate(self.employee, self.structure, 2026, 2)
        self.assertEqual(figures["unpaid_leave_days"], Decimal("2"))  # still shown
        self.assertEqual(figures["unpaid_leave_deduction"], Decimal("0"))
        self.assertEqual(figures["net_salary"], Decimal("41050.00"))

    def test_joined_mid_month_is_prorated(self):
        newcomer = make_employee_record("Riya", "Shah", department=self.department, joining_date=D(16))
        structure = self.make_structure(newcomer)
        figures = services.calculate(newcomer, structure, 2026, 2)
        self.assertEqual(figures["employed_days"], 10)
        self.assertEqual(figures["basic_salary"], Decimal("15000.00"))
        self.assertEqual(figures["total_allowances"], Decimal("7425.00"))
        self.assertEqual(figures["total_deductions"], Decimal("1900.00"))
        self.assertEqual(figures["net_salary"], Decimal("20525.00"))

    def test_left_mid_month_is_prorated(self):
        end_employment(self.employee, status=EmploymentStatus.RESIGNED, exit_date=D(13), acting_user=self.hr)
        self.employee.refresh_from_db()
        figures = services.calculate(self.employee, self.structure, 2026, 2)
        self.assertEqual(figures["employed_days"], 10)
        self.assertEqual(figures["net_salary"], Decimal("20525.00"))

    def test_no_working_days_employed(self):
        newcomer = make_employee_record("Riya", "Shah", department=self.department, joining_date=D(28))  # Saturday
        structure = self.make_structure(newcomer)
        with self.assertRaisesMessage(services.PayrollError, "no working days"):
            services.calculate(newcomer, structure, 2026, 2)

    def test_components_rounded_and_totals_add_up(self):
        newcomer = make_employee_record("Riya", "Shah", department=self.department, joining_date=D(18))  # 8 of 20
        structure = self.make_structure(newcomer, basic_salary=Decimal("33333.33"),
                                        house_rent_allowance=Decimal("13333.33"))
        figures = services.calculate(newcomer, structure, 2026, 2)
        self.assertEqual(figures["basic_salary"], Decimal("13333.33"))
        earnings = sum(Decimal(amount) for _, amount in figures["breakdown"]["earnings"])
        deductions = sum(Decimal(amount) for _, amount in figures["breakdown"]["deductions"])
        self.assertEqual(earnings - deductions, figures["net_salary"])
        self.assertEqual(figures["net_salary"].as_tuple().exponent, -2)

    def test_zero_components_left_off_breakdown(self):
        figures = services.calculate(self.employee, self.structure, 2026, 2)
        labels = [label for label, _ in figures["breakdown"]["earnings"] + figures["breakdown"]["deductions"]]
        self.assertNotIn("Other allowances", labels)
        self.assertNotIn("Tax deducted", labels)  # not entered, so not assumed

    def test_negative_net_rejected(self):
        structure = self.make_structure(self.colleague, effective_from=D(2),
                                        basic_salary=Decimal("10000"), house_rent_allowance=Decimal("0"),
                                        transport_allowance=Decimal("0"), medical_allowance=Decimal("0"),
                                        provident_fund=Decimal("0"), other_deductions=Decimal("9000"))
        self.unpaid_leave(self.colleague, D(9), D(13))  # 5 days = 2,500 more
        with self.assertRaisesMessage(services.PayrollError, "larger than the earnings"):
            services.calculate(self.colleague, structure, 2026, 2)

    def test_negative_bonus_rejected(self):
        with self.assertRaises(services.PayrollError):
            services.calculate(self.employee, self.structure, 2026, 2, bonus=Decimal("-1"))


# ---------------------------------------------------------------------------
# Running payroll
# ---------------------------------------------------------------------------
class RunPayrollTests(PayrollTestCase):
    def test_run_creates_drafts_for_everyone_with_a_structure(self):
        result = services.run_payroll(year=2026, month=2, acting_user=self.hr)
        self.assertEqual({p.employee for p in result["created"]}, {self.employee, self.colleague})
        self.assertEqual([(e, reason) for e, reason in result["skipped"]],
                         [(self.hr_employee, "no salary structure")])
        self.assertTrue(all(p.status == PayrollStatus.DRAFT for p in result["created"]))

    def test_snapshot_stored(self):
        payroll = self.draft()
        payroll.refresh_from_db()
        self.assertEqual(payroll.salary_structure, self.structure)
        self.assertEqual(payroll.net_salary, Decimal("41050.00"))
        self.assertEqual(payroll.breakdown["earnings"][0], ["Basic salary", "30000.00"])

    def test_second_run_skips_existing(self):
        services.run_payroll(year=2026, month=2, acting_user=self.hr)
        result = services.run_payroll(year=2026, month=2, acting_user=self.hr)
        self.assertEqual(result["created"], [])
        self.assertIn((self.employee, "already draft for this month"), result["skipped"])
        self.assertEqual(Payroll.objects.filter(year=2026, month=2).count(), 2)

    def test_department_filter(self):
        other = make_department("Finance", "FIN", ("Accountant",))
        accountant = make_employee_record("Meera", "Iyer", department=other, joining_date=D(6, 1, 2025))
        self.make_structure(accountant)
        result = services.run_payroll(year=2026, month=2, acting_user=self.hr, department=other)
        self.assertEqual([p.employee for p in result["created"]], [accountant])

    def test_excludes_people_not_employed_in_month(self):
        make_employee_record("Riya", "Shah", department=self.department, joining_date=D(2, 3))
        end_employment(self.colleague, status=EmploymentStatus.RESIGNED, exit_date=D(30, 1), acting_user=self.hr)
        employees = set(services.employees_for_month(2026, 2))
        self.assertEqual(employees, {self.employee, self.hr_employee})

    def test_includes_person_who_left_during_month(self):
        end_employment(self.colleague, status=EmploymentStatus.RESIGNED, exit_date=D(13), acting_user=self.hr)
        self.assertIn(self.colleague, services.employees_for_month(2026, 2))

    def test_current_month_allowed_future_month_rejected(self):
        services.run_payroll(year=2026, month=3, acting_user=self.hr, employee=self.employee)
        with self.assertRaisesMessage(services.PayrollError, "future month"):
            services.run_payroll(year=2026, month=4, acting_user=self.hr)

    def test_employee_cannot_run_payroll(self):
        with self.assertRaises(services.PayrollError):
            services.run_payroll(year=2026, month=2, acting_user=self.employee.user)

    def test_one_payroll_per_employee_per_month_in_database(self):
        payroll = self.draft()
        payroll.pk = None
        with self.assertRaises(IntegrityError), transaction.atomic():
            payroll.save()

    def test_database_rejects_invalid_month(self):
        payroll = self.draft()
        payroll.month = 13
        with self.assertRaises(IntegrityError), transaction.atomic():
            payroll.save()

    def test_database_rejects_negative_net(self):
        payroll = self.draft()
        payroll.net_salary = Decimal("-1")
        with self.assertRaises(IntegrityError), transaction.atomic():
            payroll.save()

    def test_month_summary(self):
        services.run_payroll(year=2026, month=2, acting_user=self.hr)
        summary = services.month_summary(2026, 2)
        self.assertEqual(summary["count"], 2)
        self.assertEqual(summary["eligible"], 3)
        self.assertEqual(summary["by_status"], {"DRAFT": 2, "PROCESSED": 0, "PAID": 0})
        self.assertEqual(summary["net"], Decimal("41050.00") + Decimal("51050.00"))

    def test_month_summary_empty(self):
        summary = services.month_summary(2026, 1)
        self.assertEqual(summary["count"], 0)
        self.assertEqual(summary["net"], Decimal("0"))


# ---------------------------------------------------------------------------
# Draft → processed → paid
# ---------------------------------------------------------------------------
class LifecycleTests(PayrollTestCase):
    def test_update_draft_bonus_recalculates(self):
        payroll = services.update_draft(self.draft(), bonus=Decimal("2500"), remarks="Spot award", acting_user=self.hr)
        self.assertEqual(payroll.net_salary, Decimal("43550.00"))
        self.assertEqual(payroll.remarks, "Spot award")

    def test_hr_cannot_set_own_bonus(self):
        self.make_structure(self.hr_employee)
        payroll = self.draft(self.hr_employee)
        with self.assertRaisesMessage(services.PayrollError, "your own salary or bonus"):
            services.update_draft(payroll, bonus=Decimal("5000"), remarks="", acting_user=self.hr)
        services.update_draft(payroll, bonus=Decimal("5000"), remarks="", acting_user=self.admin)

    def test_recalculate_picks_up_new_leave(self):
        payroll = self.draft()
        self.unpaid_leave(self.employee, D(9), D(9))
        payroll = services.recalculate(payroll, acting_user=self.hr)
        self.assertEqual(payroll.unpaid_leave_days, Decimal("1"))

    def test_tests_never_write_to_real_media_folder(self):
        self.assertIn("hr-portal-test-media-", str(settings.MEDIA_ROOT))

    def test_process_issues_payslip(self):
        payroll = self.processed()
        self.assertEqual(payroll.status, PayrollStatus.PROCESSED)
        self.assertEqual(payroll.processed_by, self.hr)
        self.assertEqual(payroll.processed_at, NOW)
        slip = Payslip.objects.get(payroll=payroll)
        self.assertEqual(slip.payslip_number, f"PS-2026-02-{self.employee.employee_id}")
        self.assertTrue(slip.pdf_file.name.startswith("payslips/2026/02/"))
        with slip.pdf_file.open("rb") as handle:
            self.assertEqual(handle.read(5), b"%PDF-")

    def test_process_recalculates_with_latest_data(self):
        payroll = self.draft()
        self.unpaid_leave(self.employee, D(9), D(10))
        payroll = services.process_payroll(payroll, acting_user=self.hr)
        self.assertEqual(payroll.net_salary, Decimal("36565.00"))

    def test_processed_figures_do_not_change_with_later_salary(self):
        payroll = self.processed()
        self.make_structure(self.employee, effective_from=D(1), basic_salary=Decimal("90000"))
        payroll.refresh_from_db()
        self.assertEqual(payroll.net_salary, Decimal("41050.00"))
        self.assertEqual(payroll.salary_structure, self.structure)

    def test_processed_cannot_be_edited_recalculated_or_deleted(self):
        payroll = self.processed()
        for action in (
            lambda: services.update_draft(payroll, bonus=1, remarks="", acting_user=self.hr),
            lambda: services.recalculate(payroll, acting_user=self.hr),
            lambda: services.delete_draft(payroll, acting_user=self.hr),
            lambda: services.process_payroll(payroll, acting_user=self.hr),
        ):
            with self.assertRaisesMessage(services.PayrollError, "already processed"):
                action()

    def test_delete_draft(self):
        payroll = self.draft()
        services.delete_draft(payroll, acting_user=self.hr)
        self.assertFalse(Payroll.objects.filter(pk=payroll.pk).exists())

    def test_process_month(self):
        services.run_payroll(year=2026, month=2, acting_user=self.hr)
        processed, errors = services.process_month(year=2026, month=2, acting_user=self.hr)
        self.assertEqual(len(processed), 2)
        self.assertEqual(errors, [])
        self.assertEqual(Payslip.objects.count(), 2)

    def test_process_month_reports_failures_and_continues(self):
        services.run_payroll(year=2026, month=2, acting_user=self.hr)
        SalaryStructure.objects.filter(employee=self.colleague).update(is_active=False)
        processed, errors = services.process_month(year=2026, month=2, acting_user=self.hr)
        self.assertEqual([p.employee for p in processed], [self.employee])
        self.assertEqual(errors[0][0], self.colleague)
        self.assertIn("no longer has a salary structure", errors[0][1])

    def test_mark_paid(self):
        payroll = self.processed()
        services.mark_paid([payroll], paid_on=D(28), acting_user=self.hr)
        payroll.refresh_from_db()
        self.assertEqual(payroll.status, PayrollStatus.PAID)
        self.assertEqual(payroll.paid_on, D(28))

    def test_mark_paid_rejects_future_and_early_dates(self):
        payroll = self.processed()
        with self.assertRaisesMessage(services.PayrollError, "future"):
            services.mark_paid([payroll], paid_on=D(12, 3), acting_user=self.hr)
        with self.assertRaisesMessage(services.PayrollError, "before the payroll month"):
            services.mark_paid([payroll], paid_on=D(31, 1), acting_user=self.hr)

    def test_draft_cannot_be_marked_paid(self):
        with self.assertRaisesMessage(services.PayrollError, "only processed payroll"):
            services.mark_paid([self.draft()], paid_on=D(28), acting_user=self.hr)

    def test_mark_paid_is_all_or_nothing(self):
        done = self.processed()
        draft = self.draft(self.colleague)
        with self.assertRaises(services.PayrollError):
            services.mark_paid([done, draft], paid_on=D(28), acting_user=self.hr)
        done.refresh_from_db()
        self.assertEqual(done.status, PayrollStatus.PROCESSED)

    def test_revert_withdraws_payslip(self):
        payroll = self.processed()
        path = payroll.payslip.pdf_file.path
        with self.captureOnCommitCallbacks(execute=True):
            payroll = services.revert_to_draft(payroll, acting_user=self.hr, reason="Wrong bonus")
        self.assertEqual(payroll.status, PayrollStatus.DRAFT)
        self.assertIsNone(payroll.processed_at)
        self.assertFalse(Payslip.objects.filter(payroll=payroll).exists())
        self.assertFalse(__import__("os").path.exists(path))
        self.assertEqual(payroll.remarks, "Reopened: Wrong bonus")

    def test_revert_needs_reason(self):
        with self.assertRaisesMessage(services.PayrollError, "reason"):
            services.revert_to_draft(self.processed(), acting_user=self.hr, reason=" ")

    def test_paid_cannot_be_reverted(self):
        payroll = self.processed()
        services.mark_paid([payroll], paid_on=D(28), acting_user=self.hr)
        with self.assertRaisesMessage(services.PayrollError, "Paid payroll cannot be reopened"):
            services.revert_to_draft(payroll, acting_user=self.hr, reason="Oops")

    def test_reprocess_after_revert_keeps_number(self):
        payroll = self.processed()
        services.revert_to_draft(payroll, acting_user=self.hr, reason="Fix")
        payroll = services.process_payroll(payroll, acting_user=self.hr)
        self.assertEqual(payroll.payslip.payslip_number, f"PS-2026-02-{self.employee.employee_id}")

    def test_regenerate_replaces_file(self):
        payroll = self.processed()
        old_path = payroll.payslip.pdf_file.path
        with self.captureOnCommitCallbacks(execute=True):
            slip = services.regenerate_payslip(payroll, acting_user=self.hr)
        self.assertNotEqual(slip.pdf_file.path, old_path)
        self.assertFalse(__import__("os").path.exists(old_path))
        self.assertEqual(Payslip.objects.filter(payroll=payroll).count(), 1)

    def test_regenerate_requires_issued(self):
        with self.assertRaises(services.PayrollError):
            services.regenerate_payslip(self.draft(), acting_user=self.hr)


# ---------------------------------------------------------------------------
# Views and access control
# ---------------------------------------------------------------------------
class AccessTests(PayrollTestCase):
    def test_anonymous_redirected_to_login(self):
        for url in (reverse("payroll:list"), reverse("payroll:my"), reverse("payroll:salaries")):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertIn(reverse("accounts:login"), response["Location"])

    def test_employee_forbidden_on_hr_pages(self):
        self.login(self.employee.user)
        payroll = self.draft()
        for url in (reverse("payroll:list"), reverse("payroll:salaries"),
                    reverse("payroll:salary_history", args=[self.employee.pk]),
                    reverse("payroll:salary_create", args=[self.employee.pk])):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        for url in (reverse("payroll:run"), reverse("payroll:process", args=[payroll.pk]),
                    reverse("payroll:mark_month_paid")):
            self.assertEqual(self.client.post(url, {"period": "2026-02"}).status_code, 403, url)

    def test_employee_downloads_own_payslip(self):
        payroll = self.processed()
        self.login(self.employee.user)
        response = self.client.get(reverse("payroll:payslip", args=[payroll.pk]) + "?download=1")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertIn(f"PS-2026-02-{self.employee.employee_id}.pdf", response["Content-Disposition"])
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertTrue(b"".join(response.streaming_content).startswith(b"%PDF-"))

    def test_employee_cannot_see_colleague_payslip(self):
        payroll = self.processed(self.colleague)
        self.login(self.employee.user)
        self.assertEqual(self.client.get(reverse("payroll:payslip", args=[payroll.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("payroll:detail", args=[payroll.pk])).status_code, 404)

    def test_employee_cannot_see_own_draft(self):
        payroll = self.draft()
        self.login(self.employee.user)
        self.assertEqual(self.client.get(reverse("payroll:detail", args=[payroll.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("payroll:payslip", args=[payroll.pk])).status_code, 404)

    def test_my_payslips_lists_only_own_issued(self):
        mine = self.processed()
        self.processed(self.colleague)
        self.draft(month=1)
        self.login(self.employee.user)
        response = self.client.get(reverse("payroll:my"))
        self.assertEqual(list(response.context["payrolls"]), [mine])
        self.assertContains(response, "₹41,050.00")

    def test_my_payslips_without_employee_record(self):
        self.login(self.other_hr)
        response = self.client.get(reverse("payroll:my"))
        self.assertContains(response, "do not have an employee record")

    def test_hr_views_detail_and_payslip(self):
        payroll = self.processed(self.colleague)
        self.login(self.hr)
        self.assertContains(self.client.get(reverse("payroll:detail", args=[payroll.pk])), "Mark as paid")
        response = self.client.get(reverse("payroll:payslip", args=[payroll.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn("inline", response["Content-Disposition"])

    def test_missing_pdf_file_gives_404(self):
        payroll = self.processed()
        payroll.payslip.pdf_file.storage.delete(payroll.payslip.pdf_file.name)
        self.login(self.employee.user)
        self.assertEqual(self.client.get(reverse("payroll:payslip", args=[payroll.pk])).status_code, 404)

    def test_get_not_allowed_on_actions(self):
        self.login(self.hr)
        payroll = self.draft()
        self.assertEqual(self.client.get(reverse("payroll:process", args=[payroll.pk])).status_code, 405)


class HRViewTests(PayrollTestCase):
    def setUp(self):
        super().setUp()
        self.login(self.hr)

    def test_list_defaults_to_previous_month(self):
        response = self.client.get(reverse("payroll:list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Payroll · February 2026")
        self.assertEqual(response.context["next_period"], "2026-03")

    def test_run_view(self):
        response = self.client.post(reverse("payroll:run"), {"period": "2026-02"}, follow=True)
        self.assertRedirects(response, reverse("payroll:list") + "?month=2026-02")
        self.assertContains(response, "2 draft payroll records calculated")
        self.assertContains(response, "Skipped 1")
        self.assertEqual(Payroll.objects.filter(status=PayrollStatus.DRAFT).count(), 2)

    def test_run_view_future_month(self):
        response = self.client.post(reverse("payroll:run"), {"period": "2026-05"}, follow=True)
        self.assertContains(response, "future month")

    def test_list_filters(self):
        services.run_payroll(year=2026, month=2, acting_user=self.hr)
        response = self.client.get(reverse("payroll:list"), {"month": "2026-02", "q": "Kabir"})
        self.assertEqual([p.employee for p in response.context["payrolls"]], [self.colleague])

    def test_process_and_pay_month_views(self):
        services.run_payroll(year=2026, month=2, acting_user=self.hr)
        self.client.post(reverse("payroll:process_month"), {"month": "2026-02"})
        self.assertEqual(Payroll.objects.filter(status=PayrollStatus.PROCESSED).count(), 2)
        self.client.post(reverse("payroll:mark_month_paid"), {"month": "2026-02", "paid_on": "2026-03-02"})
        self.assertEqual(Payroll.objects.filter(status=PayrollStatus.PAID, paid_on=D(2, 3)).count(), 2)

    def test_update_draft_view(self):
        payroll = self.draft()
        self.client.post(reverse("payroll:update_draft", args=[payroll.pk]), {"bonus": "1000", "remarks": "Award"})
        payroll.refresh_from_db()
        self.assertEqual(payroll.net_salary, Decimal("42050.00"))

    def test_update_draft_view_rejects_negative_bonus(self):
        payroll = self.draft()
        response = self.client.post(reverse("payroll:update_draft", args=[payroll.pk]),
                                    {"bonus": "-5", "remarks": ""}, follow=True)
        self.assertContains(response, "greater than or equal to 0")

    def test_revert_view_without_reason_shows_error(self):
        payroll = self.processed()
        response = self.client.post(reverse("payroll:revert", args=[payroll.pk]), {"reason": ""}, follow=True)
        self.assertContains(response, "give a reason")

    def test_delete_view_redirects_to_month(self):
        payroll = self.draft()
        response = self.client.post(reverse("payroll:delete", args=[payroll.pk]))
        self.assertRedirects(response, reverse("payroll:list") + "?month=2026-02")

    def test_salary_list_shows_missing(self):
        response = self.client.get(reverse("payroll:salaries"), {"missing": "1"})
        self.assertEqual([e for e, _ in response.context["rows"]], [self.hr_employee])

    def test_salary_create_view_prefills_previous_figures(self):
        response = self.client.get(reverse("payroll:salary_create", args=[self.employee.pk]))
        self.assertEqual(response.context["form"].initial["basic_salary"], Decimal("30000.00"))

    def test_salary_create_view(self):
        data = {"effective_from": "2026-04-01", "basic_salary": "35000", "house_rent_allowance": "14000",
                "transport_allowance": "1600", "medical_allowance": "1250", "other_allowances": "0",
                "provident_fund": "0", "tax_deduction": "0", "other_deductions": "0", "is_active": "on",
                "remarks": "Annual revision"}
        response = self.client.post(reverse("payroll:salary_create", args=[self.employee.pk]), data)
        self.assertRedirects(response, reverse("payroll:salary_history", args=[self.employee.pk]))
        self.assertTrue(SalaryStructure.objects.filter(employee=self.employee, basic_salary=35000).exists())

    def test_salary_form_shows_service_error(self):
        data = {"effective_from": "2026-04-01", "basic_salary": "35000", "house_rent_allowance": "0",
                "transport_allowance": "0", "medical_allowance": "0", "other_allowances": "0",
                "provident_fund": "0", "tax_deduction": "0", "other_deductions": "0", "is_active": "on"}
        response = self.client.post(reverse("payroll:salary_create", args=[self.hr_employee.pk]), data)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "your own salary")

    def test_salary_history_marks_locked_structure(self):
        self.processed()
        response = self.client.get(reverse("payroll:salary_history", args=[self.employee.pk]))
        self.assertContains(response, "Locked")

    def test_hr_dashboard_shows_payroll_card(self):
        self.processed()
        response = self.client.get(reverse("dashboard:hr"))
        self.assertContains(response, "Payroll · February 2026")
        self.assertContains(response, "1 processed")

    def test_employee_dashboard_shows_latest_payslip(self):
        self.processed()
        self.client.logout()
        self.login(self.employee.user)
        response = self.client.get(reverse("dashboard:employee"))
        self.assertContains(response, "Latest payslip · February 2026")
