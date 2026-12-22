"""Filter forms. Every report is filtered with GET parameters, so a filtered view can be bookmarked or shared."""
import calendar
import datetime

from django import forms
from django.utils import timezone

from core.mixins import BootstrapFormMixin
from departments.models import Department
from employees.models import EmploymentType
from leave_management.models import LeaveStatus, LeaveType
from payroll.models import PayrollStatus

DATE_WIDGET = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
MAX_RANGE_DAYS = 366


def previous_month():
    first = timezone.localdate().replace(day=1)
    return (first - datetime.timedelta(days=1)).strftime("%Y-%m")


class ReportFilterForm(BootstrapFormMixin, forms.Form):
    department = forms.ModelChoiceField(queryset=Department.objects.none(), required=False,
                                        empty_label="All departments")

    def __init__(self, data=None, **kwargs):
        # A first visit (no filters in the URL) uses the defaults, so the report shows straight away.
        if not data:
            data = self.defaults()
        super().__init__(data, **kwargs)
        self.fields["department"].queryset = Department.objects.order_by("name")

    def defaults(self):
        return {}

    def filter_labels(self):
        """[(label, display value)] for the report header; blank filters are left out."""
        labels = []
        for name, value in self.cleaned_data.items():
            field = self.fields[name]
            if value in (None, ""):
                continue
            if isinstance(field, forms.ChoiceField) and not isinstance(field, forms.ModelChoiceField):
                value = dict(field.choices).get(value, value)
            elif isinstance(value, datetime.date):
                value = f"{value:%d %b %Y}"
            elif isinstance(value, tuple):  # (year, month)
                value = datetime.date(value[0], value[1], 1).strftime("%B %Y")
            labels.append((field.label or name.replace("_", " ").capitalize(), str(value)))
        return labels


class MonthField(forms.CharField):
    widget = forms.TextInput(attrs={"type": "month"})

    def to_python(self, value):
        value = super().to_python(value)
        if not value:
            return None
        try:
            parsed = datetime.datetime.strptime(value, "%Y-%m")
        except ValueError:
            raise forms.ValidationError("Choose a month.")
        if parsed.date() > timezone.localdate():
            raise forms.ValidationError("Choose the current month or an earlier one.")
        return parsed.year, parsed.month

    def prepare_value(self, value):
        return f"{value[0]:04d}-{value[1]:02d}" if isinstance(value, tuple) else value


class DateRangeMixin:
    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start_date"), cleaned.get("end_date")
        if start and end:
            if end < start:
                self.add_error("end_date", "The end date must be on or after the start date.")
            elif (end - start).days >= MAX_RANGE_DAYS:
                self.add_error("end_date", "Choose a period of at most one year.")
        return cleaned


STATUS_SCOPE = [("current", "Current employees"), ("former", "Former employees"), ("all", "Everyone")]


class DirectoryForm(ReportFilterForm):
    status = forms.ChoiceField(choices=STATUS_SCOPE, label="Employees")
    employment_type = forms.ChoiceField(choices=[("", "All types")] + EmploymentType.choices, required=False,
                                        label="Employment type")

    def defaults(self):
        return {"status": "current"}


class DepartmentForm(DateRangeMixin, ReportFilterForm):
    start_date = forms.DateField(widget=DATE_WIDGET, label="Joiners and leavers from")
    end_date = forms.DateField(widget=DATE_WIDGET, label="To")

    def defaults(self):
        today = timezone.localdate()
        return {"start_date": today.replace(month=1, day=1).isoformat(), "end_date": today.isoformat()}


class AttendanceForm(ReportFilterForm):
    month = MonthField(label="Month")

    def defaults(self):
        return {"month": previous_month()}


class LeaveForm(DateRangeMixin, ReportFilterForm):
    start_date = forms.DateField(widget=DATE_WIDGET, label="From")
    end_date = forms.DateField(widget=DATE_WIDGET, label="To")
    leave_type = forms.ModelChoiceField(queryset=LeaveType.objects.none(), required=False, empty_label="All types",
                                        label="Leave type")
    status = forms.ChoiceField(choices=[("", "All statuses")] + LeaveStatus.choices, required=False)

    def defaults(self):
        """The whole current month, so leave planned for later this month is included."""
        today = timezone.localdate()
        last_day = calendar.monthrange(today.year, today.month)[1]
        return {"start_date": today.replace(day=1).isoformat(), "end_date": today.replace(day=last_day).isoformat()}

    def __init__(self, data=None, **kwargs):
        super().__init__(data, **kwargs)
        self.fields["leave_type"].queryset = LeaveType.objects.order_by("name")


class PayrollForm(ReportFilterForm):
    month = MonthField(label="Month")
    status = forms.ChoiceField(choices=[("", "All statuses")] + PayrollStatus.choices, required=False)

    def defaults(self):
        return {"month": previous_month()}
