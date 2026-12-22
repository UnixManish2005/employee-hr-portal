# 2. System Architecture and Workflow

## 2.1 Architectural Style

The portal is a **server-rendered Django application** that follows Django's **Model–View–Template (MVT)** pattern, with an extra **service layer** for business rules.

```mermaid
flowchart TB
    subgraph Client["Client (browser: desktop or mobile)"]
        UI["HTML5 + Bootstrap 5 pages"]
        JS["JavaScript + Chart.js"]
    end

    subgraph Server["Django application server (Gunicorn in production)"]
        MW["Middleware<br/>Security · Session · CSRF · Auth · Messages"]
        URL["URL router<br/>config/urls.py → app urls.py"]
        ACL["Access control<br/>core/decorators.py · core/mixins.py"]
        V["Views<br/>request handling only"]
        F["Forms<br/>input validation"]
        S["Services<br/>business rules, transactions"]
        M["Models (Django ORM)"]
        T["Templates"]
        API["DRF API views<br/>JSON for charts"]
        DOC["Document generators<br/>ReportLab (PDF) · OpenPyXL (Excel)"]
    end

    DB[("MySQL database")]
    FS[("Media storage<br/>profile photos · payslip PDFs")]

    UI -->|HTTP request| MW --> URL --> ACL --> V
    JS -->|fetch JSON| API
    V --> F
    V --> S
    API --> S
    S --> M --> DB
    S --> DOC --> FS
    V --> T -->|HTML response| UI
```

### Layer responsibilities

| Layer | Location | Responsibility | Must not |
|---|---|---|---|
| Models | `<app>/models.py` | Tables, relationships, constraints, small helper properties | Contain request logic |
| Forms | `<app>/forms.py` | Validate and clean user input; field-level errors | Write to several tables |
| Services | `<app>/services.py` | Business rules: ID generation, leave overlap and balance checks, payroll maths, check-in rules. Wrapped in `transaction.atomic` where several rows change. | Use `request` objects |
| Views | `<app>/views.py` (split into a `views/` package if large) | Read the request, call forms and services, choose the template | Contain business calculations |
| Access control | `core/decorators.py`, `core/mixins.py`, `core/permissions.py` | `@role_required`, `RoleRequiredMixin`, DRF permission classes, object-ownership checks | — |
| Templates | `templates/` | Presentation only; navigation filtered by role | Query the database directly |
| APIs | `dashboard/api.py` (mounted at `/api/`) | Read-only JSON for dashboard charts; self-service endpoints take no employee ID | Expose another employee's data |
| Selectors | `<app>/selectors.py` (where useful) | Reusable read queries such as dashboard counts | Modify data |

Keeping business rules in services means the same rule (for example "no overlapping leave") applies whether the request comes from a web form, the admin site, an API or a test.

## 2.2 Module (Django App) Breakdown

| App | Purpose | Key models | Main services |
|---|---|---|---|
| `core` | Shared building blocks | `TimeStampedModel` (abstract), `SystemSetting` | Role decorators and mixins, context processors, file validators |
| `accounts` | Login, logout, password reset and change, HR admin management, profile | `User` (custom, with `role`) | Account creation, first-login password change |
| `departments` | Departments and designations | `Department`, `Designation` | Safe delete (blocked when in use), headcount |
| `employees` | Employee records and self-service profile | `Employee` | Employee ID generation, onboarding (User + Employee in one transaction), deactivation |
| `attendance` | Check-in and check-out, monitoring, corrections | `Attendance` | Status rules (Late, Half Day), monthly summary |
| `leave_management` | Leave types, balances, applications, approvals | `LeaveType`, `LeaveBalance`, `LeaveApplication` | Day counting, overlap and balance validation, approval transaction |
| `payroll` | Salary structures, monthly runs, payslips | `SalaryStructure`, `Payroll`, `Payslip` | Net salary calculation, bulk processing, PDF payslip generation |
| `notifications` | In-app notices and announcements | `Notification` | `notify()`, `announce()` |
| `reports` | Filtered reports and exports | — (reads other apps) | PDF and Excel builders |
| `dashboard` | Role-specific home pages and chart APIs | — (reads other apps) | KPI selectors, chart data |

### App dependency direction

Dependencies flow one way to avoid circular imports. `reports` and `dashboard` only read from the others, and `notifications` is called by the others but imports none of them.

```mermaid
flowchart LR
    core --> accounts
    accounts --> employees
    departments --> employees
    employees --> attendance
    employees --> leave_management
    employees --> payroll
    attendance --> payroll
    leave_management --> payroll
    attendance -.notify.-> notifications
    leave_management -.notify.-> notifications
    payroll -.notify.-> notifications
    employees --> reports
    attendance --> reports
    leave_management --> reports
    payroll --> reports
    employees --> dashboard
    attendance --> dashboard
    leave_management --> dashboard
    payroll --> dashboard
```

(An arrow from A to B means "B depends on A".)

## 2.3 User Roles

### Super Admin
Has complete control of the system, created with `python manage.py createsuperuser`. Manages HR Administrator accounts, manages system settings (office timing, grace period, half-day threshold, company details), and can do everything an HR Administrator can do. Also has access to the Django admin site for data maintenance.

### HR Administrator
Runs daily HR operations: registers employees, maintains departments and designations, monitors and corrects attendance, reviews leave, configures salaries, processes payroll, generates payslips and reports, and sends announcements. Cannot create or modify Super Admin or other HR Administrator accounts, and cannot change system settings.

### Employee
Uses self-service only: checks in and out, views their own attendance, applies for and tracks leave, sees leave balances, views their salary and downloads their payslips, edits permitted profile fields, and reads their own notifications. Has no access to any HR screen or to other employees' records.

> Super Admin and HR Administrators may also have an `Employee` record (they work for the company too), so they can use self-service features. Their *role* decides which administrative screens they see.

## 2.4 Permission Matrix

✔ = allowed · Own = only their own records · ✖ = denied (HTTP 403 and hidden from the menu)

| Feature | Super Admin | HR Admin | Employee |
|---|:-:|:-:|:-:|
| Log in, log out, change and reset password | ✔ | ✔ | ✔ |
| Manage HR Administrator accounts | ✔ | ✖ | ✖ |
| System settings | ✔ | ✖ | ✖ |
| Django admin site | ✔ | ✖ | ✖ |
| Add, edit and deactivate employees | ✔ | ✔ | ✖ |
| View employee directory | ✔ | ✔ | ✖ |
| View and edit own profile (limited fields) | ✔ | ✔ | Own |
| Manage departments and designations | ✔ | ✔ | ✖ |
| Check in and check out | ✔ | ✔ | ✔ |
| View attendance | All | All | Own |
| Correct attendance and mark absent | ✔ | ✔ | ✖ |
| Configure leave types and allocations | ✔ | ✔ | ✖ |
| Apply for and cancel leave | ✔ | ✔ | Own |
| Approve or reject leave | ✔ | ✔ (not their own request) | ✖ |
| Configure salary structures | ✔ | ✔ | ✖ |
| Process payroll and generate payslips | ✔ | ✔ | ✖ |
| View salary and payslips | All | All | Own |
| Reports and exports | ✔ | ✔ | ✖ |
| Send announcements | ✔ | ✔ | ✖ |
| View notifications | Own | Own | Own |

### How access control is enforced

1. **Authentication:** `LoginRequiredMixin` or `@login_required` on every view except login and password reset.
2. **Role check:** `@role_required(Role.HR_ADMIN, Role.SUPER_ADMIN)` or `RoleRequiredMixin` returns **403 Forbidden** for other roles.
3. **Object ownership:** employee-facing views never take an employee ID from the URL. They filter by `request.user.employee`. For example, a payslip download runs `Payslip.objects.get(pk=pk, payroll__employee__user=request.user)`, so guessing another payslip's ID gives **404 Not Found**.
4. **Templates:** the sidebar is built from the user's role, so employees never see HR links. This is a usability measure; the server-side checks above are what actually secure the system.
5. **First-login password change:** a small middleware sends users with `must_change_password=True` to the change-password page.

## 2.5 Core Workflows

### 2.5.1 Employee onboarding
```mermaid
sequenceDiagram
    actor HR as HR Admin
    participant V as Employee view
    participant S as EmployeeService
    participant DB as MySQL
    participant N as Notifications
    HR->>V: Submit "Add employee" form
    V->>V: Validate form (email unique, age ≥ 18, photo ≤ 2 MB)
    V->>S: onboard_employee(data)
    S->>DB: BEGIN TRANSACTION
    S->>DB: Create User (role=EMPLOYEE, temporary password, must_change_password=True)
    S->>DB: Generate next employee ID (row lock) → EMP0042
    S->>DB: Create Employee, SalaryStructure, LeaveBalances for the current year
    S->>DB: COMMIT
    S->>N: Welcome notification
    V-->>HR: Success message with employee ID and temporary password
```

### 2.5.2 Daily attendance
```mermaid
flowchart TD
    A[Employee clicks Check In] --> B{Record exists for today?}
    B -- Yes --> X[Show error: already checked in]
    B -- No --> C[Create record with check-in time]
    C --> D{Work From Home selected?}
    D -- Yes --> E[Status = WFH]
    D -- No --> F{"Check-in later than office start + grace?"}
    F -- Yes --> G[Status = LATE]
    F -- No --> H[Status = PRESENT]
    E & G & H --> I[Employee clicks Check Out]
    I --> J{Checked in and not yet out?}
    J -- No --> Y[Show error]
    J -- Yes --> K[Save check-out time and worked hours]
    K --> L{"Worked hours below half-day threshold?"}
    L -- Yes --> M[Status = HALF_DAY]
    L -- No --> N[Keep status]
```
Employees with no record by the end of a working day appear as **Absent** in reports. HR can also create an explicit Absent record with remarks.

### 2.5.3 Leave application and approval
```mermaid
stateDiagram-v2
    [*] --> PENDING: Employee applies (validated)
    PENDING --> APPROVED: HR approves (balance deducted)
    PENDING --> REJECTED: HR rejects (remarks required)
    PENDING --> CANCELLED: Employee cancels
    APPROVED --> CANCELLED: HR revokes (days returned)
    APPROVED --> [*]
    REJECTED --> [*]
    CANCELLED --> [*]
```
Validation at the time of applying:
1. `end_date >= start_date`
2. `start_date` is not in the past
3. No overlap with the employee's other **Pending** or **Approved** requests: an overlap exists when `existing.start <= new.end AND existing.end >= new.start`.
4. For paid leave types: requested days ≤ remaining balance (`allocated − used − pending`).

HR can also **record** leave for an employee (approved immediately; past dates allowed) and **revoke** approved leave with a reason, which returns the days to the balance. When employment ends, pending requests are cancelled automatically.

On approval, `LeaveApplication.status` and `LeaveBalance.used_days` change inside one `transaction.atomic()` block, with the balance row locked (`select_for_update`) so two quick approvals cannot spend the same days twice. Notifications go to HR on submission and to the employee on the decision.

### 2.5.4 Monthly payroll
```mermaid
flowchart LR
    A[HR selects month and year] --> B[Load active employees with a current salary structure]
    B --> C[Count working days, paid days and unpaid-leave days]
    C --> D["Calculate:<br/>Allowances = HRA + Transport + Medical + Other<br/>Deductions = PF + Tax + Other + Unpaid-leave deduction<br/>Net = Basic + Allowances + Bonus − Deductions"]
    D --> E[Save Payroll snapshot as DRAFT; skip if the month already exists]
    E --> E2[HR reviews drafts, enters bonuses]
    E2 --> E3[Process: recalculate, lock figures, status PROCESSED]
    E3 --> F[Generate PDF payslip with ReportLab]
    F --> G[Notify employee: payslip available]
    G --> H[HR marks payroll PAID]
```
All money values use Python `Decimal` and MySQL `DECIMAL(12,2)`; floating point is never used for money.

## 2.6 Use-Case Diagram

Mermaid has no native UML use-case diagram, so the diagram below uses a flowchart with actors on the left and use cases as rounded nodes. An arrow means "can perform".

```mermaid
flowchart LR
    SA(["👤 Super Admin"])
    HR(["👤 HR Administrator"])
    EM(["👤 Employee"])

    subgraph System["Employee Management & HR Portal"]
        UC1([Log in / Log out / Reset password])
        UC2([Manage HR administrators])
        UC3([Configure system settings])
        UC4([Manage employees])
        UC5([Manage departments & designations])
        UC6([Monitor & correct attendance])
        UC7([Approve / reject leave])
        UC8([Manage salary structures])
        UC9([Process payroll & generate payslips])
        UC10([Generate reports PDF / Excel])
        UC11([Send announcements])
        UC12([View HR dashboard])
        UC13([Check in / Check out])
        UC14([View own attendance])
        UC15([Apply / cancel leave])
        UC16([View leave status & balance])
        UC17([View salary & download payslip])
        UC18([Update own profile])
        UC19([View notifications])
    end

    SA --> UC1 & UC2 & UC3 & UC12
    SA -. "inherits all HR use cases" .-> HR
    HR --> UC1 & UC4 & UC5 & UC6 & UC7 & UC8 & UC9 & UC10 & UC11 & UC12 & UC19
    EM --> UC1 & UC13 & UC14 & UC15 & UC16 & UC17 & UC18 & UC19
```

## 2.7 Data Flow Diagrams

### DFD Level 0 (context diagram)
```mermaid
flowchart LR
    SA[/"Super Admin"/]
    HR[/"HR Administrator"/]
    EM[/"Employee"/]
    P0(("0<br/>Employee Management<br/>& HR Portal"))

    SA -- "HR admin details, system settings" --> P0
    P0 -- "System-wide reports, dashboards" --> SA
    HR -- "Employee data, department data, leave decisions,<br/>salary data, payroll run requests, announcements" --> P0
    P0 -- "Dashboards, reports (PDF / Excel),<br/>leave requests, attendance records" --> HR
    EM -- "Login credentials, check-in / out,<br/>leave applications, profile updates" --> P0
    P0 -- "Attendance history, leave status,<br/>payslips (PDF), notifications" --> EM
```

### DFD Level 1
```mermaid
flowchart TB
    HR[/"HR Administrator"/]
    EM[/"Employee"/]
    SA[/"Super Admin"/]

    P1(("1.0<br/>Authenticate<br/>& Authorise"))
    P2(("2.0<br/>Manage<br/>Employees & Depts"))
    P3(("3.0<br/>Record<br/>Attendance"))
    P4(("4.0<br/>Process<br/>Leave"))
    P5(("5.0<br/>Process<br/>Payroll"))
    P6(("6.0<br/>Generate<br/>Reports & Dashboard"))
    P7(("7.0<br/>Send<br/>Notifications"))

    D1[("D1 Users")]
    D2[("D2 Employees / Departments / Designations")]
    D3[("D3 Attendance")]
    D4[("D4 Leave types / balances / applications")]
    D5[("D5 Salary structures / Payroll / Payslips")]
    D6[("D6 Notifications")]

    SA & HR & EM -- credentials --> P1
    P1 <--> D1
    P1 -- session + role --> P2 & P3 & P4 & P5 & P6

    HR -- employee & department details --> P2
    SA -- HR admin details --> P2
    P2 <--> D2
    P2 --> D1

    EM -- check-in / check-out --> P3
    HR -- corrections --> P3
    P3 <--> D3
    D2 --> P3

    EM -- leave application --> P4
    HR -- approve / reject --> P4
    P4 <--> D4
    P4 -- leave status --> EM

    HR -- salary structure, run payroll --> P5
    D3 --> P5
    D4 --> P5
    P5 <--> D5
    P5 -- payslip PDF --> EM

    D2 & D3 & D4 & D5 --> P6
    P6 -- reports & charts --> HR
    P6 -- system reports --> SA

    P3 & P4 & P5 -- events --> P7
    HR -- announcements --> P7
    P7 <--> D6
    P7 -- notifications --> EM
```

## 2.8 Final Folder Structure

The structure follows the one requested, with two small changes: a `core` app for shared code, and settings split by environment.

```
employee-hr-portal/
├── config/                     # Project configuration (not an app)
│   ├── settings/
│   │   ├── base.py             # Shared settings, read from environment variables
│   │   ├── development.py
│   │   └── production.py
│   ├── urls.py                 # Root URL router
│   ├── wsgi.py
│   └── asgi.py
│
├── core/                       # Shared code: base models, role decorators and mixins, validators
├── accounts/                   # Custom User, auth views, HR admin management
├── departments/                # Department, Designation
├── employees/                  # Employee records, ID generation, self-service profile
├── attendance/                 # Check-in and out, monitoring, corrections
├── leave_management/           # Leave types, balances, applications, approvals
├── payroll/                    # Salary structures, payroll runs, PDF payslips
├── notifications/              # In-app notifications, announcements
├── reports/                    # PDF and Excel report builders and views
├── dashboard/                  # Role dashboards, chart APIs
│
│   Each business app grows to contain:
│   ├── migrations/
│   ├── templates/<app>/        # App templates (namespaced)
│   ├── admin.py  apps.py  models.py
│   ├── forms.py  services.py  urls.py  views.py
│   └── api.py / selectors.py   # where needed
│
├── templates/                  # Project-wide templates
│   ├── base.html               # Layout: sidebar, top bar, messages
│   ├── auth_base.html          # Centred card layout for login and error pages
│   ├── partials/               # _sidebar, _topbar, _messages, _pagination, _form_field, _stat_card
│   ├── registration/           # login, password change and reset pages
│   └── 403.html  404.html  500.html  403_csrf.html   # error pages (Django finds them by name)
├── static/
│   ├── css/app.css             # Theme: navy / light blue / grey / green / red
│   ├── js/app.js  charts.js
│   ├── vendor/                 # Bootstrap 5 and Bootstrap Icons, bundled locally
│   └── images/
├── media/                      # Uploaded files (git-ignored)
├── tests/                      # Project-wide and integration tests
├── docs/                       # This documentation
├── manage.py
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

**Why `config/settings/` is split:** development and production need different security settings. Splitting them stops debug mode or insecure cookies from reaching production by accident.

**Why a `core` app:** role decorators, mixins and the timestamp base model are used by every module. Putting them in one place avoids duplication and circular imports.
