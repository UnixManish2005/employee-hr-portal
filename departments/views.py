"""Department and designation management (HR administrators and super admins)."""
from django.contrib import messages
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View
from django.views.generic import ListView

from core.mixins import HRRequiredMixin
from employees.models import CURRENT_STATUSES

from . import services
from .forms import DepartmentForm, DesignationForm
from .models import Department, Designation


class DepartmentListView(HRRequiredMixin, ListView):
    template_name = "departments/department_list.html"
    context_object_name = "departments"
    paginate_by = 15

    def get_queryset(self):
        qs = Department.objects.with_headcount().select_related("head__user")
        query = self.request.GET.get("q", "").strip()
        if query:
            qs = qs.filter(Q(name__icontains=query) | Q(code__icontains=query))
        status = self.request.GET.get("status", "")
        if status == "active":
            qs = qs.filter(is_active=True)
        elif status == "inactive":
            qs = qs.filter(is_active=False)
        return qs.order_by("name")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["q"] = self.request.GET.get("q", "")
        context["status"] = self.request.GET.get("status", "")
        totals = Department.objects.with_headcount().values_list("headcount", flat=True)
        context["total_headcount"] = sum(totals)
        return context


class DepartmentFormView(HRRequiredMixin, View):
    """Create (no pk) or edit (pk) a department."""

    template_name = "departments/department_form.html"

    def get_object(self, pk):
        return get_object_or_404(Department, pk=pk) if pk else None

    def get(self, request, pk=None):
        department = self.get_object(pk)
        return render(request, self.template_name, {"form": DepartmentForm(instance=department), "department": department})

    def post(self, request, pk=None):
        department = self.get_object(pk)
        form = DepartmentForm(request.POST, instance=department)
        if not form.is_valid():
            messages.error(request, "Please correct the errors below.")
            return render(request, self.template_name, {"form": form, "department": department})
        saved = form.save()
        messages.success(request, f"Department {saved.name} {'updated' if department else 'created'}.")
        return redirect("departments:detail", pk=saved.pk)


class DepartmentDetailView(HRRequiredMixin, View):
    template_name = "departments/department_detail.html"

    def render_page(self, request, department, designation_form=None, open_modal=False):
        designations = department.designations.annotate(
            headcount=Count("employees", filter=Q(employees__employment_status__in=CURRENT_STATUSES))
        ).order_by("level", "title")
        employees = (
            department.employees.filter(employment_status__in=CURRENT_STATUSES)
            .select_related("user", "designation").order_by("user__first_name", "user__last_name")
        )
        return render(request, self.template_name, {
            "department": department,
            "designations": designations,
            "employees": employees,
            "designation_form": designation_form or DesignationForm(department=department),
            "open_designation_modal": open_modal,
        })

    def get(self, request, pk):
        department = get_object_or_404(Department.objects.select_related("head__user"), pk=pk)
        return self.render_page(request, department)


class DepartmentDeleteView(HRRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        department = get_object_or_404(Department, pk=pk)
        try:
            services.delete_department(department)
        except services.DepartmentInUseError as error:
            messages.error(request, str(error))
            return redirect("departments:detail", pk=pk)
        messages.success(request, f"Department {department.name} deleted.")
        return redirect("departments:list")


class DesignationCreateView(HRRequiredMixin, View):
    """Posted from the modal on the department page."""

    http_method_names = ["post"]

    def post(self, request, pk):
        department = get_object_or_404(Department.objects.select_related("head__user"), pk=pk)
        form = DesignationForm(request.POST, department=department)
        if not form.is_valid():
            messages.error(request, "The designation was not saved. Please check the form.")
            return DepartmentDetailView().render_page(request, department, designation_form=form, open_modal=True)
        designation = form.save()
        messages.success(request, f"Designation {designation.title} added to {department.name}.")
        return redirect("departments:detail", pk=pk)


class DesignationUpdateView(HRRequiredMixin, View):
    template_name = "departments/designation_form.html"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            self.designation = get_object_or_404(Designation.objects.select_related("department"), pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, pk):
        form = DesignationForm(instance=self.designation, department=self.designation.department)
        return render(request, self.template_name, {"form": form, "designation": self.designation})

    def post(self, request, pk):
        form = DesignationForm(request.POST, instance=self.designation, department=self.designation.department)
        if not form.is_valid():
            messages.error(request, "Please correct the errors below.")
            return render(request, self.template_name, {"form": form, "designation": self.designation})
        form.save()
        messages.success(request, "Designation updated.")
        return redirect("departments:detail", pk=self.designation.department_id)


class DesignationDeleteView(HRRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        designation = get_object_or_404(Designation, pk=pk)
        department_id = designation.department_id
        try:
            services.delete_designation(designation)
        except services.DepartmentInUseError as error:
            messages.error(request, str(error))
        else:
            messages.success(request, f"Designation {designation.title} deleted.")
        return redirect("departments:detail", pk=department_id)
