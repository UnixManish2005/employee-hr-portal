"""URLs for the dashboard chart APIs, mounted at /api/ (see dashboard/api.py)."""
from django.urls import path

from . import api

app_name = "api"

urlpatterns = [
    path("dashboard/attendance-trend/", api.AttendanceTrendAPI.as_view(), name="attendance_trend"),
    path("dashboard/payroll-trend/", api.PayrollTrendAPI.as_view(), name="payroll_trend"),
    path("dashboard/departments/", api.DepartmentHeadcountAPI.as_view(), name="departments"),
    path("me/attendance-trend/", api.MyAttendanceTrendAPI.as_view(), name="my_attendance_trend"),
    path("me/pay-history/", api.MyPayHistoryAPI.as_view(), name="my_pay_history"),
]
