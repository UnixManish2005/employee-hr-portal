"""Business rules for departments and designations."""
from django.db import transaction


class DepartmentInUseError(Exception):
    """Raised when deleting something that employees or designations still use."""


def department_usage(department):
    """Return (employee_count, designation_count) counting every employee, past or present."""
    return department.employees.count(), department.designations.count()


@transaction.atomic
def delete_department(department):
    employees, designations = department_usage(department)
    if employees or designations:
        parts = []
        if employees:
            parts.append(f"{employees} employee record{'s' if employees != 1 else ''}")
        if designations:
            parts.append(f"{designations} designation{'s' if designations != 1 else ''}")
        raise DepartmentInUseError(
            f"{department.name} cannot be deleted because it still has {' and '.join(parts)}. "
            "Move or remove them first, or mark the department inactive instead."
        )
    department.delete()


@transaction.atomic
def delete_designation(designation):
    count = designation.employees.count()
    if count:
        raise DepartmentInUseError(
            f"{designation.title} is held by {count} employee record{'s' if count != 1 else ''} "
            "and cannot be deleted. Mark it inactive instead."
        )
    designation.delete()
