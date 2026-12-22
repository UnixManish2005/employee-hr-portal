from django.contrib import admin

from .models import Employee


@admin.register(Employee)
class EmployeeAdmin(admin.ModelAdmin):
    list_display = ("employee_id", "full_name", "department", "designation", "employment_type",
                    "employment_status", "joining_date")
    list_filter = ("employment_status", "employment_type", "department")
    search_fields = ("employee_id", "user__first_name", "user__last_name", "user__email", "phone")
    list_select_related = ("user", "department", "designation")
    readonly_fields = ("employee_id", "created_at", "updated_at")
    autocomplete_fields = ("user", "reporting_manager")
    ordering = ("employee_id",)
