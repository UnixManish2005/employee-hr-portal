"""Authentication, profile and HR-administrator management views."""
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth import views as auth_views
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic import CreateView, ListView, TemplateView, UpdateView

from core.mixins import SuperAdminRequiredMixin

from . import services
from .forms import (
    HRAdminCreateForm,
    HRAdminUpdateForm,
    LoginForm,
    StyledPasswordChangeForm,
    StyledPasswordResetForm,
    StyledSetPasswordForm,
)
from .models import Role

User = get_user_model()

# Bandit B105: a session key name, not a password
TEMP_PASSWORD_SESSION_KEY = "accounts_new_credentials"  # nosec B105


# ---------------------------------------------------------------------------
# Login / logout
# ---------------------------------------------------------------------------
class PortalLoginView(auth_views.LoginView):
    template_name = "registration/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, f"Welcome back, {form.get_user().get_short_name() or form.get_user().username}.")
        return response


class PortalLogoutView(auth_views.LogoutView):
    """Logout accepts POST only (Django 5), which protects against logout-by-link CSRF."""

    next_page = reverse_lazy("accounts:login")

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        messages.info(request, "You have been logged out.")
        return response


# ---------------------------------------------------------------------------
# Password change (logged in) and reset (forgotten)
# ---------------------------------------------------------------------------
class PortalPasswordChangeView(auth_views.PasswordChangeView):
    template_name = "registration/password_change_form.html"
    form_class = StyledPasswordChangeForm
    success_url = reverse_lazy("dashboard:home")

    def form_valid(self, form):
        response = super().form_valid(form)  # also keeps the user logged in
        user = self.request.user
        if user.must_change_password:
            user.must_change_password = False
            user.save(update_fields=["must_change_password", "updated_at"])
        messages.success(self.request, "Your password has been changed.")
        return response


class PortalPasswordResetView(auth_views.PasswordResetView):
    template_name = "registration/password_reset_form.html"
    email_template_name = "registration/password_reset_email.txt"
    subject_template_name = "registration/password_reset_subject.txt"
    form_class = StyledPasswordResetForm
    success_url = reverse_lazy("accounts:password_reset_done")


class PortalPasswordResetDoneView(auth_views.PasswordResetDoneView):
    template_name = "registration/password_reset_done.html"


class PortalPasswordResetConfirmView(auth_views.PasswordResetConfirmView):
    template_name = "registration/password_reset_confirm.html"
    form_class = StyledSetPasswordForm
    success_url = reverse_lazy("accounts:password_reset_complete")

    def form_valid(self, form):
        response = super().form_valid(form)
        user = form.user
        if user.must_change_password:
            user.must_change_password = False
            user.save(update_fields=["must_change_password", "updated_at"])
        return response


class PortalPasswordResetCompleteView(auth_views.PasswordResetCompleteView):
    template_name = "registration/password_reset_complete.html"


# ---------------------------------------------------------------------------
# Profile
# ---------------------------------------------------------------------------
class ProfileView(LoginRequiredMixin, TemplateView):
    """Shows the logged-in user's account and, if they have one, their employee record."""

    template_name = "accounts/profile.html"


# ---------------------------------------------------------------------------
# HR administrator management (Super Admin only)
# ---------------------------------------------------------------------------
class HRAdminListView(SuperAdminRequiredMixin, ListView):
    template_name = "accounts/hr_admin_list.html"
    context_object_name = "hr_admins"
    paginate_by = 15

    def get_queryset(self):
        qs = User.objects.filter(role=Role.HR_ADMIN).order_by("first_name", "last_name")
        query = self.request.GET.get("q", "").strip()
        if query:
            qs = qs.filter(
                Q(username__icontains=query) | Q(first_name__icontains=query)
                | Q(last_name__icontains=query) | Q(email__icontains=query)
            )
        status = self.request.GET.get("status")
        if status == "active":
            qs = qs.filter(is_active=True)
        elif status == "inactive":
            qs = qs.filter(is_active=False)
        return qs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["q"] = self.request.GET.get("q", "")
        context["status"] = self.request.GET.get("status", "")
        return context


class HRAdminCreateView(SuperAdminRequiredMixin, CreateView):
    form_class = HRAdminCreateForm
    template_name = "accounts/hr_admin_form.html"

    def form_valid(self, form):
        data = form.cleaned_data
        user, temporary_password = services.create_user_account(
            username=data["username"], email=data["email"],
            first_name=data["first_name"], last_name=data["last_name"],
            role=Role.HR_ADMIN,
        )
        self.request.session[TEMP_PASSWORD_SESSION_KEY] = {
            "user_id": user.pk, "password": temporary_password,
        }
        messages.success(self.request, f"HR administrator {user.get_full_name()} created.")
        return redirect("accounts:hr_admin_credentials", pk=user.pk)

    def form_invalid(self, form):
        messages.error(self.request, "Please correct the errors below.")
        return super().form_invalid(form)


class HRAdminCredentialsView(SuperAdminRequiredMixin, View):
    """Shows a temporary password exactly once, then removes it from the session."""

    def get(self, request, pk):
        user = get_object_or_404(User, pk=pk, role=Role.HR_ADMIN)
        credentials = request.session.pop(TEMP_PASSWORD_SESSION_KEY, None)
        if not credentials or credentials.get("user_id") != user.pk:
            messages.info(request, "The temporary password has already been shown. Reset it to issue a new one.")
            return redirect("accounts:hr_admin_list")
        return render(request, "accounts/hr_admin_credentials.html", {
            "account": user, "temporary_password": credentials["password"],
        })


class HRAdminUpdateView(SuperAdminRequiredMixin, UpdateView):
    form_class = HRAdminUpdateForm
    template_name = "accounts/hr_admin_form.html"
    context_object_name = "account"

    def get_queryset(self):
        return User.objects.filter(role=Role.HR_ADMIN)

    def form_valid(self, form):
        messages.success(self.request, "HR administrator updated.")
        form.save()
        return redirect("accounts:hr_admin_list")

    def form_invalid(self, form):
        messages.error(self.request, "Please correct the errors below.")
        return super().form_invalid(form)


class HRAdminToggleActiveView(SuperAdminRequiredMixin, View):
    def post(self, request, pk):
        user = get_object_or_404(User, pk=pk, role=Role.HR_ADMIN)
        services.set_account_active(user, not user.is_active, request.user)
        state = "activated" if user.is_active else "deactivated"
        messages.success(request, f"{user.get_full_name()} has been {state}.")
        return redirect(request.POST.get("next") or reverse("accounts:hr_admin_list"))


class HRAdminResetPasswordView(SuperAdminRequiredMixin, View):
    def post(self, request, pk):
        user = get_object_or_404(User, pk=pk, role=Role.HR_ADMIN)
        temporary_password = services.reset_to_temporary_password(user)
        request.session[TEMP_PASSWORD_SESSION_KEY] = {"user_id": user.pk, "password": temporary_password}
        messages.success(request, f"A new temporary password was issued for {user.get_full_name()}.")
        return redirect("accounts:hr_admin_credentials", pk=user.pk)
