"""
The working calendar, shared by attendance, leave and payroll.

Monday to Friday are working days. Public holidays are a future enhancement:
when added, only this module needs to change.
"""
import datetime

WORKING_WEEKDAYS = {0, 1, 2, 3, 4}  # Monday–Friday


def is_working_day(day):
    return day.weekday() in WORKING_WEEKDAYS


def working_days_between(start, end):
    """Working dates from start to end, both included."""
    days = []
    day = start
    while day <= end:
        if is_working_day(day):
            days.append(day)
        day += datetime.timedelta(days=1)
    return days
