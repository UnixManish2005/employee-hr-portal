from django.contrib import admin

from .models import Payroll, Payslip, SalaryStructure


class ReadOnlyAdmin(admin.ModelAdmin):
    """Payroll figures change only through the portal's services, which keep them consistent."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SalaryStructure)
class SalaryStructureAdmin(ReadOnlyAdmin):
    list_display = ("employee", "effective_from", "basic_salary", "is_active")
    list_filter = ("is_active",)
    search_fields = ("employee__employee_id", "employee__user__first_name", "employee__user__last_name")
    list_select_related = ("employee__user",)


@admin.register(Payroll)
class PayrollAdmin(ReadOnlyAdmin):
    list_display = ("employee", "year", "month", "net_salary", "status", "paid_on")
    list_filter = ("status", "year", "month")
    search_fields = ("employee__employee_id", "employee__user__first_name", "employee__user__last_name")
    list_select_related = ("employee__user",)


@admin.register(Payslip)
class PayslipAdmin(ReadOnlyAdmin):
    list_display = ("payslip_number", "generated_at", "generated_by")
    search_fields = ("payslip_number",)
