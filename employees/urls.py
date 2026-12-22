from django.urls import path

from . import views

app_name = "employees"

urlpatterns = [
    path("", views.EmployeeListView.as_view(), name="list"),
    path("new/", views.EmployeeCreateView.as_view(), name="create"),
    path("<int:pk>/", views.EmployeeDetailView.as_view(), name="detail"),
    path("<int:pk>/edit/", views.EmployeeUpdateView.as_view(), name="update"),
    path("<int:pk>/credentials/", views.EmployeeCredentialsView.as_view(), name="credentials"),
    path("<int:pk>/end-employment/", views.EmployeeExitView.as_view(), name="exit"),
    path("<int:pk>/rehire/", views.EmployeeRehireView.as_view(), name="rehire"),
    path("<int:pk>/delete/", views.EmployeeDeleteView.as_view(), name="delete"),
    path("<int:pk>/reset-password/", views.EmployeeResetPasswordView.as_view(), name="reset_password"),
    path("<int:pk>/photo/", views.employee_photo, name="photo"),
    path("me/edit/", views.MyProfileEditView.as_view(), name="my_profile_edit"),
]
