# 15. Project Report: Employee Management & HR Portal

This chapter has the final internship report. Each section can go into the report template your university gives you. Earlier chapters hold the detail. Where a section only summarises one, it links to it, so you can paste that chapter in as an annexure or expand the section from it.

> Fill in the bracketed items (your name, guide, college, organisation, dates) before submitting.

---

## Front matter

**Title:** Employee Management & HR Portal: A Role-Based Web Application for Employee Records, Attendance, Leave and Payroll

**Submitted by:** [Your name], [Roll number], MCA [semester]
**Internal guide:** [Name, designation]
**External guide / organisation:** [Name, organisation]
**Duration:** 12 weeks, [start date] to [end date]

**Certificate, declaration and acknowledgement:** use your college's wording.

**List of figures:** use the screenshots catalogued in [docs/16_screenshots.md](16_screenshots.md), plus the ER diagram and the diagrams in chapters 2 and 3.

---

## Abstract

Small and medium organisations often run HR on spreadsheets, paper registers and email. The data gets duplicated, attendance totals are worked out by hand, leave balances drift and salary figures are hard to audit. This project designs, builds, tests and deploys a web-based HR portal that brings these tasks together in one database with consistent rules.

The portal is built with Django 5.2 (LTS), MySQL, Bootstrap 5 and Chart.js. It has three roles (Super Admin, HR Admin and Employee) and covers:

- employee records with auto-generated IDs, exit and rehire
- departments and designations
- daily check-in and check-out with automatic Late, Work-from-home and Half-day detection
- a leave workflow with pro-rated yearly balances and overlap checks
- a payroll module that computes Net Salary = Basic + Allowances + Bonus − Deductions with unpaid-leave deductions and issues PDF payslips
- in-app notifications and announcements
- five reports downloadable as PDF and Excel
- a dashboard for each role, with charts fed by REST APIs

Security is part of the design rather than an add-on:

- role checks on every view
- ownership-scoped queries, so employees see only their own records
- hashed passwords and a login lockout
- CSRF protection and validated uploads
- protected file downloads
- environment-based secrets and HTTPS-only production settings

The system has 521 automated tests with 95.4% statement and branch coverage. A permission audit covers all 89 URLs for every role. Static analysis, a dependency audit and Django's deployment check run as one script. The application was rehearsed in production mode (Gunicorn, HTTPS, MySQL) and is documented for deployment on PythonAnywhere or Render.

**Keywords:** human resource management system, Django, MySQL, role-based access control, payroll, attendance, REST API, web security.

---

## Chapter 1: Introduction

### 1.1 Background
Human resource management covers employee records, attendance, leave, salary and internal communication. Past a few dozen employees, doing these by hand becomes slow and error-prone. A Human Resource Management System (HRMS) keeps the data in one place and applies the rules the same way every time. It also gives each person access to what they need and nothing more.

### 1.2 Problem statement
In the existing manual process:
- employee data is copied across files and gets out of date
- attendance is entered by hand and late arrivals are judged inconsistently
- leave balances are tracked separately from leave requests, so they disagree
- salary sheets are recalculated each month, with no record of how a figure was reached
- employees must ask HR for their own attendance, leave balance or payslip
- management has no current view of headcount, attendance or payroll cost

### 1.3 Objectives
1. Keep one accurate record for every employee, department and designation.
2. Automate attendance status from check-in and check-out times, using rules HR can configure.
3. Run leave requests through an approval workflow that keeps balances correct.
4. Calculate monthly payroll transparently and issue PDF payslips.
5. Let employees serve themselves, strictly limited to their own records.
6. Give HR and management dashboards, charts and exportable reports.
7. Build it securely, test it thoroughly and deploy it to a public HTTPS URL.

### 1.4 Scope
**In scope:** the modules listed in the abstract, for one organisation, in a web browser on desktop and phone.

**Out of scope (see Future scope):**
- statutory payroll rules (PF percentages, tax slabs, professional tax)
- a public-holiday calendar
- biometric or geo-fenced attendance
- recruitment and appraisal
- multiple companies
- native mobile apps

The spec explicitly says statutory deductions must not be assumed to apply everywhere, so HR enters any deduction as a fixed monthly amount.

### 1.5 Organisation of the report
Chapter 2 covers requirements. Chapter 3 covers design, and chapter 4 implementation. Chapter 5 presents testing and results, and chapter 6 deployment. Chapter 7 concludes and chapter 8 lists future scope.

Detailed working documents for each phase are in `docs/01` to `docs/14` and are referred to throughout.

---

## Chapter 2: Requirements Analysis

The full analysis is in [01_requirements_analysis.md](01_requirements_analysis.md): synopsis, existing and proposed systems, functional requirements per module, non-functional requirements, software and hardware requirements, assumptions and constraints. This section summarises it.

### 2.1 Users and roles
| Role | Who | Main tasks |
|---|---|---|
| Super Admin | IT or management owner | Manage HR admins, system settings, everything HR can do, HR admins' own leave and attendance |
| HR Admin | HR staff | Employees, departments, attendance corrections, leave decisions, payroll, reports, announcements |
| Employee | Every staff member | Check in and out; apply for leave; view own attendance, leave, payslips and notifications; edit own contact details |

### 2.2 Functional requirements (summary)
| Module | Key requirements |
|---|---|
| Authentication | Login, logout, password change, forced change at first login, password reset by email, lockout after 5 failures |
| Employees | Add, edit, search, filter, exit, rehire; auto ID (`EMP0001`); photo upload; employee's own profile edit limited to contact fields |
| Departments | Departments with head and code; designations per department; no deletion while in use |
| Attendance | One check-in and check-out a day; Late after office start + grace; Half day below a minimum of hours; WFH; HR corrections with remarks; monthly summary and percentage |
| Leave | Leave types (paid or unpaid, yearly allocation); pro-rated balances; working-day counting; overlap and attendance-clash checks; approve, reject, cancel, revoke |
| Payroll | Salary structures with effective dates; monthly run; pro-rating for joiners and leavers; unpaid-leave deduction; bonus; Draft → Processed → Paid; PDF payslip |
| Notifications | Events (leave decided, payslip issued, salary paid and others) and HR announcements; unread count; mark read |
| Reports | Employee directory, department summary, monthly attendance, leave, monthly payroll, each as screen, PDF and Excel |
| Dashboard | A dashboard for each role, with KPI tiles and charts (attendance rate, payroll cost, headcount, the employee's own trends) |

### 2.3 Non-functional requirements
- **Security:** role-based access, data scoped by ownership, hashed passwords, CSRF, HTTPS, no secrets in code.
- **Usability:** responsive Bootstrap 5 layout; clear messages; Indian number and date formats.
- **Reliability:** database constraints and transactions for every state change.
- **Maintainability:** one Django app per module, a service layer, automated tests.
- **Performance:** a fixed number of queries per page, independent of row count, tested.
- **Portability:** MySQL in production; SQLite also works for quick local runs.

### 2.4 Software and hardware
| Item | Used |
|---|---|
| Language and framework | Python 3.13, Django 5.2 LTS, Django REST Framework |
| Database | MySQL 8 / MariaDB 10.6+ (mysqlclient driver) |
| Front end | Django templates, Bootstrap 5, Bootstrap Icons, Chart.js 4 (bundled in the project, so no CDN is needed) |
| Libraries | Pillow (images), ReportLab (PDF), OpenPyXL (Excel), python-dotenv, WhiteNoise, Gunicorn |
| Quality tools | coverage, ruff, bandit, pip-audit, Playwright (browser checks) |
| Development machine | Any 64-bit OS, 4 GB RAM or more |
| Server | A Python web host with MySQL (PythonAnywhere or Render plus a MySQL provider) |

---

## Chapter 3: System Design

Details: [02_system_architecture.md](02_system_architecture.md) and [03_database_design.md](03_database_design.md).

### 3.1 Architecture
The portal follows Django's Model–View–Template pattern, with an additional **service layer**:

```
Browser ──HTTP──▶ URLconf ──▶ View (permission check, form handling)
                                 │
                                 ├──▶ Service (business rules, transactions) ──▶ Models ──▶ MySQL
                                 ├──▶ Selector (read queries for pages and charts)
                                 └──▶ Template (Bootstrap)  /  DRF serializer (JSON for charts)
```

- **Views stay thin.** They check the role, read the form and call a service.
- **Services hold every rule**: attendance status, leave balance, net salary and the rest. Pages, APIs, reports and the seed command all call the same function, so the rules are written once and tested directly.
- **Selectors** build read-only queries with `select_related` and aggregates, so a page uses a fixed number of queries.

### 3.2 Modules (Django apps)
| App | Responsibility |
|---|---|
| `core` | Shared models (`SystemSetting`, ID sequences), validators, workday helpers, template tags, error pages, seed command |
| `accounts` | Custom user with role, login and lockout, password flows, HR admin management |
| `departments` | Departments and designations |
| `employees` | Employee records, onboarding, exit and rehire, photos, self-service profile |
| `attendance` | Check-in and check-out, rules, HR corrections, monthly summaries |
| `leave_management` | Leave types, balances, applications, workflow |
| `payroll` | Salary structures, payroll runs, payslip PDFs |
| `notifications` | Notifications and announcements |
| `reports` | The five reports and their PDF and Excel builders |
| `dashboard` | Role dashboards, chart selectors, REST APIs |

### 3.3 Database design
There are 16 models (15 tables plus an abstract timestamp base):
- `User`
- `SystemSetting`
- `IdentifierSequence`
- `Department`, `Designation`
- `Employee`
- `Attendance`
- `LeaveType`, `LeaveBalance`, `LeaveApplication`
- `SalaryStructure`, `Payroll`, `Payslip`
- `Announcement`, `Notification`

The complete Mermaid ER diagram, the table specifications and the normalisation check (3NF) are in chapter 3.

Design rules:
- Money is `DecimalField`, never float.
- Uniqueness the business depends on is enforced in the database. Examples: one attendance row per employee per day, one payroll per employee per month, one balance per employee, type and year.
- A payroll row stores a snapshot of every figure, so a later salary change never alters a payslip already issued.
- Records are not deleted when an employee leaves. An exit date and status keep history intact.

### 3.4 Access control design
| Layer | Mechanism |
|---|---|
| URL / view | `login_required`, `hr_required`, `super_admin_required` decorators (403) |
| Object | Querysets limited to the user's own employee record, so another person's object answers 404 (its existence is not revealed) |
| API | DRF permission classes `IsHROrAdmin`, `HasEmployeeRecord` |
| Files | Photos and payslips are served by views that run the same checks; `media/` is never public |
| Self-protection | HR cannot approve their own leave, correct their own attendance or edit their own salary |

### 3.5 Key workflows
Leave approval, the payroll life cycle (Draft → Processed → Paid, with reopen) and attendance marking are drawn as state and sequence diagrams in chapters 2, 9 and 10.

---

## Chapter 4: Implementation

The project was built in ten phases over twelve weeks (roadmap: [05_development_roadmap.md](05_development_roadmap.md)). Each phase ended only when all tests passed on MySQL.

| Phase | Weeks | Delivered | Chapter |
|---|---|---|---|
| 1 | 1–2 | Requirements, architecture, ER design, project skeleton, settings split, environment setup | 01–04 |
| 2 | 3 | Custom user, roles, login, lockout, password flows, role dashboards, HR admin management | 06 |
| 3 | 4 | Departments, designations, employees, onboarding, IDs, photos, exit and rehire, self-service | 07 |
| 4 | 5 | Attendance check-in and check-out, rules, HR monitor and corrections, monthly summaries | 08 |
| 5 | 6 | Leave types, balances, workflow, clash checks | 09 |
| 6 | 7 | Salary structures, payroll calculation and life cycle, PDF payslips | 10 |
| 7 | 8 | Notifications, announcements, five PDF and Excel reports | 11 |
| 8 | 9 | Dashboard charts, REST APIs, accessible chart design | 12 |
| 9 | 10 | Security audit, edge-case tests, coverage, static analysis, hardening | 13 |
| 10 | 11–12 | Deployment, production rehearsal, report, screenshots, viva and demo material | 14–18 |

### 4.1 Business rules implemented

**Attendance.** All thresholds come from System settings. The defaults are office start 09:30, 15 minutes' grace and 4.5 hours for a full day.
- A check-in after 09:45 is *Late*.
- A check-out with fewer than 4.5 hours worked is *Half day*.
- *Work from home* is never Late.
- A past weekday with no record counts as Absent in summaries.
- The attendance percentage is (full days + ½ × half days) ÷ (working days so far − leave days), capped at 100%.

**Leave.**
- Leave is counted in working days.
- Available balance = allocated − used − pending. Pending is subtracted at once, so requests cannot add up to more than the balance.
- Mid-year joiners get pro-rated allocations, rounded down to a half day.
- A request cannot overlap another request or a day with a check-in, and must stay within one calendar year.

**Payroll** (for one employee and month):
```
ratio            = employed working days ÷ working days in the month
basic, allowances and fixed deductions are each multiplied by ratio
unpaid deduction = (basic + allowances) ÷ working days × approved unpaid-leave days
net salary       = basic + total allowances + bonus − total deductions
```
- Each component is rounded to paise with ROUND_HALF_UP, and totals are sums of the rounded parts, so a payslip always adds up.
- Processing locks the figures and issues a numbered PDF payslip (`PS-2026-11-EMP0003`).
- Reopening needs a reason and withdraws the payslip. Paid payroll cannot be reopened.

### 4.2 Notable implementation details
- **IDs** come from a locked database sequence (`IdentifierSequence`). Two HR admins adding employees at the same time cannot get the same `EMP` number.
- **Transactions and row locks** (`select_for_update`) protect leave approval and payroll processing against double clicks and concurrent edits.
- **Reports** build one `Report` object that the HTML preview, the PDF builder and the Excel builder all render, so the three always agree. Excel cells are typed (numbers, dates) and text starting with `=` is stored as text to prevent formula injection.
- **Charts** read JSON from five DRF endpoints with one uniform shape. Months before attendance tracking began are shown as gaps, not zeros. Every chart has a "View as table" alternative, and the colours were checked for colour-blind safety.
- **Uploads** are checked for real image type (JPEG or PNG only, by content, not extension), size and pixel dimensions. They are then re-encoded and resized, which also strips hidden data.
- **Demo data:** `seed_demo_data` creates a fictional company (25 employees, 180 days of attendance, 6 months of payroll), with no real personal information.

### 4.3 Screenshots
See [16_screenshots.md](16_screenshots.md). It has 25 captures from the production-mode rehearsal, each with a suggested figure caption.

---

## Chapter 5: Testing and Results

Details: [13_phase9_testing_security.md](13_phase9_testing_security.md), plus the test-case tables in chapters 6–12.

### 5.1 Strategy
| Level | Tool | Purpose |
|---|---|---|
| Unit | Django `TestCase` | Services and selectors: formulas, rules, edge cases |
| Integration | Django test client | URL → view → service → template → database, per role |
| Security | Access matrix plus role sweeps | Every URL for anonymous users, employees, HR admins and super admins; refused requests must not change data |
| Performance | `assertNumQueries`-style checks | Query count stays flat as data grows (N+1 detection) |
| Browser | Playwright | Layout, JavaScript charts, downloads, phone view |
| Deployment | `scripts/smoke_test.py` | HTTPS, headers, static files, database, login on the running server |

Tests run against a frozen clock (11 March 2026, 10:00) so date rules give the same result every day.

### 5.2 Results
| Measure | Result |
|---|---|
| Automated tests | **521 passed, 0 failed** (MySQL/MariaDB and SQLite) |
| Coverage (statements and branches) | **95.4%** |
| URLs in the permission audit | 89 of 89 classified and tested per role |
| Unauthorised access found | None (two deliberately broken permissions were caught by the sweep in a mutation check) |
| Static analysis (ruff, bandit) | Clean |
| Dependency audit (pip-audit) | No known vulnerabilities; one advisory with no fix assessed as not applicable and documented |
| `check --deploy` | No issues (two deliberate HSTS choices silenced and explained) |
| Production smoke test | 16 / 16 checks passed |

### 5.3 Sample test cases
| ID | Test | Expected | Result |
|---|---|---|---|
| TC-AT03 | Check-in at 09:46 (start 09:30, 15 min grace) | Late | Pass |
| TC-AT11 | 09:00 to 13:15 (4.25 h) | Half day | Pass |
| TC-AT12 | Exactly 4.50 h worked | Not Half day | Pass |
| TC-L12 | Apply for 15 days with 12 available | Refused, numbers shown | Pass |
| TC-L09 | Leave overlapping a pending or approved request | Refused | Pass |
| TC-P22 | February 2026, basic 30,000, allowances 14,850, deductions 3,800, 2 unpaid-leave days | Deduction ₹4,485.00, net ₹36,565.00 | Pass |
| TC-P65 | New salary structure after payroll is processed | Processed figures unchanged | Pass |
| TC-P83 | Employee opens a colleague's payslip or payroll detail | 404 | Pass |
| TC-S04 | Employee GETs and POSTs every HR, super-admin and other-person URL | 403, 404 or 405; data unchanged | Pass |
| TC-S11 | POST without a CSRF token to every URL | 403; data unchanged | Pass |
| TC-S15 | GIF, TIFF, BMP or WEBP renamed `.png`; script renamed `.jpg`; 81-megapixel image | "Only JPG and PNG…", "not a valid image", "too large" | Pass |
| TC-A06 | Five wrong passwords, then the right one | "Too many failed attempts"; no session | Pass |
| TC-DP02 | Health check with the database down (Phase 10) | HTTP 503, `"database": "unavailable"` | Pass |

### 5.4 Defects found and fixed
The defects table in chapter 13 (§13.7) lists the bugs found by testing across the project. Phase 10's production rehearsal found three more (chapter 14, §14.6):
- a Chart.js source map missing from `collectstatic`
- logins failing when the cache table was missing
- a minus sign drawn as a box in the payslip PDF

All three were fixed, and the second has a regression test.

---

## Chapter 6: Deployment

Details: [14_deployment.md](14_deployment.md).

- **Production settings:**
  - `DEBUG` off
  - secrets and hosts from environment variables
  - HTTPS redirect, secure cookies, HSTS
  - WhiteNoise for compressed, cache-busted static files
  - a database cache, so the login lockout is shared by all workers
  - JSON-only APIs
- **Hosts:** PythonAnywhere (recommended, MySQL included) or Render (`render.yaml`, `scripts/build.sh`, external MySQL over TLS).
- **Health check:** `/health/` answers 200 only when the database answers.
- **Verification:** the deploy gate `check --deploy --fail-level WARNING`, then `scripts/smoke_test.py` against the public URL.
- **Operations:** daily `mysqldump` backups, an update procedure and a troubleshooting table.

Public URL: [https://yourname.pythonanywhere.com] (fill in after deploying)

---

## Chapter 7: Conclusion

The project met its objectives. HR records, attendance, leave and payroll now live in one MySQL database, and each rule is written once in a service and enforced the same way on every page, API, report and download. Employees can check their own attendance, leave and payslips without asking HR, and the permission audit shows they cannot see anyone else's. HR gets dashboards, charts and five exportable reports. Payroll is transparent: every payslip shows how the net figure was reached and does not change after it is issued.

Technically, the project showed the value of:
- separating business rules from views
- enforcing invariants in the database as well as in code
- treating security (ownership-scoped queries, protected files, lockout) as a design input
- testing every URL for every role rather than sampling

The production rehearsal before deployment found three issues that more than five hundred unit tests did not. That showed why running the real stack is worth the extra step.

**Learning outcomes:**
- Django ORM design, transactions and row locking
- the Django REST Framework
- PDF and Excel generation
- accessible chart design
- web security practice (OWASP Top 10)
- test automation and coverage analysis
- static analysis and production deployment

---

## Chapter 8: Future Scope

| Area | Enhancement |
|---|---|
| Payroll | Configurable statutory rules (PF, ESI, professional tax, TDS slabs) per state and year; arrears; reimbursements; bank transfer file export |
| Calendar | Public-holiday calendar and configurable work weeks; shift schedules |
| Attendance | Office-network or geo-fenced check-in; biometric integration; regularisation requests from employees |
| Leave | Carry-forward and encashment rules; half-day leave; manager (not only HR) approval levels |
| Files | Object storage (for example S3-compatible) for photos and payslips, so files survive on any host |
| Notifications | Email and push notifications; background jobs (Celery or RQ) for bulk payroll and report generation |
| Modules | Recruitment, onboarding checklists, appraisals, assets, exit interviews |
| Organisation | Multi-company support; department managers with their own team view |
| Security | Two-factor authentication; audit-log viewer; single sign-on |
| Clients | A full REST API with token authentication for a mobile app |
| Scale | Database-side attendance aggregation and caching for thousands of employees |

---

## References

1. Django Software Foundation. *Django 5.2 documentation*. https://docs.djangoproject.com/en/5.2/
2. Encode OSS. *Django REST Framework documentation*. https://www.django-rest-framework.org/
3. Oracle. *MySQL 8.0 Reference Manual*. https://dev.mysql.com/doc/refman/8.0/en/
4. Bootstrap team. *Bootstrap 5 documentation*. https://getbootstrap.com/docs/5.3/
5. Chart.js contributors. *Chart.js documentation*. https://www.chartjs.org/docs/latest/
6. ReportLab. *ReportLab PDF Library User Guide*. https://docs.reportlab.com/
7. OpenPyXL. *openpyxl documentation*. https://openpyxl.readthedocs.io/
8. Python Imaging Library (Pillow). *Pillow documentation*. https://pillow.readthedocs.io/
9. OWASP Foundation. *OWASP Top 10: 2021*. https://owasp.org/Top10/
10. WhiteNoise. *WhiteNoise documentation*. https://whitenoise.readthedocs.io/
11. W3C. *Web Content Accessibility Guidelines (WCAG) 2.1*. https://www.w3.org/TR/WCAG21/
12. PythonAnywhere. *Help pages: deploying Django, MySQL*. https://help.pythonanywhere.com/
13. Render. *Render documentation: Python and Django*. https://render.com/docs

## Annexures
- A: Requirements analysis (chapter 1)
- B: Architecture and diagrams (chapter 2)
- C: Database design and ER diagram (chapter 3)
- D: Test cases per module (chapters 8–13)
- E: Deployment guide (chapter 14)
- F: Screenshots (chapter 16)
