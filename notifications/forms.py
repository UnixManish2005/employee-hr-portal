from django import forms

from core.mixins import BootstrapFormMixin
from departments.models import Department


class AnnouncementForm(BootstrapFormMixin, forms.Form):
    title = forms.CharField(max_length=150)
    message = forms.CharField(max_length=2000, widget=forms.Textarea(attrs={"rows": 5}))
    department = forms.ModelChoiceField(
        queryset=Department.objects.none(), required=False, empty_label="All employees",
        label="Send to", help_text="Everyone with a current employee record, or one department.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["department"].queryset = Department.objects.filter(is_active=True).order_by("name")
