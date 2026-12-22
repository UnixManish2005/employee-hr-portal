from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    PasswordResetForm,
    SetPasswordForm,
)
from django.core.validators import RegexValidator

from core.mixins import BootstrapFormMixin

from . import services

User = get_user_model()

username_validator = RegexValidator(
    r"^[a-zA-Z0-9_.]{3,30}$",
    "Use 3–30 letters, digits, dots or underscores.",
)


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    username = forms.CharField(
        label="Username or email",
        max_length=254,
        widget=forms.TextInput(attrs={"autofocus": True, "autocomplete": "username"}),
    )

    error_messages = {
        **AuthenticationForm.error_messages,
        "locked": "Too many failed attempts. Please wait 15 minutes and try again.",
    }

    def clean(self):
        identifier = self.cleaned_data.get("username")
        ip_address = _client_ip(self.request)
        if identifier and services.is_login_locked(identifier, ip_address):
            raise forms.ValidationError(self.error_messages["locked"], code="locked")
        try:
            cleaned = super().clean()
        except forms.ValidationError:
            if identifier:
                services.record_failed_login(identifier, ip_address)
            raise
        services.clear_failed_logins(identifier, ip_address)
        return cleaned


def _client_ip(request):
    # REMOTE_ADDR is used deliberately: X-Forwarded-For can be forged by the client.
    return request.META.get("REMOTE_ADDR", "") if request else ""


class StyledPasswordChangeForm(BootstrapFormMixin, PasswordChangeForm):
    pass


class StyledPasswordResetForm(BootstrapFormMixin, PasswordResetForm):
    pass


class StyledSetPasswordForm(BootstrapFormMixin, SetPasswordForm):
    pass


class _UniqueEmailMixin:
    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        qs = User.objects.filter(email__iexact=email)
        if self.instance and self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("A user with this email already exists.")
        return email


class HRAdminCreateForm(BootstrapFormMixin, _UniqueEmailMixin, forms.ModelForm):
    """Super Admin creates an HR Administrator. A temporary password is generated."""

    username = forms.CharField(max_length=30, validators=[username_validator])

    class Meta:
        model = User
        fields = ["username", "first_name", "last_name", "email"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("first_name", "last_name", "email"):
            self.fields[name].required = True

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError("This username is already taken.")
        return username


class HRAdminUpdateForm(BootstrapFormMixin, _UniqueEmailMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "is_active"]
        labels = {"is_active": "Account active (can log in)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("first_name", "last_name", "email"):
            self.fields[name].required = True
