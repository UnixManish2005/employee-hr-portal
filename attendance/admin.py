from django.contrib import admin

from .models import Attendance


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ("date", "employee", "status", "check_in", "check_out", "work_hours", "marked_by")
    list_filter = ("status", "date", "employee__department")
    search_fields = ("employee__employee_id", "employee__user__first_name", "employee__user__last_name")
    date_hierarchy = "date"
    list_select_related = ("employee__user", "marked_by")
    raw_id_fields = ("employee",)
    readonly_fields = ("created_at", "updated_at")
