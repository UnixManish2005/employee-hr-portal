from django.urls import path

from . import views

app_name = "core"

urlpatterns = [
    path("settings/", views.SystemSettingsView.as_view(), name="system_settings"),
]
