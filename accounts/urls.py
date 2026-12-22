from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    # Authentication
    path("login/", views.PortalLoginView.as_view(), name="login"),
    path("logout/", views.PortalLogoutView.as_view(), name="logout"),

    # Password change (logged in)
    path("password/change/", views.PortalPasswordChangeView.as_view(), name="password_change"),

    # Forgotten password
    path("password/reset/", views.PortalPasswordResetView.as_view(), name="password_reset"),
    path("password/reset/sent/", views.PortalPasswordResetDoneView.as_view(), name="password_reset_done"),
    path("password/reset/<uidb64>/<token>/", views.PortalPasswordResetConfirmView.as_view(),
         name="password_reset_confirm"),
    path("password/reset/complete/", views.PortalPasswordResetCompleteView.as_view(),
         name="password_reset_complete"),

    # Profile
    path("profile/", views.ProfileView.as_view(), name="profile"),

    # HR administrator management (Super Admin)
    path("hr-admins/", views.HRAdminListView.as_view(), name="hr_admin_list"),
    path("hr-admins/new/", views.HRAdminCreateView.as_view(), name="hr_admin_create"),
    path("hr-admins/<int:pk>/edit/", views.HRAdminUpdateView.as_view(), name="hr_admin_update"),
    path("hr-admins/<int:pk>/credentials/", views.HRAdminCredentialsView.as_view(), name="hr_admin_credentials"),
    path("hr-admins/<int:pk>/toggle-active/", views.HRAdminToggleActiveView.as_view(), name="hr_admin_toggle"),
    path("hr-admins/<int:pk>/reset-password/", views.HRAdminResetPasswordView.as_view(),
         name="hr_admin_reset_password"),
]
