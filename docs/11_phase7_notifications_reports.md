# 11. Phase 7: Notifications and Reports

**Covers:** Module 8 (Reports, FR-8.1 to FR-8.3) and Module 9 (Notifications, FR-9.1 to FR-9.6).
**Week:** 8 of the internship plan.

## 11.1 What Was Built

| Feature | Requirement | Where |
|---|---|---|
| HR is notified when an employee applies for leave | FR-9.1 | `leave_management.services.apply_for_leave` |
| Employee is notified when leave is approved, rejected, revoked or recorded by HR | FR-9.2 | `_notify_employee` |
| Employee is notified when HR records or corrects their attendance | FR-9.3 | `attendance.services.hr_record_attendance` |
| Employee is notified when a payslip is issued, withdrawn or the salary is paid | FR-9.4 | `payroll.services` |
| Welcome notification when an employee is onboarded | §2.5.1 | `employees.services.onboard_employee` |
| Announcements to all employees or one department, with a sent history | FR-9.5 | `/notifications/announcements/` |
| Unread count on the bell; dropdown with the latest five; mark one or all as read; own notifications only | FR-9.6 | top bar, `/notifications/` |
| Five reports: employee directory, department-wise summary, monthly attendance, leave, monthly payroll | FR-8.1 | `/reports/` |
| Filters: department everywhere; month, date range, status, leave type, employment type where relevant | FR-8.2 | `reports/forms.py` |
| Every report as an on-screen preview, PDF (ReportLab) and Excel (OpenPyXL) | FR-8.3 | `reports/builders.py` |
| Demo data: two announcements (company-wide and Engineering) | §5.3 | `seed_demo_data` |

## 11.2 Notifications

**Which events notify whom.**

| Event | Recipient | Title | Opens |
|---|---|---|---|
| Leave applied | Active HR administrators except the applicant; super admins if no HR administrator is left | "Leave request from …" | the request |
| Leave approved / rejected / revoked | The employee (HR remarks included) | "Leave approved" … | the request |
| HR records leave for someone | The employee | "Leave recorded" | the request |
| HR records / corrects attendance | The employee | "Attendance recorded by HR" / "corrected" | My Attendance for that month |
| Payroll processed | The employee | "Payslip available" (with net pay) | the payslip page |
| Processed payroll reopened | The employee | "Payslip withdrawn" | My Payslips |
| Payroll marked paid | The employee | "Salary paid" | the payslip page |
| Employee onboarded | The new employee | "Welcome to the HR portal" | the dashboard |
| Announcement | Current employees (all, or one department), not the sender | the announcement title | — |

Nothing is sent when an employee cancels their own request, or for payroll drafts (employees cannot see drafts).

**Rules.**
1. **Saved with the action.** `notify()` runs inside the transaction of the action it describes. If the action fails, for example a rejection without remarks, no notification is left behind.
2. **One row per recipient**, as designed in §3.3.12. Read tracking stays a simple flag. An announcement also keeps an `Announcement` row recording what was sent, to whom (`audience_label`, `recipient_count`) and by whom, so HR can see a sent history.
3. **Only active users** receive notifications. A former employee's login is disabled, so they are skipped.
4. **Internal links only.** Links must start with a single `/`. This is checked in `clean_link()`, by a database check constraint, and again with `url_has_allowed_host_and_scheme` before redirecting. A notification can never send someone to another site.
5. **Own notifications only.** Every view filters by `recipient=request.user`. Someone else's notification ID gives **404**.
6. **One-way dependency.** Other apps call `notifications.services.notify()`. The notifications app imports none of them at module level, so there are no circular imports (§2.2).
7. **Cheap top bar.** The unread count is one indexed `COUNT` query on (`recipient`, `is_read`, `created_at`). The five latest notifications load lazily, only when the page renders the dropdown.

**Opening a notification** (`/notifications/<id>/open/`) marks it read and follows its link. This is a GET because it only changes the user's own read flag, which is harmless to repeat. Mark read and mark all read are POST forms with CSRF protection.

## 11.3 Reports

| Report | Filters | Columns | Summary / totals |
|---|---|---|---|
| Employee directory | department, current / former / everyone, employment type | ID, name, department, designation, type, joined, work email, phone, manager, status (+ last day for former) | count by type |
| Department-wise summary | department, joiners/leavers period | department, code, head, designations, current staff, on notice, joined, left, average tenure | totals |
| Monthly attendance | month (not future), department | working days, present, late, WFH, half day, absent, on leave, hours, attendance % | totals, average % |
| Leave | period, department, leave type, status | employee, type, from, to, days, status, applied, reviewed by, reason | count by status, approved days by type, total days |
| Monthly payroll | month, department, status | paid days, basic, allowances, bonus, gross, deductions, net, status, paid on | money totals, count by status, net payout |

**Design.**
1. **One report object, three outputs.** Each report function returns a `Report` (title, filters, typed columns, rows, totals). `to_pdf` and `to_xlsx` render that same object, and so does the HTML preview. The screen, the PDF and the spreadsheet therefore always show the same figures.
2. **Reports reuse module rules.** The attendance report calls `attendance.services.monthly_summary` for each employee, so its percentages match the attendance pages exactly. The payroll report reads the stored payroll snapshot.
3. **Typed columns.**
   - Excel gets real numbers and dates, so HR can sort, filter and add up columns. Money uses `#,##0.00`.
   - The header row is frozen and has an auto-filter, and the sheet is set up for landscape printing.
   - The PDF switches to landscape A4 for wide reports, repeats the header row on every page, and prints "Generated … by …" and the page number in the footer.
4. **No formula injection.** Text such as a leave reason starting with `=` is written as a text cell (`data_type = "s"`), so Excel never runs it as a formula.
5. **Privacy.** The directory shows only work details, never home address, date of birth or salary. Downloads are sent with `Cache-Control: private, no-store`. Reports are HR and Super Admin only (403 for employees).
6. **Shareable filters.** Filters are GET parameters, so a filtered report can be bookmarked. The PDF and Excel buttons reuse the same query string. A first visit uses sensible defaults: last month for payroll and attendance, the current month for leave, and the current year for joiners and leavers.
7. **Money in PDFs** is printed without the ₹ sign, because the built-in PDF fonts have no rupee glyph. Column headers say "(INR)" instead. The HTML preview uses ₹.

## 11.4 New and Changed Files

| File | Change |
|---|---|
| `notifications/models.py` | `Notification` (index, internal-link check) and `Announcement` |
| `notifications/services.py`, `selectors.py` | `notify`, `announce`, `hr_reviewers`, mark read; unread count, recent |
| `notifications/forms.py`, `views.py`, `urls.py`, `admin.py`, templates | notification centre, announcements page, read-only admin |
| `notifications/migrations/0001_initial.py` | new tables |
| `reports/builders.py` | `Report`, `Column`, `to_pdf`, `to_xlsx`, `display` |
| `reports/services.py`, `forms.py`, `views.py`, `urls.py`, templates, `templatetags/report_tags.py` | the five reports and their screens |
| `leave_management/services.py`, `attendance/services.py`, `payroll/services.py`, `employees/services.py` | notification hooks (where the "Phase 7" comments were) |
| `templates/partials/_topbar.html`, `core/context_processors.py`, `static/css/app.css` | bell dropdown, unread badge, report table styles |
| `core/templatetags/portal_tags.py` | `ago` filter ("just now", "3 hours ago") |
| `core/navigation.py`, `config/urls.py` | report pages highlight **Reports**; `/notifications/`, `/reports/` |
| `core/management/commands/seed_demo_data.py` | demo announcements |
| `tests/test_phase7_notifications_reports.py` | 54 tests |
| `tests/test_phase2_access.py` | the "unbuilt module" menu test now injects a fake menu item, since every planned module now exists |

## 11.5 URL Map

| URL | Name | Who | Purpose |
|---|---|---|---|
| `/notifications/?show=unread&category=LEAVE` | `notifications:list` | everyone | Own notifications, filters, pagination |
| `/notifications/<id>/open/` | `notifications:open` | owner | Mark read and follow the link |
| `/notifications/<id>/read/` (POST) | `notifications:mark_read` | owner | Mark one read |
| `/notifications/read-all/` (POST) | `notifications:mark_all_read` | everyone | Mark all own read |
| `/notifications/announcements/` | `notifications:announce` | HR, SA | Send an announcement; sent history |
| `/reports/` | `reports:index` | HR, SA | List of reports |
| `/reports/<slug>/?…filters…[&format=pdf\|xlsx]` | `reports:report` | HR, SA | Preview or download (`employee-directory`, `department-summary`, `attendance`, `leave`, `payroll`) |

## 11.6 How to Try It

```bash
python manage.py migrate
python manage.py seed_demo_data     # adds two announcements; safe to run again
python manage.py runserver
```
1. Log in as `ananya.rao`. The bell shows 2 unread announcements. Open the dropdown, then **View all notifications**, then **Mark all as read**.
2. Apply for leave. Then log in as `neha.hr`: the bell shows "Leave request from Ananya Rao". Click it to open the request, then approve it. Back as Ananya, a "Leave approved" notification appears.
3. As `neha.hr`, open **Announcements** and send one to Engineering. Only Engineering staff receive it.
4. Open **Reports**, then **Monthly payroll**. Change the month or department, press **Show**, then download the **PDF** and **Excel** files. The figures match the Payroll page.
5. Try **Leave report** with the end date before the start date to see the error.

**Known limits (future scope):**
- no email or SMS delivery (in-app only)
- notifications are not deleted automatically (a clean-up command could remove read ones older than a year)
- no scheduled or emailed reports
- very large organisations would want the attendance report computed in bulk rather than per employee

## 11.7 Test Cases

Run `python manage.py test tests`. Expected: **441 tests, OK** (387 from Phases 1–6, 54 from Phase 7). The clock is frozen at Wednesday 11 March 2026.

| ID | Test | Input | Expected result |
|---|---|---|---|
| TC-N01 | Recipients | same user twice, inactive user, None | One notification |
| TC-N02 | Single user, category, link | | Stored as given, unread |
| TC-N03 | External links | `https://…`, `//…`, `javascript:`, `/\…` | Refused; nothing saved |
| TC-N04 | Database check | link `http://…` | IntegrityError |
| TC-N05 | Badge and dropdown data | 7 notifications | count 7; newest five |
| TC-N06 | Mark read / all read | | read_at set; count 0 |
| TC-N07 | Someone else's | mark read | Refused |
| TC-N10 | Leave applied | employee applies | Both HR notified with dates and link; applicant and SA not |
| TC-N11 | HR applies | | Other HR only |
| TC-N12 | No other HR | | Super admin notified |
| TC-N13 | Decisions | approve, reject, revoke | Three notices with remarks and link |
| TC-N14 | HR records leave | | "Leave recorded" |
| TC-N15 | Employee cancels | | Nothing new |
| TC-N16 | Failed action | reject without remarks | No notification |
| TC-N17 | Attendance | record, then correct | "recorded", then "corrected" with month link |
| TC-N18 | Onboarding | | Welcome with employee ID |
| TC-N19 | Payroll | draft, process, reopen, process, pay | Nothing for draft; available, withdrawn, available, paid |
| TC-N20 | Announcement to all | one former employee | Current employees except sender; label and count |
| TC-N21 | Announcement to a department | Finance | Finance only |
| TC-N22 | Announcement validation | blank title; employee; empty department | Refused; nothing saved |
| TC-N30 | Anonymous | | Redirect to login |
| TC-N31 | List | | Own only, unread count |
| TC-N32 | Filters | unread; Leave category | Filtered |
| TC-N33 | Top bar | | Badge "2 unread", own items only |
| TC-N34 | Open | with link / without | Read and redirected / list |
| TC-N35 | Someone else's | open, mark read | 404, unchanged |
| TC-N36 | Mark views | one, then all with `next` | Counts drop; colleague's unchanged |
| TC-N37 | Unsafe `next` | `https://example.com/` | Back to list |
| TC-N38 | GET on mark all | | 405 |
| TC-N39 | Announce page | employee GET/POST; HR POST; blank | 403, nothing sent; "sent to 2 people"; errors |
| TC-R01 | Display | money, ₹, date, empty %, days | `1,23,456.50`, `₹…`, `02 Mar 2026`, `—`, `2` |
| TC-R02 | Excel | formula-like name, numbers, totals | Text cell; numbers; `#,##0.00`; totals; frozen header; filter |
| TC-R03 | PDF | 120 rows; empty | Several pages; "No records" |
| TC-R10 | Filter forms | defaults; future month; reversed range; > 1 year | Last month / this month; errors |
| TC-R11 | Directory | current / former / department; type | Correct people; no address, DOB or salary |
| TC-R12 | Department summary | 1 joiner, 1 leaver | Current, joined, left, totals |
| TC-R13 | Attendance | one recorded day | Same figures as the attendance module |
| TC-R14 | Attendance scope | joins next month | Not listed |
| TC-R15 | Leave | overlap, status, type | Correct rows, totals, approved days |
| TC-R16 | Payroll | 1 draft, 1 processed | Totals, status counts, net payout, draft note, department filter |
| TC-R20 | Access | employee on 5 reports | 403 |
| TC-R21 | Previews | HR, 5 reports | 200 with data |
| TC-R22 | Downloads | SA, 5 reports × 2 formats | PDF and valid xlsx, `private, no-store` |
| TC-R23 | Filename | attendance January | `attendance-2026-01.xlsx` |
| TC-R24 | Filters in header | Finance, current | Listed; generated by |
| TC-R25 | Invalid filter | future month; bad month + PDF | Error shown; 400 |
| TC-R26 | Unknown report / format | | 404 |
| TC-R27 | Menu | a report page | Only **Reports** highlighted |
