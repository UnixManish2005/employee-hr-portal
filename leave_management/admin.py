from django.contrib import admin

from .models import LeaveApplication, LeaveBalance, LeaveType


@admin.register(LeaveType)
class LeaveTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "annual_allocation", "is_paid", "is_active")
    list_filter = ("is_paid", "is_active")


@admin.register(LeaveBalance)
class LeaveBalanceAdmin(admin.ModelAdmin):
    list_display = ("employee", "leave_type", "year", "allocated_days", "used_days")
    list_filter = ("year", "leave_type")
    search_fields = ("employee__employee_id", "employee__user__first_name", "employee__user__last_name")
    list_select_related = ("employee__user", "leave_type")
    raw_id_fields = ("employee",)


@admin.register(LeaveApplication)
class LeaveApplicationAdmin(admin.ModelAdmin):
    """Read-only here: approvals must go through the portal so balances stay correct."""

    list_display = ("employee", "leave_type", "start_date", "end_date", "total_days", "status", "reviewed_by")
    list_filter = ("status", "leave_type", "start_date")
    search_fields = ("employee__employee_id", "employee__user__first_name", "employee__user__last_name")
    date_hierarchy = "start_date"
    list_select_related = ("employee__user", "leave_type", "reviewed_by")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
