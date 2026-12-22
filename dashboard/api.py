"""
Read-only JSON APIs for the dashboard charts (Django REST Framework).

Every chart endpoint answers in the same shape, which static/js/charts.js draws:

    {
      "title":  "Attendance rate",
      "unit":   "percent" | "inr" | "people",
      "labels": ["Jul 2026", ...],
      "series": [{"key": "rate", "label": "Attendance", "data": [96.6, null, ...]}],
      "note":   "..."        # optional, shown under the chart
    }

A null value means "no data" (shown as a gap), never zero.

Access:
  * /api/dashboard/...  HR administrators and super admins (company-wide figures).
  * /api/me/...         any user linked to an employee record, and only for that
                        record: no employee ID is accepted, so nobody can ask for
                        someone else's data.
Authentication is the normal login session (SessionAuthentication), so the
browser's own cookie is used and no token is ever stored in JavaScript.
"""
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import HasEmployeeRecord, IsHROrAdmin

from . import selectors


class MonthsQuerySerializer(serializers.Serializer):
    """?months=3..12 (default 6)."""
    months = serializers.IntegerField(min_value=3, max_value=12, default=6)


def chart(title, unit, labels, series, note=""):
    payload = {"title": title, "unit": unit, "labels": labels, "series": series}
    if note:
        payload["note"] = note
    return payload


def series(key, label, data):
    return {"key": key, "label": label, "data": data}


def tracking_note(data):
    """Explain the empty months when attendance tracking began inside the period shown."""
    started = data.get("tracking_start")
    if started and data.get("period_start") and started > data["period_start"]:
        return f" Attendance tracking began on {started:%d %b %Y}; earlier months have no data."
    return ""


class MonthsMixin:
    def months(self, request):
        query = MonthsQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)  # 400 with the field error
        return query.validated_data["months"]


# ---------------------------------------------------------------------------
# HR and super admin
# ---------------------------------------------------------------------------
class AttendanceTrendAPI(MonthsMixin, APIView):
    permission_classes = [IsHROrAdmin]

    def get(self, request):
        data = selectors.attendance_rate_trend(self.months(request))
        return Response(chart(
            "Attendance rate", "percent", data["labels"],
            [series("rate", "Attendance rate", data["rates"])],
            note="Present, late and work-from-home days, plus half of each half day, against the working days "
                 "people were expected in. Approved leave is not counted against anyone." + tracking_note(data),
        ))


class PayrollTrendAPI(MonthsMixin, APIView):
    permission_classes = [IsHROrAdmin]

    def get(self, request):
        data = selectors.payroll_trend(self.months(request))
        return Response(chart(
            "Payroll cost", "inr", data["labels"],
            [series("net", "Net pay", data["net"]), series("deductions", "Deductions", data["deductions"])],
            note="Processed and paid payroll only; drafts are left out. Net pay plus deductions is gross earnings.",
        ) | {"people": data["people"]})


class DepartmentHeadcountAPI(APIView):
    permission_classes = [IsHROrAdmin]

    def get(self, request):
        rows = selectors.department_distribution()
        return Response(chart(
            "Employees by department", "people", [row["name"] for row in rows],
            [series("headcount", "Current employees", [row["headcount"] for row in rows])],
        ))


# ---------------------------------------------------------------------------
# Self-service: the signed-in employee's own figures
# ---------------------------------------------------------------------------
class MyAttendanceTrendAPI(MonthsMixin, APIView):
    permission_classes = [HasEmployeeRecord]

    def get(self, request):
        data = selectors.attendance_rate_trend(self.months(request), employee=request.user.employee)
        return Response(chart(
            "My attendance rate", "percent", data["labels"],
            [series("rate", "Attendance rate", data["rates"])],
            note="Approved leave is not counted against you." + tracking_note(data),
        ))


class MyPayHistoryAPI(MonthsMixin, APIView):
    permission_classes = [HasEmployeeRecord]

    def get(self, request):
        data = selectors.payroll_trend(self.months(request), employee=request.user.employee)
        return Response(chart(
            "My pay", "inr", data["labels"],
            [series("net", "Net pay", data["net"]), series("deductions", "Deductions", data["deductions"])],
            note="Months with an issued payslip. Net pay plus deductions is your gross earnings.",
        ))
