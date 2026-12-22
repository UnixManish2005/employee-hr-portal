"""
Root URL configuration.

Each app gets its own URL namespace. Accounts, dashboard and system settings
have been live since Phase 2; the other module URLs are switched on phase by phase
(see docs/05_development_roadmap.md).
"""
from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path
from django.views.generic import RedirectView


def health_check(request):
    """
    Used by the host's health check and scripts/smoke_test.py. Runs one trivial
    query, so a database outage shows as 503 instead of a healthy-looking app.
    No version numbers or settings are revealed.
    """
    from django.db import DatabaseError, connection

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
        database = "ok"
    except DatabaseError:
        database = "unavailable"
    status = 200 if database == "ok" else 503
    return JsonResponse({"status": "ok" if status == 200 else "error", "database": database,
                         "app": "Employee Management & HR Portal"}, status=status)


admin.site.site_header = "HR Portal Administration"
admin.site.site_title = "HR Portal Admin"
admin.site.index_title = "System administration"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", health_check, name="health"),
    path("", RedirectView.as_view(pattern_name="dashboard:home", permanent=False), name="root"),
    path("accounts/", include("accounts.urls")),
    path("dashboard/", include("dashboard.urls")),
    path("system/", include("core.urls")),
    path("employees/", include("employees.urls")),
    path("departments/", include("departments.urls")),
    path("attendance/", include("attendance.urls")),
    path("leave/", include("leave_management.urls")),
    path("payroll/", include("payroll.urls")),
    path("reports/", include("reports.urls")),
    path("notifications/", include("notifications.urls")),
    path("api/", include("dashboard.api_urls")),  # JSON for the dashboard charts (Phase 8)
]

# Uploaded files are NOT served from a public /media/ URL, even in development.
# Each one goes through a view that checks permissions first (e.g. employees:photo).
