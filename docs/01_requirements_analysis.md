# 1. Requirements Analysis

**Project:** Employee Management & HR Portal
**Type:** Python full-stack web application (Django + MySQL)
**Duration:** 12-week MCA internship
**Document status:** Phase 1 (Week 1) deliverable

---

## 1.1 Project Synopsis

The Employee Management & HR Portal is a web-based Human Resource Management System (HRMS) for small and medium-sized organisations. It brings employee records, departments, daily attendance, leave requests, monthly payroll, payslips, reports and notifications into one secure application.

The system has three roles: **Super Admin**, **HR Administrator** and **Employee**. Each role sees only the screens and data it is allowed to use. HR staff carry out the day-to-day work: registering employees, approving leave and processing payroll. Employees use self-service to check in, apply for leave and download payslips.

The application uses Python 3 and Django on the server, MySQL as the database, and Bootstrap 5 with Chart.js for a responsive interface. ReportLab generates PDF documents, OpenPyXL generates Excel exports, and Django REST Framework provides a small set of JSON APIs for dashboard charts.

## 1.2 Abstract

Many small organisations still keep HR records in spreadsheets, paper registers and email threads. Data is duplicated, attendance totals are calculated by hand, leave balances drift out of date, and salary calculations are hard to audit.

This project designs and implements a centralised HR portal that automates these operations. It provides employee lifecycle management with auto-generated employee IDs, department and designation management, daily check-in and check-out with automatic Late and Half Day detection, a leave workflow with balance tracking and overlap validation, a transparent payroll module (Net Salary = Basic + Allowances + Bonus − Deductions) with PDF payslips, filtered PDF and Excel reports, role-specific dashboards with charts, and in-app notifications.

Role-based access control, CSRF protection, hashed passwords, validated file uploads and environment-based configuration keep the system secure. Automated unit and integration tests cover the core business rules. The result is a deployable application that cuts manual HR effort and gives management an accurate, up-to-date view of the workforce.

## 1.3 Introduction

Human Resource Management covers recruitment records, attendance, leave, compensation and employee communication. As an organisation grows past a few dozen people, these tasks become repetitive and error-prone when done by hand. An HRMS stores this information in one database, enforces business rules consistently, and gives each person the right level of access.

This project builds such a system using industry-standard tools. It follows Django's Model–View–Template architecture, splits the code into one Django app per business module, and keeps business rules in a service layer so they can be tested independently of the web interface.

## 1.4 Problem Statement

Small and medium-sized organisations commonly manage employee information, attendance, leave applications and salary records using spreadsheets or manual processes. This causes:

1. **Data duplication and inconsistency.** The same employee details are kept in several files that drift apart.
2. **Calculation errors.** Attendance totals, leave balances and net salaries are worked out by hand.
3. **Delays.** Leave requests pass through email or paper, with no visible status for the employee.
4. **Poor access control.** Shared spreadsheets expose salary and personal data to people who should not see it.
5. **No audit trail.** It is hard to see who approved a leave request or changed a salary, and when.
6. **Slow reporting.** Monthly attendance and payroll reports must be assembled by hand.

The proposed portal addresses these problems with one centralised, role-secured web platform.

## 1.5 Project Objectives

1. Build a centralised database of employees, departments and designations with unique, auto-generated employee IDs.
2. Implement secure authentication with three roles and strict role-based authorisation.
3. Automate daily attendance capture, including Late, Half Day and Work From Home statuses, and prevent duplicate entries.
4. Implement a leave workflow (apply → review → approve or reject) with balance tracking, date-range validation and overlap prevention.
5. Implement transparent, configurable monthly payroll processing with downloadable PDF payslips.
6. Provide role-specific dashboards with key metrics and Chart.js visualisations.
7. Provide filtered reports exportable to PDF and Excel.
8. Notify users in-app about leave decisions, payroll availability and HR announcements.
9. Apply secure development practices and back the core features with automated tests.
10. Deploy the application to a cloud host with production-grade configuration.

## 1.6 Existing System

| Aspect | Existing (manual or spreadsheet) process |
|---|---|
| Employee records | Excel sheets and paper files, often duplicated across HR and accounts |
| Attendance | Paper register or a biometric export that is consolidated by hand |
| Leave | Email or paper forms; balances tracked in a separate sheet |
| Payroll | Spreadsheet formulas, copied each month; payslips made by hand |
| Reports | Assembled by hand when management asks |
| Access control | File-level sharing; salary data visible to anyone with the file |
| Communication | Email or notice board |

**Limitations:** error-prone, slow, no single source of truth, weak confidentiality, no audit trail, no employee self-service.

## 1.7 Proposed System

The proposed system is a Django web application backed by MySQL that:

- Keeps one authoritative record per employee, linked to their login account.
- Lets employees check in and check out from the browser; HR can monitor attendance and correct records.
- Routes leave requests to HR with automatic balance checks and an in-app decision notice.
- Calculates monthly payroll from each employee's salary structure, stores a snapshot of the amounts, and produces PDF payslips.
- Produces directory, department, attendance, leave and payroll reports in PDF and Excel, with date and department filters.
- Shows each role its own dashboard.

**Advantages:** accuracy, speed, confidentiality, accountability (who did what and when), employee self-service, and instant reporting.

## 1.8 Functional Requirements

Identifiers are used in the testing documentation to trace each requirement to its test cases.

### FR-1 Authentication and user management
| ID | Requirement | Roles |
|---|---|---|
| FR-1.1 | Users log in with username and password and can log out. | All |
| FR-1.2 | Passwords are stored as salted hashes (Django PBKDF2). | System |
| FR-1.3 | Users reset a forgotten password through a time-limited email link. | All |
| FR-1.4 | Logged-in users change their password (old password required). | All |
| FR-1.5 | Only HR or Super Admin create user accounts; there is no public sign-up. | HR, SA |
| FR-1.6 | Only Super Admin creates, edits or deactivates HR Administrator accounts. | SA |
| FR-1.7 | Sessions expire after inactivity or when the browser closes. | System |
| FR-1.8 | Accounts created by HR must change their password at first login. | Employee |

### FR-2 Employee management
| ID | Requirement | Roles |
|---|---|---|
| FR-2.1 | Add an employee with personal, contact, job and salary details; a login account is created at the same time. | HR, SA |
| FR-2.2 | Generate a unique employee ID automatically (format `EMP0001`). | System |
| FR-2.3 | Edit employee details. | HR, SA |
| FR-2.4 | Deactivate an employee (soft delete) so history is kept; hard delete only when the record has no history. | HR, SA |
| FR-2.5 | Search, filter (department, status, type) and paginate the employee list. | HR, SA |
| FR-2.6 | Upload a profile photo (JPEG or PNG, at most 2 MB). | HR, SA, Employee (own) |
| FR-2.7 | Employees view their own profile and edit only permitted fields (phone, address, photo). | Employee |
| FR-2.8 | Assign department, designation and reporting manager. | HR, SA |

### FR-3 Department and designation management
| ID | Requirement | Roles |
|---|---|---|
| FR-3.1 | Create, edit and list departments (unique name and code). | HR, SA |
| FR-3.2 | Delete a department only if no employees or designations use it. | HR, SA |
| FR-3.3 | Create designations within a department. | HR, SA |
| FR-3.4 | Show the employee count for each department. | HR, SA |

### FR-4 Attendance management
| ID | Requirement | Roles |
|---|---|---|
| FR-4.1 | Employees check in once per day; the system records the time. | Employee |
| FR-4.2 | Employees check out after checking in; worked hours are calculated. | Employee |
| FR-4.3 | Only one attendance record per employee per date (enforced by a database constraint). | System |
| FR-4.4 | Status is set automatically: Late after office start time plus grace period; Half Day when worked hours fall below the threshold. Employees may mark Work From Home at check-in. | System |
| FR-4.5 | HR can mark an employee Absent or correct a record, with remarks. | HR, SA |
| FR-4.6 | Employees see their own attendance history and monthly summary. | Employee |
| FR-4.7 | HR sees and filters all attendance (date, department, status). | HR, SA |

### FR-5 Leave management
| ID | Requirement | Roles |
|---|---|---|
| FR-5.1 | Leave types: Casual, Sick, Earned and Unpaid, each with an annual allocation and a paid or unpaid flag. | HR, SA configure |
| FR-5.2 | Employees apply with type, start date, end date and reason. | Employee |
| FR-5.3 | Reject requests whose end date is before the start date, or whose start date is in the past (unless HR enters it). | System |
| FR-5.4 | Reject requests that overlap an existing Pending or Approved request. | System |
| FR-5.5 | Reject paid leave that exceeds the remaining balance. | System |
| FR-5.6 | HR approves or rejects with remarks; approval deducts from the balance in the same database transaction. | HR, SA |
| FR-5.7 | Employees cancel their own requests while they are still Pending. | Employee |
| FR-5.8 | Employees see their leave history, status and balances. | Employee |

### FR-6 Payroll management
| ID | Requirement | Roles |
|---|---|---|
| FR-6.1 | Configure a salary structure per employee: basic salary, allowance components and deduction components, with an effective date. | HR, SA |
| FR-6.2 | Process monthly payroll for one employee or all active employees. | HR, SA |
| FR-6.3 | Net Salary = Basic Salary + Allowances + Bonus − Deductions. Unpaid-leave deduction is a configurable, visible line item. | System |
| FR-6.4 | Only one payroll record per employee per month. | System |
| FR-6.5 | Payroll records store the amounts used, so later salary changes do not alter history. | System |
| FR-6.6 | Generate a PDF payslip for a processed payroll. | HR, SA |
| FR-6.7 | Employees view and download only their own payslips. | Employee |
| FR-6.8 | Statutory deductions (PF, tax) are not assumed; they are optional amounts that HR enters. | System |

### FR-7 Dashboards
| ID | Requirement | Roles |
|---|---|---|
| FR-7.1 | HR and Super Admin dashboard: total and active employees, on leave today, present and absent today, pending leave requests, department distribution chart, monthly attendance trend, monthly payroll summary, recent joiners. | HR, SA |
| FR-7.2 | Super Admin dashboard adds HR-admin management and system settings links. | SA |
| FR-7.3 | Employee dashboard: today's check-in status, leave balances, recent requests, latest payslip, unread notifications. | Employee |

### FR-8 Reports and exports
| ID | Requirement | Roles |
|---|---|---|
| FR-8.1 | Employee directory, department-wise, monthly attendance, leave and monthly payroll reports. | HR, SA |
| FR-8.2 | Filters for date range, month and department where relevant. | HR, SA |
| FR-8.3 | Export each report to PDF and Excel (.xlsx). | HR, SA |

### FR-9 Notifications
| ID | Requirement | Roles |
|---|---|---|
| FR-9.1 | HR is notified when an employee applies for leave. | System |
| FR-9.2 | The employee is notified when leave is approved or rejected. | System |
| FR-9.3 | The employee is notified when HR corrects their attendance. | System |
| FR-9.4 | The employee is notified when their payslip is available. | System |
| FR-9.5 | HR or Super Admin can send an announcement to all employees or to one department. | HR, SA |
| FR-9.6 | Users see an unread count in the top bar, can mark notifications read, and see only their own. | All |

## 1.9 Non-Functional Requirements

| ID | Category | Requirement |
|---|---|---|
| NFR-1 | Security | Hashed passwords, CSRF tokens on every form, role checks on every view, object-level checks so employees reach only their own records, validated uploads, secrets in environment variables, HTTPS and secure cookies in production. |
| NFR-2 | Usability | Consistent Bootstrap 5 layout, sidebar navigation filtered by role, clear success and error messages, forms that show field-level errors. |
| NFR-3 | Responsiveness | Usable on screens from 360 px (phone) to desktop. |
| NFR-4 | Performance | List pages paginated (15 rows); dashboard queries use aggregation and `select_related` to avoid N+1 queries; typical page response under one second on modest hosting for about 500 employees. |
| NFR-5 | Reliability and integrity | Database constraints (unique, foreign keys, checks) back the form validation; multi-step updates (leave approval, payroll run) run inside transactions. |
| NFR-6 | Maintainability | One Django app per module, a service layer for business rules, PEP 8 style, docstrings, and migrations kept in version control. |
| NFR-7 | Testability | Automated tests for every core rule; the suite runs against MySQL or SQLite. |
| NFR-8 | Portability | Configured through environment variables; deployable to Render or PythonAnywhere. |
| NFR-9 | Auditability | Created and updated timestamps on all records; approver and processor stored on leave and payroll records. |
| NFR-10 | Privacy | Only fictional sample data in development and demos; salary data visible only to HR, Super Admin and the employee concerned. |

## 1.10 Software and Hardware Requirements

### Development software
| Component | Version / tool |
|---|---|
| Operating system | Windows 10/11, Ubuntu 22.04+ or macOS 13+ |
| Language | Python 3.12 or 3.13 |
| Framework | Django 5.2 LTS, Django REST Framework 3.16+ |
| Database | MySQL 8.0+ (MariaDB 10.6+ also works) |
| DB client | MySQL Workbench 8.0 |
| Front end | HTML5, CSS3, Bootstrap 5.3, JavaScript (ES6), Chart.js 4 |
| Libraries | Pillow, ReportLab, OpenPyXL, python-dotenv, mysqlclient, WhiteNoise, Gunicorn |
| Editor | Visual Studio Code with the Python and Django extensions |
| Version control | Git, GitHub |
| API testing | Postman |
| Browser | Latest Chrome, Edge or Firefox |

### Development hardware (minimum)
| Component | Minimum | Recommended |
|---|---|---|
| Processor | Dual-core 2 GHz | Quad-core |
| RAM | 4 GB | 8 GB |
| Storage | 2 GB free | 5 GB free (SSD) |
| Network | Needed for package installs and deployment | — |

### Deployment
| Item | Option |
|---|---|
| App host | Render (web service) or PythonAnywhere |
| Database | PythonAnywhere's built-in MySQL; on Render, an external managed MySQL service (Render itself offers managed PostgreSQL, not MySQL) |
| Client | Any modern browser on desktop or mobile |

## 1.11 Assumptions and Constraints

- One organisation per installation (not multi-tenant).
- One shift per day, with a configurable office start time; shift rosters are a future enhancement.
- Payroll is monthly. Statutory deductions are entered by HR, not calculated from tax rules.
- Biometric devices, geolocation and an email inbox for notifications are out of scope (future enhancements).
- All sample data is fictional.
