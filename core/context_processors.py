"""Values available in every template."""
from .models import SystemSetting
from .navigation import build_navigation


def portal(request):
    match = getattr(request, "resolver_match", None)
    namespace = match.namespace if match else ""
    view_name = match.view_name if match else ""
    user = getattr(request, "user", None)

    context = {
        "system_settings": SystemSetting.load(),
        "navigation": build_navigation(user, namespace, view_name) if user else [],
        "unread_notification_count": 0,
        "recent_notifications": [],
    }
    if user is not None and user.is_authenticated:
        try:
            from notifications.selectors import recent, unread_count
        except ImportError:
            pass
        else:
            from django.utils.functional import SimpleLazyObject

            context["unread_notification_count"] = unread_count(user)
            # Only queried when the top bar dropdown is rendered.
            context["recent_notifications"] = SimpleLazyObject(lambda: recent(user))
    return context
