"""Read-only leave queries used by attendance, dashboards and (Phase 6) payroll."""
from decimal import Decimal

from core.workdays import is_working_day, working_days_between

from .models import LeaveApplication, LeaveStatus


def approved_leave_dates(employee, start, end):
    """Working dates between start and end covered by the employee's approved leave."""
    dates = set()
    for application in (
        LeaveApplication.objects.filter(employee=employee, status=LeaveStatus.APPROVED)
        .overlapping(start, end).only("start_date", "end_date")
    ):
        dates.update(working_days_between(max(application.start_date, start), min(application.end_date, end)))
    return dates


def unpaid_leave_days(employee, start, end):
    """Approved unpaid-leave working days inside start..end (used by payroll)."""
    days = 0
    for application in (
        LeaveApplication.objects.filter(employee=employee, status=LeaveStatus.APPROVED, leave_type__is_paid=False)
        .overlapping(start, end).only("start_date", "end_date")
    ):
        days += len(working_days_between(max(application.start_date, start), min(application.end_date, end)))
    return Decimal(days)


def employees_on_leave(day):
    """Ids of employees on approved leave on `day` (empty on weekends)."""
    if not is_working_day(day):
        return set()
    return set(
        LeaveApplication.objects.filter(status=LeaveStatus.APPROVED).overlapping(day, day)
        .values_list("employee_id", flat=True)
    )


def pending_count():
    return LeaveApplication.objects.filter(status=LeaveStatus.PENDING).count()
