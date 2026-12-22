"""
Leave business rules.

  * Leave is counted in working days (Monday–Friday); weekends inside a range are free.
  * A request must not overlap another Pending or Approved request of the same employee.
  * Paid leave needs enough balance: allocated − used − days already pending.
  * Approval and the balance deduction happen in one transaction, with the balance row locked.
  * Balances are per calendar year. New joiners get a pro-rated share; nothing is carried forward.
"""
import datetime
from decimal import ROUND_FLOOR, Decimal

from django.db import transaction
from django.db.models import Sum
from django.urls import reverse
from django.utils import timezone

from attendance.models import Attendance
from notifications.models import Category
from notifications.services import hr_reviewers, notify
from core.workdays import working_days_between
from employees.models import CURRENT_STATUSES, Employee

from .models import ACTIVE_STATUSES, LeaveApplication, LeaveBalance, LeaveStatus, LeaveType

MIN_REASON_LENGTH = 10
MAX_DAYS_AHEAD = 365


class LeaveError(Exception):
    """A rule stopped the action; the message is shown to the user."""


def format_days(value):
    """Decimal('2.0') -> '2 days', Decimal('0.5') -> '0.5 days', Decimal('1') -> '1 day'."""
    text = f"{value:.1f}".rstrip("0").rstrip(".")
    return f"{text} day" if text == "1" else f"{text} days"


# ---------------------------------------------------------------------------
# Counting and allocation
# ---------------------------------------------------------------------------
def count_leave_days(start, end):
    return Decimal(len(working_days_between(start, end)))


def prorated_allocation(annual, joining_date, year):
    """
    Share of the annual allocation for someone who joined during `year`.
    A month counts if the person joined on or before the 15th. The result is
    rounded down to the nearest half day.
    """
    annual = Decimal(annual)
    if joining_date.year < year:
        return annual
    if joining_date.year > year:
        return Decimal("0")
    months = 12 - joining_date.month + (1 if joining_date.day <= 15 else 0)
    share = annual * months / 12
    return ((share * 2).to_integral_value(rounding=ROUND_FLOOR) / 2).quantize(Decimal("0.1"))


def get_balance(employee, leave_type, year, *, lock=False):
    """The balance row for a paid leave type, created (pro-rated) on first use."""
    balance, _ = LeaveBalance.objects.get_or_create(
        employee=employee, leave_type=leave_type, year=year,
        defaults={"allocated_days": prorated_allocation(leave_type.annual_allocation, employee.joining_date, year)},
    )
    if lock:
        balance = LeaveBalance.objects.select_for_update().get(pk=balance.pk)
    return balance


def ensure_balances(employee, year=None):
    """Create any missing balance rows for the active paid leave types (used at onboarding)."""
    year = year or timezone.localdate().year
    return [get_balance(employee, leave_type, year)
            for leave_type in LeaveType.objects.filter(is_active=True, is_paid=True)]


def pending_days(employee, leave_type, year, *, exclude_pk=None):
    pending = LeaveApplication.objects.filter(
        employee=employee, leave_type=leave_type, status=LeaveStatus.PENDING, start_date__year=year,
    )
    if exclude_pk:
        pending = pending.exclude(pk=exclude_pk)
    return pending.aggregate(total=Sum("total_days"))["total"] or Decimal("0")


def balance_summary(employee, year=None):
    """
    One row per leave type for display: paid types show allocated, used, pending
    and available days; unpaid types show days taken and pending.
    Missing balance rows are created only for the current or a future year.
    """
    today = timezone.localdate()
    year = year or today.year
    if employee is None:
        return []
    if year >= today.year and employee.is_current:
        ensure_balances(employee, year)

    balances = {b.leave_type_id: b for b in LeaveBalance.objects.filter(employee=employee, year=year)}
    totals = {
        (row["leave_type"], row["status"]): row["days"]
        for row in LeaveApplication.objects.filter(
            employee=employee, start_date__year=year, status__in=ACTIVE_STATUSES,
        ).values("leave_type", "status").annotate(days=Sum("total_days"))
    }
    rows = []
    for leave_type in LeaveType.objects.order_by("-is_paid", "name"):
        pending = totals.get((leave_type.pk, LeaveStatus.PENDING), Decimal("0"))
        if leave_type.is_paid:
            balance = balances.get(leave_type.pk)
            if balance is None:
                continue
            rows.append({
                "leave_type": leave_type, "paid": True, "balance": balance,
                "allocated": balance.allocated_days, "used": balance.used_days, "pending": pending,
                "available": balance.remaining_days - pending,
            })
        else:
            used = totals.get((leave_type.pk, LeaveStatus.APPROVED), Decimal("0"))
            if not leave_type.is_active and not used and not pending:
                continue
            rows.append({"leave_type": leave_type, "paid": False, "used": used, "pending": pending})
    return rows


# ---------------------------------------------------------------------------
# Validation shared by "apply" and "HR records leave"
# ---------------------------------------------------------------------------
def _validate_dates(employee, leave_type, start, end, *, allow_past, exclude_pk=None):
    """Check every date rule. Returns the number of working days requested."""
    today = timezone.localdate()
    if not leave_type.is_active:
        raise LeaveError(f"{leave_type.name} is no longer available.")
    if end < start:
        raise LeaveError("The end date cannot be before the start date.")
    if start.year != end.year:
        raise LeaveError("Leave balances are yearly. Please split this into one request per calendar year.")
    if not allow_past and start < today:
        raise LeaveError("Leave cannot start in the past. Ask HR to record leave that has already been taken.")
    if start > today + datetime.timedelta(days=MAX_DAYS_AHEAD):
        raise LeaveError("Leave can be requested at most one year ahead.")
    if start < employee.joining_date:
        raise LeaveError(f"Leave cannot start before the joining date ({employee.joining_date:%d %b %Y}).")
    if employee.exit_date and end > employee.exit_date:
        raise LeaveError(f"Leave cannot continue after the last working day ({employee.exit_date:%d %b %Y}).")

    days = count_leave_days(start, end)
    if days == 0:
        raise LeaveError("The selected dates fall on a weekend. Choose at least one working day.")

    clash = (
        LeaveApplication.objects.filter(employee=employee, status__in=ACTIVE_STATUSES)
        .overlapping(start, end).exclude(pk=exclude_pk).select_related("leave_type").first()
    )
    if clash:
        state = clash.get_status_display().lower()
        article = "an" if state[0] in "aeiou" else "a"
        raise LeaveError(
            f"These dates overlap {article} {state} {clash.leave_type.name} request ({clash.date_range_display})."
        )
    _check_no_attendance(employee, start, end)
    return days


def _check_no_attendance(employee, start, end):
    attended = (
        Attendance.objects.filter(employee=employee, date__range=(start, end), check_in__isnull=False)
        .order_by("date").first()
    )
    if attended:
        raise LeaveError(
            f"Attendance is recorded on {attended.date:%d %b %Y}, so that day cannot also be leave. "
            "Correct the attendance first, or choose other dates."
        )


def _check_balance(employee, leave_type, year, days, *, exclude_pk=None, lock=False):
    """For paid leave: days must fit in allocated − used − other pending days. Returns the balance."""
    if not leave_type.is_paid:
        return None
    balance = get_balance(employee, leave_type, year, lock=lock)
    pending = pending_days(employee, leave_type, year, exclude_pk=exclude_pk)
    available = balance.remaining_days - pending
    if days > available:
        detail = f" ({format_days(pending)} already pending)" if pending else ""
        raise LeaveError(
            f"Not enough {leave_type.name} balance: {format_days(days)} requested, "
            f"{format_days(max(available, Decimal('0')))} available{detail}."
        )
    return balance


def _clean_reason(reason):
    reason = (reason or "").strip()
    if len(reason) < MIN_REASON_LENGTH:
        raise LeaveError(f"Please give a reason of at least {MIN_REASON_LENGTH} characters.")
    return reason


def _lock_employee(employee):
    """Serialise leave changes for one employee so two requests cannot both pass the overlap check."""
    return Employee.objects.select_for_update().get(pk=employee.pk)


# ---------------------------------------------------------------------------
# Employee actions
# ---------------------------------------------------------------------------
@transaction.atomic
def apply_for_leave(*, employee, leave_type, start_date, end_date, reason):
    if employee is None:
        raise LeaveError("You do not have an employee record, so you cannot apply for leave. Please contact HR.")
    employee = _lock_employee(employee)
    if employee.employment_status not in CURRENT_STATUSES:
        raise LeaveError("Only current employees can apply for leave.")
    reason = _clean_reason(reason)
    days = _validate_dates(employee, leave_type, start_date, end_date, allow_past=False)
    _check_balance(employee, leave_type, start_date.year, days)
    application = LeaveApplication.objects.create(
        employee=employee, leave_type=leave_type, start_date=start_date, end_date=end_date,
        total_days=days, reason=reason,
    )
    notify(
        hr_reviewers(exclude_user=employee.user), category=Category.LEAVE, link=_detail_link(application),
        title=f"Leave request from {employee.full_name}",
        message=f"{employee.full_name} applied for {format_days(days)} of {leave_type.name} "
                f"({application.date_range_display}).",
    )
    return application


@transaction.atomic
def cancel_leave(application, *, acting_user):
    """An employee withdraws their own request while it is still pending."""
    application = LeaveApplication.objects.select_for_update().select_related("employee").get(pk=application.pk)
    if application.employee.user_id != acting_user.pk:
        raise LeaveError("You can only cancel your own leave requests.")
    if application.status != LeaveStatus.PENDING:
        raise LeaveError(
            f"This request is already {application.get_status_display().lower()}. "
            "Only pending requests can be cancelled; ask HR about approved leave."
        )
    application.status = LeaveStatus.CANCELLED
    application.save(update_fields=["status", "updated_at"])
    return application


# ---------------------------------------------------------------------------
# HR actions
# ---------------------------------------------------------------------------
def _check_reviewer(application, acting_user):
    if not acting_user.is_hr_or_admin:
        raise LeaveError("Only HR administrators can review leave.")
    if application.employee.user_id == acting_user.pk and not acting_user.is_super_admin:
        raise LeaveError("You cannot review your own leave. Another HR administrator or a super admin must do it.")


def _locked_application(application):
    return (
        LeaveApplication.objects.select_for_update()
        .select_related("employee__user", "leave_type").get(pk=application.pk)
    )


def _detail_link(application):
    return reverse("leave_management:detail", args=[application.pk])


_DECISION_TEXT = {
    "approved": ("Leave approved", "Your {type} for {dates} was approved."),
    "rejected": ("Leave rejected", "Your {type} request for {dates} was rejected."),
    "revoked": ("Approved leave cancelled", "HR cancelled your approved {type} for {dates}. The days were returned."),
    "recorded": ("Leave recorded", "HR recorded {days} of {type} for you ({dates})."),
}


def _notify_employee(application, decision):
    title, template = _DECISION_TEXT[decision]
    message = template.format(type=application.leave_type.name, dates=application.date_range_display,
                              days=format_days(application.total_days))
    if application.review_remarks and decision != "recorded":
        message += f" Remarks: {application.review_remarks}"
    notify(application.employee.user, title=title, message=message, category=Category.LEAVE,
           link=_detail_link(application))


def _mark_reviewed(application, status, acting_user, remarks):
    application.status = status
    application.reviewed_by = acting_user
    application.reviewed_at = timezone.now()
    application.review_remarks = (remarks or "").strip()
    application.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_remarks", "updated_at"])


@transaction.atomic
def approve_leave(application, *, acting_user, remarks=""):
    application = _locked_application(application)
    _check_reviewer(application, acting_user)
    if application.status != LeaveStatus.PENDING:
        raise LeaveError(f"This request is already {application.get_status_display().lower()}.")
    employee = application.employee
    if employee.exit_date and application.end_date > employee.exit_date:
        raise LeaveError(f"{employee.full_name}'s employment ends before this leave does.")
    _check_no_attendance(employee, application.start_date, application.end_date)

    if application.leave_type.is_paid:
        balance = get_balance(employee, application.leave_type, application.start_date.year, lock=True)
        if application.total_days > balance.remaining_days:
            raise LeaveError(
                f"Not enough {application.leave_type.name} balance: {format_days(application.total_days)} "
                f"requested, {format_days(balance.remaining_days)} remaining."
            )
        balance.used_days += application.total_days
        balance.save(update_fields=["used_days", "updated_at"])
    _mark_reviewed(application, LeaveStatus.APPROVED, acting_user, remarks)
    _notify_employee(application, "approved")
    return application


@transaction.atomic
def reject_leave(application, *, acting_user, remarks):
    application = _locked_application(application)
    _check_reviewer(application, acting_user)
    if application.status != LeaveStatus.PENDING:
        raise LeaveError(f"This request is already {application.get_status_display().lower()}.")
    if not (remarks or "").strip():
        raise LeaveError("Please give a reason for rejecting the request.")
    _mark_reviewed(application, LeaveStatus.REJECTED, acting_user, remarks)
    _notify_employee(application, "rejected")
    return application


@transaction.atomic
def revoke_leave(application, *, acting_user, remarks):
    """Cancel approved leave (plans changed, or entered by mistake) and give the days back."""
    application = _locked_application(application)
    _check_reviewer(application, acting_user)
    if application.status != LeaveStatus.APPROVED:
        raise LeaveError("Only approved leave can be revoked.")
    if not (remarks or "").strip():
        raise LeaveError("Please give a reason for revoking the leave.")
    _restore_balance(application)
    _mark_reviewed(application, LeaveStatus.CANCELLED, acting_user, remarks)
    _notify_employee(application, "revoked")
    return application


def _restore_balance(application):
    if not application.leave_type.is_paid:
        return
    balance = get_balance(application.employee, application.leave_type, application.start_date.year, lock=True)
    balance.used_days = max(balance.used_days - application.total_days, Decimal("0"))
    balance.save(update_fields=["used_days", "updated_at"])


@transaction.atomic
def record_leave(*, employee, leave_type, start_date, end_date, reason, acting_user):
    """
    HR enters leave for an employee, e.g. someone who phoned in sick. Past dates
    are allowed (within employment) and the leave is approved straight away.
    """
    if not acting_user.is_hr_or_admin:
        raise LeaveError("Only HR administrators can record leave.")
    if employee.user_id == acting_user.pk and not acting_user.is_super_admin:
        raise LeaveError("You cannot record your own leave. Apply for it from My Leave instead.")
    employee = _lock_employee(employee)
    reason = _clean_reason(reason)
    days = _validate_dates(employee, leave_type, start_date, end_date, allow_past=True)
    balance = _check_balance(employee, leave_type, start_date.year, days, lock=True)
    application = LeaveApplication.objects.create(
        employee=employee, leave_type=leave_type, start_date=start_date, end_date=end_date,
        total_days=days, reason=reason, status=LeaveStatus.APPROVED,
        reviewed_by=acting_user, reviewed_at=timezone.now(), review_remarks="Recorded by HR.",
    )
    if balance is not None:
        balance.used_days += days
        balance.save(update_fields=["used_days", "updated_at"])
    _notify_employee(application, "recorded")
    return application


@transaction.atomic
def adjust_allocation(balance, *, allocated_days, acting_user):
    """HR changes one employee's allocation for a year (e.g. a special grant)."""
    if not acting_user.is_hr_or_admin:
        raise LeaveError("Only HR administrators can change balances.")
    balance = LeaveBalance.objects.select_for_update().select_related("employee", "leave_type").get(pk=balance.pk)
    if balance.employee.user_id == acting_user.pk and not acting_user.is_super_admin:
        raise LeaveError("You cannot change your own leave balance.")
    if allocated_days < 0:
        raise LeaveError("The allocation cannot be negative.")
    committed = balance.used_days + pending_days(balance.employee, balance.leave_type, balance.year)
    if allocated_days < committed:
        raise LeaveError(
            f"The allocation cannot be lower than the days already used or pending ({format_days(committed)})."
        )
    balance.allocated_days = allocated_days
    balance.save(update_fields=["allocated_days", "updated_at"])
    return balance


def close_leave_on_exit(employee):
    """
    Called when employment ends: pending requests are cancelled, and approved
    leave that would start after the exit date is cancelled with its days returned.
    """
    LeaveApplication.objects.filter(employee=employee, status=LeaveStatus.PENDING).update(
        status=LeaveStatus.CANCELLED, review_remarks="Cancelled automatically: employment ended.",
        updated_at=timezone.now(),
    )
    if employee.exit_date:
        later = (
            LeaveApplication.objects.select_for_update().select_related("employee", "leave_type")
            .filter(employee=employee, status=LeaveStatus.APPROVED, start_date__gt=employee.exit_date)
        )
        for application in later:
            _restore_balance(application)
            application.status = LeaveStatus.CANCELLED
            application.review_remarks = "Cancelled automatically: employment ended."
            application.save(update_fields=["status", "review_remarks", "updated_at"])
