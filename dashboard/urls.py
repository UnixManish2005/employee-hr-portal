from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home, name="home"),
    path("admin/", views.super_admin_dashboard, name="super_admin"),
    path("hr/", views.hr_dashboard, name="hr"),
    path("me/", views.employee_dashboard, name="employee"),
]
