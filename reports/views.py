"""Reports (HR and Super Admin only): HTML preview with filters, and PDF / Excel downloads of the same data."""
from django.http import HttpResponse
from django.shortcuts import render
from django.http import Http404

from core.decorators import hr_required
from core.models import SystemSetting

from . import forms, services
from .builders import to_pdf, to_xlsx

REPORTS = {
    "employee-directory": {
        "title": "Employee directory", "icon": "person-lines-fill", "form": forms.DirectoryForm,
        "build": services.employee_directory,
        "description": "Everyone's ID, department, designation, type, joining date and work contact details.",
    },
    "department-summary": {
        "title": "Department-wise summary", "icon": "diagram-3", "form": forms.DepartmentForm,
        "build": services.department_summary,
        "description": "Headcount, notice period, joiners, leavers and average tenure per department.",
    },
    "attendance": {
        "title": "Monthly attendance", "icon": "calendar-check", "form": forms.AttendanceForm,
        "build": services.monthly_attendance,
        "description": "Present, late, WFH, half days, absences, leave and attendance % per employee for a month.",
    },
    "leave": {
        "title": "Leave report", "icon": "calendar2-x", "form": forms.LeaveForm, "build": services.leave_report,
        "description": "Leave requests in a period with type, days, status and reviewer; approved days by type.",
    },
    "payroll": {
        "title": "Monthly payroll", "icon": "cash-stack", "form": forms.PayrollForm, "build": services.monthly_payroll,
        "description": "Basic, allowances, bonus, deductions and net pay per employee, with totals.",
    },
}
CONTENT_TYPES = {
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


@hr_required
def index(request):
    return render(request, "reports/index.html", {"reports": REPORTS})


@hr_required
def report(request, slug):
    definition = REPORTS.get(slug)
    if definition is None:
        raise Http404("Unknown report.")
    params = request.GET.copy()
    export = params.pop("format", [""])[0]
    form = definition["form"](params or None)
    context = {"definition": definition, "slug": slug, "form": form, "reports": REPORTS}
    if not form.is_valid():
        return render(request, "reports/report.html", context, status=200 if export == "" else 400)

    result = definition["build"](**form.cleaned_data)
    result.filters = form.filter_labels()
    result.generated_by = request.user.get_full_name() or request.user.username
    if export in CONTENT_TYPES:
        company = SystemSetting.load().company_name
        content = to_pdf(result, company) if export == "pdf" else to_xlsx(result, company)
        response = HttpResponse(content, content_type=CONTENT_TYPES[export])
        response["Content-Disposition"] = f'attachment; filename="{result.filename_base}.{export}"'
        response["Cache-Control"] = "private, no-store"
        return response
    if export:
        raise Http404("Unknown format.")
    context.update({"report": result, "query": params.urlencode()})
    return render(request, "reports/report.html", context)
