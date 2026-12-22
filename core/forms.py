from django import forms

from .mixins import BootstrapFormMixin
from .models import SystemSetting


class SystemSettingForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = SystemSetting
        fields = [
            "company_name", "company_address", "office_start_time",
            "late_grace_minutes", "half_day_hours", "deduct_unpaid_leave",
        ]
        widgets = {
            "company_address": forms.Textarea(attrs={"rows": 3}),
            "office_start_time": forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        }

    def clean_company_name(self):
        name = self.cleaned_data["company_name"].strip()
        if not name:
            raise forms.ValidationError("Company name is required.")
        return name
