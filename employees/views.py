"""Employee directory, records and self-service profile."""
import mimetypes

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View
from django.views.generic import DetailView, ListView

from accounts.services import can_manage_account
from core.mixins import HRRequiredMixin
from departments.models import Department

from . import services
from .forms import EmployeeExitForm, EmployeeForm, SelfProfileForm
from .models import CURRENT_STATUSES, EXITED_STATUSES, Employee, EmploymentStatus, EmploymentType

NEW_CREDENTIALS_SESSION_KEY = "employees_new_credentials"


# ---------------------------------------------------------------------------
# Directory and profile (HR / Super Admin)
# ---------------------------------------------------------------------------
class EmployeeListView(HRRequiredMixin, ListView):
    template_name = "employees/employee_list.html"
    context_object_name = "employees"
    paginate_by = 15

    STATUS_FILTERS = {
        "": ("Current employees", CURRENT_STATUSES),
        "exited": ("Former employees", EXITED_STATUSES),
        "all": ("All records", None),
    }

    def get_queryset(self):
        params = self.request.GET
        qs = Employee.objects.with_related()

        query = params.get("q", "").strip()
        if query:
            qs = qs.filter(
                Q(employee_id__icontains=query) | Q(user__first_name__icontains=query)
                | Q(user__last_name__icontains=query) | Q(user__email__icontains=query)
                | Q(phone__icontains=query)
            )
        department = params.get("department", "")
        if department.isdigit():
            qs = qs.filter(department_id=department)
        employment_type = params.get("type", "")
        if employment_type in EmploymentType.values:
            qs = qs.filter(employment_type=employment_type)

        status = params.get("status", "")
        if status in EmploymentStatus.values:
            qs = qs.filter(employment_status=status)
        else:
            statuses = self.STATUS_FILTERS.get(status, self.STATUS_FILTERS[""])[1]
            if statuses:
                qs = qs.filter(employment_status__in=statuses)

        sort = params.get("sort", "")
        ordering = {
            "name": ("user__first_name", "user__last_name"),
            "joined": ("-joining_date",),
            "department": ("department__name", "user__first_name"),
        }.get(sort, ("employee_id",))
        return qs.order_by(*ordering)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        params = self.request.GET
        context.update({
            "q": params.get("q", ""),
            "selected_department": params.get("department", ""),
            "selected_type": params.get("type", ""),
            "selected_status": params.get("status", ""),
            "selected_sort": params.get("sort", ""),
            "departments": Department.objects.order_by("name"),
            "employment_types": EmploymentType.choices,
            "status_options": [
                ("", "Current employees"), ("all", "All records"), ("exited", "Former employees"),
                *[(value, label) for value, label in EmploymentStatus.choices],
            ],
            "filters_active": any(params.get(k) for k in ("q", "department", "type", "status")),
        })
        return context


class EmployeeDetailView(HRRequiredMixin, DetailView):
    template_name = "employees/employee_detail.html"
    context_object_name = "employee"

    def get_queryset(self):
        return Employee.objects.with_related()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        employee = self.object
        context.update({
            "direct_reports": employee.direct_reports.select_related("user", "designation").order_by("user__first_name"),
            "headed_departments": employee.headed_departments.all(),
            "can_manage_account": can_manage_account(self.request.user, employee.user),
            "is_self": employee.user_id == self.request.user.pk,
            "exit_form": EmployeeExitForm(employee=employee, initial={"exit_date": services.today()}),
            "exited": employee.employment_status in EXITED_STATUSES,
        })
        return context


# ---------------------------------------------------------------------------
# Create / edit (HR / Super Admin)
# ---------------------------------------------------------------------------
class EmployeeCreateView(HRRequiredMixin, View):
    template_name = "employees/employee_form.html"

    def get(self, request):
        form = EmployeeForm(acting_user=request.user, initial={"joining_date": services.today()})
        return render(request, self.template_name, {"form": form})

    def post(self, request):
        form = EmployeeForm(request.POST, request.FILES, acting_user=request.user)
        if not form.is_valid():
            messages.error(request, "Please correct the errors below.")
            return render(request, self.template_name, {"form": form})
        try:
            employee, temporary_password = services.onboard_employee(
                employee=form.instance,
                account=form.account_data(),
                existing_user=form.cleaned_data.get("link_user"),
            )
        except services.EmployeeRuleError as error:
            messages.error(request, str(error))
            return render(request, self.template_name, {"form": form})

        messages.success(request, f"{employee.full_name} added as {employee.employee_id}.")
        if temporary_password:
            request.session[NEW_CREDENTIALS_SESSION_KEY] = {"employee_id": employee.pk, "password": temporary_password}
            return redirect("employees:credentials", pk=employee.pk)
        return redirect("employees:detail", pk=employee.pk)


class EmployeeUpdateView(HRRequiredMixin, View):
    template_name = "employees/employee_form.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            self.employee = get_object_or_404(Employee.objects.with_related(), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, pk):
        if self.employee.employment_status in EXITED_STATUSES:
            messages.warning(request, "This is a former employee. Rehire them before editing job details.")
            return redirect("employees:detail", pk=pk)
        form = EmployeeForm(instance=self.employee, acting_user=request.user)
        return render(request, self.template_name, {"form": form, "employee": self.employee})

    def post(self, request, pk):
        if self.employee.employment_status in EXITED_STATUSES:
            raise PermissionDenied("Former employees cannot be edited.")
        form = EmployeeForm(request.POST, request.FILES, instance=self.employee, acting_user=request.user)
        if not form.is_valid():
            messages.error(request, "Please correct the errors below.")
            return render(request, self.template_name, {"form": form, "employee": self.employee})
        try:
            services.update_employee(employee=form.instance, account=form.account_data())
        except services.EmployeeRuleError as error:
            messages.error(request, str(error))
            return render(request, self.template_name, {"form": form, "employee": self.employee})
        messages.success(request, f"{self.employee.full_name}'s record has been updated.")
        return redirect("employees:detail", pk=pk)


class EmployeeCredentialsView(HRRequiredMixin, View):
    """Shows a new employee's temporary password exactly once."""

    def get(self, request, pk):
        employee = get_object_or_404(Employee.objects.select_related("user"), pk=pk)
        credentials = request.session.pop(NEW_CREDENTIALS_SESSION_KEY, None)
        if not credentials or credentials.get("employee_id") != employee.pk:
            messages.info(request, "The temporary password has already been shown. Reset it to issue a new one.")
            return redirect("employees:detail", pk=pk)
        return render(request, "employees/employee_credentials.html", {
            "employee": employee, "temporary_password": credentials["password"],
        })


# ---------------------------------------------------------------------------
# Actions (POST only)
# ---------------------------------------------------------------------------
class _EmployeeActionView(HRRequiredMixin, View):
    http_method_names = ["post"]

    def get_employee(self, pk):
        return get_object_or_404(Employee.objects.select_related("user"), pk=pk)


class EmployeeExitView(_EmployeeActionView):
    def post(self, request, pk):
        employee = self.get_employee(pk)
        form = EmployeeExitForm(request.POST, employee=employee)
        if not form.is_valid():
            for errors in form.errors.values():
                for error in errors:
                    messages.error(request, error)
            return redirect("employees:detail", pk=pk)
        try:
            orphaned = services.end_employment(
                employee, status=form.cleaned_data["status"],
                exit_date=form.cleaned_data["exit_date"], acting_user=request.user,
            )
        except services.EmployeeRuleError as error:
            messages.error(request, str(error))
            return redirect("employees:detail", pk=pk)
        messages.success(request, f"Employment ended for {employee.full_name}. Their login has been disabled.")
        if orphaned:
            plural = orphaned != 1
            messages.warning(request, f"{orphaned} direct report{'s' if plural else ''} now "
                                      f"ha{'ve' if plural else 's'} no reporting manager. Please reassign.")
        return redirect("employees:detail", pk=pk)


class EmployeeRehireView(_EmployeeActionView):
    def post(self, request, pk):
        employee = self.get_employee(pk)
        try:
            services.rehire_employee(employee, acting_user=request.user)
        except services.EmployeeRuleError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, f"{employee.full_name} is active again and can log in.")
        return redirect("employees:detail", pk=pk)


class EmployeeDeleteView(_EmployeeActionView):
    def post(self, request, pk):
        employee = self.get_employee(pk)
        name = employee.full_name
        try:
            services.delete_employee(employee, acting_user=request.user)
        except services.EmployeeRuleError as error:
            messages.error(request, str(error))
            return redirect("employees:detail", pk=pk)
        messages.success(request, f"The record for {name} has been deleted.")
        return redirect("employees:list")


class EmployeeResetPasswordView(_EmployeeActionView):
    def post(self, request, pk):
        employee = self.get_employee(pk)
        try:
            password = services.reset_employee_password(employee, acting_user=request.user)
        except services.EmployeeRuleError as error:
            messages.error(request, str(error))
            return redirect("employees:detail", pk=pk)
        request.session[NEW_CREDENTIALS_SESSION_KEY] = {"employee_id": employee.pk, "password": password}
        messages.success(request, f"A new temporary password was issued for {employee.full_name}.")
        return redirect("employees:credentials", pk=pk)


# ---------------------------------------------------------------------------
# Self-service (any logged-in user with an employee record)
# ---------------------------------------------------------------------------
class MyProfileEditView(LoginRequiredMixin, View):
    template_name = "employees/my_profile_form.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            self.employee = getattr(request.user, "employee", None)
            if self.employee is None:
                messages.info(request, "You do not have an employee record yet. Ask HR to create one.")
                return redirect("accounts:profile")
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        return render(request, self.template_name, {"form": SelfProfileForm(instance=self.employee)})

    def post(self, request):
        form = SelfProfileForm(request.POST, request.FILES, instance=self.employee)
        if not form.is_valid():
            messages.error(request, "Please correct the errors below.")
            return render(request, self.template_name, {"form": form})
        services.update_own_profile(form.instance)
        messages.success(request, "Your contact details have been updated.")
        return redirect("accounts:profile")


@login_required
def employee_photo(request, pk):
    """
    Serve a profile photo after a permission check. Photos are not exposed
    through a public /media/ URL: only HR, super admins and the employee
    themselves can load them.
    """
    employee = get_object_or_404(Employee.objects.only("profile_image", "user_id"), pk=pk)
    if not (request.user.is_hr_or_admin or employee.user_id == request.user.pk):
        raise PermissionDenied
    if not employee.profile_image:
        raise Http404("No photo.")
    try:
        handle = employee.profile_image.open("rb")
    except FileNotFoundError:
        raise Http404("Photo file missing.")
    content_type = mimetypes.guess_type(employee.profile_image.name)[0] or "image/jpeg"
    response = FileResponse(handle, content_type=content_type)
    response["Cache-Control"] = "private, max-age=3600"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def photo_url(employee):
    return reverse("employees:photo", args=[employee.pk]) if employee and employee.profile_image else ""
