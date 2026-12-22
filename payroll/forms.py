import datetime
from decimal import Decimal

from django import forms
from django.utils import timezone

from core.mixins import BootstrapFormMixin
from departments.models import Department

from .models import SalaryStructure

DATE_WIDGET = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
MONEY_ATTRS = {"step": "0.01", "min": "0", "inputmode": "decimal"}


class SalaryStructureForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = SalaryStructure
        fields = [
            "effective_from", "basic_salary",
            "house_rent_allowance", "transport_allowance", "medical_allowance", "other_allowances",
            "provident_fund", "tax_deduction", "other_deductions", "is_active", "remarks",
        ]
        widgets = {"effective_from": DATE_WIDGET}
        help_texts = {"basic_salary": "Monthly amount in INR.", "effective_from": "The first day this pay applies."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in self.Meta.fields:
            field = self.fields[name]
            if isinstance(field, forms.DecimalField):
                field.widget.attrs.update(MONEY_ATTRS)


def parse_period(value, default=None):
    """'2026-03' -> (2026, 3); falls back to `default` (year, month) or the previous month."""
    try:
        parsed = datetime.datetime.strptime(value or "", "%Y-%m")
        if 2000 <= parsed.year <= 2100:
            return parsed.year, parsed.month
    except ValueError:
        pass
    if default:
        return default
    first = timezone.localdate().replace(day=1)
    previous = first - datetime.timedelta(days=1)
    return previous.year, previous.month


class RunPayrollForm(BootstrapFormMixin, forms.Form):
    period = forms.CharField(label="Month", widget=forms.TextInput(attrs={"type": "month"}))
    department = forms.ModelChoiceField(queryset=Department.objects.none(), required=False,
                                        empty_label="All departments")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["department"].queryset = Department.objects.order_by("name")
        self.fields["period"].widget.attrs["max"] = timezone.localdate().strftime("%Y-%m")

    def clean_period(self):
        value = self.cleaned_data["period"]
        try:
            parsed = datetime.datetime.strptime(value, "%Y-%m")
        except ValueError:
            raise forms.ValidationError("Choose a month.")
        return parsed.year, parsed.month


class DraftUpdateForm(BootstrapFormMixin, forms.Form):
    bonus = forms.DecimalField(min_value=Decimal("0"), max_digits=12, decimal_places=2, required=False,
                               widget=forms.NumberInput(attrs=MONEY_ATTRS), help_text="One-off amount for this month.")
    remarks = forms.CharField(max_length=255, required=False, help_text="Shown on the payslip.")


class PaidOnForm(BootstrapFormMixin, forms.Form):
    paid_on = forms.DateField(widget=DATE_WIDGET, label="Paid on")


class ReasonForm(BootstrapFormMixin, forms.Form):
    reason = forms.CharField(max_length=200, label="Reason")
