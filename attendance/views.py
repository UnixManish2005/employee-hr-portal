"""Attendance: employee check-in/out and history, HR monitoring and corrections."""
import datetime

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.decorators import hr_required
from departments.models import Department
from employees.models import Employee

from . import services
from .forms import CheckInForm, HRAttendanceForm, parse_day, parse_month
from .models import Attendance, AttendanceStatus


def _month_navigation(year, month):
    first = datetime.date(year, month, 1)
    previous = (first - datetime.timedelta(days=1)).replace(day=1)
    following = (first + datetime.timedelta(days=32)).replace(day=1)
    today = timezone.localdate()
    return {
        "month_value": f"{year:04d}-{month:02d}",
        "month_label": first.strftime("%B %Y"),
        "previous_month": previous.strftime("%Y-%m"),
        "next_month": following.strftime("%Y-%m") if following <= today else None,
        "max_month": today.strftime("%Y-%m"),
    }


# ---------------------------------------------------------------------------
# Employee self-service
# ---------------------------------------------------------------------------
@login_required
def my_attendance(request):
    employee = getattr(request.user, "employee", None)
    year, month = parse_month(request.GET.get("month"))
    context = {
        "employee": employee,
        "today": timezone.localdate(),
        "check_in_form": CheckInForm(),
        **_month_navigation(year, month),
    }
    if employee is not None:
        context["today_record"] = services.today_record(employee)
        context["summary"] = services.monthly_summary(employee, year, month)
        context["can_record_today"] = (
            employee.is_current and services.employed_on(employee, timezone.localdate())
        )
    return render(request, "attendance/my_attendance.html", context)


def _back_to(request, default="attendance:my"):
    target = request.POST.get("next", "")
    allowed = {reverse("attendance:my"), reverse("dashboard:employee"), reverse("dashboard:hr"),
               reverse("dashboard:super_admin")}
    return redirect(target if target in allowed else default)


@login_required
@require_POST
def check_in_view(request):
    form = CheckInForm(request.POST)
    wfh = form.is_valid() and form.cleaned_data["wfh"]
    try:
        record = services.check_in(getattr(request.user, "employee", None), wfh=wfh)
    except services.AttendanceError as error:
        messages.error(request, str(error))
    else:
        time = timezone.localtime(record.check_in).strftime("%H:%M")
        if record.status == AttendanceStatus.LATE:
            messages.warning(request, f"Checked in at {time}. This is after the office start time, so today is marked Late.")
        else:
            messages.success(request, f"Checked in at {time} ({record.get_status_display()}). Have a good day!")
    return _back_to(request)


@login_required
@require_POST
def check_out_view(request):
    try:
        record = services.check_out(getattr(request.user, "employee", None))
    except services.AttendanceError as error:
        messages.error(request, str(error))
    else:
        time = timezone.localtime(record.check_out).strftime("%H:%M")
        text = f"Checked out at {time}. You worked {record.work_hours} hours today."
        if record.status == AttendanceStatus.HALF_DAY:
            messages.warning(request, text + " This is below the full-day threshold, so today is marked Half day.")
        else:
            messages.success(request, text)
    return _back_to(request)


# ---------------------------------------------------------------------------
# HR
# ---------------------------------------------------------------------------
STATUS_FILTER_CHOICES = [
    ("", "All statuses"),
    ("attended", "Attended (present, late, WFH, half day)"),
    (AttendanceStatus.PRESENT, "Present"),
    (AttendanceStatus.LATE, "Late"),
    (AttendanceStatus.WFH, "Work from home"),
    (AttendanceStatus.HALF_DAY, "Half day"),
    ("absent", "Absent"),
    ("not_checked_in", "Not checked in"),
    ("on_leave", "On leave"),
]


@hr_required
def monitor(request):
    day = parse_day(request.GET.get("date"))
    if day > timezone.localdate():
        day = timezone.localdate()
    department = None
    if request.GET.get("department", "").isdigit():
        department = Department.objects.filter(pk=request.GET["department"]).first()

    overview = services.daily_overview(day, department)
    rows = overview["rows"]

    status = request.GET.get("status", "")
    if status == "attended":
        rows = [r for r in rows if r["key"] in (AttendanceStatus.PRESENT, AttendanceStatus.LATE,
                                                 AttendanceStatus.WFH, AttendanceStatus.HALF_DAY)]
    elif status == "absent":
        rows = [r for r in rows if r["key"] in (AttendanceStatus.ABSENT, "absent")]
    elif status:
        rows = [r for r in rows if r["key"] == status]

    query = request.GET.get("q", "").strip().lower()
    if query:
        rows = [r for r in rows if query in r["employee"].full_name.lower()
                or query in r["employee"].employee_id.lower()]

    page = Paginator(rows, 25).get_page(request.GET.get("page"))
    return render(request, "attendance/monitor.html", {
        "overview": overview,
        "page_obj": page, "paginator": page.paginator, "is_paginated": page.has_other_pages(),
        "rows": page.object_list,
        "day": day, "is_today": day == timezone.localdate(),
        "previous_day": day - datetime.timedelta(days=1),
        "next_day": day + datetime.timedelta(days=1) if day < timezone.localdate() else None,
        "departments": Department.objects.order_by("name"),
        "selected_department": request.GET.get("department", ""),
        "status_choices": STATUS_FILTER_CHOICES, "selected_status": status,
        "q": request.GET.get("q", ""),
    })


@hr_required
def employee_history(request, pk):
    employee = get_object_or_404(Employee.objects.with_related(), pk=pk)
    year, month = parse_month(request.GET.get("month"))
    return render(request, "attendance/employee_history.html", {
        "employee": employee,
        "summary": services.monthly_summary(employee, year, month),
        "today": timezone.localdate(),
        **_month_navigation(year, month),
    })


@hr_required
def record_attendance(request):
    """Create or correct a record. ?employee=<id>&date=YYYY-MM-DD pre-fills the form."""
    if request.method == "POST":
        form = HRAttendanceForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            try:
                record, created = services.hr_record_attendance(
                    employee=data["employee"], day=data["date"], status=data["status"],
                    check_in_time=data["check_in_time"], check_out_time=data["check_out_time"],
                    remarks=data["remarks"], acting_user=request.user,
                )
            except services.AttendanceError as error:
                messages.error(request, str(error))
            else:
                verb = "recorded" if created else "corrected"
                messages.success(request, f"Attendance {verb} for {record.employee.full_name} on {record.date:%d %b %Y}.")
                return redirect(f"{reverse('attendance:monitor')}?date={record.date.isoformat()}")
        else:
            messages.error(request, "Please correct the errors below.")
        existing = None
    else:
        initial = {"date": parse_day(request.GET.get("date"))}
        existing = None
        employee_id = request.GET.get("employee", "")
        if employee_id.isdigit():
            initial["employee"] = employee_id
            existing = Attendance.objects.filter(employee_id=employee_id, date=initial["date"]).first()
        if existing:
            tz = timezone.get_current_timezone()
            initial.update({
                "status": existing.status,
                "check_in_time": existing.check_in.astimezone(tz).time() if existing.check_in else None,
                "check_out_time": existing.check_out.astimezone(tz).time() if existing.check_out else None,
                "remarks": existing.remarks,
            })
        form = HRAttendanceForm(initial=initial)
    return render(request, "attendance/record_form.html", {"form": form, "existing": existing})
