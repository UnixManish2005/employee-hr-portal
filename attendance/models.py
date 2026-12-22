"""
Daily attendance records.

One row per employee per day (enforced by a unique constraint). A working day
with no row counts as Absent in summaries and reports, so the system does not
need a nightly job to insert "absent" rows. HR can still record an explicit
Absent with a remark.
"""
from django.conf import settings
from django.db import models
from django.db.models import F, Q

from core.models import TimeStampedModel


class AttendanceStatus(models.TextChoices):
    PRESENT = "PRESENT", "Present"
    LATE = "LATE", "Late"
    HALF_DAY = "HALF_DAY", "Half day"
    WFH = "WFH", "Work from home"
    ABSENT = "ABSENT", "Absent"


# Statuses that count as a full day worked, and the badge colour for each status
FULL_DAY_STATUSES = (AttendanceStatus.PRESENT, AttendanceStatus.LATE, AttendanceStatus.WFH)
STATUS_BADGES = {
    AttendanceStatus.PRESENT: "success",
    AttendanceStatus.LATE: "warning",
    AttendanceStatus.HALF_DAY: "info",
    AttendanceStatus.WFH: "info",
    AttendanceStatus.ABSENT: "danger",
}


class Attendance(TimeStampedModel):
    employee = models.ForeignKey(
        "employees.Employee", on_delete=models.PROTECT, related_name="attendance_records",
    )
    date = models.DateField(db_index=True)
    check_in = models.DateTimeField(null=True, blank=True)
    check_out = models.DateTimeField(null=True, blank=True)
    work_hours = models.DecimalField(max_digits=4, decimal_places=2, default=0)
    status = models.CharField(max_length=10, choices=AttendanceStatus.choices, db_index=True)
    remarks = models.CharField(max_length=255, blank=True)
    marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="attendance_marked",
        help_text="Set when HR created or corrected the record.",
    )

    class Meta:
        ordering = ["-date", "employee__employee_id"]
        verbose_name_plural = "attendance records"
        constraints = [
            models.UniqueConstraint(fields=["employee", "date"], name="one_attendance_per_employee_per_day"),
            models.CheckConstraint(
                condition=Q(check_out__isnull=True) | Q(check_in__isnull=False, check_out__gt=F("check_in")),
                name="attendance_checkout_after_checkin",
            ),
            models.CheckConstraint(
                condition=Q(work_hours__gte=0) & Q(work_hours__lte=24),
                name="attendance_work_hours_range",
            ),
        ]
        indexes = [models.Index(fields=["date", "status"], name="attendance_date_status_idx")]

    def __str__(self):
        return f"{self.employee.employee_id} · {self.date} · {self.get_status_display()}"

    @property
    def badge(self):
        return STATUS_BADGES.get(self.status, "secondary")

    @property
    def is_open(self):
        """Checked in but not yet checked out."""
        return self.check_in is not None and self.check_out is None

    @property
    def was_corrected(self):
        return self.marked_by_id is not None
