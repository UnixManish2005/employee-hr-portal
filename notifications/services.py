"""
Creating and reading notifications.

Other modules call notify() from inside their own transactions, so a notice is
saved only if the action it describes is saved too. This module imports none of
the others (dependencies point one way: they call it).
"""
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from .models import Announcement, Category, Notification


class NotificationError(Exception):
    """A rule stopped the action; the message is shown to the user."""


def clean_link(link):
    """Only internal paths are stored, so a notification can never send someone to another site."""
    link = (link or "").strip()
    if not link:
        return ""
    if not link.startswith("/") or link.startswith("//") or "\\" in link or len(link) > 255:
        raise ValueError(f"Notification links must be internal paths, got {link!r}.")
    return link


def _recipients(users):
    if users is None:
        return []
    if isinstance(users, get_user_model()):
        users = [users]
    seen, result = set(), []
    for user in users:
        if user is not None and user.is_active and user.pk not in seen:
            seen.add(user.pk)
            result.append(user)
    return result


def notify(users, *, title, message, category=Category.SYSTEM, link="", announcement=None):
    """Create one notification per active recipient. Returns how many were created."""
    link = clean_link(link)
    rows = [
        Notification(recipient=user, title=title[:150], message=message, category=category, link=link,
                     announcement=announcement)
        for user in _recipients(users)
    ]
    Notification.objects.bulk_create(rows)
    return len(rows)


def hr_reviewers(exclude_user=None):
    """Active HR administrators (excluding someone, e.g. the applicant). Falls back to super admins."""
    from accounts.models import Role

    User = get_user_model()
    reviewers = User.objects.filter(is_active=True, role=Role.HR_ADMIN)
    if exclude_user is not None:
        reviewers = reviewers.exclude(pk=exclude_user.pk)
    if not reviewers.exists():
        reviewers = User.objects.filter(is_active=True, role=Role.SUPER_ADMIN)
    return list(reviewers)


def announcement_audience(department=None, exclude_user=None):
    """Active users with a current employee record (in one department, if given)."""
    from employees.models import CURRENT_STATUSES

    User = get_user_model()
    users = User.objects.filter(is_active=True, employee__employment_status__in=CURRENT_STATUSES)
    if department is not None:
        users = users.filter(employee__department=department)
    if exclude_user is not None:
        users = users.exclude(pk=exclude_user.pk)
    return users


@transaction.atomic
def announce(*, title, message, acting_user, department=None):
    if not acting_user.is_hr_or_admin:
        raise NotificationError("Only HR administrators can send announcements.")
    title, message = (title or "").strip(), (message or "").strip()
    if not title or not message:
        raise NotificationError("An announcement needs a title and a message.")
    recipients = list(announcement_audience(department, exclude_user=acting_user))
    if not recipients:
        raise NotificationError("Nobody would receive this announcement.")
    announcement = Announcement.objects.create(
        title=title, message=message, department=department, sent_by=acting_user,
        audience_label=f"{department.name} department" if department else "All employees",
        recipient_count=len(recipients),
    )
    notify(recipients, title=title, message=message, category=Category.ANNOUNCEMENT, announcement=announcement)
    return announcement


def mark_read(notification, *, user):
    """Mark one of the user's own notifications as read (idempotent)."""
    if notification.recipient_id != user.pk:
        raise NotificationError("You can only change your own notifications.")
    if not notification.is_read:
        notification.is_read = True
        notification.read_at = timezone.now()
        notification.save(update_fields=["is_read", "read_at", "updated_at"])
    return notification


def mark_all_read(user):
    return Notification.objects.for_user(user).unread().update(is_read=True, read_at=timezone.now(),
                                                               updated_at=timezone.now())
