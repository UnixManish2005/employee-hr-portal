# Employee Management & HR Portal

A web-based HR management system built with **Python, Django and MySQL**. It covers employee records, departments, attendance, leave, payroll with PDF payslips, reports, dashboards and notifications, for three roles: Super Admin, HR Administrator and Employee.

> MCA internship project · 12-week plan · **Current status: Phase 10 complete, all phases done** (every module built; security audit; 521 tests at 95.4% coverage; production rehearsal passed; deployment guide, project report, screenshots, viva questions and demo script written)

## Features

| Module | Highlights |
|---|---|
| Authentication | Login, logout, password reset and change, first-login password change, three roles |
| Employees | Auto-generated IDs (`EMP0001`), profiles with photos, search, filters, soft deactivation |
| Departments | Departments, designations, headcounts, safe delete |
| Attendance | Check-in and out, automatic Late and Half Day, WFH, one record per day, HR corrections |
| Leave | CL, SL, EL and UL types, balances, overlap and balance validation, approval workflow |
| Payroll | Configurable salary structures, Net = Basic + Allowances + Bonus − Deductions, PDF payslips |
| Reports | Directory, department, attendance, leave and payroll reports in PDF and Excel |
| Dashboards | Role-specific dashboards with Chart.js charts |
| Notifications | Leave, attendance and payroll events; HR announcements |

## Tech Stack

Python 3.12+ · Django 5.2 LTS · Django REST Framework · MySQL 8 · Bootstrap 5 · Chart.js · ReportLab · OpenPyXL · Pillow

## Quick Start

Full instructions: [docs/04_environment_setup.md](docs/04_environment_setup.md)

```bash
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env          # then set DJANGO_SECRET_KEY and DB_PASSWORD
python manage.py migrate
python manage.py createsuperuser
python manage.py seed_demo_data   # optional: fictional demo company (password Demo@12345)
python manage.py runserver    # then open http://127.0.0.1:8000/
```

Run the tests:
```bash
python manage.py test tests
```

Run every quality gate (lint, security lint, dependency audit, migrations, tests with coverage, production settings check):
```bash
pip install -r requirements-dev.txt
./scripts/quality.sh
```

## Documentation

| # | Document |
|---|---|
| 1 | [Requirements analysis](docs/01_requirements_analysis.md): synopsis, abstract, problem statement, objectives, existing and proposed system, functional and non-functional requirements, software and hardware |
| 2 | [System architecture](docs/02_system_architecture.md): layers, modules, roles, permission matrix, workflows, use-case diagram, DFD levels 0 and 1, folder structure |
| 3 | [Database design](docs/03_database_design.md): ER diagram, table specifications, constraints, indexes, normalisation |
| 4 | [Environment setup](docs/04_environment_setup.md): step-by-step setup, MySQL, Git, troubleshooting |
| 5 | [Development roadmap](docs/05_development_roadmap.md): 12-week plan and delivery phases |
| 6 | [Phase 2: authentication and access control](docs/06_phase2_authentication.md): what was built, URL map, design notes, test cases |
| 7 | [Phase 3: departments and employees](docs/07_phase3_employees_departments.md): what was built, design decisions, URL map, test cases |
| 8 | [Phase 4: attendance](docs/08_phase4_attendance.md): rules, design decisions, URL map, test cases |
| 9 | [Phase 5: leave management](docs/09_phase5_leave.md): rules, workflow, design decisions, URL map, test cases |
| 10 | [Phase 6: payroll and payslips](docs/10_phase6_payroll.md): calculation, life cycle, design decisions, URL map, test cases |
| 11 | [Phase 7: notifications and reports](docs/11_phase7_notifications_reports.md): events, announcements, the five reports, design decisions, URL map, test cases |
| 12 | [Phase 8: dashboard analytics](docs/12_phase8_dashboard_analytics.md): chart APIs, calculations, chart design, URL map, test cases |
| 13 | [Phase 9: testing and security](docs/13_phase9_testing_security.md): test strategy, coverage, permission audit, OWASP checklist, bugs found, how to run the quality gates |
| 14 | [Deployment guide](docs/14_deployment.md): PythonAnywhere (recommended) and Render, environment variables, production rehearsal, checklist, backups, troubleshooting |
| 15 | [Project report](docs/15_project_report.md): abstract, introduction, requirements, design, implementation, testing and results, deployment, conclusion, future scope, references |
| 16 | [Screenshots](docs/16_screenshots.md): 25 captioned screenshots (in `docs/screenshots/`) and a checklist for retaking them |
| 17 | [Viva questions](docs/17_viva_questions.md): 60 project-specific questions with answers |
| 18 | [Demo script](docs/18_demo_script.md): timed live demo, fallback plan, presentation outline |

## Deployment

Full guide: [docs/14_deployment.md](docs/14_deployment.md). In short, on the server:

```bash
export DJANGO_SETTINGS_MODULE=config.settings.production   # plus the variables in .env.example
./scripts/build.sh            # install, collectstatic, migrate, createcachetable, check --deploy
python manage.py createsuperuser
```

Then check the live site:

```bash
python scripts/smoke_test.py https://your-site.example.com
```

PythonAnywhere is recommended because MySQL is included. Render works with `render.yaml` and an external MySQL database.

## Project Structure

```
config/            settings (base / development / production), urls, wsgi, asgi
core/              shared base models, access-control helpers
accounts/          custom User model with roles, authentication
employees/  departments/  attendance/  leave_management/
payroll/  notifications/  reports/  dashboard/
templates/  static/  media/  tests/  docs/
scripts/           quality.sh (all quality gates), build.sh (production build), smoke_test.py (checks a deployed site)
render.yaml        Render deployment blueprint
```

## Security Notes

- Secrets and database credentials come from environment variables (`.env` is git-ignored).
- Passwords are hashed with Django's PBKDF2; CSRF protection is on for all forms.
- Role checks on every view (not just hidden links); login lockout after 5 failed attempts.
- Uploaded images are checked by content, re-encoded, and served only after a permission check (no public `/media/`).
- Production settings enforce HTTPS, secure cookies and HSTS.
- All sample data is fictional.
