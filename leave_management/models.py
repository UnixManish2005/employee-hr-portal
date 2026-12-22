"""Leave types, yearly balances and leave applications."""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import F, Q

from core.models import TimeStampedModel


class LeaveType(TimeStampedModel):
    """Casual, Sick, Earned, Unpaid… configured by HR."""

    name = models.CharField(max_length=50, unique=True)
    code = models.CharField(max_length=5, unique=True, help_text="Short code, e.g. CL. Stored in capitals.")
    annual_allocation = models.DecimalField(
        max_digits=4, decimal_places=1, default=Decimal("0"),
        validators=[MinValueValidator(Decimal("0"))],
        help_text="Days per calendar year. New joiners get a pro-rated share. Use 0 for unpaid leave.",
    )
    is_paid = models.BooleanField(
        default=True,
        help_text="Paid leave is limited by the balance. Unpaid leave has no balance and is deducted in payroll.",
    )
    is_active = models.BooleanField(default=True, help_text="Inactive types cannot be chosen for new requests.")
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=Q(annual_allocation__gte=0), name="leavetype_allocation_not_negative"),
        ]

    def __str__(self):
        return f"{self.name} ({self.code})"


class LeaveBalance(TimeStampedModel):
    """Days allocated to and used by one employee, for one paid leave type, in one calendar year."""

    employee = models.ForeignKey("employees.Employee", on_delete=models.CASCADE, related_name="leave_balances")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, related_name="balances")
    year = models.PositiveSmallIntegerField()
    allocated_days = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal("0"))
    used_days = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal("0"))

    class Meta:
        ordering = ["-year", "leave_type__name"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "leave_type", "year"], name="one_balance_per_type_per_year"),
            models.CheckConstraint(condition=Q(allocated_days__gte=0), name="balance_allocated_not_negative"),
            models.CheckConstraint(condition=Q(used_days__gte=0), name="balance_used_not_negative"),
            models.CheckConstraint(condition=Q(used_days__lte=F("allocated_days")), name="balance_used_within_allocation"),
        ]

    def __str__(self):
        return f"{self.employee} · {self.leave_type.code} {self.year}: {self.used_days}/{self.allocated_days}"

    @property
    def remaining_days(self):
        return self.allocated_days - self.used_days


class LeaveStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    APPROVED = "APPROVED", "Approved"
    REJECTED = "REJECTED", "Rejected"
    CANCELLED = "CANCELLED", "Cancelled"


# Requests in these states hold their dates: a new request may not overlap them.
ACTIVE_STATUSES = (LeaveStatus.PENDING, LeaveStatus.APPROVED)
STATUS_BADGES = {
    LeaveStatus.PENDING: "warning",
    LeaveStatus.APPROVED: "success",
    LeaveStatus.REJECTED: "danger",
    LeaveStatus.CANCELLED: "secondary",
}


class LeaveApplicationQuerySet(models.QuerySet):
    def with_related(self):
        return self.select_related(
            "employee__user", "employee__department", "employee__designation", "leave_type", "reviewed_by",
        )

    def overlapping(self, start, end):
        """Requests whose dates touch the range start..end (both included)."""
        return self.filter(start_date__lte=end, end_date__gte=start)


class LeaveApplication(TimeStampedModel):
    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="leave_applications")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, related_name="applications")
    start_date = models.DateField()
    end_date = models.DateField()
    total_days = models.DecimalField(max_digits=4, decimal_places=1, help_text="Working days only.")
    reason = models.TextField()
    status = models.CharField(max_length=10, choices=LeaveStatus.choices, default=LeaveStatus.PENDING, db_index=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="leave_reviews",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_remarks = models.CharField(max_length=255, blank=True)

    objects = LeaveApplicationQuerySet.as_manager()

    class Meta:
        ordering = ["-start_date", "-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(end_date__gte=F("start_date")), name="leave_end_not_before_start"),
            models.CheckConstraint(condition=Q(total_days__gt=0), name="leave_total_days_positive"),
        ]
        indexes = [
            models.Index(fields=["employee", "status"], name="leave_employee_status_idx"),
            models.Index(fields=["status", "start_date"], name="leave_status_start_idx"),
        ]

    def __str__(self):
        dates = f"{self.start_date:%d %b}–{self.end_date:%d %b %Y}"
        return f"{self.employee} · {self.leave_type.code} {dates} ({self.get_status_display()})"

    @property
    def badge(self):
        return STATUS_BADGES.get(self.status, "secondary")

    @property
    def is_pending(self):
        return self.status == LeaveStatus.PENDING

    @property
    def date_range_display(self):
        if self.start_date == self.end_date:
            return f"{self.start_date:%d %b %Y}"
        if self.start_date.year == self.end_date.year:
            return f"{self.start_date:%d %b} – {self.end_date:%d %b %Y}"
        return f"{self.start_date:%d %b %Y} – {self.end_date:%d %b %Y}"
