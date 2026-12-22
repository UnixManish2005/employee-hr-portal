"""Leave: employee self-service (apply, cancel, history) and HR review and configuration."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.decorators import hr_required
from departments.models import Department
from employees.models import Employee

from . import services
from .forms import BalanceAdjustForm, HRLeaveEntryForm, LeaveRequestForm, LeaveTypeForm, ReviewForm
from .models import LeaveApplication, LeaveBalance, LeaveStatus, LeaveType


def _year(request):
    today = timezone.localdate()
    value = request.GET.get("year", "")
    if value.isdigit() and 2000 <= int(value) <= today.year + 1:
        return int(value)
    return today.year


def _year_choices(employee=None):
    today = timezone.localdate()
    first = employee.joining_date.year if employee else today.year - 2
    return list(range(today.year + 1, max(first, today.year - 5) - 1, -1))


# ---------------------------------------------------------------------------
# Employee self-service
# ---------------------------------------------------------------------------
@login_required
def my_leave(request):
    employee = getattr(request.user, "employee", None)
    year = _year(request)
    context = {"employee": employee, "year": year}
    if employee is not None:
        # All requests (newest first); the year selector applies to the balances.
        applications = LeaveApplication.objects.filter(employee=employee).select_related("leave_type", "reviewed_by")
        page = Paginator(applications, 15).get_page(request.GET.get("page"))
        context.update({
            "balances": services.balance_summary(employee, year),
            "page_obj": page, "paginator": page.paginator, "is_paginated": page.has_other_pages(),
            "applications": page.object_list,
            "years": _year_choices(employee),
            "can_apply": employee.is_current,
        })
    return render(request, "leave_management/my_leave.html", context)


@login_required
def apply(request):
    employee = getattr(request.user, "employee", None)
    if employee is None or not employee.is_current:
        messages.error(request, "Only current employees with an employee record can apply for leave.")
        return redirect("leave_management:my")

    form = LeaveRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            application = services.apply_for_leave(
                employee=employee, leave_type=data["leave_type"], start_date=data["start_date"],
                end_date=data["end_date"], reason=data["reason"],
            )
        except services.LeaveError as error:
            form.add_error(None, str(error))
        else:
            messages.success(
                request,
                f"Leave request sent: {application.leave_type.name}, {application.date_range_display} "
                f"({services.format_days(application.total_days)}). HR will review it.",
            )
            return redirect("leave_management:detail", application.pk)
    return render(request, "leave_management/apply.html", {
        "form": form, "balances": services.balance_summary(employee),
    })


def _visible_application(request, pk):
    application = get_object_or_404(LeaveApplication.objects.with_related(), pk=pk)
    if not request.user.is_hr_or_admin and application.employee.user_id != request.user.pk:
        raise PermissionDenied
    return application


@login_required
def detail(request, pk):
    application = _visible_application(request, pk)
    is_own = application.employee.user_id == request.user.pk
    can_review = request.user.is_hr_or_admin and (not is_own or request.user.is_super_admin)
    context = {"application": application, "is_own": is_own, "can_review": can_review}
    if can_review:
        context["review_form"] = ReviewForm()
        context["balances"] = services.balance_summary(application.employee, application.start_date.year)
        context["overlapping_team"] = (
            LeaveApplication.objects.with_related()
            .filter(employee__department=application.employee.department, status=LeaveStatus.APPROVED)
            .overlapping(application.start_date, application.end_date)
            .exclude(employee=application.employee)[:10]
        )
    return render(request, "leave_management/detail.html", context)


@login_required
@require_POST
def cancel(request, pk):
    application = _visible_application(request, pk)
    try:
        services.cancel_leave(application, acting_user=request.user)
    except services.LeaveError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Your leave request was cancelled.")
    return redirect("leave_management:detail", pk)


# ---------------------------------------------------------------------------
# HR
# ---------------------------------------------------------------------------
STATUS_TABS = [
    ("PENDING", "Pending"), ("APPROVED", "Approved"), ("REJECTED", "Rejected"),
    ("CANCELLED", "Cancelled"), ("all", "All"),
]


@hr_required
def review_list(request):
    status = request.GET.get("status", "PENDING")
    if status not in dict(STATUS_TABS):
        status = "PENDING"
    applications = LeaveApplication.objects.with_related()
    counts = dict(applications.values_list("status").annotate(n=Count("id")))
    if status != "all":
        applications = applications.filter(status=status)

    query = request.GET.get("q", "").strip()
    if query:
        applications = applications.filter(
            Q(employee__employee_id__icontains=query) | Q(employee__user__first_name__icontains=query)
            | Q(employee__user__last_name__icontains=query)
        )
    department = request.GET.get("department", "")
    if department.isdigit():
        applications = applications.filter(employee__department_id=department)
    leave_type = request.GET.get("type", "")
    if leave_type.isdigit():
        applications = applications.filter(leave_type_id=leave_type)
    # Oldest pending first, so nothing waits too long; other tabs newest first.
    applications = applications.order_by("created_at") if status == "PENDING" else applications.order_by("-start_date")

    page = Paginator(applications, 15).get_page(request.GET.get("page"))
    return render(request, "leave_management/review_list.html", {
        "page_obj": page, "paginator": page.paginator, "is_paginated": page.has_other_pages(),
        "applications": page.object_list,
        "tabs": [(value, label, counts.get(value) if value != "all" else sum(counts.values()))
                 for value, label in STATUS_TABS],
        "status": status, "q": query,
        "departments": Department.objects.order_by("name"), "selected_department": department,
        "leave_types": LeaveType.objects.order_by("name"), "selected_type": leave_type,
        "today": timezone.localdate(),
    })


@hr_required
@require_POST
def review(request, pk):
    application = get_object_or_404(LeaveApplication, pk=pk)
    form = ReviewForm(request.POST)
    if not form.is_valid():
        messages.error(request, " ".join(e for errors in form.errors.values() for e in errors))
        return redirect("leave_management:detail", pk)
    decision, remarks = form.cleaned_data["decision"], form.cleaned_data["remarks"]
    action = {"approve": services.approve_leave, "reject": services.reject_leave, "revoke": services.revoke_leave}
    try:
        application = action[decision](application, acting_user=request.user, remarks=remarks)
    except services.LeaveError as error:
        messages.error(request, str(error))
        return redirect("leave_management:detail", pk)
    verb = {"approve": "approved", "reject": "rejected", "revoke": "revoked"}[decision]
    messages.success(request, f"Leave for {application.employee.full_name} ({application.date_range_display}) {verb}.")
    return redirect(f"{reverse('leave_management:review_list')}?status={'PENDING' if decision != 'revoke' else 'CANCELLED'}")


@hr_required
def record(request):
    initial = {}
    if request.GET.get("employee", "").isdigit():
        initial["employee"] = request.GET["employee"]
    form = HRLeaveEntryForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            application = services.record_leave(
                employee=data["employee"], leave_type=data["leave_type"], start_date=data["start_date"],
                end_date=data["end_date"], reason=data["reason"], acting_user=request.user,
            )
        except services.LeaveError as error:
            form.add_error(None, str(error))
        else:
            messages.success(
                request,
                f"Leave recorded and approved for {application.employee.full_name}: "
                f"{application.date_range_display} ({services.format_days(application.total_days)}).",
            )
            return redirect("leave_management:detail", application.pk)
    return render(request, "leave_management/record_form.html", {"form": form})


@hr_required
def employee_balances(request, pk):
    employee = get_object_or_404(Employee.objects.with_related(), pk=pk)
    year = _year(request)
    return render(request, "leave_management/employee_balances.html", {
        "employee": employee, "year": year, "years": _year_choices(employee),
        "balances": services.balance_summary(employee, year),
        "applications": LeaveApplication.objects.filter(employee=employee, start_date__year=year)
        .select_related("leave_type", "reviewed_by"),
        "can_adjust": employee.user_id != request.user.pk or request.user.is_super_admin,
    })


@hr_required
@require_POST
def adjust_balance(request, pk):
    balance = get_object_or_404(LeaveBalance.objects.select_related("employee__user", "leave_type"), pk=pk)
    form = BalanceAdjustForm(request.POST)
    target = f"{reverse('leave_management:employee_balances', args=[balance.employee_id])}?year={balance.year}"
    if not form.is_valid():
        messages.error(request, " ".join(form.errors["allocated_days"]))
        return redirect(target)
    try:
        services.adjust_allocation(balance, allocated_days=form.cleaned_data["allocated_days"], acting_user=request.user)
    except services.LeaveError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, f"{balance.leave_type.name} allocation for {balance.year} updated.")
    return redirect(target)


# ---------------------------------------------------------------------------
# Leave types
# ---------------------------------------------------------------------------
@hr_required
def type_list(request):
    types = LeaveType.objects.annotate(request_count=Count("applications")).order_by("-is_active", "-is_paid", "name")
    return render(request, "leave_management/type_list.html", {"types": types})


@hr_required
def type_form(request, pk=None):
    leave_type = get_object_or_404(LeaveType, pk=pk) if pk else None
    form = LeaveTypeForm(request.POST or None, instance=leave_type)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, f"Leave type '{saved.name}' saved."
                         + (" Existing balances keep their allocation; adjust them per employee if needed."
                            if leave_type and "annual_allocation" in form.changed_data else ""))
        return redirect("leave_management:type_list")
    return render(request, "leave_management/type_form.html", {"form": form, "leave_type": leave_type})


@hr_required
@require_POST
def type_delete(request, pk):
    leave_type = get_object_or_404(LeaveType, pk=pk)
    if leave_type.applications.exists() or leave_type.balances.filter(used_days__gt=0).exists():
        messages.error(request, f"'{leave_type.name}' has been used, so it cannot be deleted. Mark it inactive instead.")
    else:
        leave_type.balances.all().delete()
        leave_type.delete()
        messages.success(request, f"Leave type '{leave_type.name}' deleted.")
    return redirect("leave_management:type_list")
