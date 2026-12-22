"""
Attendance business rules.

Status rules (settings come from core.SystemSetting, editable by the Super Admin):
  * check-in with "Work from home" ticked         → WFH
  * check-in later than office start + grace       → LATE
  * otherwise                                      → PRESENT
  * at check-out, worked hours < half-day hours    → HALF_DAY (overrides the above)
"""
import calendar
import datetime
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from core.models import SystemSetting
from notifications.models import Category
from notifications.services import notify
from core.workdays import WORKING_WEEKDAYS, is_working_day  # noqa: F401  (re-exported for callers)
from employees.models import CURRENT_STATUSES, Employee
from leave_management.selectors import approved_leave_dates, employees_on_leave

from .models import FULL_DAY_STATUSES, Attendance, AttendanceStatus

TWO_PLACES = Decimal("0.01")


class AttendanceError(Exception):
    """A rule stopped the action; the message is shown to the user."""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def worked_hours(check_in, check_out):
    if not check_in or not check_out:
        return Decimal("0")
    seconds = (check_out - check_in).total_seconds()
    return (Decimal(seconds) / Decimal(3600)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


def late_cutoff(day, settings_row=None):
    """Aware datetime after which a check-in on `day` counts as late."""
    settings_row = settings_row or SystemSetting.load()
    start = datetime.datetime.combine(day, settings_row.office_start_time)
    start = timezone.make_aware(start, timezone.get_current_timezone())
    return start + datetime.timedelta(minutes=settings_row.late_grace_minutes)


def status_for_check_in(moment, wfh, settings_row=None):
    if wfh:
        return AttendanceStatus.WFH
    if moment > late_cutoff(timezone.localdate(moment), settings_row):
        return AttendanceStatus.LATE
    return AttendanceStatus.PRESENT


def employed_on(employee, day):
    """Was the person an employee on `day` (between joining and exit, inclusive)?"""
    if day < employee.joining_date:
        return False
    return employee.exit_date is None or day <= employee.exit_date


def _ensure_can_self_record(employee, today):
    if employee is None:
        raise AttendanceError("You do not have an employee record, so attendance cannot be recorded. Please contact HR.")
    if employee.employment_status not in CURRENT_STATUSES:
        raise AttendanceError("Attendance can only be recorded for current employees.")
    if not employed_on(employee, today):
        raise AttendanceError("You can record attendance from your joining date until your last working day.")


# ---------------------------------------------------------------------------
# Employee self-service
# ---------------------------------------------------------------------------
def today_record(employee):
    if employee is None:
        return None
    return Attendance.objects.filter(employee=employee, date=timezone.localdate()).first()


def check_in(employee, *, wfh=False, now=None):
    now = now or timezone.now()
    today = timezone.localdate(now)
    _ensure_can_self_record(employee, today)

    if today in approved_leave_dates(employee, today, today):
        raise AttendanceError("You are on approved leave today. If your plans changed, ask HR to revoke the leave first.")

    existing = Attendance.objects.filter(employee=employee, date=today).first()
    if existing:
        if existing.status == AttendanceStatus.ABSENT:
            raise AttendanceError("HR has marked you absent today. Please contact HR if this is wrong.")
        raise AttendanceError(f"You already checked in today at {timezone.localtime(existing.check_in):%H:%M}.")

    try:
        # A nested atomic block turns a race (two clicks at once) into a clean error
        # instead of breaking the surrounding transaction.
        with transaction.atomic():
            return Attendance.objects.create(
                employee=employee, date=today, check_in=now,
                status=status_for_check_in(now, wfh),
            )
    except IntegrityError:
        raise AttendanceError("You already checked in today.")


@transaction.atomic
def check_out(employee, *, now=None):
    now = now or timezone.now()
    today = timezone.localdate(now)
    _ensure_can_self_record(employee, today)

    record = Attendance.objects.select_for_update().filter(employee=employee, date=today).first()
    if record is None or record.check_in is None:
        raise AttendanceError("You have not checked in today.")
    if record.check_out is not None:
        raise AttendanceError(f"You already checked out today at {timezone.localtime(record.check_out):%H:%M}.")
    if now <= record.check_in:
        raise AttendanceError("Check-out time must be after check-in time.")

    record.check_out = now
    record.work_hours = worked_hours(record.check_in, now)
    if record.work_hours < SystemSetting.load().half_day_hours:
        record.status = AttendanceStatus.HALF_DAY
    record.save(update_fields=["check_out", "work_hours", "status", "updated_at"])
    return record


# ---------------------------------------------------------------------------
# HR: mark or correct a record
# ---------------------------------------------------------------------------
@transaction.atomic
def hr_record_attendance(*, employee, day, status, check_in_time, check_out_time, remarks, acting_user):
    """
    Create or correct an attendance record on behalf of an employee.
    The chosen status is kept as given (HR's decision); hours are recalculated.
    Returns (record, created).
    """
    if employee.user_id == acting_user.pk and not acting_user.is_super_admin:
        raise AttendanceError("You cannot change your own attendance. Ask another HR administrator or a super admin.")
    if day > timezone.localdate():
        raise AttendanceError("Attendance cannot be recorded for a future date.")
    if not employed_on(employee, day):
        raise AttendanceError(f"{employee.full_name} was not employed on {day:%d %b %Y}.")
    if not (remarks or "").strip():
        raise AttendanceError("A remark is required when HR records or corrects attendance.")
    if status != AttendanceStatus.ABSENT and day in approved_leave_dates(employee, day, day):
        raise AttendanceError(
            f"{employee.full_name} is on approved leave on {day:%d %b %Y}. Revoke the leave first if they worked that day."
        )

    tz = timezone.get_current_timezone()
    if status == AttendanceStatus.ABSENT:
        check_in_at = check_out_at = None
    else:
        if check_in_time is None:
            raise AttendanceError("Enter a check-in time, or choose Absent.")
        check_in_at = timezone.make_aware(datetime.datetime.combine(day, check_in_time), tz)
        check_out_at = (
            timezone.make_aware(datetime.datetime.combine(day, check_out_time), tz) if check_out_time else None
        )
        if check_out_at and check_out_at <= check_in_at:
            raise AttendanceError("Check-out time must be after check-in time.")

    record, created = Attendance.objects.select_for_update().get_or_create(
        employee=employee, date=day,
        defaults={"status": status},
    )
    record.status = status
    record.check_in = check_in_at
    record.check_out = check_out_at
    record.work_hours = worked_hours(check_in_at, check_out_at)
    record.remarks = remarks.strip()
    record.marked_by = acting_user
    record.save()
    notify(
        employee.user, category=Category.ATTENDANCE,
        link=f"{reverse('attendance:my')}?month={day:%Y-%m}",
        title="Attendance recorded by HR" if created else "Attendance corrected by HR",
        message=f"Your attendance for {day:%a %d %b %Y} is now {record.get_status_display()}. "
                f"Remarks: {record.remarks}",
    )
    return record, created


# ---------------------------------------------------------------------------
# Summaries
# ---------------------------------------------------------------------------
def month_bounds(year, month):
    return datetime.date(year, month, 1), datetime.date(year, month, calendar.monthrange(year, month)[1])


def _leave_days(employee, start, end):
    """Working dates covered by approved leave."""
    return approved_leave_dates(employee, start, end)


def format_percentage(value):
    """81.30 -> '81.3%', 100.0 -> '100%', None -> '—' (nothing expected yet)."""
    if value is None:
        return "—"
    return f"{value:.1f}".rstrip("0").rstrip(".") + "%"


def monthly_summary(employee, year, month):
    """
    Day-by-day attendance for one employee and month, plus totals.

    Days before joining, after exit or in the future are left out. A past
    working day with no record counts as Absent; today with no record is shown
    as "Not checked in" (the day is not over yet).
    """
    start, end = month_bounds(year, month)
    today = timezone.localdate()
    records = {r.date: r for r in Attendance.objects.filter(employee=employee, date__range=(start, end))}
    leave_days = _leave_days(employee, start, end)

    days, totals = [], {s.value: 0 for s in AttendanceStatus}
    totals.update({"unrecorded_absent": 0, "on_leave": 0, "missed_checkout": 0})
    working_days = 0
    hours = Decimal("0")

    day = start
    while day <= end:
        if day > today or not employed_on(employee, day):
            day += datetime.timedelta(days=1)
            continue
        record = records.get(day)
        working = is_working_day(day)
        if working:
            working_days += 1
        if record:
            totals[record.status] += 1
            hours += record.work_hours
            if record.is_open and day < today:
                totals["missed_checkout"] += 1
            label, badge = record.get_status_display(), record.badge
        elif day in leave_days:
            totals["on_leave"] += 1
            label, badge = "On leave", "secondary"
        elif not working:
            label, badge = "Weekend", "secondary"
        elif day == today:
            label, badge = "Not checked in", "secondary"
        else:
            totals["unrecorded_absent"] += 1
            label, badge = "Absent", "danger"
        days.append({"date": day, "record": record, "label": label, "badge": badge, "working": working})
        day += datetime.timedelta(days=1)

    full_days = sum(totals[s] for s in FULL_DAY_STATUSES)
    absent = totals[AttendanceStatus.ABSENT] + totals["unrecorded_absent"]

    # Attendance % = days attended / working days expected, where
    #   days attended = full days + ½ × half days
    #   expected      = working days so far − leave days − today (if today has no record yet)
    today_pending = (
        start <= today <= end and is_working_day(today)
        and today not in records and today not in leave_days  # a leave day is already left out as "on leave"
        and employed_on(employee, today)
    )
    expected = working_days - totals["on_leave"] - (1 if today_pending else 0)
    attended = Decimal(full_days) + Decimal(totals[AttendanceStatus.HALF_DAY]) / 2
    # Weekend work counts as attended but not as expected, so cap at 100 %.
    percentage = (
        min((attended * 100 / expected).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP), Decimal("100"))
        if expected > 0 else None
    )
    worked_days = sum(1 for d in days if d["record"] and d["record"].work_hours)

    return {
        "year": year, "month": month, "start": start, "end": end,
        "days": list(reversed(days)),  # newest first
        "working_days": working_days,
        "present": totals[AttendanceStatus.PRESENT],
        "late": totals[AttendanceStatus.LATE],
        "wfh": totals[AttendanceStatus.WFH],
        "half_day": totals[AttendanceStatus.HALF_DAY],
        "absent": absent,
        "on_leave": totals["on_leave"],
        "missed_checkout": totals["missed_checkout"],
        "total_hours": hours,
        "average_hours": (hours / worked_days).quantize(TWO_PLACES) if worked_days else Decimal("0"),
        "attendance_percentage": percentage,
        "attendance_display": format_percentage(percentage),
    }


def daily_overview(day, department=None):
    """
    Every person employed on `day`, with their record (or None) and a display label.
    Used by the HR attendance monitor and the dashboards.
    """
    employees = (
        Employee.objects.with_related()
        .filter(joining_date__lte=day)
        .exclude(exit_date__lt=day)  # former employees always have an exit date
        .order_by("user__first_name", "user__last_name")
    )
    if department:
        employees = employees.filter(department=department)
    records = {r.employee_id: r for r in Attendance.objects.filter(date=day, employee__in=employees)}
    on_leave = employees_on_leave(day)
    today = timezone.localdate()
    working = is_working_day(day)

    rows = []
    counts = {s.value: 0 for s in AttendanceStatus}
    counts.update({"not_checked_in": 0, "unrecorded_absent": 0, "on_leave": 0})
    for employee in employees:
        record = records.get(employee.pk)
        if record:
            counts[record.status] += 1
            key, label, badge = record.status, record.get_status_display(), record.badge
        elif employee.pk in on_leave:
            counts["on_leave"] += 1
            key, label, badge = "on_leave", "On leave", "secondary"
        elif not working:
            key, label, badge = "weekend", "Weekend", "secondary"
        elif day == today:
            counts["not_checked_in"] += 1
            key, label, badge = "not_checked_in", "Not checked in", "secondary"
        else:
            counts["unrecorded_absent"] += 1
            key, label, badge = "absent", "Absent (no record)", "danger"
        rows.append({"employee": employee, "record": record, "key": key, "label": label, "badge": badge})

    present_like = sum(counts[s] for s in FULL_DAY_STATUSES) + counts[AttendanceStatus.HALF_DAY]
    return {
        "day": day, "rows": rows, "working_day": working, "total": len(rows),
        "present": present_like,
        "late": counts[AttendanceStatus.LATE],
        "wfh": counts[AttendanceStatus.WFH],
        "half_day": counts[AttendanceStatus.HALF_DAY],
        "absent": counts[AttendanceStatus.ABSENT] + counts["unrecorded_absent"],
        "not_checked_in": counts["not_checked_in"],
        "on_leave": counts["on_leave"],
    }

