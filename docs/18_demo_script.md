# 18. Demo Script and Presentation Outline

Phase 10, roadmap week 12. This chapter has a timed live-demo script, a slide outline for the final presentation, and a plan for when something goes wrong on the day.

---

## 18.1 Before the demo (the day before)

- [ ] Deployed site opens over HTTPS; `python scripts/smoke_test.py https://<your-site>` shows 16/16
- [ ] Free-plan web app renewed (PythonAnywhere) or woken up a few minutes before (Render)
- [ ] Fresh demo data: `python manage.py seed_demo_data --force` on the server. It is fictional data only
- [ ] The same project running locally as a backup (`python manage.py runserver`) with the same demo data
- [ ] Three browser windows, signed in: a normal window as **HR** (`neha.hr`), a private window as **Employee** (`ananya.rao`), and a second browser as **Super Admin** (`admin`). All use the password `Demo@12345`
- [ ] Browser zoom at 110–125% so the audience can read it; bookmarks bar hidden; notifications muted
- [ ] Editor open on `payroll/services.py`, `attendance/services.py` and `tests/test_phase9_security.py`
- [ ] A terminal with the virtual environment active, in the project folder
- [ ] `docs/screenshots/` open in a folder window, as the last-resort fallback

## 18.2 Live demo script (about 12 minutes)

The demo follows one employee through a month: checking in, leave, payroll and payslip, and shows that she cannot see anyone else's data. Say the line in quotes and do the action under it.

### 1. Login and roles (1 min)
- Open the login page. "There are three roles, each with its own dashboard and menu."
- Show the Super Admin window: **System settings** (office start 09:30, 15 minutes' grace, 4.5 hours for a full day). "These values drive the attendance and payroll rules; nothing is hard-coded."

### 2. Employee checks in (1.5 min)
- Employee window, dashboard. "Ananya has not checked in yet today."
- Click **Check in**. The time appears with the status: *Present* up to 09:45, *Late* after that. "The rule is applied at check-in from the settings we just saw."
- Open **My Attendance**: monthly summary and percentage. "Approved leave doesn't count against her, and today isn't counted as absent while the day is still running."

### 3. HR sees it live (1 min)
- HR window: **Attendance** (Daily attendance). Ananya appears with her check-in time and status.
- Optional: click **Record** on someone else, choose Present, and type a remark. "HR corrections need a remark, and the employee sees it in her history."

### 4. Leave workflow (2.5 min)
- Employee: **My Leave → Apply for leave**. Choose Casual Leave for two working days next month and point at the available balance. Submit.
- "The balance already shows those days as pending, so she can't send several requests that together exceed it."
- Try once more with the same dates: an overlap error. "Overlapping requests are refused."
- HR: dashboard tile **Leave, n pending** → **Review** her request. Point at her balances and "Also on leave in Engineering". Click **Approve**.
- Employee: the bell shows a new notification, "Leave approved".

### 5. Payroll and payslip (3 min)
- HR: **Payroll**, choose December 2026, then **Run payroll**. "Drafts are created for everyone with a salary structure. Employees can't see drafts."
- Open Ananya's draft. Point at basic, allowances, deductions and net. Add a bonus of 5,000 and click **Save and recalculate**: the net rises by exactly 5,000.
- "Net = Basic + Allowances + Bonus − Deductions. Unpaid leave is deducted per working day. There are no statutory assumptions: HR enters PF and tax as fixed amounts."
- Click **Process and issue payslip**. "The figures are now locked and a numbered PDF payslip is issued. A later salary change won't alter it."
- Employee: notification "Payslip available", then **My Payslips → Download**. Open the PDF: earnings and deductions side by side, net in figures and words.

### 6. Security in one minute (1 min)
- In the employee window, type `/payroll/` in the address bar: **403**. "Employees can't open HR pages."
- Change the payslip URL's number to a colleague's payroll ID: **404**. "Other people's records aren't just hidden; their existence isn't revealed."
- "All 89 URLs are tested this way for every role, with GET and POST, and every refused request is checked to change nothing in the database."

### 7. Reports and dashboard (1.5 min)
- HR: **Reports → Monthly payroll**, November 2026: totals in Indian number format. Click **Excel**, open it: real numbers, frozen header, filters. Click **PDF**.
- HR dashboard: attendance rate and payroll cost charts. Switch to **Last 12 months**. Open **View as table**. "Every chart has a table view for accessibility. Months before tracking began are gaps, not zeros."

### 8. Close (30 s)
- Terminal: show the end of `./scripts/quality.sh` from earlier (or run `python manage.py test tests.test_phase9_security` live, which takes about 30 seconds). "521 tests, 95.4% coverage, lint, security lint, dependency audit and the deployment check all pass."
- "It is deployed at <your URL>, and the deployment guide, report and test documentation are in the `docs` folder."

## 18.3 If something goes wrong

| Problem | What to do |
|---|---|
| The hosted site is slow or down | Switch to the local copy (same data). Say: "The free host is asleep; here is the same build locally." |
| Wi-Fi fails | Local copy, which needs no internet: Chart.js and Bootstrap are bundled in the project, not loaded from a CDN |
| Check-in says she already checked in | Expected after a rehearsal. Show the message ("the second check-in is refused") and carry on |
| No pending leave to approve | Apply for one as the employee first, or pick any pending request on the HR dashboard |
| December payroll already run | Open the existing draft or processed payroll instead; or show **Reopen as draft** → edit → reprocess |
| A page shows an error | Don't debug live. Move to the next step and show the matching screenshot from `docs/screenshots/` |

## 18.4 Presentation outline (12–15 slides, about 10 minutes, then the demo)

| # | Slide | Content | Visual |
|---|---|---|---|
| 1 | Title | Project name, your name, roll number, guide, organisation, dates | Logo or the login screenshot |
| 2 | Problem | Manual HR: duplicate data, hand-counted attendance, wrong balances, unauditable salaries | Four icons, one line each |
| 3 | Objectives | The seven objectives (chapter 15, §1.3) | Numbered list |
| 4 | Users and roles | Super Admin, HR Admin, Employee, with what each can do | Three-column table |
| 5 | Technology stack | Django 5.2 LTS, MySQL, Bootstrap 5, Chart.js, DRF, ReportLab, OpenPyXL, Pillow | Logos |
| 6 | Architecture | Browser → URL → view → service and selector → models → MySQL; one app per module | The diagram from chapter 15, §3.1 |
| 7 | Database design | 15 tables; key constraints; payroll snapshot | ER diagram (chapter 3) |
| 8 | Attendance and leave rules | Late, Half day, WFH; balance = allocated − used − pending; overlap and clash checks | Rule table and the leave state diagram |
| 9 | Payroll | The formula, the TC-P22 worked example (₹36,565.00), Draft → Processed → Paid | Payslip screenshot |
| 10 | Dashboards and reports | Three dashboards, five reports, PDF and Excel | HR dashboard screenshot |
| 11 | Security | Role decorators, ownership-scoped queries (404), protected files, hashing, lockout, CSRF, HTTPS; OWASP coverage | Access-control diagram or the 403 screenshot |
| 12 | Testing | 521 tests, 95.4% coverage, 89-URL access matrix, query-count tests, quality gates; bugs found | Results table (chapter 15, §5.2) |
| 13 | Deployment | Production settings, PythonAnywhere or Render, health check, smoke test 16/16 | Deployment flow: push → build → check → live |
| 14 | Live demo | (switch to the browser) | — |
| 15 | Conclusion and future scope | Objectives met; statutory payroll rules, holidays, object storage, 2FA, mobile API | Two columns |
| 16 | Thank you and questions | Public URL, GitHub link | QR code of the URL (optional) |

**Timing tips:**
- Spend no more than a minute per slide.
- Keep the demo to its 12 minutes.
- Leave at least 5 minutes for questions.
- Rehearse once with a timer, using the fallback plan.

## 18.5 Likely follow-up questions during the demo

The full list is in [17_viva_questions.md](17_viva_questions.md). The ones examiners most often ask while watching:
- "What if two HR admins approve the same request?" (Q54)
- "Why 404 and not 403?" (Q58)
- "Where is the net-salary formula in the code?" Open `payroll/services.py` (Q22)
- "Show me a test." Open `tests/test_phase9_security.py`, the access matrix (Q28)
- "How are passwords stored?" (Q29)
