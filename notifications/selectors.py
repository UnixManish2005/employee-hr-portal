"""Read-only queries used by the top bar and the dashboards."""
from .models import Notification


def unread_count(user):
    if not getattr(user, "is_authenticated", False):
        return 0
    return Notification.objects.for_user(user).unread().count()


def recent(user, limit=5):
    if not getattr(user, "is_authenticated", False):
        return []
    return list(Notification.objects.for_user(user).order_by("-created_at", "-id")[:limit])
