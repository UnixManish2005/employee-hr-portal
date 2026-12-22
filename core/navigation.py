"""
Sidebar menu, built on the server from the user's role.

Each item names a URL. Items whose URL does not exist yet (modules built in
later phases) are skipped automatically, so the menu grows as modules are added.
Hiding links is for usability only: every view also checks the role itself.
"""
from django.urls import NoReverseMatch, reverse

from accounts.models import Role

HR = (Role.HR_ADMIN, Role.SUPER_ADMIN)
ALL = (Role.SUPER_ADMIN, Role.HR_ADMIN, Role.EMPLOYEE)
SA = (Role.SUPER_ADMIN,)

NAVIGATION = [
    {"section": None, "items": [
        {"label": "Dashboard", "icon": "speedometer2", "url": "dashboard:home", "roles": ALL},
    ]},
    {"section": "HR Management", "items": [
        {"label": "Employees", "icon": "people", "url": "employees:list", "roles": HR},
        {"label": "Departments", "icon": "diagram-3", "url": "departments:list", "roles": HR},
        {"label": "Attendance", "icon": "calendar-check", "url": "attendance:monitor", "roles": HR,
         "also": ("attendance:record", "attendance:employee_history")},
        {"label": "Leave Requests", "icon": "calendar2-x", "url": "leave_management:review_list", "roles": HR,
         "also": ("leave_management:record", "leave_management:employee_balances", "leave_management:type_list",
                  "leave_management:type_create", "leave_management:type_update")},
        {"label": "Payroll", "icon": "cash-stack", "url": "payroll:list", "roles": HR,
         "also": ("payroll:salaries", "payroll:salary_history", "payroll:salary_create", "payroll:salary_update")},
        {"label": "Reports", "icon": "file-earmark-bar-graph", "url": "reports:index", "roles": HR,
         "also": ("reports:report",)},
        {"label": "Announcements", "icon": "megaphone", "url": "notifications:announce", "roles": HR},
    ]},
    {"section": "My Workspace", "items": [
        {"label": "My Attendance", "icon": "clock-history", "url": "attendance:my", "roles": ALL},
        {"label": "My Leave", "icon": "calendar-heart", "url": "leave_management:my", "roles": ALL,
         "also": ("leave_management:apply",)},
        {"label": "My Payslips", "icon": "receipt", "url": "payroll:my", "roles": ALL},
        {"label": "Notifications", "icon": "bell", "url": "notifications:list", "roles": ALL},
        {"label": "My Profile", "icon": "person-circle", "url": "accounts:profile", "roles": ALL},
    ]},
    {"section": "Administration", "items": [
        {"label": "HR Administrators", "icon": "person-badge", "url": "accounts:hr_admin_list", "roles": SA},
        {"label": "System Settings", "icon": "gear", "url": "core:system_settings", "roles": SA},
        {"label": "Django Admin", "icon": "tools", "url": "admin:index", "roles": SA},
    ]},
]


def build_navigation(user, current_namespace="", current_view=""):
    """Return the sections and items this user may see, marking the active item.

    An item is active when the current view is its own URL or one listed in its
    "also". Only when no item matches that way does the namespace decide (e.g.
    employees:detail highlights Employees), so two items of one app never light up together.
    """
    if not user.is_authenticated:
        return []
    sections = []
    for section in NAVIGATION:
        items = []
        for item in section["items"]:
            if user.role not in item["roles"]:
                continue
            try:
                href = reverse(item["url"])
            except NoReverseMatch:
                continue  # module not built yet
            exact = current_view == item["url"] or current_view in item.get("also", ())
            items.append({**item, "href": href, "active": exact})
        if items:
            sections.append({"section": section["section"], "items": items})

    all_items = [item for section in sections for item in section["items"]]
    if not any(item["active"] for item in all_items):
        for item in all_items:
            namespace = item["url"].split(":")[0]
            if namespace not in ("dashboard", "accounts", "core", "admin") and namespace == current_namespace:
                item["active"] = True
                break  # first item of the app wins
    return sections
