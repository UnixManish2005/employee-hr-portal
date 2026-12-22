from django.contrib import messages
from django.contrib.messages.views import SuccessMessageMixin
from django.urls import reverse_lazy
from django.views.generic import UpdateView

from .forms import SystemSettingForm
from .mixins import SuperAdminRequiredMixin
from .models import SystemSetting


class SystemSettingsView(SuperAdminRequiredMixin, SuccessMessageMixin, UpdateView):
    """Super Admin edits organisation-wide settings."""

    form_class = SystemSettingForm
    template_name = "core/system_settings.html"
    success_url = reverse_lazy("core:system_settings")
    success_message = "System settings saved."

    def get_object(self, queryset=None):
        return SystemSetting.load()

    def form_invalid(self, form):
        messages.error(self.request, "Please correct the errors below.")
        return super().form_invalid(form)
