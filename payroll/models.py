"""Salary structures (dated history), monthly payroll records and issued payslips."""
import uuid
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q

from core.models import TimeStampedModel

MONEY = {"max_digits": 12, "decimal_places": 2}
ZERO = Decimal("0.00")


def _money_field(**extra):
    return models.DecimalField(**MONEY, default=ZERO, validators=[MinValueValidator(ZERO)], **extra)


class SalaryStructureQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)

    def effective_on(self, day):
        """Active structures that had started by `day`, newest first."""
        return self.active().filter(effective_from__lte=day).order_by("-effective_from")


class SalaryStructure(TimeStampedModel):
    """
    Monthly pay for one employee from `effective_from` onwards. A pay change is
    a new row; older rows stay as salary history.

    PF, tax and other deductions are optional fixed amounts entered by HR. The
    portal does not assume any statutory rule or rate.
    """

    ALLOWANCE_FIELDS = ("house_rent_allowance", "transport_allowance", "medical_allowance", "other_allowances")
    DEDUCTION_FIELDS = ("provident_fund", "tax_deduction", "other_deductions")

    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="salary_structures")
    basic_salary = models.DecimalField(**MONEY, validators=[MinValueValidator(Decimal("0.01"))])
    house_rent_allowance = _money_field(verbose_name="house rent allowance (HRA)")
    transport_allowance = _money_field()
    medical_allowance = _money_field()
    other_allowances = _money_field()
    provident_fund = _money_field(
        verbose_name="provident fund (PF)", help_text="Optional. Enter the amount if your organisation deducts it.",
    )
    tax_deduction = _money_field(help_text="Optional. Enter the amount if tax is deducted at source.")
    other_deductions = _money_field()
    effective_from = models.DateField()
    is_active = models.BooleanField(default=True, help_text="Inactive structures are ignored by payroll.")
    remarks = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )

    objects = SalaryStructureQuerySet.as_manager()

    class Meta:
        ordering = ["-effective_from"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "effective_from"], name="one_structure_per_employee_per_date"),
            models.CheckConstraint(condition=Q(basic_salary__gt=0), name="structure_basic_positive"),
            models.CheckConstraint(
                condition=Q(house_rent_allowance__gte=0, transport_allowance__gte=0, medical_allowance__gte=0,
                            other_allowances__gte=0, provident_fund__gte=0, tax_deduction__gte=0,
                            other_deductions__gte=0),
                name="structure_amounts_not_negative",
            ),
        ]

    def __str__(self):
        return f"{self.employee} from {self.effective_from:%d %b %Y}"

    @property
    def total_allowances(self):
        return sum((getattr(self, f) for f in self.ALLOWANCE_FIELDS), ZERO)

    @property
    def fixed_deductions(self):
        return sum((getattr(self, f) for f in self.DEDUCTION_FIELDS), ZERO)

    @property
    def gross_salary(self):
        return self.basic_salary + self.total_allowances

    @property
    def expected_net(self):
        """Net pay for a full month with no unpaid leave and no bonus."""
        return self.gross_salary - self.fixed_deductions


class PayrollStatus(models.TextChoices):
    DRAFT = "DRAFT", "Draft"
    PROCESSED = "PROCESSED", "Processed"
    PAID = "PAID", "Paid"


STATUS_BADGES = {PayrollStatus.DRAFT: "secondary", PayrollStatus.PROCESSED: "info", PayrollStatus.PAID: "success"}
ISSUED_STATUSES = (PayrollStatus.PROCESSED, PayrollStatus.PAID)  # visible to the employee, with a payslip


class PayrollQuerySet(models.QuerySet):
    def with_related(self):
        return self.select_related(
            "employee__user", "employee__department", "employee__designation", "processed_by", "payslip",
        )

    def issued(self):
        return self.filter(status__in=ISSUED_STATUSES)


class Payroll(TimeStampedModel):
    """
    One employee's pay for one month. Every amount is stored (a snapshot), so a
    later salary change never alters history. Net = basic + allowances + bonus − deductions.
    """

    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="payrolls")
    salary_structure = models.ForeignKey(SalaryStructure, on_delete=models.PROTECT, related_name="payrolls")
    month = models.PositiveSmallIntegerField()
    year = models.PositiveSmallIntegerField()

    working_days = models.PositiveSmallIntegerField(help_text="Weekdays in the month.")
    employed_days = models.PositiveSmallIntegerField(help_text="Working days within the employment period.")
    unpaid_leave_days = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal("0"))
    paid_days = models.DecimalField(max_digits=4, decimal_places=1, help_text="Employed days − unpaid leave days.")

    basic_salary = models.DecimalField(**MONEY)
    total_allowances = models.DecimalField(**MONEY)
    bonus = models.DecimalField(**MONEY, default=ZERO)
    unpaid_leave_deduction = models.DecimalField(**MONEY, default=ZERO)
    total_deductions = models.DecimalField(**MONEY)
    net_salary = models.DecimalField(**MONEY)
    breakdown = models.JSONField(default=dict, help_text="Component amounts used, for the payslip.")

    status = models.CharField(max_length=10, choices=PayrollStatus.choices, default=PayrollStatus.DRAFT, db_index=True)
    processed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    processed_at = models.DateTimeField(null=True, blank=True)
    paid_on = models.DateField(null=True, blank=True)
    remarks = models.CharField(max_length=255, blank=True)

    objects = PayrollQuerySet.as_manager()

    class Meta:
        ordering = ["-year", "-month", "employee__employee_id"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "year", "month"], name="one_payroll_per_employee_per_month"),
            models.CheckConstraint(condition=Q(month__gte=1, month__lte=12), name="payroll_month_valid"),
            models.CheckConstraint(condition=Q(net_salary__gte=0), name="payroll_net_not_negative"),
            models.CheckConstraint(condition=Q(bonus__gte=0), name="payroll_bonus_not_negative"),
            models.CheckConstraint(condition=Q(paid_days__gte=0), name="payroll_paid_days_not_negative"),
        ]
        indexes = [models.Index(fields=["year", "month", "status"], name="payroll_period_status_idx")]

    def __str__(self):
        return f"{self.employee} · {self.period_label} ({self.get_status_display()})"

    @property
    def period_label(self):
        import calendar

        return f"{calendar.month_name[self.month]} {self.year}"

    @property
    def period_value(self):
        return f"{self.year:04d}-{self.month:02d}"

    @property
    def gross_earnings(self):
        return self.basic_salary + self.total_allowances + self.bonus

    @property
    def breakdown_rows(self):
        """Earnings and deductions side by side: [(label, amount, label, amount), ...] padded with blanks."""
        earnings = self.breakdown.get("earnings", [])
        deductions = self.breakdown.get("deductions", [])
        rows = []
        for index in range(max(len(earnings), len(deductions), 1)):
            e = earnings[index] if index < len(earnings) else ("", "")
            d = deductions[index] if index < len(deductions) else ("", "")
            rows.append((e[0], e[1], d[0], d[1]))
        return rows

    @property
    def badge(self):
        return STATUS_BADGES.get(self.status, "secondary")

    @property
    def is_draft(self):
        return self.status == PayrollStatus.DRAFT

    @property
    def is_issued(self):
        return self.status in ISSUED_STATUSES

    @property
    def is_prorated(self):
        return self.employed_days < self.working_days


def payslip_path(instance, filename):
    payroll = instance.payroll
    return f"payslips/{payroll.year}/{payroll.month:02d}/{uuid.uuid4().hex}.pdf"


class Payslip(models.Model):
    """The issued PDF. Kept apart from Payroll so the PDF can be regenerated without touching the figures."""

    payroll = models.OneToOneField(Payroll, on_delete=models.CASCADE, related_name="payslip")
    payslip_number = models.CharField(max_length=30, unique=True)
    pdf_file = models.FileField(upload_to=payslip_path, max_length=255)
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    generated_at = models.DateTimeField()

    def __str__(self):
        return self.payslip_number

    @property
    def download_name(self):
        return f"{self.payslip_number}.pdf"
