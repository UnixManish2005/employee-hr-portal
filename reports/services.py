"""
The five reports (FR-8.1). Each function takes cleaned filter values and returns a Report.
Reports only read from other modules and reuse their rules (e.g. the attendance
percentage comes from attendance.services.monthly_summary), so a report never
disagrees with the screen it summarises.
"""
import calendar
from collections import Counter
from decimal import Decimal

from django.db.models import Count, Q

from attendance import services as attendance_services
from core.money import format_inr
from departments.models import Department
from employees.models import CURRENT_STATUSES, EXITED_STATUSES, Employee, EmploymentStatus
from leave_management.models import LeaveApplication, LeaveStatus
from payroll import services as payroll_services
from payroll.models import Payroll, PayrollStatus

from .builders import DATE, DAYS, INT, LONGTEXT, MONEY, PERCENT, Column, Report

ZERO = Decimal("0")


def _period_label(year, month):
    return f"{calendar.month_name[month]} {year}"


# ---------------------------------------------------------------------------
# 1. Employee directory
# ---------------------------------------------------------------------------
def employee_directory(*, status="current", department=None, employment_type="", **_):
    employees = Employee.objects.with_related().order_by("employee_id")
    if status == "current":
        employees = employees.filter(employment_status__in=CURRENT_STATUSES)
    elif status == "former":
        employees = employees.filter(employment_status__in=EXITED_STATUSES)
    if department:
        employees = employees.filter(department=department)
    if employment_type:
        employees = employees.filter(employment_type=employment_type)
    rows = [{
        "employee_id": e.employee_id, "name": e.full_name, "department": e.department.name,
        "designation": e.designation.title, "type": e.get_employment_type_display(),
        "joining_date": e.joining_date, "email": e.email, "phone": e.phone,
        "manager": e.reporting_manager.full_name if e.reporting_manager else "",
        "status": e.get_employment_status_display(), "exit_date": e.exit_date,
    } for e in employees.select_related("reporting_manager__user")]
    by_type = Counter(row["type"] for row in rows)
    columns = [
        Column("employee_id", "Employee ID", width=0.8), Column("name", "Name", width=1.3),
        Column("department", "Department", width=1.1), Column("designation", "Designation", width=1.4),
        Column("type", "Type", width=0.8), Column("joining_date", "Joined", DATE, width=0.8),
        Column("email", "Email", width=1.8), Column("phone", "Phone", width=0.9),
        Column("manager", "Reporting manager", width=1.2), Column("status", "Status", width=0.8),
    ]
    if status != "current":
        columns.append(Column("exit_date", "Last day", DATE, width=0.8))
    return Report(
        slug="employee-directory", title="Employee Directory", columns=columns, rows=rows,
        summary=[("Employees", len(rows))] + sorted(by_type.items()),
        note="Contact details are for internal use only. Home address, date of birth and salary are not included.",
    )


# ---------------------------------------------------------------------------
# 2. Department-wise summary
# ---------------------------------------------------------------------------
def department_summary(*, start_date, end_date, department=None, **_):
    departments = Department.objects.select_related("head__user").annotate(
        designations_count=Count("designations", distinct=True),
        current=Count("employees", filter=Q(employees__employment_status__in=CURRENT_STATUSES), distinct=True),
        on_notice=Count("employees", filter=Q(employees__employment_status=EmploymentStatus.ON_NOTICE), distinct=True),
        joined=Count("employees", filter=Q(employees__joining_date__range=(start_date, end_date)), distinct=True),
        left=Count("employees", filter=Q(employees__exit_date__range=(start_date, end_date)), distinct=True),
    ).order_by("name")
    if department:
        departments = departments.filter(pk=department.pk)
    today = end_date
    tenure = {}
    for dept_id, joining in Employee.objects.current().values_list("department_id", "joining_date"):
        tenure.setdefault(dept_id, []).append((today - joining).days / 365.25)
    rows = []
    for d in departments:
        years = tenure.get(d.pk, [])
        rows.append({
            "name": d.name, "code": d.code, "head": d.head.full_name if d.head else "",
            "designations": d.designations_count, "current": d.current, "on_notice": d.on_notice,
            "joined": d.joined, "left": d.left,
            "tenure": Decimal(str(round(sum(years) / len(years), 1))) if years else None,
            "status": "Active" if d.is_active else "Inactive",
        })
    totals = {key: sum(r[key] for r in rows) for key in ("current", "on_notice", "joined", "left")}
    return Report(
        slug="department-summary", title="Department-wise Summary", rows=rows, totals=totals,
        columns=[
            Column("name", "Department", width=1.5), Column("code", "Code", width=0.6),
            Column("head", "Head", width=1.4), Column("designations", "Designations", INT, width=0.9),
            Column("current", "Current staff", INT, width=0.9), Column("on_notice", "On notice", INT, width=0.8),
            Column("joined", "Joined", INT, width=0.7), Column("left", "Left", INT, width=0.6),
            Column("tenure", "Avg. tenure (yrs)", DAYS, width=1.0), Column("status", "Status", width=0.7),
        ],
        summary=[("Current staff", totals["current"]), ("Joined in period", totals["joined"]),
                 ("Left in period", totals["left"])],
        filename_suffix=f"{start_date:%Y%m%d}-{end_date:%Y%m%d}",
        note="Joined and Left count employees whose joining date or last working day falls in the period.",
    )


# ---------------------------------------------------------------------------
# 3. Monthly attendance
# ---------------------------------------------------------------------------
def monthly_attendance(*, month, department=None, **_):
    year, month_number = month
    start, end = attendance_services.month_bounds(year, month_number)
    employees = (Employee.objects.with_related().filter(joining_date__lte=end).exclude(exit_date__lt=start)
                 .order_by("employee_id"))
    if department:
        employees = employees.filter(department=department)
    rows = []
    for e in employees:
        s = attendance_services.monthly_summary(e, year, month_number)
        rows.append({
            "employee_id": e.employee_id, "name": e.full_name, "department": e.department.name,
            "working_days": s["working_days"], "present": s["present"], "late": s["late"], "wfh": s["wfh"],
            "half_day": s["half_day"], "absent": s["absent"], "on_leave": s["on_leave"],
            "hours": s["total_hours"], "percentage": s["attendance_percentage"],
        })
    keys = ("present", "late", "wfh", "half_day", "absent", "on_leave")
    totals = {key: sum(r[key] for r in rows) for key in keys}
    totals["hours"] = sum((r["hours"] for r in rows), ZERO)
    percentages = [r["percentage"] for r in rows if r["percentage"] is not None]
    average = (sum(percentages) / len(percentages)).quantize(Decimal("0.1")) if percentages else None
    return Report(
        slug="attendance", title=f"Monthly Attendance · {_period_label(year, month_number)}", rows=rows, totals=totals,
        columns=[
            Column("employee_id", "Employee ID", width=0.8), Column("name", "Name", width=1.4),
            Column("department", "Department", width=1.2), Column("working_days", "Working days", INT, width=0.8),
            Column("present", "Present", INT, width=0.7), Column("late", "Late", INT, width=0.6),
            Column("wfh", "WFH", INT, width=0.6), Column("half_day", "Half day", INT, width=0.7),
            Column("absent", "Absent", INT, width=0.7), Column("on_leave", "On leave", INT, width=0.7),
            Column("hours", "Hours", DAYS, width=0.7), Column("percentage", "Attendance %", PERCENT, width=0.9),
        ],
        summary=[("Employees", len(rows)), ("Average attendance", f"{average}%" if average is not None else "—")],
        filename_suffix=f"{year:04d}-{month_number:02d}",
        note="Working days count weekdays within each person's employment, up to today. A past working day with no "
             "record counts as Absent. Approved leave is shown separately and is not counted as absence.",
    )


# ---------------------------------------------------------------------------
# 4. Leave
# ---------------------------------------------------------------------------
def leave_report(*, start_date, end_date, department=None, leave_type=None, status="", **_):
    applications = (LeaveApplication.objects.with_related().overlapping(start_date, end_date)
                    .select_related("reviewed_by").order_by("start_date", "employee__employee_id"))
    if department:
        applications = applications.filter(employee__department=department)
    if leave_type:
        applications = applications.filter(leave_type=leave_type)
    if status:
        applications = applications.filter(status=status)
    rows = [{
        "employee_id": a.employee.employee_id, "name": a.employee.full_name, "department": a.employee.department.name,
        "type": a.leave_type.code, "start": a.start_date, "end": a.end_date, "days": a.total_days,
        "status": a.get_status_display(), "applied": a.created_at.date(), "reason": a.reason,
        "reviewed_by": (a.reviewed_by.get_full_name() or a.reviewed_by.username) if a.reviewed_by else "",
    } for a in applications]
    approved_days = Counter()
    for a in applications:
        if a.status == LeaveStatus.APPROVED:
            approved_days[a.leave_type.code] += a.total_days
    by_status = Counter(row["status"] for row in rows)
    return Report(
        slug="leave", title="Leave Report", rows=rows,
        totals={"days": sum((r["days"] for r in rows), ZERO)},
        columns=[
            Column("employee_id", "Employee ID", width=0.8), Column("name", "Name", width=1.3),
            Column("department", "Department", width=1.1), Column("type", "Type", width=0.5),
            Column("start", "From", DATE, width=0.8), Column("end", "To", DATE, width=0.8),
            Column("days", "Days", DAYS, width=0.5), Column("status", "Status", width=0.8),
            Column("applied", "Applied", DATE, width=0.8), Column("reviewed_by", "Reviewed by", width=1.0),
            Column("reason", "Reason", LONGTEXT, width=2.0),
        ],
        summary=[("Requests", len(rows))] + sorted(by_status.items())
                + [(f"Approved {code} days", f"{days.normalize():f}") for code, days in sorted(approved_days.items())],
        filename_suffix=f"{start_date:%Y%m%d}-{end_date:%Y%m%d}",
        note="Lists every request that overlaps the period. Days are the working days of the whole request.",
    )


# ---------------------------------------------------------------------------
# 5. Monthly payroll
# ---------------------------------------------------------------------------
def monthly_payroll(*, month, department=None, status="", **_):
    year, month_number = month
    payrolls = Payroll.objects.with_related().filter(year=year, month=month_number).order_by("employee__employee_id")
    if department:
        payrolls = payrolls.filter(employee__department=department)
    if status:
        payrolls = payrolls.filter(status=status)
    rows = [{
        "employee_id": p.employee.employee_id, "name": p.employee.full_name, "department": p.employee.department.name,
        "paid_days": p.paid_days, "basic": p.basic_salary, "allowances": p.total_allowances, "bonus": p.bonus,
        "gross": p.gross_earnings, "deductions": p.total_deductions, "net": p.net_salary,
        "status": p.get_status_display(), "paid_on": p.paid_on,
    } for p in payrolls]
    money_keys = ("basic", "allowances", "bonus", "gross", "deductions", "net")
    totals = {key: sum((r[key] for r in rows), ZERO) for key in money_keys}
    counts = payrolls.order_by().values("status").annotate(n=Count("id"))  # no ordering: it would split the groups
    by_status = {PayrollStatus(c["status"]).label: c["n"] for c in counts}
    note = "Draft figures are provisional until processed." if any(r["status"] == "Draft" for r in rows) else ""
    eligible = payroll_services.employees_for_month(year, month_number, department).count()
    return Report(
        slug="payroll", title=f"Monthly Payroll · {_period_label(year, month_number)}", rows=rows, totals=totals,
        columns=[
            Column("employee_id", "Employee ID", width=0.8), Column("name", "Name", width=1.4),
            Column("department", "Department", width=1.2), Column("paid_days", "Paid days", DAYS, width=0.6),
            Column("basic", "Basic", MONEY), Column("allowances", "Allowances", MONEY), Column("bonus", "Bonus", MONEY),
            Column("gross", "Gross", MONEY), Column("deductions", "Deductions", MONEY), Column("net", "Net pay", MONEY),
            Column("status", "Status", width=0.8), Column("paid_on", "Paid on", DATE, width=0.8),
        ],
        summary=[("Records", len(rows)), ("Employed in month", eligible)] + sorted(by_status.items())
                + [("Net payout (INR)", format_inr(totals["net"]))],
        filename_suffix=f"{year:04d}-{month_number:02d}", note=note,
    )
