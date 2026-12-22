from django.urls import path

from . import views

app_name = "attendance"

urlpatterns = [
    path("", views.my_attendance, name="my"),
    path("check-in/", views.check_in_view, name="check_in"),
    path("check-out/", views.check_out_view, name="check_out"),
    path("monitor/", views.monitor, name="monitor"),
    path("record/", views.record_attendance, name="record"),
    path("employee/<int:pk>/", views.employee_history, name="employee_history"),
]
