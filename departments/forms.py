from django import forms
from django.core.validators import RegexValidator

from core.mixins import BootstrapFormMixin

from .models import Department, Designation

code_validator = RegexValidator(r"^[A-Za-z0-9]{2,10}$", "Use 2–10 letters or digits, no spaces.")


class DepartmentForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Department
        fields = ["name", "code", "description", "head", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 3})}
        labels = {"is_active": "Active"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["code"].validators.append(code_validator)
        from employees.models import Employee

        if self.instance.pk:
            # The head must currently work in this department.
            self.fields["head"].queryset = (
                Employee.objects.current().filter(department=self.instance)
                .select_related("user").order_by("user__first_name", "user__last_name")
            )
            self.fields["head"].empty_label = "— No head assigned —"
        else:
            # A new department has no employees yet, so there is nobody to choose.
            del self.fields["head"]

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        qs = Department.objects.filter(name__iexact=name)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("A department with this name already exists.")
        return name

    def clean_code(self):
        code = self.cleaned_data["code"].strip().upper()
        qs = Department.objects.filter(code__iexact=code)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("This code is already used by another department.")
        return code


class DesignationForm(BootstrapFormMixin, forms.ModelForm):
    """Designation within a fixed department (the department comes from the URL)."""

    class Meta:
        model = Designation
        fields = ["title", "level", "description", "is_active"]
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}
        labels = {"is_active": "Active"}

    def __init__(self, *args, department, **kwargs):
        self.department = department
        super().__init__(*args, **kwargs)

    def clean_title(self):
        title = self.cleaned_data["title"].strip()
        qs = Designation.objects.filter(department=self.department, title__iexact=title)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError(f"{self.department.name} already has a designation with this title.")
        return title

    def save(self, commit=True):
        self.instance.department = self.department
        return super().save(commit=commit)
