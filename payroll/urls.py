from django.urls import path

from . import views

app_name = "payroll"

urlpatterns = [
    path("", views.payroll_list, name="list"),
    path("run/", views.run, name="run"),
    path("process-month/", views.process_month, name="process_month"),
    path("mark-month-paid/", views.mark_month_paid, name="mark_month_paid"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/update/", views.update_draft, name="update_draft"),
    path("<int:pk>/recalculate/", views.recalculate, name="recalculate"),
    path("<int:pk>/process/", views.process, name="process"),
    path("<int:pk>/reopen/", views.revert, name="revert"),
    path("<int:pk>/mark-paid/", views.mark_paid, name="mark_paid"),
    path("<int:pk>/delete/", views.delete, name="delete"),
    path("<int:pk>/regenerate/", views.regenerate, name="regenerate"),
    path("<int:pk>/payslip/", views.payslip, name="payslip"),
    path("salaries/", views.salary_list, name="salaries"),
    path("salaries/employee/<int:pk>/", views.salary_history, name="salary_history"),
    path("salaries/employee/<int:employee_pk>/new/", views.salary_form, name="salary_create"),
    path("salaries/<int:pk>/edit/", views.salary_form, name="salary_update"),
    path("my/", views.my_payslips, name="my"),
]
