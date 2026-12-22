"""Payroll: salary structures, monthly runs and payslips (HR); own payslips (employees)."""
import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Prefetch, Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.services import can_manage_account
from core.decorators import hr_required
from departments.models import Department
from employees.models import Employee

from . import services
from .forms import DraftUpdateForm, PaidOnForm, ReasonForm, RunPayrollForm, SalaryStructureForm, parse_period
from .models import Payroll, PayrollStatus, SalaryStructure


def _list_url(year, month, **extra):
    query = "&".join(f"{k}={v}" for k, v in extra.items() if v)
    return f"{reverse('payroll:list')}?month={year:04d}-{month:02d}" + (f"&{query}" if query else "")


def _report_skipped(request, skipped, limit=6):
    if not skipped:
        return
    lines = [f"{employee.full_name}: {reason}" for employee, reason in skipped[:limit]]
    more = f" … and {len(skipped) - limit} more." if len(skipped) > limit else ""
    messages.warning(request, f"Skipped {len(skipped)}: " + "; ".join(lines) + more)


def _month_nav(year, month):
    first = datetime.date(year, month, 1)
    previous = (first - datetime.timedelta(days=1)).replace(day=1)
    following = (first + datetime.timedelta(days=32)).replace(day=1)
    today = timezone.localdate()
    return {
        "year": year, "month": month, "period_value": f"{year:04d}-{month:02d}",
        "period_label": services.period_label(year, month),
        "previous_period": previous.strftime("%Y-%m"),
        "next_period": following.strftime("%Y-%m") if following <= today else None,
        "max_period": today.strftime("%Y-%m"),
    }


# ---------------------------------------------------------------------------
# Monthly payroll (HR)
# ---------------------------------------------------------------------------
@hr_required
def payroll_list(request):
    year, month = parse_period(request.GET.get("month"))
    payrolls = Payroll.objects.with_related().filter(year=year, month=month).order_by("employee__employee_id")
    status = request.GET.get("status", "")
    if status in PayrollStatus.values:
        payrolls = payrolls.filter(status=status)
    department = request.GET.get("department", "")
    if department.isdigit():
        payrolls = payrolls.filter(employee__department_id=department)
    query = request.GET.get("q", "").strip()
    if query:
        payrolls = payrolls.filter(
            Q(employee__employee_id__icontains=query) | Q(employee__user__first_name__icontains=query)
            | Q(employee__user__last_name__icontains=query)
        )
    page = Paginator(payrolls, 25).get_page(request.GET.get("page"))
    summary = services.month_summary(year, month)
    return render(request, "payroll/payroll_list.html", {
        **_month_nav(year, month),
        "page_obj": page, "paginator": page.paginator, "is_paginated": page.has_other_pages(),
        "payrolls": page.object_list, "summary": summary,
        "not_run": max(summary["eligible"] - summary["count"], 0),
        "run_form": RunPayrollForm(initial={"period": f"{year:04d}-{month:02d}"}),
        "paid_form": PaidOnForm(initial={"paid_on": timezone.localdate()}),
        "departments": Department.objects.order_by("name"), "selected_department": department,
        "status_choices": PayrollStatus.choices, "selected_status": status, "q": query,
    })


@hr_required
@require_POST
def run(request):
    form = RunPayrollForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Choose a month to run payroll for.")
        return redirect("payroll:list")
    year, month = form.cleaned_data["period"]
    try:
        result = services.run_payroll(year=year, month=month, acting_user=request.user,
                                      department=form.cleaned_data["department"])
    except services.PayrollError as error:
        messages.error(request, str(error))
    else:
        created = len(result["created"])
        if created:
            messages.success(request, f"{created} draft payroll record{'s' if created != 1 else ''} calculated for "
                                      f"{services.period_label(year, month)}. Review bonuses, then process.")
        elif not result["skipped"]:
            messages.info(request, "Nobody was employed in that month.")
        _report_skipped(request, result["skipped"])
    return redirect(_list_url(year, month))


@hr_required
@require_POST
def process_month(request):
    year, month = parse_period(request.POST.get("month"))
    processed, errors = services.process_month(year=year, month=month, acting_user=request.user)
    if processed:
        messages.success(request, f"{len(processed)} payroll record{'s' if len(processed) != 1 else ''} processed "
                                  "and payslips issued.")
    elif not errors:
        messages.info(request, "There were no drafts to process.")
    _report_skipped(request, errors)
    return redirect(_list_url(year, month))


@hr_required
@require_POST
def mark_month_paid(request):
    year, month = parse_period(request.POST.get("month"))
    form = PaidOnForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter the payment date.")
        return redirect(_list_url(year, month))
    processed = Payroll.objects.filter(year=year, month=month, status=PayrollStatus.PROCESSED)
    try:
        count = services.mark_paid(list(processed), paid_on=form.cleaned_data["paid_on"], acting_user=request.user)
    except services.PayrollError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"{count} payroll record{'s' if count != 1 else ''} marked as paid."
                         if count else "There was no processed payroll to mark as paid.")
    return redirect(_list_url(year, month))


# ---------------------------------------------------------------------------
# One payroll record
# ---------------------------------------------------------------------------
def _visible_payroll(request, pk):
    """HR see every record; employees only their own issued records (anything else is 404)."""
    payrolls = Payroll.objects.with_related()
    if not request.user.is_hr_or_admin:
        payrolls = payrolls.issued().filter(employee__user=request.user)
    return get_object_or_404(payrolls, pk=pk)


@login_required
def detail(request, pk):
    payroll = _visible_payroll(request, pk)
    context = {"payroll": payroll, "is_hr": request.user.is_hr_or_admin}
    if request.user.is_hr_or_admin:
        context.update({
            "draft_form": DraftUpdateForm(initial={"bonus": payroll.bonus, "remarks": payroll.remarks}),
            "can_set_bonus": can_manage_account(request.user, payroll.employee.user),
            "paid_form": PaidOnForm(initial={"paid_on": timezone.localdate()}),
            "reason_form": ReasonForm(),
        })
    return render(request, "payroll/payroll_detail.html", context)


def _payroll_action(request, pk, action, success):
    payroll = get_object_or_404(Payroll.objects.select_related("employee__user"), pk=pk)
    try:
        result = action(payroll)
    except services.PayrollError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, success(payroll))
        if result == "deleted":
            return redirect(_list_url(payroll.year, payroll.month))
    return redirect("payroll:detail", pk)


@hr_required
@require_POST
def update_draft(request, pk):
    form = DraftUpdateForm(request.POST)
    if not form.is_valid():
        messages.error(request, " ".join(e for errors in form.errors.values() for e in errors))
        return redirect("payroll:detail", pk)
    data = form.cleaned_data
    return _payroll_action(
        request, pk,
        lambda p: services.update_draft(p, bonus=data["bonus"], remarks=data["remarks"], acting_user=request.user),
        lambda p: "Draft updated and recalculated.",
    )


@hr_required
@require_POST
def recalculate(request, pk):
    return _payroll_action(request, pk, lambda p: services.recalculate(p, acting_user=request.user),
                           lambda p: "Recalculated with the latest salary and leave.")


@hr_required
@require_POST
def process(request, pk):
    return _payroll_action(request, pk, lambda p: services.process_payroll(p, acting_user=request.user),
                           lambda p: f"Payroll processed and payslip issued for {p.employee.full_name}.")


@hr_required
@require_POST
def revert(request, pk):
    form = ReasonForm(request.POST)
    reason = form.cleaned_data["reason"] if form.is_valid() else ""
    return _payroll_action(request, pk,
                           lambda p: services.revert_to_draft(p, acting_user=request.user, reason=reason),
                           lambda p: "Payroll reopened as a draft; the payslip was withdrawn.")


@hr_required
@require_POST
def mark_paid(request, pk):
    form = PaidOnForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Enter a valid payment date.")
        return redirect("payroll:detail", pk)
    return _payroll_action(
        request, pk,
        lambda p: services.mark_paid([p], paid_on=form.cleaned_data["paid_on"], acting_user=request.user),
        lambda p: "Marked as paid.",
    )


@hr_required
@require_POST
def delete(request, pk):
    def action(payroll):
        services.delete_draft(payroll, acting_user=request.user)
        return "deleted"
    return _payroll_action(request, pk, action, lambda p: f"Draft for {p.employee.full_name} deleted.")


@hr_required
@require_POST
def regenerate(request, pk):
    return _payroll_action(request, pk, lambda p: services.regenerate_payslip(p, acting_user=request.user),
                           lambda p: "Payslip PDF regenerated.")


@login_required
def payslip(request, pk):
    """Serve the PDF after the same ownership check as the detail page (others get 404)."""
    payroll = _visible_payroll(request, pk)
    slip = getattr(payroll, "payslip", None) if payroll.is_issued else None
    if slip is None or not slip.pdf_file:
        raise Http404("No payslip for this payroll.")
    try:
        handle = slip.pdf_file.open("rb")
    except FileNotFoundError:
        raise Http404("Payslip file missing; ask HR to regenerate it.")
    response = FileResponse(handle, content_type="application/pdf",
                            as_attachment=request.GET.get("download") == "1", filename=slip.download_name)
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


# ---------------------------------------------------------------------------
# Salary structures (HR)
# ---------------------------------------------------------------------------
@hr_required
def salary_list(request):
    today = timezone.localdate()
    employees = Employee.objects.with_related().current().prefetch_related(
        Prefetch("salary_structures", to_attr="current_structures",
                 queryset=SalaryStructure.objects.effective_on(today)),
    ).order_by("employee_id")
    query = request.GET.get("q", "").strip()
    if query:
        employees = employees.filter(
            Q(employee_id__icontains=query) | Q(user__first_name__icontains=query) | Q(user__last_name__icontains=query)
        )
    department = request.GET.get("department", "")
    if department.isdigit():
        employees = employees.filter(department_id=department)
    rows = [(e, e.current_structures[0] if e.current_structures else None) for e in employees]
    if request.GET.get("missing") == "1":
        rows = [row for row in rows if row[1] is None]
    page = Paginator(rows, 25).get_page(request.GET.get("page"))
    return render(request, "payroll/salary_list.html", {
        "page_obj": page, "paginator": page.paginator, "is_paginated": page.has_other_pages(), "rows": page.object_list,
        "missing_count": sum(1 for _, s in rows if s is None) if request.GET.get("missing") != "1" else len(rows),
        "departments": Department.objects.order_by("name"), "selected_department": department, "q": query,
        "missing": request.GET.get("missing") == "1",
    })


@hr_required
def salary_history(request, pk):
    employee = get_object_or_404(Employee.objects.with_related(), pk=pk)
    current = services.current_structure(employee)
    structures = employee.salary_structures.select_related("created_by").order_by("-effective_from")
    return render(request, "payroll/salary_history.html", {
        "employee": employee, "structures": structures, "current": current,
        "payrolls": employee.payrolls.select_related("payslip").order_by("-year", "-month")[:12],
        "can_manage": can_manage_account(request.user, employee.user),
        "locked_ids": set(employee.payrolls.issued().values_list("salary_structure_id", flat=True)),
    })


@hr_required
def salary_form(request, employee_pk=None, pk=None):
    if pk:
        structure = get_object_or_404(SalaryStructure.objects.select_related("employee__user"), pk=pk)
        employee = structure.employee
    else:
        employee = get_object_or_404(Employee.objects.with_related(), pk=employee_pk)
        latest = employee.salary_structures.order_by("-effective_from").first()
        structure = SalaryStructure(employee=employee)
        if latest and request.method == "GET":  # start from the previous figures
            for field in ("basic_salary", *SalaryStructure.ALLOWANCE_FIELDS, *SalaryStructure.DEDUCTION_FIELDS):
                setattr(structure, field, getattr(latest, field))
    initial = {} if pk else {"effective_from": max(employee.joining_date, timezone.localdate().replace(day=1))}
    form = SalaryStructureForm(request.POST or None, instance=structure, initial=initial)
    if request.method == "POST" and form.is_valid():
        try:
            services.save_structure(form.save(commit=False), acting_user=request.user)
        except services.PayrollError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, f"Salary structure saved for {employee.full_name}.")
            return redirect("payroll:salary_history", employee.pk)
    return render(request, "payroll/salary_form.html", {
        "form": form, "employee": employee, "structure": structure if pk else None,
        "can_manage": can_manage_account(request.user, employee.user),
    })


# ---------------------------------------------------------------------------
# Employee self-service
# ---------------------------------------------------------------------------
@login_required
def my_payslips(request):
    employee = getattr(request.user, "employee", None)
    context = {"employee": employee}
    if employee is not None:
        payrolls = employee.payrolls.issued().select_related("payslip").order_by("-year", "-month")
        page = Paginator(payrolls, 12).get_page(request.GET.get("page"))
        context.update({
            "current": services.current_structure(employee),
            "page_obj": page, "paginator": page.paginator, "is_paginated": page.has_other_pages(),
            "payrolls": page.object_list,
        })
    return render(request, "payroll/my_payslips.html", context)
