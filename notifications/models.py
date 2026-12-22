"""In-app notifications (one row per recipient) and the announcements HR sends."""
from django.conf import settings
from django.db import models

from core.models import TimeStampedModel


class Category(models.TextChoices):
    LEAVE = "LEAVE", "Leave"
    ATTENDANCE = "ATTENDANCE", "Attendance"
    PAYROLL = "PAYROLL", "Payroll"
    ANNOUNCEMENT = "ANNOUNCEMENT", "Announcement"
    SYSTEM = "SYSTEM", "System"


CATEGORY_ICONS = {
    Category.LEAVE: ("calendar-heart", "amber"),
    Category.ATTENDANCE: ("calendar-check", "sky"),
    Category.PAYROLL: ("cash-stack", "green"),
    Category.ANNOUNCEMENT: ("megaphone", "navy"),
    Category.SYSTEM: ("info-circle", "navy"),
}


class Announcement(models.Model):
    """What HR sent, to whom and when. Each recipient also gets a Notification row."""

    title = models.CharField(max_length=150)
    message = models.TextField(max_length=2000)
    department = models.ForeignKey(
        "departments.Department", on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
    )
    audience_label = models.CharField(max_length=120, help_text="Kept even if the department is renamed or removed.")
    recipient_count = models.PositiveIntegerField(default=0)
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.title} → {self.audience_label}"


class NotificationQuerySet(models.QuerySet):
    def for_user(self, user):
        return self.filter(recipient=user)

    def unread(self):
        return self.filter(is_read=False)


class Notification(TimeStampedModel):
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=150)
    message = models.TextField()
    category = models.CharField(max_length=15, choices=Category.choices, default=Category.SYSTEM, db_index=True)
    link = models.CharField(max_length=255, blank=True, help_text="Internal path only, e.g. /leave/12/.")
    is_read = models.BooleanField(default=False)
    read_at = models.DateTimeField(null=True, blank=True)
    announcement = models.ForeignKey(
        Announcement, on_delete=models.CASCADE, null=True, blank=True, related_name="notifications",
    )

    objects = NotificationQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["recipient", "is_read", "created_at"], name="notif_recipient_unread_idx")]
        constraints = [
            models.CheckConstraint(condition=models.Q(link="") | models.Q(link__startswith="/"),
                                   name="notification_link_internal"),
        ]

    def __str__(self):
        return f"{self.recipient} · {self.title}"

    @property
    def icon(self):
        return CATEGORY_ICONS.get(self.category, CATEGORY_ICONS[Category.SYSTEM])[0]

    @property
    def tone(self):
        return CATEGORY_ICONS.get(self.category, CATEGORY_ICONS[Category.SYSTEM])[1]
