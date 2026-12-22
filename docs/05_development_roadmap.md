# 5. Development Roadmap

## 5.1 Twelve-Week Internship Plan

| Week | Focus | Deliverables | Done when |
|---|---|---|---|
| **Month 1: Planning and core development** | | | |
| 1 | Requirements and design | Synopsis, requirements, architecture, use-case diagram, DFD, ER diagram, schema (docs 01–03) | Documents reviewed by your guide ✅ |
| 2 | Environment, setup and authentication | Django project, MySQL connection, custom User; login, logout, password reset and change pages; base layout ✅ | Users log in and out; reset email appears in the console |
| 3 | Employees and departments | Department and Designation CRUD; Employee CRUD with ID generation, photo upload, search and pagination ✅ | HR adds an employee who can then log in |
| 4 | Roles, profile, first dashboard | Role decorators and mixins, role-filtered sidebar, 403 page, HR admin management, system settings, basic dashboards ✅; own-profile editing (with Phase 3) | An employee gets 403 on every HR URL |
| **Month 2: Business modules** | | | |
| 5 | Attendance | Check-in and out, Late and Half Day rules, history, monthly summary, HR monitoring and corrections ✅ | No duplicate check-in is possible |
| 6 | Leave | Leave types, balances, apply, cancel, approve, reject; overlap and balance validation ✅ | Overlapping or over-balance requests are rejected |
| 7 | Payroll | Salary structures, monthly payroll run, payroll history ✅ | Net salary matches the formula in tests |
| 8 | Payslips, reports, notifications | ReportLab payslip PDF, 5 reports in PDF and Excel with filters, notification centre, announcements ✅ | Employee downloads only their own payslip |
| **Month 3: Integration and finalisation** | | | |
| 9 | Analytics and UI polish | Chart.js charts using DRF endpoints, responsive layout review, demo-data command | Dashboards show live charts on a phone and a desktop ✅ |
| 10 | Testing and security | Full unit and integration test suite, coverage report, `check --deploy`, permission audit, bug fixes | All tests pass on MySQL ✅ |
| 11 | Deployment | Production settings, hosted MySQL, static and media files, environment variables on the host, smoke test | Production rehearsal passes the smoke test (16/16) ✅; public URL after following docs/14 on your host account |
| 12 | Documentation and viva | Testing documentation, screenshots, results, conclusion, future scope, internship report, presentation, demo script | Report and slides ready ✅ |

## 5.2 Implementation Phases (how the code will be delivered)

Each phase finishes with passing migrations, tests and a manual check before the next one starts.

| Phase | Content | Weeks |
|---|---|---|
| **1** ✅ | Architecture, requirements, database design, environment setup, project skeleton, custom User model | 1–2 |
| **2** ✅ | `core` (role decorators, mixins, validators, SystemSetting, first-login middleware), `accounts` (all auth views and templates), base layout (sidebar, top bar, theme CSS), error pages | 2, 4 |
| **3** ✅ | `departments` and `employees`: models, services, forms, views, templates, admin, tests; `seed_demo_data` command with fictional data | 3–4 |
| **4** ✅ | `attendance` module plus tests; attendance on dashboards; demo attendance history | 5 |
| **5** ✅ | `leave_management` module plus tests; leave in attendance summaries and dashboards; demo leave data | 6 |
| **6** ✅ | `payroll`: salary structures, payroll run, PDF payslips, plus tests; payroll on dashboards; demo payroll history | 7–8 |
| **7** ✅ | `notifications` and `reports` (PDF and Excel) plus tests; notification hooks in leave, attendance, payroll and onboarding; demo announcements | 8 |
| **8** ✅ | `dashboard`: DRF chart APIs (`/api/`), Chart.js trend, payroll and department charts on the three role dashboards, table views, plus tests | 9 |
| **9** ✅ | Permission audit (access matrix and role sweeps), security tests, coverage 95.4%, ruff/bandit/pip-audit, `check --deploy` gate, hardening, testing documentation | 10 |
| **10** ✅ | Deployment guide (Render or PythonAnywhere), production rehearsal, health check and smoke test, final report chapters, screenshots, viva questions, demo script | 11–12 |

## 5.3 Sample Data Plan

A management command (`python manage.py seed_demo_data`, built in Phase 3 and extended in each later phase) will create **fictional** data only:

- 1 Super Admin, 2 HR Administrators, about 25 employees with made-up names and `@example.com` email addresses
- 5 departments (Engineering, Human Resources, Finance, Sales & Marketing, Operations), each with 3–4 designations
- 4 leave types (CL 12, SL 10, EL 15, UL 0 days a year) and balances for every employee
- 180 days of attendance with a realistic mix of statuses (60 until Phase 8)
- Leave requests in every status
- Salary structures and three months of processed payroll

No real personal information is used anywhere in the project.
