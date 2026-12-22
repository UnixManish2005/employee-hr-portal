"""Small template helpers used across the portal's templates."""
from django import template

register = template.Library()


@register.simple_tag(takes_context=True)
def query_replace(context, **kwargs):
    """
    Rebuild the current query string with some values replaced.
    Used by pagination so search and filter values survive page changes:
        <a href="?{% query_replace page=3 %}">
    """
    query = context["request"].GET.copy()
    for key, value in kwargs.items():
        if value in (None, ""):
            query.pop(key, None)
        else:
            query[key] = value
    return query.urlencode()


@register.filter
def initials(user):
    """'Asha Verma' -> 'AV'; falls back to the first letter of the username."""
    first = (getattr(user, "first_name", "") or "")[:1]
    last = (getattr(user, "last_name", "") or "")[:1]
    return (first + last).upper() or (getattr(user, "username", "?") or "?")[:1].upper()


@register.inclusion_tag("partials/_form_field.html")
def form_field(field, col_class=""):
    """Render a label, widget, help text and errors with Bootstrap markup."""
    return {"field": field, "col_class": col_class}


@register.inclusion_tag("partials/_avatar.html")
def avatar(user, size=""):
    """
    Profile photo when the user has an employee record with a photo,
    otherwise their initials. `size` can be "lg".
    """
    from django.urls import reverse

    photo = ""
    employee = None
    try:
        employee = user.employee
    except Exception:  # no employee record (e.g. a super admin without one)
        employee = None
    if employee is not None and employee.profile_image:
        photo = reverse("employees:photo", args=[employee.pk])
    return {"photo": photo, "initials": initials(user), "size": size,
            "name": user.get_full_name() or user.username}


@register.filter
def inr(value):
    """12345.5 -> '₹12,345.50' (Indian digit grouping)."""
    from core.money import format_inr

    return format_inr(value, symbol="₹") if value not in (None, "") else ""


@register.filter
def ago(value):
    """'3 hours ago', or 'just now' for anything under a minute."""
    from django.utils import timezone
    from django.utils.timesince import timesince

    if not value:
        return ""
    if (timezone.now() - value).total_seconds() < 60:
        return "just now"
    return f"{timesince(value).split(',')[0]} ago"
