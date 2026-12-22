"""Departments and the designations (job titles) that belong to them."""
from django.db import models

from core.models import TimeStampedModel


class DepartmentQuerySet(models.QuerySet):
    def active(self):
        return self.filter(is_active=True)

    def with_headcount(self):
        """Annotate active-employee and designation counts (one query, no N+1)."""
        from employees.models import CURRENT_STATUSES

        return self.annotate(
            headcount=models.Count(
                "employees",
                filter=models.Q(employees__employment_status__in=CURRENT_STATUSES),
                distinct=True,
            ),
            designation_count=models.Count("designations", distinct=True),
        )


class Department(TimeStampedModel):
    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(
        max_length=10, unique=True,
        help_text="Short code such as ENG or HR. Stored in capitals.",
    )
    description = models.TextField(blank=True)
    head = models.ForeignKey(
        "employees.Employee",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="headed_departments",
        help_text="Department head (must be an employee of this department).",
    )
    is_active = models.BooleanField(default=True)

    objects = DepartmentQuerySet.as_manager()

    class Meta:
        ordering = ["name"]
        # `name` is unique; with MySQL's utf8mb4_unicode_ci collation that is also
        # case-insensitive. DepartmentForm checks case-insensitively on every database.

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        self.code = (self.code or "").strip().upper()
        self.name = (self.name or "").strip()
        super().save(*args, **kwargs)


class Designation(TimeStampedModel):
    title = models.CharField(max_length=100)
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name="designations")
    level = models.PositiveSmallIntegerField(
        default=1, help_text="Seniority, used for sorting (1 = entry level)."
    )
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["department__name", "level", "title"]
        constraints = [
            models.UniqueConstraint(fields=["department", "title"], name="unique_designation_per_department"),
        ]

    def __str__(self):
        return f"{self.title} ({self.department.code})"
