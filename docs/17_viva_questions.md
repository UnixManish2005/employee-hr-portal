# 17. Viva Questions and Answers

These questions are specific to this project, grouped from easy to hard. Answer in your own words; each answer names the file or chapter to show if the examiner asks for proof. Practise opening those files quickly.

---

## A. Project overview

**1. What does your project do, in one minute?**
It is a web portal for a company's HR work. HR keeps employee, department and designation records; employees check in and out; leave goes through an approval workflow with balances; HR runs monthly payroll and employees download PDF payslips. There are notifications, five PDF and Excel reports, and a dashboard with charts for each role. There are three roles (Super Admin, HR Admin and Employee), and employees can only ever see their own records.

**2. Why did you choose this project?**
Small companies still do HR in spreadsheets: duplicate data, hand-calculated attendance, wrong leave balances and salary figures nobody can audit. The problem is real, and it exercises everything an MCA should show: database design, business rules, security, reports, an API, testing and deployment.

**3. Who are the users and what can each do?**
- *Super Admin:* everything HR can do, plus managing HR admins, system settings, and HR admins' own leave and attendance.
- *HR Admin:* employees, departments, attendance corrections, leave decisions, payroll, reports and announcements, but not their own leave, attendance or salary.
- *Employee:* check in and out, apply for leave, view their own attendance, leave, payslips and notifications, and edit their own contact details.

The permission matrix is in chapter 2, §2.4.

**4. What is the technology stack and why?**
- **Django 5.2 LTS:** ORM, authentication, CSRF protection, forms and admin built in, with long-term security support.
- **MySQL:** a reliable relational database with transactions and row locks; offered by common hosts.
- **Bootstrap 5:** a responsive layout without a front-end build step.
- **Chart.js:** light, accessible charts.
- **ReportLab** for PDFs, **OpenPyXL** for Excel, **Pillow** for images, **DRF** for the chart APIs.

**5. What is new or better compared with existing HR software?**
It is not meant to replace commercial HRMS products. Its strengths are transparency and correctness for a small firm:
- every payslip shows how the net figure was computed and never changes after it is issued
- rules HR can configure
- strict per-employee data isolation
- free to host

---

## B. Architecture and design

**6. Explain Django's MVT pattern in your project.**
- The **Model** defines tables (for example `Attendance`).
- The **View** handles the request: it checks the role, validates the form and calls a service.
- The **Template** renders HTML with Bootstrap.
- Django itself acts as the controller through the URLconf.

**7. What is the service layer and why did you add it?**
The service layer is plain Python functions that hold the business rules (`attendance/services.py`, `payroll/services.py` and so on). Views, APIs, reports and the seed command all call the same functions, so a rule like the net-salary formula exists exactly once. It is tested directly without HTTP, and it is where transactions and locks live.

**8. What is a selector?**
A read-only query function, for example `dashboard/selectors.py: attendance_rate_trend`. It builds an efficient query (`select_related`, aggregates) for a page or chart, so views don't write queries themselves and the number of queries is controlled.

**9. Why one Django app per module?**
Each app (accounts, employees, attendance, leave_management, payroll and the rest) has its own models, URLs, templates and services. Dependencies point one way: payroll reads leave, leave reads attendance. This keeps the code findable and each module testable alone. See chapter 2, §2.2.

**10. Explain your database design. How many tables?**
There are 15 tables from 16 models (one is an abstract timestamp base):
- the custom `User`
- `SystemSetting` and `IdentifierSequence`
- `Department` and `Designation`
- `Employee`
- `Attendance`
- `LeaveType`, `LeaveBalance` and `LeaveApplication`
- `SalaryStructure`, `Payroll` and `Payslip`
- `Announcement` and `Notification`

Show the ER diagram in chapter 3.

**11. Why is `Employee` separate from `User`?**
`User` is the login identity (username, password, role). `Employee` is the HR record (ID, department, designation, joining date, salary history). A Super Admin can exist without an employee record, and authentication stays standard Django. They are linked one-to-one, with `on_delete=PROTECT`.

**12. Is your database normalised?**
Yes, to 3NF: department names live only in `Department`, designations reference their department, leave types are a table rather than text, and so on. The deliberate exception is `Payroll`, which copies every amount (basic, each allowance, each deduction). That is a **snapshot**, so a later salary change cannot alter a payslip already issued. It is historical data, not redundancy.

**13. Which constraints are enforced in the database, not just in code?**
- one attendance row per employee per day
- one payroll per employee per month
- one leave balance per employee, type and year
- `used ≤ allocated`
- an end date not before the start date
- unique employee IDs and department codes
- `PROTECT` on foreign keys, so a department in use cannot be deleted

Code can have bugs; constraints are the last line of defence.

**14. Why use `DecimalField` for money?**
Floats are binary and cannot represent 0.10 exactly, so sums drift by fractions of a paisa. Decimal is exact. Each component is rounded with ROUND_HALF_UP and totals are sums of the rounded parts, so the payslip always adds up.

**15. How are employee IDs like `EMP0007` generated? What if two HR admins add someone at the same moment?**
From `IdentifierSequence`, a table holding the last number used. `next_value` reads the row with `select_for_update()` inside a transaction, so the second request waits for the first to commit and gets the next number. Counting existing employees would break if two saves ran together or a record were deleted. See `core/models.py`.

---

## C. Business rules

**16. How is attendance status decided?**
The rules come from System settings (defaults: start 09:30, grace 15 minutes, 4.5 hours for a full day):
- check-in by 09:45 is Present; after that, Late
- "work from home" is never Late
- at check-out, fewer than 4.5 hours turns the day into Half day

HR can override any record with a required remark, and the employee sees it. See chapter 8, §8.2.

**17. How is the attendance percentage calculated?**
(full days + ½ × half days) ÷ (working days so far − approved leave days − today if not checked in yet), capped at 100%. Leave is not counted against the employee, and today does not count as absent while the day is still running.

**18. How are leave days counted?**
In working days (Monday to Friday). A Friday-to-Monday request is 2 days. A weekend-only request is refused.

**19. How do you stop an employee from submitting several requests that together exceed the balance?**
Available = allocated − used − **pending**. A pending request reserves its days immediately. On approval the balance is checked again under a row lock (TC-L23), because HR might have reduced the allocation in the meantime.

**20. What about someone who joins mid-year?**
Allocations are pro-rated by month: a month counts if they joined on or before the 15th. The result is rounded down to a half day. Example: joining 20 July with 12 days a year gives 5 months, so 5.0 days.

**21. Can leave and attendance conflict?**
No. Leave cannot cover a day with a check-in, an employee cannot check in on an approved leave day, and HR cannot mark Present on a leave day without revoking the leave. This matters because payroll trusts that a day is never both worked and on leave.

**22. Explain the payroll calculation.**
For one month:
```
ratio            = employed working days ÷ working days in the month
basic, each allowance and each fixed deduction are multiplied by ratio
unpaid deduction = (basic + allowances) ÷ working days × approved unpaid-leave days
net salary       = basic + total allowances + bonus − total deductions
```
Worked example (TC-P22): February 2026 has 20 working days. Basic is 30,000, allowances 14,850, PF and other deductions 3,800, plus 2 unpaid days:
- the unpaid deduction is 44,850 ÷ 20 × 2 = 4,485
- net = 30,000 + 14,850 − 8,285 = **₹36,565.00**

**23. Do you calculate PF and income tax?**
No, deliberately. Statutory rules differ by state, company size and year, and the specification says not to assume they apply everywhere. HR enters PF, tax and other deductions as fixed monthly amounts in the salary structure. Configurable statutory rules are listed as future scope.

**24. What is the payroll life cycle?**
Draft → Processed → Paid.
- A draft is recalculated on every save and is invisible to the employee.
- Processing recalculates once more, locks the figures and issues a numbered PDF payslip.
- HR can reopen a processed payroll with a reason; the payslip is withdrawn and the same number is reused on reprocessing.
- Paid payroll cannot be reopened.

**25. If an employee's salary is raised, what happens to old payslips?**
Nothing. A new `SalaryStructure` with a later `effective_from` is added; old structures used by issued payroll cannot be edited. The issued payroll row keeps its snapshot (TC-P65).

**26. Which salary structure applies if a raise starts on the 15th?**
The latest active structure effective on or before the last day of the month, so the raise applies to the whole month. This keeps one structure per payroll and matches how most small firms handle mid-month revisions.

---

## D. Security

**27. How do you make sure an employee sees only their own data?**
In two layers:
- Role decorators (`hr_required`, `super_admin_required`) return 403 on HR pages.
- On shared pages, objects are fetched through a queryset filtered to the logged-in user's employee record. For someone else's payslip the lookup finds nothing, so the answer is 404, which does not even reveal that the record exists.

Files (photos, payslips) are served through views with the same checks, never from a public `/media/` URL.

**28. How did you prove there is no unauthorised access?**
`tests/test_phase9_security.py` has an access matrix: every one of the 89 URLs is classified (public, login, own, HR, super admin). One test fails if a new URL is not classified. Sweeps then request every URL as every role with GET and POST and check the status code and that the **database is unchanged**. As a mutation check, I removed one decorator and one ownership filter, and the sweep caught both.

**29. How are passwords stored?**
Never in plain text. Django hashes them with PBKDF2-SHA256, using a random salt and a high iteration count. Four validators reject short, common, numeric-only or username-like passwords. New accounts get a one-time temporary password and must change it at first login.

**30. What happens with repeated wrong passwords?**
After 5 failures for the same username and IP, login is refused for 15 minutes, even with the right password. The counter lives in the cache, keyed by a SHA-256 hash of username and IP, so it works across Gunicorn workers (database cache in production). In Phase 10 I made it fail open with a logged error if the cache is unreachable, so a missing cache table cannot lock the whole company out.

**31. What is CSRF and how is it handled?**
Cross-site request forgery: another website makes the logged-in user's browser submit a form to our site. Django's middleware requires a secret token in every POST, and every form includes `{% csrf_token %}`. The chart APIs are read-only GETs. A test POSTs to every URL without the token and expects 403 with nothing changed.

**32. And XSS? SQL injection?**
- **XSS:** Django templates escape output by default. A test puts `<script>` in a leave reason and checks four pages show it escaped.
- **SQL injection:** all queries use the ORM, which parameterises values; there is no raw SQL built from input.
- **Excel formula injection:** text starting with `=` is written as a text cell.

**33. How are uploads secured?**
- The image is opened with Pillow restricted to JPEG and PNG by **content**, not by extension: a GIF renamed `.jpg` is refused.
- There is a size limit and a pixel limit (against decompression bombs).
- The image is re-encoded and resized to at most 512 px, which also strips hidden data.
- Uploads are served only through a permission-checked view.

**34. Where are secrets kept?**
In environment variables, loaded from a `.env` file that is git-ignored; `.env.example` lists the names with no values. Production refuses to start without `DJANGO_SECRET_KEY`.

**35. What production security settings did you use?**
- `DEBUG=False`
- `ALLOWED_HOSTS`
- HTTPS redirect, HSTS
- secure, HttpOnly and SameSite cookies
- sessions that end at browser close or after 8 hours
- `X-Frame-Options: DENY`, `nosniff`, a same-origin referrer policy

`check --deploy --fail-level WARNING` is a gate in `scripts/quality.sh`.

**36. Which OWASP Top 10 items did you address?**
All ten are covered in the table in chapter 13, §13.5. The main ones:
- A01 Broken Access Control: the access matrix
- A02 Cryptographic Failures: hashing, HTTPS
- A03 Injection: ORM, escaping
- A05 Security Misconfiguration: the deploy check
- A06 Vulnerable Components: pip-audit
- A07 Authentication Failures: lockout, validators

---

## E. Reports, dashboard and API

**37. How do the screen, PDF and Excel versions of a report stay identical?**
Each report function returns one `Report` object (title, filters, typed columns, rows, totals). The HTML preview, `to_pdf` and `to_xlsx` all render that same object.

**38. Why is there no ₹ sign in PDFs?**
ReportLab's built-in fonts have no rupee glyph and would draw a box. The headers say "(INR)" instead; HTML pages use ₹. For the same reason the payslip formula uses a plain hyphen for minus.

**39. What REST APIs did you build and why DRF?**
There are five read-only endpoints under `/api/`:
- for HR and Super Admin: attendance trend, payroll trend, department headcount
- for employees: their own attendance trend and pay history

They all return one JSON shape `{title, unit, labels, series, note}`, so one JavaScript function draws every chart. DRF gives permission classes, query validation (months 3–12) and serializers.

**40. How do you handle months before attendance tracking began?**
They are returned as `null` and drawn as gaps, with a note. Showing 0% would wrongly suggest nobody came to work.

**41. Are the charts accessible?**
- Every chart has a "View as table" alternative.
- The colours were checked with a colour-blindness validator.
- Text uses text colours, not series colours.
- There is no dual axis.
- Months are labelled without rotation.

---

## F. Testing

**42. How many tests, and what kinds?**
521 automated tests: unit (services), integration (views via the test client), security sweeps and query-count checks. Coverage is 95.4% of statements and branches. Browser checks were done with Playwright, and the deployed site is checked with `scripts/smoke_test.py`. See chapter 13.

**43. Dates change every day; how do your tests stay stable?**
Tests freeze the clock at 11 March 2026, 10:00 (`tests/helpers.py: frozen()`), so "today", Late and month calculations give the same result every run.

**44. What is a query-count test?**
A test that measures the number of SQL queries a page runs with 3 employees and then with 12. If the count grows with the rows, the page has an N+1 problem (one extra query per row). Six busy pages are tested; the allowed growth is at most 2 queries.

**45. Name a real bug your tests or checks found.**
Examples:
- A security review found that the login lockout counter was kept in each Gunicorn worker's own memory, so an attacker could get extra attempts by hitting different workers. Production now uses a shared database cache (Phase 9).
- Comparing chart data with the attendance module showed a day on approved leave being subtracted twice from the attendance percentage (Phase 8).
- The production rehearsal found `collectstatic` failing on a missing Chart.js source map, and logins failing when the cache table was missing (Phase 10).

**46. What is coverage and is 95% enough?**
Coverage is the percentage of statements and branches executed by tests. It shows what is *untested*, not that tested code is correct. That is why the important rules also have value-checking tests (exact net salary, exact status). The remaining 5% is mostly defensive branches and error paths that are hard to trigger.

**47. What does `scripts/quality.sh` do?**
It runs six gates and stops at the first failure:
1. ruff (lint)
2. bandit (security lint)
3. pip-audit (known vulnerabilities in dependencies)
4. `makemigrations --check` (models and migrations agree)
5. the tests with coverage and a 90% floor
6. `check --deploy` with production settings

---

## G. Deployment

**48. Where and how did you deploy?**
On PythonAnywhere (MySQL included) or on Render with an external MySQL. The steps are:
- production settings from environment variables
- `collectstatic` (WhiteNoise serves compressed, hashed static files)
- `migrate`
- `createcachetable`
- `check --deploy`
- then a smoke test against the public URL

See chapter 14.

**49. What is WSGI and what is Gunicorn?**
WSGI is the standard interface between a Python web application and a web server. `config/wsgi.py` exposes the Django application. Gunicorn is a WSGI server that runs several worker processes. PythonAnywhere uses its own WSGI server, and you point it at the same application.

**50. Why WhiteNoise?**
With `DEBUG=False` Django does not serve static files. WhiteNoise serves them from the application itself, compressed (gzip and Brotli), with hashed file names so browsers can cache them for a year. It needs no separate web-server configuration.

**51. Why is `/media/` not mapped publicly on the server?**
It holds employee photos and payslips. A public mapping would bypass the permission checks and let anyone with a URL download a payslip.

**52. What does `/health/` do?**
It runs `SELECT 1` and returns 200 `{"status": "ok", "database": "ok"}`, or 503 if the database does not answer. Render uses it to decide whether a new deploy is healthy.

**53. How would you back up the data?**
A daily `mysqldump --single-transaction`, gzipped, keeping seven days, plus an archive of the `media/` folder. Restore by piping the dump into `mysql`. See chapter 14, §14.9.

---

## H. Hard and "what if" questions

**54. What if two HR admins approve the same leave request at the same time?**
`approve` locks the application row with `select_for_update()` inside a transaction and checks the status is still Pending. The second request waits, then sees it is already Approved and is refused. Balances cannot be deducted twice.

**55. What if HR processes payroll and then finds a mistake?**
They reopen it with a reason. It goes back to Draft, the payslip is withdrawn (the PDF file is deleted only after the transaction commits), they fix it and process again. The payslip number stays the same. Paid payroll cannot be reopened; the fix goes into next month.

**56. How would the system handle 5,000 employees?**
Most pages are paginated and use a fixed number of queries. The daily attendance view and the monthly attendance report build rows in Python, which is fine for hundreds but should move to database-side aggregation for thousands. Bulk payroll and report generation should move to background jobs (Celery or RQ), and photos to object storage.

**57. Why not use Django signals for notifications?**
Services call `notify()` explicitly in the same transaction as the change. That is easier to read and test, and a notification never exists for a change that was rolled back. Signals would hide the side effect away from the code that causes it.

**58. Why does someone else's payslip give 404 rather than 403?**
A 403 confirms that the record exists. With 404, a curious employee cannot probe which payroll IDs belong to whom. HR-only pages give 403, because their existence is not secret.

**59. Why weekends only and no public holidays?**
Holidays differ by state and company, so a hard-coded list would be wrong for most users. Working days are defined once in `core/workdays.py`, so a holiday calendar can be added in one place later (future scope).

**60. What would you do differently?**
- Plan object storage for uploads from the start, since free hosts have temporary disks.
- Run a production rehearsal earlier, because it found issues that unit tests could not.
- Add a holiday calendar and manager-level approvals sooner, as real companies need both.
