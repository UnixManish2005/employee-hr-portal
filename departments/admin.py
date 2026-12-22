from django.contrib import admin

from .models import Department, Designation


class DesignationInline(admin.TabularInline):
    model = Designation
    extra = 0
    fields = ("title", "level", "is_active")


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "head", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "code")
    raw_id_fields = ("head",)
    inlines = [DesignationInline]


@admin.register(Designation)
class DesignationAdmin(admin.ModelAdmin):
    list_display = ("title", "department", "level", "is_active")
    list_filter = ("department", "is_active")
    search_fields = ("title",)
