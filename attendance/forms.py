import datetime

from django import forms
from django.utils import timezone

from core.mixins import BootstrapFormMixin
from employees.models import Employee

from .models import AttendanceStatus


class CheckInForm(forms.Form):
    wfh = forms.BooleanField(required=False, label="I am working from home today")


class HRAttendanceForm(BootstrapFormMixin, forms.Form):
    """HR records attendance for a day, or corrects an existing record."""

    employee = forms.ModelChoiceField(queryset=Employee.objects.none())
    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    status = forms.ChoiceField(choices=AttendanceStatus.choices)
    check_in_time = forms.TimeField(
        required=False, label="Check-in time",
        widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
    )
    check_out_time = forms.TimeField(
        required=False, label="Check-out time",
        widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"),
        help_text="Leave empty if the employee has not checked out.",
    )
    remarks = forms.CharField(
        max_length=255, widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Required. Explain the entry or correction, e.g. 'Forgot to check out; confirmed by manager'.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["employee"].queryset = (
            Employee.objects.select_related("user").order_by("user__first_name", "user__last_name")
        )
        self.fields["employee"].label_from_instance = lambda e: f"{e.full_name} ({e.employee_id})"
        self.fields["date"].widget.attrs["max"] = timezone.localdate().isoformat()

    def clean(self):
        cleaned = super().clean()
        status = cleaned.get("status")
        check_in, check_out = cleaned.get("check_in_time"), cleaned.get("check_out_time")
        if status == AttendanceStatus.ABSENT:
            if check_in or check_out:
                self.add_error("status", "An Absent record cannot have check-in or check-out times.")
        elif status and not check_in:
            self.add_error("check_in_time", "Enter the check-in time, or choose Absent.")
        if check_in and check_out and check_out <= check_in:
            self.add_error("check_out_time", "Check-out must be after check-in.")
        day = cleaned.get("date")
        if day and day > timezone.localdate():
            self.add_error("date", "Attendance cannot be recorded for a future date.")
        return cleaned


def parse_month(value, default=None):
    """'2026-03' -> (2026, 3). Invalid or missing values fall back to the current month."""
    default = default or timezone.localdate()
    try:
        parsed = datetime.datetime.strptime(value or "", "%Y-%m")
        if not 2000 <= parsed.year <= 2100:
            raise ValueError
        return parsed.year, parsed.month
    except ValueError:
        return default.year, default.month


def parse_day(value, default=None):
    default = default or timezone.localdate()
    try:
        return datetime.date.fromisoformat(value or "")
    except ValueError:
        return default
