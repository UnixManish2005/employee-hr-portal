from django.urls import path

from . import views

app_name = "leave_management"

urlpatterns = [
    path("", views.my_leave, name="my"),
    path("apply/", views.apply, name="apply"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/cancel/", views.cancel, name="cancel"),
    path("<int:pk>/review/", views.review, name="review"),
    path("requests/", views.review_list, name="review_list"),
    path("record/", views.record, name="record"),
    path("employee/<int:pk>/", views.employee_balances, name="employee_balances"),
    path("balances/<int:pk>/adjust/", views.adjust_balance, name="adjust_balance"),
    path("types/", views.type_list, name="type_list"),
    path("types/new/", views.type_form, name="type_create"),
    path("types/<int:pk>/edit/", views.type_form, name="type_update"),
    path("types/<int:pk>/delete/", views.type_delete, name="type_delete"),
]
