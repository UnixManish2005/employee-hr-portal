from django.contrib import admin

from .models import IdentifierSequence, SystemSetting


@admin.register(SystemSetting)
class SystemSettingAdmin(admin.ModelAdmin):
    list_display = ("company_name", "office_start_time", "late_grace_minutes", "half_day_hours", "updated_at")

    def has_add_permission(self, request):
        return not SystemSetting.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(IdentifierSequence)
class IdentifierSequenceAdmin(admin.ModelAdmin):
    list_display = ("name", "last_value")
    readonly_fields = ("name",)
