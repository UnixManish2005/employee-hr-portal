"""Shared helpers for creating test users. All data is fictional."""
from django.contrib.auth import get_user_model

from accounts.models import Role

PASSWORD = "Test@Pass1234"


def make_user(username, role=Role.EMPLOYEE, **extra):
    User = get_user_model()
    extra.setdefault("email", f"{username}@example.com")
    extra.setdefault("first_name", username.capitalize())
    extra.setdefault("last_name", "Tester")
    if role == Role.SUPER_ADMIN:
        return User.objects.create_superuser(username=username, password=PASSWORD, **extra)
    return User.objects.create_user(username=username, password=PASSWORD, role=role, **extra)


def make_super_admin(username="superadmin", **extra):
    return make_user(username, Role.SUPER_ADMIN, **extra)


def make_hr(username="hradmin", **extra):
    return make_user(username, Role.HR_ADMIN, **extra)


def make_employee(username="employee", **extra):
    return make_user(username, Role.EMPLOYEE, **extra)


def make_department(name="Engineering", code="ENG", titles=("Software Engineer", "Engineering Manager")):
    from departments.models import Department, Designation

    department = Department.objects.create(name=name, code=code)
    for level, title in enumerate(titles, start=1):
        Designation.objects.create(department=department, title=title, level=level)
    return department


def make_employee_record(first="Asha", last="Verma", department=None, user=None, **fields):
    """Create an employee through the real onboarding service. Returns the Employee."""
    import datetime

    from employees.models import Employee
    from employees.services import onboard_employee

    department = department or make_department(code=f"D{first[:3].upper()}{last[:3].upper()}", name=f"Dept {first} {last}")
    employee = Employee(
        department=department,
        designation=fields.pop("designation", None) or department.designations.first(),
        joining_date=fields.pop("joining_date", datetime.date(2024, 4, 1)),
        date_of_birth=fields.pop("date_of_birth", datetime.date(1995, 6, 15)),
        gender=fields.pop("gender", "FEMALE"),
        phone=fields.pop("phone", "9876543210"),
        **fields,
    )
    if user is not None:
        employee, _ = onboard_employee(employee=employee, existing_user=user)
    else:
        username = f"{first}.{last}".lower()
        employee, _ = onboard_employee(employee=employee, account={
            "username": username, "email": f"{username}@example.com", "first_name": first, "last_name": last,
        })
        # Tests act as the employee straight away, so skip the first-login password change
        # (that rule has its own tests) and give the account the shared test password.
        employee.user.set_password(PASSWORD)
        employee.user.must_change_password = False
        employee.user.save()
    return employee


def at(day, hour, minute=0):
    """Aware datetime in the project's time zone."""
    import datetime

    from django.utils import timezone

    return timezone.make_aware(datetime.datetime.combine(day, datetime.time(hour, minute)),
                               timezone.get_current_timezone())


def frozen(moment):
    """Context manager: freeze django.utils.timezone.now (and so localdate) at an aware datetime."""
    from unittest import mock

    return mock.patch("django.utils.timezone.now", return_value=moment)
