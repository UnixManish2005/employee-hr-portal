# 3. Database Design

**DBMS:** MySQL 8.0 (InnoDB, `utf8mb4`) · **Access layer:** Django ORM · **Schema changes:** Django migrations only

## 3.1 Design Principles

1. **Normalised to 3NF.** Each fact is stored once. Name and email live only in `User`; department name lives only in `Department`.
2. **Login identity is separate from HR data.** `User` holds credentials and role; `Employee` holds HR details, linked one-to-one. This keeps Django's authentication system untouched.
3. **History is preserved.** Employees are deactivated rather than deleted. Foreign keys that point at historical data use `PROTECT`, so a referenced row cannot be deleted by accident.
4. **Payroll stores snapshots.** A `Payroll` row copies the amounts it was calculated from, so a later salary change never rewrites past payslips.
5. **Rules live in the database as well as the forms.** Unique constraints, check constraints and foreign keys back the form validation, so bad data is rejected even if it arrives some other way.
6. **Money is `DECIMAL(12,2)`.** It is never stored as floating point.
7. **Every business table has timestamps.** `created_at` and `updated_at` come from `core.TimeStampedModel`.

## 3.2 Entity-Relationship Diagram

```mermaid
erDiagram
    USER ||--o| EMPLOYEE : "has profile"
    DEPARTMENT ||--o{ DESIGNATION : "defines"
    DEPARTMENT ||--o{ EMPLOYEE : "employs"
    DESIGNATION ||--o{ EMPLOYEE : "holds"
    EMPLOYEE |o--o{ EMPLOYEE : "reports to"
    EMPLOYEE |o--o| DEPARTMENT : "heads"
    EMPLOYEE ||--o{ ATTENDANCE : "records"
    EMPLOYEE ||--o{ LEAVE_APPLICATION : "applies"
    EMPLOYEE ||--o{ LEAVE_BALANCE : "has"
    LEAVE_TYPE ||--o{ LEAVE_APPLICATION : "categorises"
    LEAVE_TYPE ||--o{ LEAVE_BALANCE : "allocates"
    USER |o--o{ LEAVE_APPLICATION : "reviews"
    EMPLOYEE ||--o{ SALARY_STRUCTURE : "is paid by"
    EMPLOYEE ||--o{ PAYROLL : "receives"
    SALARY_STRUCTURE ||--o{ PAYROLL : "basis for"
    USER |o--o{ PAYROLL : "processes"
    PAYROLL ||--o| PAYSLIP : "produces"
    USER ||--o{ NOTIFICATION : "receives"

    USER {
        bigint id PK
        varchar username UK
        varchar email UK
        varchar password "PBKDF2 hash"
        varchar first_name
        varchar last_name
        varchar role "SUPER_ADMIN, HR_ADMIN, EMPLOYEE"
        bool is_active
        bool must_change_password
        datetime last_login
        datetime created_at
        datetime updated_at
    }
    DEPARTMENT {
        bigint id PK
        varchar name UK
        varchar code UK
        text description
        bigint head_id FK "Employee, nullable"
        bool is_active
        datetime created_at
        datetime updated_at
    }
    DESIGNATION {
        bigint id PK
        varchar title
        bigint department_id FK
        smallint level
        text description
        bool is_active
        datetime created_at
        datetime updated_at
    }
    EMPLOYEE {
        bigint id PK
        bigint user_id FK, UK
        varchar employee_id UK "EMP0001"
        varchar phone
        text address
        date date_of_birth
        varchar gender
        bigint department_id FK
        bigint designation_id FK
        bigint reporting_manager_id FK "self, nullable"
        date joining_date
        varchar employment_type
        varchar employment_status
        date exit_date
        varchar profile_image
        varchar emergency_contact_name
        varchar emergency_contact_phone
        datetime created_at
        datetime updated_at
    }
    ATTENDANCE {
        bigint id PK
        bigint employee_id FK
        date date
        datetime check_in
        datetime check_out
        decimal work_hours
        varchar status "PRESENT, ABSENT, HALF_DAY, LATE, WFH"
        varchar remarks
        bigint marked_by_id FK "User, nullable"
        datetime created_at
        datetime updated_at
    }
    LEAVE_TYPE {
        bigint id PK
        varchar name UK
        varchar code UK "CL, SL, EL, UL"
        decimal annual_allocation
        bool is_paid
        bool is_active
        text description
        datetime created_at
        datetime updated_at
    }
    LEAVE_BALANCE {
        bigint id PK
        bigint employee_id FK
        bigint leave_type_id FK
        smallint year
        decimal allocated_days
        decimal used_days
        datetime created_at
        datetime updated_at
    }
    LEAVE_APPLICATION {
        bigint id PK
        bigint employee_id FK
        bigint leave_type_id FK
        date start_date
        date end_date
        decimal total_days
        text reason
        varchar status "PENDING, APPROVED, REJECTED, CANCELLED"
        bigint reviewed_by_id FK "User, nullable"
        datetime reviewed_at
        varchar review_remarks
        datetime created_at
        datetime updated_at
    }
    SALARY_STRUCTURE {
        bigint id PK
        bigint employee_id FK
        decimal basic_salary
        decimal house_rent_allowance
        decimal transport_allowance
        decimal medical_allowance
        decimal other_allowances
        decimal provident_fund
        decimal tax_deduction
        decimal other_deductions
        date effective_from
        bool is_active
        datetime created_at
        datetime updated_at
    }
    PAYROLL {
        bigint id PK
        bigint employee_id FK
        bigint salary_structure_id FK
        smallint month
        smallint year
        smallint working_days
        decimal paid_days
        decimal unpaid_leave_days
        decimal basic_salary
        decimal total_allowances
        decimal bonus
        decimal unpaid_leave_deduction
        decimal total_deductions
        decimal net_salary
        varchar status "DRAFT, PROCESSED, PAID"
        bigint processed_by_id FK
        datetime processed_at
        date paid_on
        varchar remarks
        datetime created_at
        datetime updated_at
    }
    PAYSLIP {
        bigint id PK
        bigint payroll_id FK, UK
        varchar payslip_number UK
        varchar pdf_file
        bigint generated_by_id FK
        datetime generated_at
        datetime created_at
        datetime updated_at
    }
    NOTIFICATION {
        bigint id PK
        bigint recipient_id FK
        varchar title
        text message
        varchar category "LEAVE, ATTENDANCE, PAYROLL, ANNOUNCEMENT, SYSTEM"
        varchar link
        bool is_read
        datetime read_at
        datetime created_at
        datetime updated_at
    }
```

`SystemSetting` (a single-row configuration table in `core`) and `IdentifierSequence` (named counters, §3.3.14) are left out of the diagram because they have no relationships.

## 3.3 Table Specifications

Notation: **PK** primary key · **FK** foreign key · **UK** unique · **NN** not null · **IX** indexed. Django creates the `id BIGINT AUTO_INCREMENT` primary key for every table and an index on every foreign key.

### 3.3.1 `accounts_user` (app: accounts) · built in Phase 1 ✅
Extends Django's `AbstractUser`.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | BIGINT | PK | |
| username | VARCHAR(150) | UK, NN | Login name |
| email | VARCHAR(254) | UK, NN | Used for password reset |
| password | VARCHAR(128) | NN | `pbkdf2_sha256$…` hash, never plain text |
| first_name, last_name | VARCHAR(150) | | Single source of the person's name |
| role | VARCHAR(20) | NN, IX, default `EMPLOYEE` | `SUPER_ADMIN`, `HR_ADMIN`, `EMPLOYEE` |
| is_active | BOOL | NN | False blocks login (deactivation) |
| is_staff, is_superuser | BOOL | NN | Django admin access (Super Admin only) |
| must_change_password | BOOL | NN, default false | Forces a password change at first login |
| last_login, date_joined | DATETIME | | Django built-ins |
| created_at, updated_at | DATETIME | NN | |

### 3.3.2 `departments_department`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| name | VARCHAR(100) | UK, NN | e.g. "Engineering" |
| code | VARCHAR(10) | UK, NN | e.g. "ENG"; stored in upper case |
| description | TEXT | | |
| head_id | BIGINT | FK → employee, nullable, `SET_NULL` | Department head |
| is_active | BOOL | NN, default true | |

Deletion is blocked by the service layer when the department has employees or designations, and by `PROTECT` on the foreign keys that point to it.

### 3.3.3 `departments_designation`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| title | VARCHAR(100) | NN | e.g. "Software Engineer" |
| department_id | BIGINT | FK → department, `PROTECT`, NN | |
| level | SMALLINT UNSIGNED | default 1 | Seniority, for sorting |
| description | TEXT | | |
| is_active | BOOL | NN | |

**Unique together:** (`department_id`, `title`). The same title may exist in different departments.

### 3.3.4 `employees_employee`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| user_id | BIGINT | FK → user, UK (one-to-one), `PROTECT` | Login account |
| employee_id | VARCHAR(20) | UK, NN | Generated `EMP0001`, `EMP0002`, …; never reused |
| phone | VARCHAR(15) | NN | Validated with a regular expression |
| address | TEXT | | |
| date_of_birth | DATE | NN | Must make the employee at least 18 on the joining date |
| gender | VARCHAR(10) | NN | `MALE`, `FEMALE`, `OTHER`, `PREFER_NOT` |
| department_id | BIGINT | FK → department, `PROTECT`, NN, IX | |
| designation_id | BIGINT | FK → designation, `PROTECT`, NN | Must belong to the chosen department (form check) |
| reporting_manager_id | BIGINT | FK → employee (self), `SET_NULL`, nullable | Cannot be the employee themselves |
| joining_date | DATE | NN, IX | |
| employment_type | VARCHAR(20) | NN | `FULL_TIME`, `PART_TIME`, `CONTRACT`, `INTERN` |
| employment_status | VARCHAR(20) | NN, IX, default `ACTIVE` | `ACTIVE`, `ON_NOTICE`, `RESIGNED`, `TERMINATED` |
| exit_date | DATE | nullable | Required when the status is `RESIGNED` or `TERMINATED` |
| profile_image | VARCHAR(255) | nullable | Path under `media/profiles/<year>/`; JPEG or PNG, at most 2 MB |
| emergency_contact_name, emergency_contact_phone | VARCHAR | | |

**Salary information** lives in `payroll_salarystructure`, so salary history is kept and access to it can be restricted separately.
**Check constraint:** `exit_date IS NULL OR exit_date >= joining_date`.
**Employee ID generation:** inside the onboarding transaction, `core.IdentifierSequence` locks its `employee_id` counter row (`select_for_update`), adds one, and the result is padded to four digits. A dedicated counter, rather than "highest existing ID + 1", means numbers are never reused after a deletion. The unique constraint is the final guard against duplicates.
**Implemented differently from the first draft:** "cannot be their own manager" and "no reporting loops" are checked in `employees/services.py`, because MySQL does not allow a CHECK constraint on an AUTO_INCREMENT column. Department name uniqueness is case-insensitive through MySQL's `utf8mb4_unicode_ci` collation, and is also checked in the form.

### 3.3.5 `attendance_attendance`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| employee_id | BIGINT | FK → employee, `PROTECT`, NN | |
| date | DATE | NN, IX | Local date |
| check_in | DATETIME | nullable | Null for an HR-marked Absent record |
| check_out | DATETIME | nullable | |
| work_hours | DECIMAL(4,2) | default 0 | Calculated at check-out |
| status | VARCHAR(10) | NN, IX | `PRESENT`, `ABSENT`, `HALF_DAY`, `LATE`, `WFH` |
| remarks | VARCHAR(255) | | Required when HR corrects a record |
| marked_by_id | BIGINT | FK → user, `SET_NULL`, nullable | Set when HR creates or edits the record |

**Unique together:** (`employee_id`, `date`), named `one_attendance_per_employee_per_day`. This is the database-level guard against duplicate check-ins.
**Check constraints:** `check_out IS NULL OR (check_in IS NOT NULL AND check_out > check_in)`, and `0 <= work_hours <= 24`.
**Composite index:** (`date`, `status`) for the "present or absent today" dashboard counts.

### 3.3.6 `leave_management_leavetype`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| name | VARCHAR(50) | UK, NN | Casual Leave, Sick Leave, Earned Leave, Unpaid Leave |
| code | VARCHAR(5) | UK, NN | CL, SL, EL, UL |
| annual_allocation | DECIMAL(4,1) | NN, ≥ 0 | Days per year (0 for unpaid leave) |
| is_paid | BOOL | NN | Unpaid leave skips the balance check and is deducted in payroll |
| is_active | BOOL | NN | |
| description | TEXT | | |

### 3.3.7 `leave_management_leavebalance`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| employee_id | BIGINT | FK → employee, `CASCADE` | |
| leave_type_id | BIGINT | FK → leavetype, `PROTECT` | |
| year | SMALLINT UNSIGNED | NN | Calendar year |
| allocated_days | DECIMAL(4,1) | NN, ≥ 0 | Pro-rated for joiners part-way through a year |
| used_days | DECIMAL(4,1) | NN, ≥ 0, default 0 | Updated on approval |

**Unique together:** (`employee_id`, `leave_type_id`, `year`), named `one_balance_per_type_per_year`.
**Check constraints:** `used_days <= allocated_days`, `allocated_days >= 0`, `used_days >= 0`.
Balances exist only for **paid** types; unpaid leave is unlimited and is totalled from approved applications. Rows are created at onboarding (pro-rated) and otherwise on first use in a year; nothing is carried forward.
`remaining_days` is a calculated property (`allocated − used`), not a stored column, so it cannot get out of step.

### 3.3.8 `leave_management_leaveapplication`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| employee_id | BIGINT | FK → employee, `PROTECT` | |
| leave_type_id | BIGINT | FK → leavetype, `PROTECT` | |
| start_date, end_date | DATE | NN | |
| total_days | DECIMAL(4,1) | NN, > 0 | Working days only (weekends excluded) |
| reason | TEXT | NN | At least 10 characters |
| status | VARCHAR(10) | NN, IX, default `PENDING` | |
| reviewed_by_id | BIGINT | FK → user, `SET_NULL`, nullable | |
| reviewed_at | DATETIME | nullable | |
| review_remarks | VARCHAR(255) | | Required on rejection |

**Check constraints:** `end_date >= start_date`, `total_days > 0`. A request must fall within one calendar year (checked in code), so it draws on exactly one balance row.
**Composite indexes:** (`employee_id`, `status`) for the employee's history and the overlap check; (`status`, `start_date`) for the HR pending queue and "on leave today".
**Overlap rule:** enforced in `leave_management/services.py`, because MySQL cannot express "no overlapping date ranges" as a constraint. The check and the insert run in one transaction, with the employee row locked (`select_for_update`), so two simultaneous requests cannot both pass.

### 3.3.9 `payroll_salarystructure`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| employee_id | BIGINT | FK → employee, `PROTECT` | |
| basic_salary | DECIMAL(12,2) | NN, > 0 | Monthly |
| house_rent_allowance, transport_allowance, medical_allowance, other_allowances | DECIMAL(12,2) | NN, ≥ 0, default 0 | Allowance components |
| provident_fund, tax_deduction, other_deductions | DECIMAL(12,2) | NN, ≥ 0, default 0 | **Optional** fixed monthly amounts entered by HR; not calculated from statutory rules |
| effective_from | DATE | NN | |
| is_active | BOOL | NN | |
| remarks | VARCHAR(255) | | e.g. "Annual revision" |
| created_by_id | BIGINT | FK → user, `SET_NULL` | Who entered it |

**Unique together:** (`employee_id`, `effective_from`).
**Check constraints:** `basic_salary > 0`; every allowance and deduction `>= 0`.
A structure used by processed or paid payroll is locked; a pay change is a new row.
The structure that applies to a month is the latest active one whose `effective_from` falls on or before the last day of that month. Older rows remain as salary history.

### 3.3.10 `payroll_payroll`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| employee_id | BIGINT | FK → employee, `PROTECT` | |
| salary_structure_id | BIGINT | FK → salarystructure, `PROTECT` | Structure used |
| month | SMALLINT UNSIGNED | NN, 1–12 | |
| year | SMALLINT UNSIGNED | NN | |
| working_days | SMALLINT UNSIGNED | NN | Weekdays in the month |
| employed_days | SMALLINT UNSIGNED | NN | Working days inside the employment period (pro-rating for joiners and leavers) |
| paid_days | DECIMAL(4,1) | NN, ≥ 0 | employed_days − unpaid_leave_days |
| unpaid_leave_days | DECIMAL(4,1) | NN, default 0 | From approved Unpaid Leave requests |
| basic_salary | DECIMAL(12,2) | NN | Snapshot |
| total_allowances | DECIMAL(12,2) | NN | Snapshot (sum of components) |
| bonus | DECIMAL(12,2) | NN, ≥ 0, default 0 | Entered for that month |
| unpaid_leave_deduction | DECIMAL(12,2) | NN, default 0 | (basic + allowances) ÷ working_days × unpaid_leave_days; can be switched off in settings |
| total_deductions | DECIMAL(12,2) | NN | PF + tax + other + unpaid-leave deduction |
| net_salary | DECIMAL(12,2) | NN, ≥ 0 | **basic + allowances + bonus − deductions** |
| breakdown | JSON | NN | Each earning and deduction line as used, for the payslip |
| status | VARCHAR(10) | NN, IX | `DRAFT`, `PROCESSED`, `PAID` |
| processed_by_id | BIGINT | FK → user, `SET_NULL` | |
| processed_at | DATETIME | nullable | |
| paid_on | DATE | nullable | |
| remarks | VARCHAR(255) | | |

**Unique together:** (`employee_id`, `year`, `month`). Payroll cannot run twice for the same employee and month.
**Check constraints:** `month BETWEEN 1 AND 12`, `net_salary >= 0`, `bonus >= 0`, `paid_days >= 0`.
Basic, allowances and fixed deductions are multiplied by employed_days ÷ working_days when someone joins or leaves during the month. Each component is rounded to paise, and totals are sums of the rounded components.
**Composite index:** (`year`, `month`, `status`) for the monthly summary.

### 3.3.11 `payroll_payslip`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| payroll_id | BIGINT | FK → payroll, UK (one-to-one), `CASCADE` | |
| payslip_number | VARCHAR(30) | UK, NN | `PS-2026-12-EMP0001` |
| pdf_file | VARCHAR(255) | | `media/payslips/<year>/<month>/…pdf`; served only through a permission-checked view, never by a public URL |
| generated_by_id | BIGINT | FK → user, `SET_NULL` | |
| generated_at | DATETIME | NN | |

`Payroll` holds the calculation and `Payslip` is the issued document. Keeping them apart lets HR regenerate a PDF (for example after a template change) without touching the payroll figures.

### 3.3.12 `notifications_notification`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| recipient_id | BIGINT | FK → user, `CASCADE`, NN | |
| title | VARCHAR(150) | NN | |
| message | TEXT | NN | |
| category | VARCHAR(15) | NN, IX | `LEAVE`, `ATTENDANCE`, `PAYROLL`, `ANNOUNCEMENT`, `SYSTEM` |
| link | VARCHAR(255) | | Internal URL path only (validated to start with `/`) |
| is_read | BOOL | NN, default false | |
| read_at | DATETIME | nullable | |
| announcement_id | BIGINT | FK → announcement, `CASCADE`, nullable | Set for announcement notices |

**Composite index:** (`recipient_id`, `is_read`, `created_at`) for the unread badge and the notification list.
Announcements create one row per recipient. That keeps read tracking simple and is fine at the scale of a small or medium organisation.
**Check constraint:** `link = '' OR link LIKE '/%'`, so only internal paths are stored.

### 3.3.12a `notifications_announcement`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| title | VARCHAR(150) | NN | |
| message | TEXT | NN | Up to 2,000 characters |
| department_id | BIGINT | FK → department, `SET_NULL`, nullable | Empty = all employees |
| audience_label | VARCHAR(120) | NN | "All employees" or "Finance department"; kept even if the department is renamed |
| recipient_count | INT UNSIGNED | NN | |
| sent_by_id | BIGINT | FK → user, `SET_NULL` | |
| created_at | DATETIME | NN, IX | |

Added in Phase 7 so HR can see what was sent, to whom and by whom.

### 3.3.13 `core_systemsetting` (single-row configuration)
| Column | Type | Notes |
|---|---|---|
| company_name | VARCHAR(150) | Shown on payslips and reports |
| company_address | TEXT | Payslip header |
| office_start_time | TIME | Default 09:30 |
| late_grace_minutes | SMALLINT | Default 15 |
| half_day_hours | DECIMAL(3,1) | Default 4.5 |
| deduct_unpaid_leave | BOOL | Default true; switches the unpaid-leave deduction on or off |
| updated_at | DATETIME | |

Default values come from environment variables (see `.env.example`); the Super Admin can change them from the settings screen.

### 3.3.14 `core_identifiersequence` (counters for readable IDs)
| Column | Type | Constraints | Notes |
|---|---|---|---|
| name | VARCHAR(50) | UK, NN | e.g. `employee_id` |
| last_value | INT UNSIGNED | NN, default 0 | Last number issued; incremented under a row lock |

## 3.4 Relationship Summary

| Relationship | Cardinality | On delete of parent |
|---|---|---|
| User → Employee | 1 : 0..1 | PROTECT (deactivate instead) |
| Department → Designation | 1 : N | PROTECT |
| Department → Employee | 1 : N | PROTECT |
| Designation → Employee | 1 : N | PROTECT |
| Employee → Employee (manager) | 1 : N | SET NULL |
| Employee → Department (head) | 0..1 : 0..1 | SET NULL |
| Employee → Attendance | 1 : N | PROTECT |
| Employee → LeaveApplication | 1 : N | PROTECT |
| Employee → LeaveBalance | 1 : N | CASCADE |
| LeaveType → LeaveApplication / LeaveBalance | 1 : N | PROTECT |
| Employee → SalaryStructure | 1 : N | PROTECT |
| Employee → Payroll | 1 : N | PROTECT |
| SalaryStructure → Payroll | 1 : N | PROTECT |
| Payroll → Payslip | 1 : 0..1 | CASCADE |
| User → Notification | 1 : N | CASCADE |
| User → reviewer / processor / marker fields | 1 : N | SET NULL |

## 3.5 Normalisation Check

- **1NF:** every column holds one atomic value; there are no repeating groups. Allowances are separate columns, not a comma-separated list.
- **2NF:** every table has a single-column surrogate key, so no partial dependencies exist. Natural composite keys (employee + date, employee + month + year) are enforced as unique constraints.
- **3NF:** there are no transitive dependencies. Department name is reached through `department_id`; employee name through `user_id`. The one deliberate exception is that `Payroll` copies salary amounts. This is a historical snapshot, not redundancy: it records what was actually paid.

## 3.6 Migrations

Migrations are created per app and committed to Git.

```bash
python manage.py makemigrations            # create migration files from model changes
python manage.py showmigrations            # see which have been applied
python manage.py sqlmigrate accounts 0001  # view the SQL Django will run
python manage.py migrate                   # apply them to MySQL
```

Phase 1 created `accounts/migrations/0001_initial.py` (the custom `User`). Each later phase adds the migrations for the app it builds.
