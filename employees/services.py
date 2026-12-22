"""
Business rules for employee records.

Views pass in data that forms have already validated; these functions apply
the rules that involve several tables (user account + employee record + ID
sequence) inside a single database transaction.
"""
import io

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import ProtectedError
from django.utils import timezone

from accounts import services as account_services
from accounts.models import Role
from core.models import IdentifierSequence

from .models import EXITED_STATUSES, Employee, EmploymentStatus

EMPLOYEE_ID_SEQUENCE = "employee_id"
PHOTO_MAX_PIXELS = 512


class EmployeeRuleError(Exception):
    """A business rule prevented the requested change; the message is shown to the user."""


# ---------------------------------------------------------------------------
# Employee ID
# ---------------------------------------------------------------------------
def _highest_existing_number(prefix):
    """Used once, to seed the counter when employees already exist (e.g. imported data)."""
    highest = 0
    for value in Employee.objects.filter(employee_id__startswith=prefix).values_list("employee_id", flat=True):
        digits = value[len(prefix):]
        if digits.isdigit():
            highest = max(highest, int(digits))
    return highest


def generate_employee_id():
    """Next ID such as EMP0007. Call inside transaction.atomic()."""
    prefix = settings.EMPLOYEE_ID_PREFIX
    number = IdentifierSequence.next_value(EMPLOYEE_ID_SEQUENCE, start_from=_highest_existing_number(prefix))
    return f"{prefix}{number:04d}"


# ---------------------------------------------------------------------------
# Profile photos
# ---------------------------------------------------------------------------
def process_profile_image(file_obj):
    """
    Re-encode an uploaded photo as a JPEG of at most 512×512 pixels.

    Re-encoding strips metadata such as GPS location, removes anything hidden in
    the file, and keeps storage small. The upload has already passed
    core.validators.validate_image_file.
    """
    from PIL import Image, ImageOps

    file_obj.seek(0)
    with Image.open(file_obj, formats=("JPEG", "PNG")) as image:
        image = ImageOps.exif_transpose(image)
        image.thumbnail((PHOTO_MAX_PIXELS, PHOTO_MAX_PIXELS))
        if image.mode not in ("RGB", "L"):
            background = Image.new("RGB", image.size, "white")
            alpha = image.convert("RGBA")
            background.paste(alpha, mask=alpha.split()[-1])
            image = background
        output = io.BytesIO()
        image.convert("RGB").save(output, format="JPEG", quality=85, optimize=True)
    return ContentFile(output.getvalue())


def _store_photo(employee, old_name):
    """Process a newly uploaded photo and remove the replaced file after commit."""
    photo = employee.profile_image
    if photo and not photo._committed:  # a new upload assigned by the form
        employee.profile_image.save("photo.jpg", process_profile_image(photo.file), save=False)
    new_name = employee.profile_image.name or ""
    if old_name and old_name != new_name:
        storage = employee.profile_image.storage
        transaction.on_commit(lambda: storage.delete(old_name))


def _old_photo_name(employee):
    if not employee.pk:
        return ""
    return Employee.objects.filter(pk=employee.pk).values_list("profile_image", flat=True).first() or ""


# ---------------------------------------------------------------------------
# Validation shared by forms and services
# ---------------------------------------------------------------------------
def validate_reporting_manager(employee, manager):
    """Return an error message, or None if `manager` is acceptable."""
    if manager is None:
        return None
    if employee.pk and manager.pk == employee.pk:
        return "An employee cannot report to themselves."
    if not manager.is_current:
        return "The reporting manager must be a current employee."
    # Walk up the chain to stop loops such as A → B → A.
    seen, current = set(), manager
    while current is not None and current.pk not in seen:
        if employee.pk and current.pk == employee.pk:
            return f"{manager.full_name} already reports (directly or indirectly) to this employee."
        seen.add(current.pk)
        current = current.reporting_manager
    return None


# ---------------------------------------------------------------------------
# Create / update
# ---------------------------------------------------------------------------
@transaction.atomic
def onboard_employee(*, employee, account=None, existing_user=None):
    """
    Create the employee record and its login account in one transaction.

    `employee` is an unsaved Employee prepared by EmployeeForm (job and contact
    fields filled in). Pass either `account` (dict with username, email,
    first_name, last_name) to create a new Employee-role login, or
    `existing_user` to give an existing HR admin / super admin an employee record.

    Returns (employee, temporary_password); the password is None for existing users.
    """
    temporary_password = None
    if existing_user is not None:
        if existing_user.role == Role.EMPLOYEE:
            raise EmployeeRuleError("Only administrator accounts can be linked; create employees with a new account.")
        if Employee.objects.filter(user=existing_user).exists():
            raise EmployeeRuleError(f"{existing_user.get_full_name()} already has an employee record.")
        user = existing_user
    else:
        username = account.get("username") or account_services.suggest_username(
            account["first_name"], account["last_name"]
        )
        user, temporary_password = account_services.create_user_account(
            username=username, email=account["email"],
            first_name=account["first_name"], last_name=account["last_name"],
            role=Role.EMPLOYEE,
        )

    error = validate_reporting_manager(employee, employee.reporting_manager)
    if error:
        raise EmployeeRuleError(error)

    employee.user = user
    employee.employee_id = generate_employee_id()
    _store_photo(employee, old_name="")
    employee.save()
    from leave_management.services import ensure_balances  # local import: leave depends on employees

    ensure_balances(employee)
    from notifications.services import notify  # local import, like the leave one above

    notify(
        user, title="Welcome to the HR portal",
        message=f"Hello {user.first_name or user.username}, your employee ID is {employee.employee_id}. "
                "You can check in, apply for leave and download payslips here.",
        link="/dashboard/",
    )
    return employee, temporary_password


@transaction.atomic
def update_employee(*, employee, account=None):
    """
    Save changes prepared by EmployeeForm. `account` (first_name, last_name,
    email) is only passed when the acting user may manage this login.
    """
    if employee.employment_status not in (EmploymentStatus.ACTIVE, EmploymentStatus.ON_NOTICE):
        raise EmployeeRuleError("Use 'End employment' to record a resignation or termination.")
    error = validate_reporting_manager(employee, employee.reporting_manager)
    if error:
        raise EmployeeRuleError(error)
    _store_photo(employee, _old_photo_name(employee))
    employee.save()

    if account:
        user = employee.user
        user.first_name = account["first_name"]
        user.last_name = account["last_name"]
        user.email = account["email"].lower()
        user.save(update_fields=["first_name", "last_name", "email", "updated_at"])
    return employee


@transaction.atomic
def update_own_profile(employee):
    """Employee self-service: only the fields in SelfProfileForm reach here."""
    _store_photo(employee, _old_photo_name(employee))
    employee.save(update_fields=[
        "phone", "address", "emergency_contact_name", "emergency_contact_phone",
        "profile_image", "updated_at",
    ])
    return employee


# ---------------------------------------------------------------------------
# Leaving, rehiring, deleting
# ---------------------------------------------------------------------------
def _check_can_manage(employee, acting_user):
    if employee.user_id == acting_user.pk:
        raise EmployeeRuleError("You cannot change your own employment status.")
    if not account_services.can_manage_account(acting_user, employee.user):
        raise EmployeeRuleError("Only a super admin can change the employment of an administrator.")


@transaction.atomic
def end_employment(employee, *, status, exit_date, acting_user):
    """
    Record a resignation or termination. The record and its history are kept;
    the login is disabled. Returns the number of direct reports that were left
    without a manager, so HR can reassign them.
    """
    _check_can_manage(employee, acting_user)
    if status not in EXITED_STATUSES:
        raise EmployeeRuleError("Choose Resigned or Terminated.")
    if exit_date < employee.joining_date:
        raise EmployeeRuleError("The exit date cannot be before the joining date.")

    employee.employment_status = status
    employee.exit_date = exit_date
    employee.save(update_fields=["employment_status", "exit_date", "updated_at"])

    employee.user.is_active = False
    employee.user.save(update_fields=["is_active", "updated_at"])

    employee.headed_departments.update(head=None)
    orphaned = employee.direct_reports.update(reporting_manager=None)

    from leave_management.services import close_leave_on_exit  # local import: leave depends on employees

    close_leave_on_exit(employee)
    return orphaned


@transaction.atomic
def rehire_employee(employee, *, acting_user):
    """Undo an exit recorded by mistake, or rehire: status Active, login re-enabled."""
    _check_can_manage(employee, acting_user)
    if employee.employment_status not in EXITED_STATUSES:
        raise EmployeeRuleError(f"{employee.full_name} is already a current employee.")
    employee.employment_status = EmploymentStatus.ACTIVE
    employee.exit_date = None
    employee.save(update_fields=["employment_status", "exit_date", "updated_at"])
    employee.user.is_active = True
    employee.user.save(update_fields=["is_active", "updated_at"])
    return employee


@transaction.atomic
def delete_employee(employee, *, acting_user):
    """
    Permanently delete a record created by mistake. Refused once the employee
    has history (attendance, leave, payroll), because those tables PROTECT it;
    use end_employment instead.
    """
    _check_can_manage(employee, acting_user)
    user, photo_name = employee.user, employee.profile_image.name
    storage = employee.profile_image.storage
    try:
        employee.delete()
    except ProtectedError:
        raise EmployeeRuleError(
            f"{employee.full_name} has attendance, leave or payroll history, so the record cannot be "
            "deleted. Use 'End employment' instead."
        )
    if user.role == Role.EMPLOYEE:
        user.delete()  # administrators keep their login; only the employee record goes
    if photo_name:
        transaction.on_commit(lambda: storage.delete(photo_name))


def reset_employee_password(employee, *, acting_user):
    if not account_services.can_manage_account(acting_user, employee.user):
        raise EmployeeRuleError("Only a super admin can reset an administrator's password.")
    if employee.user_id == acting_user.pk:
        raise EmployeeRuleError("Use 'Change password' to change your own password.")
    return account_services.reset_to_temporary_password(employee.user)


def today():
    return timezone.localdate()
