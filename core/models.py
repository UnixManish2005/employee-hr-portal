"""Shared models used across the HR Portal."""
import datetime
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class TimeStampedModel(models.Model):
    """Abstract base: adds created_at / updated_at. Creates no table of its own."""

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


def _default_office_start():
    hours, minutes = settings.OFFICE_START_TIME.split(":")
    return datetime.time(int(hours), int(minutes))


class SystemSetting(models.Model):
    """
    Organisation-wide settings editable by the Super Admin.

    Exactly one row (pk=1) exists. Always read it with SystemSetting.load().
    First-time defaults come from environment variables (see .env.example).
    """

    company_name = models.CharField(max_length=150, default="")
    company_address = models.TextField(blank=True)
    office_start_time = models.TimeField(default=_default_office_start)
    late_grace_minutes = models.PositiveSmallIntegerField(
        default=15, validators=[MaxValueValidator(180)],
        help_text="Minutes after office start before a check-in counts as Late.",
    )
    half_day_hours = models.DecimalField(
        max_digits=3, decimal_places=1, default=Decimal("4.5"),
        validators=[MinValueValidator(Decimal("1")), MaxValueValidator(Decimal("12"))],
        help_text="Days with fewer worked hours than this are marked Half Day.",
    )
    deduct_unpaid_leave = models.BooleanField(
        default=True,
        help_text="Deduct approved Unpaid Leave days from the monthly salary.",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "system settings"
        verbose_name_plural = "system settings"

    def __str__(self):
        return "System settings"

    def save(self, *args, **kwargs):
        self.pk = 1  # enforce a single row
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        pass  # the settings row must never be removed

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(
            pk=1,
            defaults={
                "company_name": settings.COMPANY_NAME,
                "late_grace_minutes": settings.LATE_GRACE_MINUTES,
                "half_day_hours": Decimal(str(settings.HALF_DAY_HOURS)),
            },
        )
        return obj


class IdentifierSequence(models.Model):
    """
    Named counters for human-readable identifiers such as employee IDs.

    next_value() locks the counter row inside a transaction, so two requests
    can never receive the same number, and numbers are never reused, even
    after records are deleted.
    """

    name = models.CharField(max_length=50, unique=True)
    last_value = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "identifier sequence"

    def __str__(self):
        return f"{self.name}: {self.last_value}"

    @classmethod
    def next_value(cls, name, start_from=0):
        """
        Return the next number for `name`. Must be called inside transaction.atomic().
        `start_from` seeds a brand-new counter (e.g. from existing data).
        """
        from django.db import transaction

        if not transaction.get_connection().in_atomic_block:
            raise RuntimeError("IdentifierSequence.next_value() must run inside transaction.atomic().")
        cls.objects.get_or_create(name=name, defaults={"last_value": start_from})
        sequence = cls.objects.select_for_update().get(name=name)
        sequence.last_value += 1
        sequence.save(update_fields=["last_value"])
        return sequence.last_value
