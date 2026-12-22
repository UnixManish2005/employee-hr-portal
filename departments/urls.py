from django.urls import path

from . import views

app_name = "departments"

urlpatterns = [
    path("", views.DepartmentListView.as_view(), name="list"),
    path("new/", views.DepartmentFormView.as_view(), name="create"),
    path("<int:pk>/", views.DepartmentDetailView.as_view(), name="detail"),
    path("<int:pk>/edit/", views.DepartmentFormView.as_view(), name="update"),
    path("<int:pk>/delete/", views.DepartmentDeleteView.as_view(), name="delete"),
    path("<int:pk>/designations/new/", views.DesignationCreateView.as_view(), name="designation_create"),
    path("designations/<int:pk>/edit/", views.DesignationUpdateView.as_view(), name="designation_update"),
    path("designations/<int:pk>/delete/", views.DesignationDeleteView.as_view(), name="designation_delete"),
]
