"""Notification centre (everyone, own notifications only) and announcements (HR)."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from core.decorators import hr_required

from . import services
from .forms import AnnouncementForm
from .models import Announcement, Category, Notification


@login_required
def notification_list(request):
    notifications = Notification.objects.for_user(request.user)
    show = request.GET.get("show", "all")
    if show == "unread":
        notifications = notifications.unread()
    category = request.GET.get("category", "")
    if category in Category.values:
        notifications = notifications.filter(category=category)
    page = Paginator(notifications, 20).get_page(request.GET.get("page"))
    return render(request, "notifications/notification_list.html", {
        "page_obj": page, "paginator": page.paginator, "is_paginated": page.has_other_pages(),
        "notifications": page.object_list, "show": show, "category": category,
        "categories": Category.choices,
        "unread_total": Notification.objects.for_user(request.user).unread().count(),
    })


def _own(request, pk):
    # Someone else's notification is "not found", so IDs cannot be probed.
    return get_object_or_404(Notification, pk=pk, recipient=request.user)


@login_required
def open_notification(request, pk):
    """
    Mark as read and follow the link. A GET is acceptable here: it only changes the
    user's own read flag, which is harmless to repeat. The link was checked to be
    an internal path when it was stored and is checked again before redirecting.
    """
    notification = _own(request, pk)
    services.mark_read(notification, user=request.user)
    link = notification.link
    if link and url_has_allowed_host_and_scheme(link, allowed_hosts={request.get_host()},
                                                require_https=request.is_secure()):
        return redirect(link)
    return redirect("notifications:list")


@login_required
@require_POST
def mark_read(request, pk):
    services.mark_read(_own(request, pk), user=request.user)
    return redirect(_back(request))


@login_required
@require_POST
def mark_all_read(request):
    count = services.mark_all_read(request.user)
    messages.success(request, f"{count} notification{'s' if count != 1 else ''} marked as read." if count
                     else "Nothing was unread.")
    return redirect(_back(request))


def _back(request):
    target = request.POST.get("next", "")
    if target and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
        return target
    return "notifications:list"


@hr_required
def announce(request):
    form = AnnouncementForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            announcement = services.announce(acting_user=request.user, **form.cleaned_data)
        except services.NotificationError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, f"Announcement sent to {announcement.recipient_count} "
                                      f"{'person' if announcement.recipient_count == 1 else 'people'}.")
            return redirect("notifications:announce")
    sent = Announcement.objects.select_related("sent_by", "department")
    page = Paginator(sent, 10).get_page(request.GET.get("page"))
    return render(request, "notifications/announce.html", {
        "form": form, "page_obj": page, "paginator": page.paginator, "is_paginated": page.has_other_pages(),
        "announcements": page.object_list,
    })
