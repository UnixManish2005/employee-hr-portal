"""Role-specific dashboards. /dashboard/ sends each user to the right one."""
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from accounts.models import Role
from attendance import services as attendance_services
from attendance.forms import CheckInForm
from core.decorators import hr_required, super_admin_required
from leave_management import services as leave_services
from leave_management.models import LeaveApplication, LeaveStatus

from . import selectors


@login_required
def home(request):
    destination = {
        Role.SUPER_ADMIN: "dashboard:super_admin",
        Role.HR_ADMIN: "dashboard:hr",
    }.get(request.user.role, "dashboard:employee")
    return redirect(destination)


def _hr_context():
    return {
        "workforce": selectors.workforce_summary(),
        "recent_joiners": selectors.recent_joiners(),
        "attendance_today": selectors.attendance_today(),
        "leave": selectors.leave_overview(),
        "payroll": selectors.payroll_overview(),
    }


@super_admin_required
def super_admin_dashboard(request):
    return render(request, "dashboard/super_admin.html", {
        **_hr_context(),
        "summary": selectors.account_summary(),
    })


@hr_required
def hr_dashboard(request):
    return render(request, "dashboard/hr.html", _hr_context())


@login_required
def employee_dashboard(request):
    employee = getattr(request.user, "employee", None)
    context = {"employee": employee}
    if employee is not None:
        today = timezone.localdate()
        context.update({
            "today_record": attendance_services.today_record(employee),
            "can_record_today": employee.is_current and attendance_services.employed_on(employee, today),
            "check_in_form": CheckInForm(),
            "month_summary": attendance_services.monthly_summary(employee, today.year, today.month),
            "leave_balances": leave_services.balance_summary(employee),
            "upcoming_leave": LeaveApplication.objects.filter(
                employee=employee, status__in=(LeaveStatus.PENDING, LeaveStatus.APPROVED), end_date__gte=today,
            ).select_related("leave_type").order_by("start_date")[:3],
            "latest_payslip": employee.payrolls.issued().order_by("-year", "-month").first(),
        })
    return render(request, "dashboard/employee.html", context)
