import datetime

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Q

from accounts.models import Role
from accounts.services import can_manage_account
from core.mixins import BootstrapFormMixin
from departments.models import Department, Designation

from . import services
from .models import EXITED_STATUSES, Employee, EmploymentStatus

User = get_user_model()

MINIMUM_AGE = 18
MAX_DAYS_AHEAD_FOR_JOINING = 180


class DesignationSelect(forms.Select):
    """Adds data-department to each <option> so the page can filter by department."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        instance = getattr(value, "instance", None)
        if instance is not None:
            option["attrs"]["data-department"] = instance.department_id
        return option


def _age_on(birth_date, on_date):
    return on_date.year - birth_date.year - ((on_date.month, on_date.day) < (birth_date.month, birth_date.day))


class EmployeeForm(BootstrapFormMixin, forms.ModelForm):
    """
    Add or edit an employee. Account fields (name, email, username) are not model
    fields of Employee; they belong to the linked User and are handed to the service.
    """

    # Account fields
    link_user = forms.ModelChoiceField(
        queryset=User.objects.none(), required=False,
        label="Link an existing administrator account",
        help_text="Optional. Gives an HR admin or super admin an employee record. Leave empty to create a new employee login.",
    )
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)
    email = forms.EmailField(required=False, label="Work email")
    username = forms.RegexField(
        regex=r"^[a-zA-Z0-9_.]{3,30}$", max_length=30, required=False,
        error_messages={"invalid": "Use 3–30 letters, digits, dots or underscores."},
        help_text="Leave blank to generate one such as asha.verma.",
    )

    class Meta:
        model = Employee
        fields = [
            "department", "designation", "reporting_manager", "joining_date",
            "employment_type", "employment_status", "exit_date",
            "date_of_birth", "gender", "phone", "address",
            "emergency_contact_name", "emergency_contact_phone", "profile_image",
        ]
        widgets = {
            "designation": DesignationSelect(attrs={"data-filter-source": "#id_department"}),
            "joining_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "date_of_birth": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "exit_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "address": forms.Textarea(attrs={"rows": 2}),
            "profile_image": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png"}),
        }
        labels = {"exit_date": "Last working day", "phone": "Mobile number"}
        help_texts = {
            "profile_image": "JPG or PNG, up to 2 MB. Resized automatically.",
            "exit_date": "Only for employees on notice.",
        }

    def __init__(self, *args, acting_user, **kwargs):
        self.acting_user = acting_user
        super().__init__(*args, **kwargs)
        instance = self.instance
        self.is_create = instance.pk is None

        # Dropdowns: active choices, plus the current value when editing an old record
        dept_q = Q(is_active=True)
        desig_q = Q(is_active=True, department__is_active=True)
        if not self.is_create:
            dept_q |= Q(pk=instance.department_id)
            desig_q |= Q(pk=instance.designation_id)
        self.fields["department"].queryset = Department.objects.filter(dept_q)
        self.fields["designation"].queryset = Designation.objects.filter(desig_q).select_related("department")
        self.fields["designation"].label_from_instance = lambda d: d.title

        managers = Employee.objects.current().select_related("user").order_by("user__first_name", "user__last_name")
        if not self.is_create:
            managers = managers.exclude(pk=instance.pk)
        self.fields["reporting_manager"].queryset = managers
        self.fields["reporting_manager"].label_from_instance = lambda e: f"{e.full_name} ({e.employee_id})"
        self.fields["reporting_manager"].empty_label = "— None —"

        # Status: exits are recorded with the separate "End employment" action
        self.fields["employment_status"].choices = [
            (EmploymentStatus.ACTIVE, EmploymentStatus.ACTIVE.label),
            (EmploymentStatus.ON_NOTICE, EmploymentStatus.ON_NOTICE.label),
        ]

        if self.is_create:
            self.fields["link_user"].queryset = User.objects.filter(
                role__in=[Role.HR_ADMIN, Role.SUPER_ADMIN], employee__isnull=True, is_active=True,
            ).order_by("first_name")
            self.fields["link_user"].label_from_instance = lambda u: f"{u.get_full_name()} ({u.get_role_display()})"
            self.fields["link_user"].empty_label = "— No, create a new employee login —"
            if not self.fields["link_user"].queryset.exists():
                del self.fields["link_user"]
        else:
            del self.fields["link_user"]
            del self.fields["username"]
            user = instance.user
            self.can_edit_account = can_manage_account(acting_user, user)
            self.initial.update({"first_name": user.first_name, "last_name": user.last_name, "email": user.email})
            if not self.can_edit_account:
                for name in ("first_name", "last_name", "email"):
                    self.fields[name].disabled = True
                    self.fields[name].help_text = "Only a super admin can change an administrator's login details."

        for name in ("first_name", "last_name", "email"):
            self.fields[name].widget.attrs["data-account-field"] = "1"

    # ----- field-level checks -----
    def clean_date_of_birth(self):
        dob = self.cleaned_data["date_of_birth"]
        if dob >= services.today():
            raise forms.ValidationError("Date of birth must be in the past.")
        return dob

    def clean_joining_date(self):
        joining = self.cleaned_data["joining_date"]
        if joining > services.today() + datetime.timedelta(days=MAX_DAYS_AHEAD_FOR_JOINING):
            raise forms.ValidationError(f"Joining date can be at most {MAX_DAYS_AHEAD_FOR_JOINING} days ahead.")
        return joining

    def clean_email(self):
        return (self.cleaned_data.get("email") or "").strip().lower()

    # ----- cross-field checks -----
    def clean(self):
        cleaned = super().clean()
        linking = bool(cleaned.get("link_user"))

        # Account fields are required unless an existing account is linked
        if not linking and (self.is_create or getattr(self, "can_edit_account", False)):
            for name in ("first_name", "last_name", "email"):
                if not cleaned.get(name):
                    self.add_error(name, "This field is required.")
        email = cleaned.get("email")
        if email and not linking:
            clash = User.objects.filter(email__iexact=email)
            if not self.is_create:
                clash = clash.exclude(pk=self.instance.user_id)
            if clash.exists():
                self.add_error("email", "Another account already uses this email.")
        username = cleaned.get("username")
        if username and not linking and User.objects.filter(username__iexact=username).exists():
            self.add_error("username", "This username is already taken.")

        department, designation = cleaned.get("department"), cleaned.get("designation")
        if department and designation and designation.department_id != department.pk:
            self.add_error(
                "designation", f"{designation.title} belongs to {designation.department.name}, not {department.name}.",
            )

        dob, joining = cleaned.get("date_of_birth"), cleaned.get("joining_date")
        if dob and joining and _age_on(dob, joining) < MINIMUM_AGE:
            self.add_error("date_of_birth", f"Employees must be at least {MINIMUM_AGE} on their joining date.")

        status, exit_date = cleaned.get("employment_status"), cleaned.get("exit_date")
        if status == EmploymentStatus.ON_NOTICE and not exit_date:
            self.add_error("exit_date", "Enter the last working day for an employee on notice.")
        if status == EmploymentStatus.ACTIVE and exit_date:
            self.add_error("exit_date", "Leave this empty for an active employee, or set the status to On notice.")
        if exit_date and joining and exit_date < joining:
            self.add_error("exit_date", "The last working day cannot be before the joining date.")

        manager = cleaned.get("reporting_manager")
        if manager is not None:
            error = services.validate_reporting_manager(self.instance, manager)
            if error:
                self.add_error("reporting_manager", error)
        return cleaned

    def account_data(self):
        """Values for the User record, or None when they must not be changed."""
        if self.is_create:
            if self.cleaned_data.get("link_user"):
                return None
            keys = ("username", "first_name", "last_name", "email")
        else:
            if not self.can_edit_account:
                return None
            keys = ("first_name", "last_name", "email")
        return {key: self.cleaned_data.get(key) for key in keys}


class EmployeeExitForm(BootstrapFormMixin, forms.Form):
    status = forms.ChoiceField(
        choices=[(s.value, s.label) for s in EXITED_STATUSES], label="Reason",
    )
    exit_date = forms.DateField(
        label="Last working day", widget=forms.DateInput(attrs={"type": "date"}),
    )

    def __init__(self, *args, employee, **kwargs):
        self.employee = employee
        super().__init__(*args, **kwargs)

    def clean_exit_date(self):
        exit_date = self.cleaned_data["exit_date"]
        if exit_date < self.employee.joining_date:
            raise forms.ValidationError("The last working day cannot be before the joining date.")
        if exit_date > services.today() + datetime.timedelta(days=90):
            raise forms.ValidationError("For a future exit, set the status to On notice instead.")
        return exit_date


class SelfProfileForm(BootstrapFormMixin, forms.ModelForm):
    """The only fields employees may change about themselves."""

    class Meta:
        model = Employee
        fields = ["phone", "address", "emergency_contact_name", "emergency_contact_phone", "profile_image"]
        widgets = {
            "address": forms.Textarea(attrs={"rows": 3}),
            "profile_image": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png"}),
        }
        labels = {"phone": "Mobile number", "profile_image": "Profile photo"}
        help_texts = {"profile_image": "JPG or PNG, up to 2 MB."}
