"""Role-based access control and form styling for class-based views and forms."""
from django import forms
from django.contrib.auth.mixins import AccessMixin

from accounts.models import Role


class RoleRequiredMixin(AccessMixin):
    """
    Restrict a class-based view to the roles listed in `allowed_roles`.

    Anonymous users go to the login page (handle_no_permission); authenticated
    users with another role get HTTP 403 because raise_exception applies to them.
    """

    allowed_roles = ()

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if request.user.role not in self.allowed_roles:
            self.raise_exception = True
            return self.handle_no_permission()
        return super().dispatch(request, *args, **kwargs)


class HRRequiredMixin(RoleRequiredMixin):
    allowed_roles = (Role.HR_ADMIN, Role.SUPER_ADMIN)


class SuperAdminRequiredMixin(RoleRequiredMixin):
    allowed_roles = (Role.SUPER_ADMIN,)


class BootstrapFormMixin:
    """
    Adds Bootstrap 5 classes to every widget so templates stay simple.
    After validation, fields with errors also get `is-invalid` (shown in red).
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, (forms.CheckboxInput,)):
                css = "form-check-input"
            elif isinstance(widget, (forms.CheckboxSelectMultiple, forms.RadioSelect)):
                css = ""
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                css = "form-select"
            else:
                css = "form-control"
            existing = widget.attrs.get("class", "")
            widget.attrs["class"] = f"{existing} {css}".strip()

    def full_clean(self):
        # Mark invalid fields only after validation has run, so subclasses can
        # still adjust fields (e.g. make them required) in their own __init__.
        super().full_clean()
        for name in self.errors:
            if name in self.fields:
                widget = self.fields[name].widget
                classes = widget.attrs.get("class", "")
                if "is-invalid" not in classes.split():
                    widget.attrs["class"] = f"{classes} is-invalid".strip()
