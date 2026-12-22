"""
Employee records.

Name and email live on the linked User (accounts.User), so they are stored once.
Salary information lives in payroll.SalaryStructure (Phase 6), which keeps a
history of salary changes and can be restricted separately.
"""
import uuid
from pathlib import Path

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from core.models import TimeStampedModel
from core.validators import phone_validator, validate_image_file


class Gender(models.TextChoices):
    MALE = "MALE", "Male"
    FEMALE = "FEMALE", "Female"
    OTHER = "OTHER", "Other"
    PREFER_NOT = "PREFER_NOT", "Prefer not to say"


class EmploymentType(models.TextChoices):
    FULL_TIME = "FULL_TIME", "Full-time"
    PART_TIME = "PART_TIME", "Part-time"
    CONTRACT = "CONTRACT", "Contract"
    INTERN = "INTERN", "Intern"


class EmploymentStatus(models.TextChoices):
    ACTIVE = "ACTIVE", "Active"
    ON_NOTICE = "ON_NOTICE", "On notice"
    RESIGNED = "RESIGNED", "Resigned"
    TERMINATED = "TERMINATED", "Terminated"


# Still working for the company (can log in, appear in attendance and payroll)
CURRENT_STATUSES = (EmploymentStatus.ACTIVE, EmploymentStatus.ON_NOTICE)
# Left the company (record kept for history; login disabled)
EXITED_STATUSES = (EmploymentStatus.RESIGNED, EmploymentStatus.TERMINATED)


def employee_photo_path(instance, filename):
    """Random file names: the original name is never trusted or exposed."""
    extension = Path(filename).suffix.lower() or ".jpg"
    return f"profiles/{uuid.uuid4().hex}{extension}"


class EmployeeQuerySet(models.QuerySet):
    def current(self):
        return self.filter(employment_status__in=CURRENT_STATUSES)

    def with_related(self):
        return self.select_related("user", "department", "designation", "reporting_manager__user")


class Employee(TimeStampedModel):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="employee",
    )
    employee_id = models.CharField(max_length=20, unique=True, editable=False)

    # Personal and contact details
    phone = models.CharField(max_length=16, validators=[phone_validator])
    address = models.TextField(blank=True)
    date_of_birth = models.DateField()
    gender = models.CharField(max_length=10, choices=Gender.choices)
    emergency_contact_name = models.CharField(max_length=100, blank=True)
    emergency_contact_phone = models.CharField(max_length=16, blank=True, validators=[phone_validator])
    profile_image = models.ImageField(
        upload_to=employee_photo_path, blank=True, validators=[validate_image_file],
    )

    # Job details
    department = models.ForeignKey("departments.Department", on_delete=models.PROTECT, related_name="employees")
    designation = models.ForeignKey("departments.Designation", on_delete=models.PROTECT, related_name="employees")
    reporting_manager = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="direct_reports",
    )
    joining_date = models.DateField(db_index=True)
    employment_type = models.CharField(
        max_length=20, choices=EmploymentType.choices, default=EmploymentType.FULL_TIME,
    )
    employment_status = models.CharField(
        max_length=20, choices=EmploymentStatus.choices, default=EmploymentStatus.ACTIVE, db_index=True,
    )
    exit_date = models.DateField(null=True, blank=True, help_text="Last working day.")

    objects = EmployeeQuerySet.as_manager()

    class Meta:
        ordering = ["employee_id"]
        indexes = [
            models.Index(fields=["department", "employment_status"], name="emp_dept_status_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(exit_date__isnull=True) | Q(exit_date__gte=F("joining_date")),
                name="employee_exit_after_joining",
            ),
            # "Not their own manager" is checked in forms/services: MySQL does not
            # allow CHECK constraints on an AUTO_INCREMENT column such as id.
        ]

    def __str__(self):
        return f"{self.employee_id} · {self.full_name}"

    # Convenience accessors so templates do not reach into user everywhere
    @property
    def full_name(self):
        return self.user.get_full_name() or self.user.username

    @property
    def email(self):
        return self.user.email

    @property
    def is_current(self):
        return self.employment_status in CURRENT_STATUSES

    @property
    def tenure(self):
        """Time with the company, e.g. '2 yrs 3 mos', up to today or the exit date."""
        from django.utils import timezone

        end = self.exit_date or timezone.localdate()
        if end < self.joining_date:
            return "Starts " + self.joining_date.strftime("%d %b %Y")
        months = (end.year - self.joining_date.year) * 12 + (end.month - self.joining_date.month)
        if end.day < self.joining_date.day:
            months -= 1
        years, months = divmod(months, 12)
        parts = []
        if years:
            parts.append(f"{years} yr{'s' if years != 1 else ''}")
        if months:
            parts.append(f"{months} mo{'s' if months != 1 else ''}")
        return " ".join(parts) or "Less than a month"

    @property
    def status_badge(self):
        return {
            EmploymentStatus.ACTIVE: "success",
            EmploymentStatus.ON_NOTICE: "warning",
            EmploymentStatus.RESIGNED: "secondary",
            EmploymentStatus.TERMINATED: "danger",
        }.get(self.employment_status, "secondary")
