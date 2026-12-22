"""
Create fictional demo data for development, testing and the project demonstration.

    python manage.py seed_demo_data
    python manage.py seed_demo_data --password "Demo@2026" --employees 30

Every name, email, phone number and address is invented. Emails use the
reserved example.com domain. Running the command twice does not duplicate data.
Attendance history is generated for past working days (Phase 4), and leave
types, balances and a mix of leave requests (Phase 5). Phase 6 adds payroll.
"""
import datetime
import random
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Role
from attendance import services as attendance_services
from core.workdays import working_days_between
from attendance.models import Attendance, AttendanceStatus
from core.models import SystemSetting
from leave_management import services as leave_services
from leave_management.models import LeaveApplication, LeaveStatus, LeaveType
from payroll import services as payroll_services
from notifications import services as notification_services
from notifications.models import Announcement, Category, Notification
from payroll.models import Payroll, PayrollStatus, SalaryStructure
from departments.models import Department, Designation
from employees import services as employee_services
from employees.models import Employee, EmploymentType

DEPARTMENTS = [
    ("Engineering", "ENG", "Builds and maintains the company's software products.", [
        ("Engineering Manager", 4), ("Senior Software Engineer", 3), ("Software Engineer", 2), ("QA Engineer", 2),
    ]),
    ("Human Resources", "HR", "Recruitment, employee relations and HR operations.", [
        ("HR Manager", 4), ("HR Executive", 2), ("Recruiter", 2),
    ]),
    ("Finance", "FIN", "Accounting, payroll and financial planning.", [
        ("Finance Manager", 4), ("Accountant", 2), ("Payroll Specialist", 2),
    ]),
    ("Sales & Marketing", "SALES", "Customer acquisition, campaigns and partnerships.", [
        ("Sales Manager", 4), ("Business Development Executive", 2), ("Marketing Executive", 2),
    ]),
    ("Operations", "OPS", "Facilities, IT support and day-to-day operations.", [
        ("Operations Manager", 4), ("IT Support Engineer", 2), ("Office Administrator", 1),
    ]),
]

FIRST_NAMES = [
    ("Aarav", "MALE"), ("Diya", "FEMALE"), ("Kabir", "MALE"), ("Ananya", "FEMALE"), ("Vihaan", "MALE"),
    ("Isha", "FEMALE"), ("Arjun", "MALE"), ("Meera", "FEMALE"), ("Reyansh", "MALE"), ("Saanvi", "FEMALE"),
    ("Ishaan", "MALE"), ("Aditi", "FEMALE"), ("Dhruv", "MALE"), ("Kavya", "FEMALE"), ("Aditya", "MALE"),
    ("Nisha", "FEMALE"), ("Rohan", "MALE"), ("Pooja", "FEMALE"), ("Karan", "MALE"), ("Sneha", "FEMALE"),
    ("Yash", "MALE"), ("Tara", "FEMALE"), ("Nikhil", "MALE"), ("Riya", "FEMALE"), ("Samir", "MALE"),
    ("Lavanya", "FEMALE"), ("Varun", "MALE"), ("Priya", "FEMALE"), ("Manav", "MALE"), ("Zoya", "FEMALE"),
]
LAST_NAMES = [
    "Sharma", "Iyer", "Patel", "Nair", "Reddy", "Das", "Kulkarni", "Menon", "Bose", "Chopra",
    "Joshi", "Rao", "Pillai", "Gupta", "Shetty", "Verma", "Bhat", "Kapoor", "Mehta", "Sethi",
]
STREETS = ["Lotus Lane", "Maple Avenue", "Sunrise Road", "Lake View Street", "Park Crescent", "Hill Top Road"]
CITIES = ["Pune", "Bengaluru", "Hyderabad", "Chennai", "Kochi", "Ahmedabad"]

HR_ADMINS = [("neha.hr", "Neha", "Kulkarni", "FEMALE"), ("vikram.hr", "Vikram", "Sethi", "MALE")]


class Command(BaseCommand):
    help = "Create fictional demo data (departments, designations, HR admins, employees)."

    def add_arguments(self, parser):
        parser.add_argument("--password", default="Demo@12345",
                            help="Password for every demo login (default: Demo@12345).")
        parser.add_argument("--employees", type=int, default=25, help="Number of regular employees (default 25).")
        parser.add_argument("--attendance-days", type=int, default=180,
                            help="Days of past attendance to generate (default 180, 0 to skip).")
        parser.add_argument("--payroll-months", type=int, default=6,
                            help="Past months of payroll to generate (default 6, 0 to skip).")
        parser.add_argument("--seed", type=int, default=2026, help="Random seed, for repeatable data.")
        parser.add_argument("--force", action="store_true", help="Allow running when DEBUG is False.")

    def handle(self, *args, **options):
        if not settings.DEBUG and not options["force"]:
            raise CommandError("DEBUG is False. Demo data is for development; add --force if you are sure.")
        if not 0 <= options["employees"] <= len(FIRST_NAMES) * len(LAST_NAMES):
            raise CommandError("Choose between 0 and 600 employees.")

        # Bandit B311: repeatable fake demo data, not security
        self.rng = random.Random(options["seed"])  # nosec B311
        self.password = options["password"]
        self.today = timezone.localdate()

        with transaction.atomic():
            super_admin = self._super_admin()
            departments = self._departments()
            hr_admins = self._hr_admins(departments)
            created = self._employees(departments, options["employees"])
            self._assign_heads_and_managers(departments)
            leave_created = self._leave(options["attendance_days"], super_admin, hr_admins)
            attendance_created = self._attendance(options["attendance_days"], hr_admins)
            structures_created = self._salary_structures(hr_admins[0])
            payroll_created = self._payroll(options["payroll_months"], super_admin, hr_admins[0])
            announcements_created = self._announcements(hr_admins[0], departments)

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write(f"  Departments: {Department.objects.count()} · Designations: {Designation.objects.count()}")
        self.stdout.write(f"  Employees: {Employee.objects.count()} ({created} new)")
        self.stdout.write(f"  Attendance records: {Attendance.objects.count()} ({attendance_created} new)")
        self.stdout.write(f"  Leave types: {LeaveType.objects.count()} · Leave requests: "
                          f"{LeaveApplication.objects.count()} ({leave_created} new)")
        self.stdout.write(f"  Salary structures: {SalaryStructure.objects.count()} ({structures_created} new) · "
                          f"Payroll records: {Payroll.objects.count()} ({payroll_created} new)")
        self.stdout.write(f"  Announcements: {Announcement.objects.count()} ({announcements_created} new) · "
                          f"Notifications: {Notification.objects.count()}")
        self.stdout.write("  Logins (all use the password given with --password, default Demo@12345):")
        self.stdout.write(f"    Super Admin : {super_admin.username}")
        for user in hr_admins:
            self.stdout.write(f"    HR Admin    : {user.username}")
        sample = Employee.objects.filter(user__role=Role.EMPLOYEE).select_related("user").first()
        if sample:
            self.stdout.write(f"    Employee    : {sample.user.username}  (or any other employee username)")

    # ------------------------------------------------------------------
    def _make_login(self, user):
        user.set_password(self.password)
        user.must_change_password = False
        user.is_active = True
        user.save()
        return user

    def _super_admin(self):
        User = get_user_model()
        user = User.objects.filter(role=Role.SUPER_ADMIN).order_by("id").first()
        if user is None:
            user = User.objects.create_superuser(
                "admin", "admin@example.com", self.password, first_name="Kavya", last_name="Rao",
            )
            self.stdout.write("  Created super admin 'admin'.")
        return user

    def _departments(self):
        result = {}
        for name, code, description, designations in DEPARTMENTS:
            department, _ = Department.objects.get_or_create(
                code=code, defaults={"name": name, "description": description},
            )
            for title, level in designations:
                Designation.objects.get_or_create(department=department, title=title, defaults={"level": level})
            result[code] = department
        return result

    def _random_person_details(self, gender):
        joining = self.today - datetime.timedelta(days=self.rng.randint(20, 6 * 365))
        age_at_joining = self.rng.randint(21, 45)
        birth = joining.replace(year=joining.year - age_at_joining) - datetime.timedelta(days=self.rng.randint(0, 300))
        return {
            "phone": f"9{self.rng.randint(100000000, 999999999)}",
            "address": f"{self.rng.randint(1, 250)}, {self.rng.choice(STREETS)}\n{self.rng.choice(CITIES)}",
            "date_of_birth": birth,
            "gender": gender,
            "joining_date": joining,
            "emergency_contact_name": f"{self.rng.choice(FIRST_NAMES)[0]} {self.rng.choice(LAST_NAMES)}",
            "emergency_contact_phone": f"9{self.rng.randint(100000000, 999999999)}",
        }

    def _hr_admins(self, departments):
        User = get_user_model()
        hr_department = departments["HR"]
        users = []
        for index, (username, first, last, gender) in enumerate(HR_ADMINS):
            user = User.objects.filter(username=username).first()
            if user is None:
                user = User.objects.create_user(
                    username, f"{username}@example.com", self.password,
                    first_name=first, last_name=last, role=Role.HR_ADMIN,
                )
            self._make_login(user)
            if not Employee.objects.filter(user=user).exists():
                title = "HR Manager" if index == 0 else "HR Executive"
                employee = Employee(
                    department=hr_department,
                    designation=Designation.objects.get(department=hr_department, title=title),
                    employment_type=EmploymentType.FULL_TIME,
                    **self._random_person_details(gender),
                )
                employee_services.onboard_employee(employee=employee, existing_user=user)
            users.append(user)
        return users

    def _employees(self, departments, count):
        User = get_user_model()
        existing = Employee.objects.filter(user__role=Role.EMPLOYEE).count()
        created = 0
        names = [(f, g, last) for f, g in FIRST_NAMES for last in LAST_NAMES]
        self.rng.shuffle(names)
        codes = list(departments)
        weights = [9, 2, 3, 6, 4]  # Engineering is the largest department
        for first, gender, last in names:
            if existing + created >= count:
                break
            username = f"{first}.{last}".lower()
            if User.objects.filter(username=username).exists():
                continue
            department = departments[self.rng.choices(codes, weights=weights)[0]]
            designations = list(department.designations.order_by("-level"))
            # Mostly mid/junior roles; the senior title is used for department heads
            designation = self.rng.choice(designations[1:] or designations)
            employee = Employee(
                department=department, designation=designation,
                employment_type=self.rng.choices(
                    [EmploymentType.FULL_TIME, EmploymentType.CONTRACT, EmploymentType.PART_TIME, EmploymentType.INTERN],
                    weights=[80, 10, 5, 5],
                )[0],
                **self._random_person_details(gender),
            )
            employee, _ = employee_services.onboard_employee(
                employee=employee,
                account={"username": username, "email": f"{username}@example.com",
                         "first_name": first, "last_name": last},
            )
            self._make_login(employee.user)
            created += 1
        return created

    def _assign_heads_and_managers(self, departments):
        for department in departments.values():
            members = list(Employee.objects.current().filter(department=department).order_by("joining_date"))
            if not members:
                continue
            head = department.head
            if head is None or head.department_id != department.pk:
                head = members[0]
                top = department.designations.order_by("-level").first()
                if top and head.designation_id != top.pk:
                    head.designation = top
                    head.save(update_fields=["designation", "updated_at"])
                department.head = head
                department.save(update_fields=["head", "updated_at"])
            Employee.objects.filter(pk__in=[m.pk for m in members if m.pk != head.pk],
                                    reporting_manager__isnull=True).update(reporting_manager=head)

    # ------------------------------------------------------------------
    def _attendance(self, days, hr_admins):
        """Plausible attendance for past working days. Existing records are kept.

        Today is left empty so check-in can be tried live. Roughly: 80% on time,
        8% late, 7% work from home, 3% half day, 2% absent (recorded by HR).
        """
        if days <= 0:
            return 0
        settings_row = SystemSetting.load()
        tz = timezone.get_current_timezone()
        start_minutes = settings_row.office_start_time.hour * 60 + settings_row.office_start_time.minute
        marker = hr_admins[0] if hr_admins else None

        def at(day, minutes):
            moment = datetime.datetime.combine(day, datetime.time()) + datetime.timedelta(minutes=minutes)
            return timezone.make_aware(moment, tz)

        employees = list(Employee.objects.all())
        window_start = self.today - datetime.timedelta(days=days)
        existing = set(Attendance.objects.filter(date__gte=window_start).values_list("employee_id", "date"))
        for application in LeaveApplication.objects.filter(status=LeaveStatus.APPROVED, end_date__gte=window_start):
            existing.update(
                (application.employee_id, day)
                for day in working_days_between(application.start_date, application.end_date)
            )
        records = []
        for offset in range(days, 0, -1):
            day = self.today - datetime.timedelta(days=offset)
            if not attendance_services.is_working_day(day):
                continue
            for employee in employees:
                if not attendance_services.employed_on(employee, day) or (employee.pk, day) in existing:
                    continue
                roll = self.rng.random()
                if roll < 0.02:
                    records.append(Attendance(
                        employee=employee, date=day, status=AttendanceStatus.ABSENT,
                        remarks="Did not report to work; not informed in advance.", marked_by=marker,
                    ))
                    continue
                wfh = 0.80 <= roll < 0.87
                if 0.87 <= roll < 0.95:  # late arrival
                    arrive = start_minutes + settings_row.late_grace_minutes + self.rng.randint(5, 75)
                else:
                    arrive = start_minutes + self.rng.randint(-25, settings_row.late_grace_minutes)
                hours = self.rng.uniform(3.0, 4.2) if roll >= 0.97 else self.rng.uniform(8.0, 9.6)
                check_in = at(day, arrive)
                check_out = check_in + datetime.timedelta(minutes=int(hours * 60))
                work_hours = attendance_services.worked_hours(check_in, check_out)
                status = attendance_services.status_for_check_in(check_in, wfh, settings_row)
                if work_hours < settings_row.half_day_hours:
                    status = AttendanceStatus.HALF_DAY
                records.append(Attendance(
                    employee=employee, date=day, check_in=check_in, check_out=check_out,
                    work_hours=work_hours, status=status,
                ))
        Attendance.objects.bulk_create(records, batch_size=500)
        return len(records)

    # ------------------------------------------------------------------
    LEAVE_TYPES = [
        ("CL", "Casual Leave", Decimal("12"), True, "Short personal needs and errands."),
        ("SL", "Sick Leave", Decimal("10"), True, "Illness or medical appointments."),
        ("EL", "Earned Leave", Decimal("15"), True, "Planned holidays."),
        ("UL", "Unpaid Leave", Decimal("0"), False, "When paid leave is used up. Deducted from salary."),
    ]
    LEAVE_REASONS = {
        "CL": ["Family function in my home town.", "Personal work at the bank.", "Moving to a new flat."],
        "SL": ["Fever and doctor's advice to rest.", "Dental treatment.", "Recovering from a viral infection."],
        "EL": ["Family holiday that was planned earlier.", "Travelling for a cousin's wedding.", "Annual vacation."],
        "UL": ["Extended personal leave after paid leave ran out."],
    }

    def _leave(self, days_back, super_admin, hr_admins):
        """Leave types, this year's balances and, on the first run only, a realistic mix of requests."""
        types = {}
        for code, name, allocation, paid, description in self.LEAVE_TYPES:
            types[code], _ = LeaveType.objects.get_or_create(code=code, defaults={
                "name": name, "annual_allocation": allocation, "is_paid": paid, "description": description,
            })
        reviewers = list(hr_admins) + [super_admin]
        created = 0
        generate_requests = not LeaveApplication.objects.exists()  # requests are generated only once

        def working_range(start, length):
            while not attendance_services.is_working_day(start):
                start += datetime.timedelta(days=1)
            end, count = start, 1
            while count < length:
                end += datetime.timedelta(days=1)
                if attendance_services.is_working_day(end):
                    count += 1
            return start, end

        def reviewer_for(employee):
            return next(r for r in reviewers if r.pk != employee.user_id)

        def reason(code):
            return self.rng.choice(self.LEAVE_REASONS[code])

        for employee in Employee.objects.current().select_related("user"):
            leave_services.ensure_balances(employee, self.today.year)
            if not generate_requests:
                continue
            reviewer = reviewer_for(employee)
            plans = []
            # Leave already taken (recorded by HR) inside the attendance window.
            for _ in range(self.rng.choice([0, 1, 1, 2])):
                start = self.today - datetime.timedelta(days=self.rng.randint(5, max(days_back, 6)))
                plans.append(("past", self.rng.choice(["CL", "SL", "SL", "EL"]), working_range(start, self.rng.randint(1, 3))))
            # Requests for the coming weeks.
            roll = self.rng.random()
            if roll < 0.65:
                start = self.today + datetime.timedelta(days=self.rng.randint(3, 45))
                outcome = "pending" if roll < 0.35 else "approved" if roll < 0.55 else "rejected"
                plans.append((outcome, self.rng.choice(["CL", "EL", "EL", "UL"]), working_range(start, self.rng.randint(1, 5))))

            for outcome, code, (start, end) in plans:
                try:
                    if outcome == "past":
                        leave_services.record_leave(
                            employee=employee, leave_type=types[code], start_date=start, end_date=end,
                            reason=reason(code), acting_user=reviewer,
                        )
                    else:
                        application = leave_services.apply_for_leave(
                            employee=employee, leave_type=types[code], start_date=start, end_date=end,
                            reason=reason(code),
                        )
                        if outcome == "approved":
                            leave_services.approve_leave(application, acting_user=reviewer, remarks="Enjoy your time off.")
                        elif outcome == "rejected":
                            leave_services.reject_leave(
                                application, acting_user=reviewer,
                                remarks="Project release that week; please choose other dates.",
                            )
                    created += 1
                except leave_services.LeaveError:
                    continue  # e.g. dates already taken, before joining, or crossing the year: just skip
        return created

    # ------------------------------------------------------------------
    # Payroll (all amounts are fictional demo figures)
    # ------------------------------------------------------------------
    BASIC_BANDS = {1: (18000, 22000), 2: (28000, 45000), 3: (55000, 75000), 4: (90000, 120000)}

    def _round_to(self, value, step=100):
        return Decimal(int(round(value / step)) * step)

    def _structure_figures(self, basic):
        """Demo amounts as an HR user might enter them. PF and tax are entered for some people only:
        the portal does not assume any statutory rule applies."""
        figures = {
            "basic_salary": basic,
            "house_rent_allowance": self._round_to(basic * Decimal("0.4")),
            "transport_allowance": Decimal("1600"),
            "medical_allowance": Decimal("1250"),
            "other_allowances": self._round_to(Decimal(self.rng.choice([0, 0, 1500, 2500, 4000]))),
            "provident_fund": Decimal("0"),
            "tax_deduction": Decimal("0"),
            "other_deductions": Decimal(self.rng.choice([0, 0, 0, 200])),
        }
        if self.rng.random() < 0.7:
            figures["provident_fund"] = self._round_to(basic * Decimal("0.12"), 10)
        if basic >= 50000:
            figures["tax_deduction"] = self._round_to(basic * Decimal(self.rng.choice(["0.05", "0.08", "0.10"])))
        return figures

    def _salary_structures(self, hr_user):
        created = 0
        raise_date = datetime.date(self.today.year if self.today.month >= 4 else self.today.year - 1, 4, 1)
        employees = Employee.objects.filter(salary_structures__isnull=True).select_related("designation", "user")
        for employee in employees.order_by("employee_id"):
            low, high = self.BASIC_BANDS.get(employee.designation.level, self.BASIC_BANDS[2])
            basic = self._round_to(Decimal(self.rng.randint(low, high)), 500)
            starts_before_raise = employee.joining_date < raise_date - datetime.timedelta(days=180)
            if starts_before_raise:  # an older structure, then a yearly raise on 1 April
                SalaryStructure.objects.create(
                    employee=employee, effective_from=employee.joining_date, created_by=hr_user,
                    remarks="Salary at joining", **self._structure_figures(self._round_to(basic / Decimal("1.08"), 500)),
                )
                created += 1
            SalaryStructure.objects.create(
                employee=employee, effective_from=raise_date if starts_before_raise else employee.joining_date,
                created_by=hr_user, remarks="Annual revision" if starts_before_raise else "Salary at joining",
                **self._structure_figures(basic),
            )
            created += 1
        return created

    def _payroll(self, months, super_admin, hr_user):
        if months <= 0:
            return 0
        created = 0
        first_of_month = self.today.replace(day=1)
        periods = []
        cursor = first_of_month
        for _ in range(months):
            cursor = (cursor - datetime.timedelta(days=1)).replace(day=1)
            periods.append((cursor.year, cursor.month))
        for index, (year, month) in enumerate(reversed(periods)):
            result = payroll_services.run_payroll(year=year, month=month, acting_user=hr_user)
            created += len(result["created"])
            for payroll in result["created"]:
                if self.rng.random() < 0.15:  # an occasional performance bonus
                    payroll_services.update_draft(
                        payroll, bonus=self._round_to(Decimal(self.rng.randint(2000, 10000)), 500),
                        remarks="Performance bonus", acting_user=super_admin,
                    )
            payroll_services.process_month(year=year, month=month, acting_user=hr_user)
            if index < len(periods) - 1:  # older months are paid; the latest is processed, awaiting payment
                _, month_end = payroll_services.month_bounds(year, month)
                processed = Payroll.objects.filter(year=year, month=month, status=PayrollStatus.PROCESSED)
                payroll_services.mark_paid(list(processed), paid_on=month_end, acting_user=hr_user)
        if periods:
            # Pay notices for past months would have been read long ago: leave only the latest month's unread.
            latest = payroll_services.period_label(*periods[0])
            Notification.objects.filter(category=Category.PAYROLL, is_read=False).exclude(
                message__contains=latest).update(is_read=True, read_at=timezone.now())
        return created

    # ------------------------------------------------------------------
    DEMO_ANNOUNCEMENTS = [
        (None, "Office closed on 1 January",
         "The office will be closed on New Year's Day. Wishing everyone a happy new year!"),
        ("ENG", "Engineering town hall on Friday",
         "Join the quarterly engineering town hall on Friday at 4 pm in the main conference room."),
    ]

    def _announcements(self, hr_user, departments):
        if Announcement.objects.exists():
            return 0
        for code, title, message in self.DEMO_ANNOUNCEMENTS:
            notification_services.announce(title=title, message=message, acting_user=hr_user,
                                           department=departments.get(code) if code else None)
        return len(self.DEMO_ANNOUNCEMENTS)
