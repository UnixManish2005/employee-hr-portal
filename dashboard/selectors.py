"""
Read-only queries for the dashboards.

Employee figures arrive in Phase 3; attendance, leave and payroll figures are
added as those modules are built. The chart series at the end (Phase 8) are
served as JSON by dashboard/api.py.
"""
import calendar
import datetime
from decimal import ROUND_HALF_UP, Decimal

from django.contrib.auth import get_user_model
from django.db.models import Count, Q, Sum
from django.utils import timezone

from accounts.models import Role
from departments.models import Department
from employees.models import CURRENT_STATUSES, Employee, EmploymentStatus


def account_summary():
    User = get_user_model()
    return User.objects.aggregate(
        total_users=Count("id"),
        active_users=Count("id", filter=Q(is_active=True)),
        super_admins=Count("id", filter=Q(role=Role.SUPER_ADMIN)),
        hr_admins=Count("id", filter=Q(role=Role.HR_ADMIN, is_active=True)),
        employees=Count("id", filter=Q(role=Role.EMPLOYEE, is_active=True)),
        pending_password_change=Count("id", filter=Q(must_change_password=True, is_active=True)),
    )


def workforce_summary():
    today = timezone.localdate()
    month_start = today.replace(day=1)
    return Employee.objects.aggregate(
        total_records=Count("id"),
        current=Count("id", filter=Q(employment_status__in=CURRENT_STATUSES)),
        on_notice=Count("id", filter=Q(employment_status=EmploymentStatus.ON_NOTICE)),
        joined_this_month=Count("id", filter=Q(joining_date__gte=month_start, joining_date__lte=today)),
        exited=Count("id", filter=~Q(employment_status__in=CURRENT_STATUSES)),
    )


def department_distribution():
    """[{'name', 'code', 'headcount', 'percent'}] for current employees, largest first."""
    rows = list(
        Department.objects.with_headcount().filter(is_active=True)
        .order_by("-headcount", "name").values("pk", "name", "code", "headcount")
    )
    total = sum(r["headcount"] for r in rows) or 1
    for row in rows:
        row["percent"] = round(row["headcount"] * 100 / total)
    return rows


def recent_joiners(limit=5):
    return Employee.objects.with_related().order_by("-joining_date", "-id")[:limit]


def recent_users(limit=5):
    return get_user_model().objects.order_by("-date_joined")[:limit]


def attendance_today():
    """Today's attendance counts for the HR dashboard (rows are dropped)."""
    from django.utils import timezone

    from attendance.services import daily_overview

    overview = daily_overview(timezone.localdate())
    overview.pop("rows")
    return overview


def leave_overview(limit=6):
    """Pending requests and approved leave starting in the next 14 days, for HR dashboards."""
    import datetime

    from django.utils import timezone

    from leave_management.models import LeaveApplication, LeaveStatus

    today = timezone.localdate()
    pending = LeaveApplication.objects.with_related().filter(status=LeaveStatus.PENDING).order_by("created_at")
    upcoming = (
        LeaveApplication.objects.with_related()
        .filter(status=LeaveStatus.APPROVED)
        .overlapping(today, today + datetime.timedelta(days=14))
        .order_by("start_date")
    )
    return {
        "pending_count": pending.count(),
        "pending": list(pending[:limit]),
        "upcoming": list(upcoming[:limit]),
    }


def payroll_overview():
    """Last month's payroll progress for the HR dashboard (payroll is normally run after the month ends)."""
    from payroll import services as payroll_services
    from payroll.forms import parse_period

    year, month = parse_period(None)
    summary = payroll_services.month_summary(year, month)
    return {
        "year": year, "month": month, "period_value": f"{year:04d}-{month:02d}",
        "period_label": payroll_services.period_label(year, month),
        "summary": summary, "not_run": max(summary["eligible"] - summary["count"], 0),
    }



# ---------------------------------------------------------------------------
# Chart data (Phase 8). The dashboard APIs serialise these plain values.
# ---------------------------------------------------------------------------
def recent_months(count, today=None):
    """The last `count` calendar months ending with the current one, oldest first: [(year, month), ...]."""
    today = today or timezone.localdate()
    year, month = today.year, today.month
    months = []
    for _ in range(count):
        months.append((year, month))
        year, month = (year - 1, 12) if month == 1 else (year, month - 1)
    return months[::-1]


def month_label(year, month):
    return datetime.date(year, month, 1).strftime("%b %Y")


def attendance_tracking_start():
    """Date of the first attendance record: the day the portal started tracking attendance."""
    from django.db.models import Min

    from attendance.models import Attendance

    return Attendance.objects.aggregate(first=Min("date"))["first"]


def attendance_rate_trend(months=6, employee=None):
    """
    Attendance % per month for everyone (or one employee), using the rules of
    attendance.services.monthly_summary, computed with three bulk queries:

        attended = full days (present, late, WFH) + 1/2 x half days (weekend work included)
        expected = working days employed, up to today
                   - approved-leave days without a record - today if not recorded yet
        rate     = attended / expected x 100, capped at 100

    Days before the first attendance record in the system are not counted: the
    portal was not tracking attendance yet, so they are not absences. A month
    with nothing to count gives None (a gap in the chart, not a zero).
    """
    from attendance.models import FULL_DAY_STATUSES, Attendance, AttendanceStatus
    from core.workdays import is_working_day, working_days_between
    from leave_management.models import LeaveApplication, LeaveStatus

    today = timezone.localdate()
    periods = recent_months(months, today)
    tracking = attendance_tracking_start()
    labels = [month_label(*period) for period in periods]
    period_start = datetime.date(*periods[0], 1)
    if tracking is None:
        return {"labels": labels, "rates": [None] * len(periods), "tracking_start": None, "period_start": period_start}

    start = max(period_start, tracking)
    employees = Employee.objects.filter(joining_date__lte=today).exclude(exit_date__lt=start)
    attendance = Attendance.objects.filter(date__range=(start, today))
    leave_rows = LeaveApplication.objects.filter(status=LeaveStatus.APPROVED).overlapping(start, today)
    if employee is not None:
        employees = employees.filter(pk=employee.pk)
        attendance = attendance.filter(employee=employee)
        leave_rows = leave_rows.filter(employee=employee)
    employees = list(employees.values_list("pk", "joining_date", "exit_date"))
    records = {(e, day): status for e, day, status in attendance.values_list("employee_id", "date", "status")}
    on_leave = {}
    for employee_id, leave_start, leave_end in leave_rows.values_list("employee_id", "start_date", "end_date"):
        on_leave.setdefault(employee_id, set()).update(
            working_days_between(max(leave_start, start), min(leave_end, today)))

    rates = []
    for year, month in periods:
        first = max(datetime.date(year, month, 1), start)
        last = min(datetime.date(year, month, calendar.monthrange(year, month)[1]), today)
        attended, expected = Decimal("0"), 0
        for employee_id, joined, exit_date in employees:
            day = max(first, joined)
            stop = min(last, exit_date) if exit_date else last
            leave_days = on_leave.get(employee_id, ())
            while day <= stop:
                status = records.get((employee_id, day))
                working = is_working_day(day)
                if status is not None:
                    if status in FULL_DAY_STATUSES:
                        attended += 1
                    elif status == AttendanceStatus.HALF_DAY:
                        attended += Decimal("0.5")
                    expected += 1 if working else 0
                elif working and day not in leave_days and day != today:
                    expected += 1  # a past working day without a record is an absence
                day += datetime.timedelta(days=1)
        rates.append(
            float(min((attended * 100 / expected).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP), Decimal(100)))
            if expected else None
        )
    return {"labels": labels, "rates": rates, "tracking_start": tracking, "period_start": period_start}


def payroll_trend(months=6, employee=None):
    """
    Issued payroll (processed or paid) per month: net pay and deductions, which
    stack to gross earnings. Drafts are left out. A month without issued payroll
    gives None.
    """
    from payroll.models import Payroll

    periods = recent_months(months)
    issued = Payroll.objects.issued()
    if employee is not None:
        issued = issued.filter(employee=employee)
    totals = {
        (row["year"], row["month"]): row
        for row in issued.filter(year__gte=periods[0][0]).order_by()  # no ordering: it would split the groups
        .values("year", "month")
        .annotate(net=Sum("net_salary"), deductions=Sum("total_deductions"), people=Count("id"))
    }
    rows = [totals.get(period) for period in periods]
    return {
        "labels": [month_label(*period) for period in periods],
        "net": [float(row["net"]) if row else None for row in rows],
        "deductions": [float(row["deductions"]) if row else None for row in rows],
        "people": [row["people"] if row else 0 for row in rows],
    }
