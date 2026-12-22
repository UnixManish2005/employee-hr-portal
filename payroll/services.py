"""
Payroll business rules.

    Net Salary = Basic + Allowances + Bonus − Deductions
    Deductions = PF + Tax + Other (fixed amounts HR entered, all optional)
                 + Unpaid-leave deduction (if switched on in System Settings)

  * Monthly amounts are pro-rated when someone joins or leaves during the month:
    amount × employed working days ÷ working days in the month.
  * Unpaid-leave deduction = (basic + allowances) ÷ working days × approved unpaid-leave days.
  * Every component is rounded to paise (2 places) and totals are sums of the rounded
    components, so the payslip always adds up. Money is Decimal throughout, never float.

Life cycle: DRAFT (calculated, bonus can be entered) → PROCESSED (locked, payslip issued) → PAID.
"""
import calendar
import datetime
from decimal import ROUND_HALF_UP, Decimal

from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from accounts.services import can_manage_account
from core.models import SystemSetting
from core.money import format_inr
from core.workdays import working_days_between
from employees.models import Employee
from leave_management.selectors import unpaid_leave_days
from leave_management.services import format_days
from notifications.models import Category
from notifications.services import notify

from .models import ISSUED_STATUSES, ZERO, Payroll, PayrollStatus, Payslip, SalaryStructure

PAISE = Decimal("0.01")


class PayrollError(Exception):
    """A rule stopped the action; the message is shown to the user."""


def money(value):
    return Decimal(value).quantize(PAISE, rounding=ROUND_HALF_UP)


def month_bounds(year, month):
    return datetime.date(year, month, 1), datetime.date(year, month, calendar.monthrange(year, month)[1])


def period_label(year, month):
    return f"{calendar.month_name[month]} {year}"


# ---------------------------------------------------------------------------
# Salary structures
# ---------------------------------------------------------------------------
def structure_for(employee, year, month):
    """The structure that applies to a month: the latest active one started by the month's last day."""
    _, end = month_bounds(year, month)
    return SalaryStructure.objects.filter(employee=employee).effective_on(end).first()


def current_structure(employee):
    return SalaryStructure.objects.filter(employee=employee).effective_on(timezone.localdate()).first()


def _check_can_manage_pay(employee, acting_user):
    if not acting_user.is_hr_or_admin:
        raise PayrollError("Only HR administrators can change salaries.")
    if not can_manage_account(acting_user, employee.user):
        if employee.user_id == acting_user.pk:
            raise PayrollError("You cannot change your own salary or bonus. A super admin must do it.")
        raise PayrollError("Only a super admin can change an administrator's salary or bonus.")


def _validate_structure(structure):
    employee = structure.employee
    if structure.effective_from < employee.joining_date:
        raise PayrollError(f"The salary cannot start before the joining date ({employee.joining_date:%d %b %Y}).")
    if employee.exit_date and structure.effective_from > employee.exit_date:
        raise PayrollError("The salary cannot start after the employee's last working day.")
    clash = SalaryStructure.objects.filter(employee=employee, effective_from=structure.effective_from)
    if clash.exclude(pk=structure.pk).exists():
        raise PayrollError(f"A salary structure starting on {structure.effective_from:%d %b %Y} already exists.")
    if structure.expected_net < 0:
        raise PayrollError("The fixed deductions are larger than basic salary plus allowances.")


@transaction.atomic
def save_structure(structure, *, acting_user):
    """Create a new structure, or edit one that no processed payroll has used yet."""
    _check_can_manage_pay(structure.employee, acting_user)
    if structure.pk and Payroll.objects.filter(salary_structure_id=structure.pk, status__in=ISSUED_STATUSES).exists():
        raise PayrollError(
            "This structure has been used for processed payroll, so it cannot be changed. "
            "Add a new structure with a new effective date instead."
        )
    _validate_structure(structure)
    if not structure.pk:
        structure.created_by = acting_user
    structure.save()
    return structure


# ---------------------------------------------------------------------------
# Calculation
# ---------------------------------------------------------------------------
ALLOWANCE_LABELS = {
    "house_rent_allowance": "House rent allowance",
    "transport_allowance": "Transport allowance",
    "medical_allowance": "Medical allowance",
    "other_allowances": "Other allowances",
}
DEDUCTION_LABELS = {
    "provident_fund": "Provident fund",
    "tax_deduction": "Tax deducted",
    "other_deductions": "Other deductions",
}


def calculate(employee, structure, year, month, bonus=ZERO):
    """Return the payroll figures for one employee and month (nothing is saved)."""
    start, end = month_bounds(year, month)
    working = working_days_between(start, end)
    working_days = len(working)
    employed_from = max(start, employee.joining_date)
    employed_to = min(end, employee.exit_date) if employee.exit_date else end
    employed_days = sum(1 for day in working if employed_from <= day <= employed_to)
    if employed_days == 0:
        raise PayrollError(f"{employee.full_name} had no working days in {period_label(year, month)}.")

    unpaid_days = unpaid_leave_days(employee, employed_from, employed_to)
    ratio = Decimal(employed_days) / Decimal(working_days)
    bonus = money(bonus or ZERO)
    if bonus < 0:
        raise PayrollError("The bonus cannot be negative.")

    basic = money(structure.basic_salary * ratio)
    allowances = [(ALLOWANCE_LABELS[f], money(getattr(structure, f) * ratio)) for f in SalaryStructure.ALLOWANCE_FIELDS]
    deductions = [(DEDUCTION_LABELS[f], money(getattr(structure, f) * ratio)) for f in SalaryStructure.DEDUCTION_FIELDS]
    total_allowances = sum((amount for _, amount in allowances), ZERO)

    unpaid_deduction = ZERO
    if unpaid_days and SystemSetting.load().deduct_unpaid_leave:
        unpaid_deduction = money(structure.gross_salary / working_days * unpaid_days)
        deductions.append((f"Unpaid leave ({format_days(unpaid_days)})", unpaid_deduction))
    total_deductions = sum((amount for _, amount in deductions), ZERO)

    net = basic + total_allowances + bonus - total_deductions
    if net < 0:
        raise PayrollError(f"Deductions for {employee.full_name} are larger than the earnings for this month.")

    earnings = [("Basic salary", basic)] + [item for item in allowances if item[1]]
    if bonus:
        earnings.append(("Bonus", bonus))
    return {
        "salary_structure": structure,
        "working_days": working_days,
        "employed_days": employed_days,
        "unpaid_leave_days": unpaid_days,
        "paid_days": Decimal(employed_days) - unpaid_days,
        "basic_salary": basic,
        "total_allowances": total_allowances,
        "bonus": bonus,
        "unpaid_leave_deduction": unpaid_deduction,
        "total_deductions": total_deductions,
        "net_salary": net,
        "breakdown": {
            "earnings": [[label, str(amount)] for label, amount in earnings],
            "deductions": [[label, str(amount)] for label, amount in deductions if amount],
        },
    }


def _apply(payroll, figures):
    for field, value in figures.items():
        setattr(payroll, field, value)


# ---------------------------------------------------------------------------
# Running payroll (creates drafts)
# ---------------------------------------------------------------------------
def employees_for_month(year, month, department=None):
    start, end = month_bounds(year, month)
    employees = (
        Employee.objects.with_related().filter(joining_date__lte=end).exclude(exit_date__lt=start)
        .order_by("employee_id")
    )
    return employees.filter(department=department) if department else employees


@transaction.atomic
def run_payroll(*, year, month, acting_user, department=None, employee=None):
    """
    Calculate draft payroll for everyone employed during the month (or one
    department or person). Returns {"created": [...], "skipped": [(employee, reason)]}.
    """
    if not acting_user.is_hr_or_admin:
        raise PayrollError("Only HR administrators can run payroll.")
    start, _ = month_bounds(year, month)
    if start > timezone.localdate():
        raise PayrollError("Payroll cannot be run for a future month.")

    employees = [employee] if employee else employees_for_month(year, month, department)
    existing = dict(
        Payroll.objects.filter(year=year, month=month, employee__in=[e.pk for e in employees])
        .values_list("employee_id", "status")
    )
    created, skipped = [], []
    for person in employees:
        if person.pk in existing:
            skipped.append((person, f"already {PayrollStatus(existing[person.pk]).label.lower()} for this month"))
            continue
        structure = structure_for(person, year, month)
        if structure is None:
            skipped.append((person, "no salary structure"))
            continue
        try:
            figures = calculate(person, structure, year, month)
            with transaction.atomic():
                payroll = Payroll(employee=person, year=year, month=month)
                _apply(payroll, figures)
                payroll.save()
        except PayrollError as error:
            skipped.append((person, str(error)))
        except IntegrityError:
            skipped.append((person, "already exists for this month"))
        else:
            created.append(payroll)
    return {"created": created, "skipped": skipped}


def _locked(payroll):
    return Payroll.objects.select_for_update().select_related("employee__user").get(pk=payroll.pk)


def _require_draft(payroll):
    if payroll.status != PayrollStatus.DRAFT:
        raise PayrollError(f"This payroll is already {payroll.get_status_display().lower()} and cannot be changed.")


def _recalculate(payroll):
    structure = structure_for(payroll.employee, payroll.year, payroll.month)
    if structure is None:
        raise PayrollError(f"{payroll.employee.full_name} no longer has a salary structure for this month.")
    _apply(payroll, calculate(payroll.employee, structure, payroll.year, payroll.month, payroll.bonus))


@transaction.atomic
def update_draft(payroll, *, bonus, remarks, acting_user):
    """HR enters this month's bonus and remarks. The figures are recalculated."""
    payroll = _locked(payroll)
    _require_draft(payroll)
    if money(bonus or ZERO) != payroll.bonus:
        _check_can_manage_pay(payroll.employee, acting_user)
    payroll.bonus = money(bonus or ZERO)
    payroll.remarks = (remarks or "").strip()
    _recalculate(payroll)
    payroll.save()
    return payroll


@transaction.atomic
def recalculate(payroll, *, acting_user):
    """Pick up salary or leave changes made after the draft was created."""
    if not acting_user.is_hr_or_admin:
        raise PayrollError("Only HR administrators can recalculate payroll.")
    payroll = _locked(payroll)
    _require_draft(payroll)
    _recalculate(payroll)
    payroll.save()
    return payroll


@transaction.atomic
def delete_draft(payroll, *, acting_user):
    if not acting_user.is_hr_or_admin:
        raise PayrollError("Only HR administrators can delete payroll.")
    payroll = _locked(payroll)
    _require_draft(payroll)
    payroll.delete()


# ---------------------------------------------------------------------------
# Processing, payslips, payment
# ---------------------------------------------------------------------------
def _notify(payroll, title, message, link=None):
    notify(payroll.employee.user, title=title, message=message, category=Category.PAYROLL,
           link=link or reverse("payroll:detail", args=[payroll.pk]))


def payslip_number(payroll):
    return f"PS-{payroll.year}-{payroll.month:02d}-{payroll.employee.employee_id}"


def _issue_payslip(payroll, acting_user):
    from .payslip_pdf import render_payslip  # ReportLab is only loaded when a PDF is made

    payslip = Payslip.objects.filter(payroll=payroll).first()
    old_name = payslip.pdf_file.name if payslip else ""
    if payslip is None:
        payslip = Payslip(payroll=payroll, payslip_number=payslip_number(payroll))
    pdf = render_payslip(payroll, payslip.payslip_number)
    payslip.generated_by = acting_user
    payslip.generated_at = timezone.now()
    payslip.pdf_file.save(payslip.payslip_number + ".pdf", ContentFile(pdf), save=False)
    payslip.save()
    if old_name:
        transaction.on_commit(lambda: payslip.pdf_file.storage.delete(old_name))
    return payslip


@transaction.atomic
def process_payroll(payroll, *, acting_user):
    """Final calculation, lock the figures and issue the payslip PDF."""
    if not acting_user.is_hr_or_admin:
        raise PayrollError("Only HR administrators can process payroll.")
    payroll = _locked(payroll)
    _require_draft(payroll)
    _recalculate(payroll)
    payroll.status = PayrollStatus.PROCESSED
    payroll.processed_by = acting_user
    payroll.processed_at = timezone.now()
    payroll.save()
    _issue_payslip(payroll, acting_user)
    _notify(payroll, "Payslip available",
            f"Your payslip for {payroll.period_label} is ready. Net pay: ₹{format_inr(payroll.net_salary)}.")
    return payroll


def process_month(*, year, month, acting_user, department=None):
    """Process every draft for the month, one transaction each. Returns (processed, errors)."""
    drafts = Payroll.objects.filter(year=year, month=month, status=PayrollStatus.DRAFT).select_related("employee__user")
    if department:
        drafts = drafts.filter(employee__department=department)
    processed, errors = [], []
    for payroll in drafts:
        try:
            processed.append(process_payroll(payroll, acting_user=acting_user))
        except PayrollError as error:
            errors.append((payroll.employee, str(error)))
    return processed, errors


@transaction.atomic
def regenerate_payslip(payroll, *, acting_user):
    if not acting_user.is_hr_or_admin:
        raise PayrollError("Only HR administrators can regenerate payslips.")
    payroll = _locked(payroll)
    if payroll.status not in ISSUED_STATUSES:
        raise PayrollError("Payslips exist only for processed payroll.")
    return _issue_payslip(payroll, acting_user)


@transaction.atomic
def revert_to_draft(payroll, *, acting_user, reason):
    """Undo processing (not payment) to correct a mistake. The payslip is withdrawn."""
    if not acting_user.is_hr_or_admin:
        raise PayrollError("Only HR administrators can reopen payroll.")
    payroll = _locked(payroll)
    if payroll.status == PayrollStatus.PAID:
        raise PayrollError("Paid payroll cannot be reopened.")
    if payroll.status != PayrollStatus.PROCESSED:
        raise PayrollError("Only processed payroll can be reopened.")
    if not (reason or "").strip():
        raise PayrollError("Please give a reason for reopening.")
    payslip = Payslip.objects.filter(payroll=payroll).first()
    if payslip:
        name, storage = payslip.pdf_file.name, payslip.pdf_file.storage
        payslip.delete()
        transaction.on_commit(lambda: storage.delete(name))
    payroll.status = PayrollStatus.DRAFT
    payroll.processed_by = None
    payroll.processed_at = None
    payroll.remarks = f"Reopened: {reason.strip()}"[:255]
    payroll.save()
    _notify(payroll, "Payslip withdrawn",
            f"Your payslip for {payroll.period_label} was withdrawn for correction. A new one will follow.",
            link=reverse("payroll:my"))
    return payroll


@transaction.atomic
def mark_paid(payrolls, *, paid_on, acting_user):
    """Record that processed payroll was paid. Returns how many were updated."""
    if not acting_user.is_hr_or_admin:
        raise PayrollError("Only HR administrators can record payments.")
    if paid_on > timezone.localdate():
        raise PayrollError("The payment date cannot be in the future.")
    count = 0
    for payroll in payrolls:
        payroll = _locked(payroll)
        if payroll.status != PayrollStatus.PROCESSED:
            raise PayrollError(f"{payroll.employee.full_name}'s payroll is {payroll.get_status_display().lower()}; "
                               "only processed payroll can be marked paid.")
        if paid_on < month_bounds(payroll.year, payroll.month)[0]:
            raise PayrollError("The payment date cannot be before the payroll month.")
        payroll.status = PayrollStatus.PAID
        payroll.paid_on = paid_on
        payroll.save(update_fields=["status", "paid_on", "updated_at"])
        _notify(payroll, "Salary paid", f"Your salary for {payroll.period_label} was paid on {paid_on:%d %b %Y}.")
        count += 1
    return count


# ---------------------------------------------------------------------------
# Summaries
# ---------------------------------------------------------------------------
def month_summary(year, month):
    from django.db.models import Count, Sum

    rows = Payroll.objects.filter(year=year, month=month)
    totals = rows.aggregate(
        count=Count("id"), basic=Sum("basic_salary"), allowances=Sum("total_allowances"), bonus=Sum("bonus"),
        deductions=Sum("total_deductions"), net=Sum("net_salary"),
    )
    by_status = dict(rows.values_list("status").annotate(n=Count("id")))
    totals = {k: (v if v is not None else ZERO) for k, v in totals.items()}
    totals["gross"] = totals["basic"] + totals["allowances"] + totals["bonus"]
    totals["by_status"] = {s.value: by_status.get(s.value, 0) for s in PayrollStatus}
    totals["eligible"] = employees_for_month(year, month).count()
    return totals
