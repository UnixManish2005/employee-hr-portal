from decimal import Decimal

from django import forms
from django.utils import timezone

from core.mixins import BootstrapFormMixin
from employees.models import Employee

from .models import LeaveType
from .services import MIN_REASON_LENGTH

DATE_WIDGET = {"widget": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}


class LeaveRequestForm(BootstrapFormMixin, forms.Form):
    """Employee applies for leave. Overlap and balance rules are checked by the service."""

    leave_type = forms.ModelChoiceField(queryset=LeaveType.objects.none(), empty_label="Choose a leave type")
    start_date = forms.DateField(**DATE_WIDGET)
    end_date = forms.DateField(**DATE_WIDGET, help_text="Weekends inside the range are not counted.")
    reason = forms.CharField(
        min_length=MIN_REASON_LENGTH, max_length=1000, widget=forms.Textarea(attrs={"rows": 3}),
        help_text=f"At least {MIN_REASON_LENGTH} characters.",
    )

    def __init__(self, *args, allow_past=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["leave_type"].queryset = LeaveType.objects.filter(is_active=True).order_by("-is_paid", "name")
        self.fields["leave_type"].label_from_instance = (
            lambda t: t.name if t.is_paid else f"{t.name} (unpaid, deducted from salary)"
        )
        if not allow_past:
            today = timezone.localdate().isoformat()
            self.fields["start_date"].widget.attrs["min"] = today
            self.fields["end_date"].widget.attrs["min"] = today
        for name in ("start_date", "end_date"):
            self.fields[name].widget.attrs["data-leave-range"] = name

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start_date"), cleaned.get("end_date")
        if start and end and end < start:
            self.add_error("end_date", "The end date cannot be before the start date.")
        return cleaned


class HRLeaveEntryForm(LeaveRequestForm):
    """HR records leave for an employee (past dates allowed; approved immediately)."""

    employee = forms.ModelChoiceField(queryset=Employee.objects.none())
    field_order = ["employee", "leave_type", "start_date", "end_date", "reason"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, allow_past=True, **kwargs)
        self.fields["employee"].queryset = (
            Employee.objects.current().select_related("user").order_by("user__first_name", "user__last_name")
        )
        self.fields["employee"].label_from_instance = lambda e: f"{e.full_name} ({e.employee_id})"
        self.order_fields(self.field_order)


class ReviewForm(BootstrapFormMixin, forms.Form):
    DECISIONS = [("approve", "Approve"), ("reject", "Reject"), ("revoke", "Revoke")]
    decision = forms.ChoiceField(choices=DECISIONS, widget=forms.HiddenInput)
    remarks = forms.CharField(
        required=False, max_length=255, widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Required when rejecting or revoking. The employee sees this.",
    )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("decision") in ("reject", "revoke") and not cleaned.get("remarks", "").strip():
            self.add_error("remarks", "Please give a reason.")
        return cleaned


class LeaveTypeForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = LeaveType
        fields = ["name", "code", "annual_allocation", "is_paid", "is_active", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()
        if not code.isalnum():
            raise forms.ValidationError("Use letters and digits only.")
        return code

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        clash = LeaveType.objects.filter(name__iexact=name).exclude(pk=self.instance.pk)
        if clash.exists():
            raise forms.ValidationError("A leave type with this name already exists.")
        return name

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("is_paid") is False and cleaned.get("annual_allocation"):
            self.add_error("annual_allocation", "Unpaid leave has no allocation; set it to 0.")
        if cleaned.get("is_paid") and cleaned.get("annual_allocation") == Decimal("0"):
            self.add_error("annual_allocation", "Paid leave needs an allocation above 0.")
        allocation = cleaned.get("annual_allocation")
        if allocation is not None and (allocation * 2) % 1:
            self.add_error("annual_allocation", "Use whole or half days, e.g. 12 or 7.5.")
        if self.instance.pk and "is_paid" in self.changed_data and self.instance.applications.exists():
            self.add_error("is_paid", "This type already has requests, so paid/unpaid cannot change. Create a new type instead.")
        return cleaned


class BalanceAdjustForm(BootstrapFormMixin, forms.Form):
    allocated_days = forms.DecimalField(
        min_value=Decimal("0"), max_value=Decimal("365"), max_digits=4, decimal_places=1, label="Allocated days",
    )

    def clean_allocated_days(self):
        value = self.cleaned_data["allocated_days"]
        if (value * 2) % 1:
            raise forms.ValidationError("Use whole or half days.")
        return value
