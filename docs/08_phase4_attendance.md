# 8. Phase 4: Attendance Management

**Covers:** Module 4 (Attendance Management), requirements FR-4.1 to FR-4.7, plus attendance figures on the dashboards.
**Week:** 5 of the internship plan.

## 8.1 What Was Built

| Feature | Requirement | Where |
|---|---|---|
| Check-in once per day; the time is recorded | FR-4.1 | `attendance/services.py` (`check_in`) |
| Check-out after check-in; worked hours calculated to two decimals | FR-4.2 | `check_out`, `worked_hours` |
| One record per employee per date, enforced by the database | FR-4.3 | `UniqueConstraint` `one_attendance_per_employee_per_day` |
| Automatic **Late** (after office start + grace) and **Half day** (below the hours threshold); **Work from home** chosen at check-in | FR-4.4 | `status_for_check_in`, `check_out`; thresholds in **System Settings** |
| HR records a missing day, marks Absent or corrects a record, always with a reason | FR-4.5 | `hr_record_attendance`, `/attendance/record/` |
| Employee's own history: month by month, with day-by-day table and summary cards | FR-4.6 | `monthly_summary`, `/attendance/` |
| HR daily view: filter by date, department, status and name; per-employee monthly history | FR-4.7 | `daily_overview`, `/attendance/monitor/`, `/attendance/employee/<id>/` |
| Dashboards: today's counts for HR and Super Admin; check-in card and month summary for employees | FR-7.1 (partial) | `dashboard/selectors.py`, `_attendance_today.html`, `_today_card.html` |
| Demo data: about 60 days of plausible attendance | §5.3 | `seed_demo_data --attendance-days` |

## 8.2 The Rules

All thresholds come from the `SystemSetting` row, which a Super Admin edits under **Administration → System Settings**. With the defaults:

| Situation | Result |
|---|---|
| Check-in at or before 09:45 (office start 09:30 + 15 minutes grace) | Present |
| Check-in after 09:45 | Late |
| "Working from home" ticked at check-in | Work from home (never Late) |
| Check-out with fewer than 4.5 hours worked | Half day (replaces Present, Late or WFH) |
| Exactly 4.5 hours or more | Status from check-in is kept |
| Second check-in, or second check-out, on the same day | Refused, with the earlier time shown |
| Check-out with no check-in today | Refused |
| HR has already marked the day Absent | Check-in refused, "contact HR" |
| Before the joining date, after the exit date, or employment ended | Refused |
| Past working day (Mon–Fri) with no record | Counted as Absent in summaries |
| Today with no record yet | "Not checked in" (not Absent: the day is not over) |
| Saturday and Sunday | Weekend, not counted. Work on a weekend is recorded and counts as attended. |

**Attendance percentage** = days attended ÷ working days expected, where days attended = full days (Present, Late, WFH) + ½ × half days, and expected = working days so far in the month − leave days − today if not yet checked in. It is capped at 100% (weekend work could otherwise push it over), and shown as "—" when nothing is expected yet (for example, someone who joins today).

**HR corrections**
- The status HR chooses is kept as chosen, because HR's decision wins over the automatic rule. Hours are recalculated from the times entered.
- Absent clears both times.
- A remark is required.
- `marked_by` records who made the change, and the employee sees the remark in their history.
- HR cannot change their own attendance; a Super Admin can change anyone's.
- Future dates and dates outside the person's employment are refused.

## 8.3 Design Decisions (useful for the viva)

- **Three layers against duplicate check-ins.**
  1. The service checks for an existing record.
  2. A nested `transaction.atomic()` turns a database `IntegrityError` (two clicks at the same instant) into a friendly message.
  3. The `(employee, date)` unique constraint makes a duplicate impossible even if the code were bypassed.
- **Locking at check-out.** `check_out` reads the row with `SELECT … FOR UPDATE`, so two simultaneous check-outs cannot both succeed.
- **No row means absent.** Nothing is written for people who do not turn up. Summaries treat past working days without a record as Absent. This avoids a nightly job, and if HR later records the day, the summary updates by itself. HR can still write an explicit Absent record with a reason.
- **The server's clock, not the browser's.** Check-in and check-out take the time on the server (`timezone.now()`, stored in UTC, shown in `TIME_ZONE`, default Asia/Kolkata). Employees cannot type a time, and the POST-only buttons are CSRF-protected.
- **Status rules live in one place.** Views and dashboards call `attendance/services.py`. No template or view decides what Late means.
- **Database checks as well as code checks.**
  - `check_out` must be later than `check_in` and cannot exist without it.
  - `work_hours` must be between 0 and 24.
  - The `(date, status)` index serves the daily counts.
- **Employees reach only their own data.** No URL takes another employee's id except the HR-only history page. Everything for employees is looked up from `request.user.employee`, and tests confirm that the HR pages return 403 to employees.
- **Safe redirects.** After check-in, the `next` field may only point to a short list of the portal's own pages, so the form cannot be used to redirect someone to another site.
- **Leave integration point.** `_leave_days()` is the single place where approved leave will be read. Phase 5 fills it in, and summaries then show "On leave" and leave those days out of the percentage.

## 8.4 New and Changed Files

```
attendance/   models.py (Attendance, AttendanceStatus)   services.py   forms.py   views.py   urls.py   admin.py
              templates/attendance/ my_attendance, monitor, record_form, employee_history,
                                    _today_card (check-in widget), _month_summary (cards + day table)
              migrations/0001_initial.py
config/urls.py                     + attendance/
core/navigation.py                 exact-view highlighting (Attendance vs My Attendance)
core/management/commands/seed_demo_data.py   + attendance history (--attendance-days, default 60)
dashboard/    selectors.attendance_today(); HR, Super Admin and Employee dashboards updated
employees/templates/employees/employee_detail.html   + Attendance button
static/css/app.css                 + .stat-grid
tests/test_phase4_attendance.py
```

## 8.5 URL Map

| URL | Name | Method | Who |
|---|---|---|---|
| `/attendance/` | `attendance:my` | GET (`?month=YYYY-MM`) | anyone; content only with an employee record |
| `/attendance/check-in/` | `check_in` | POST | employee (own record) |
| `/attendance/check-out/` | `check_out` | POST | employee (own record) |
| `/attendance/monitor/` | `monitor` | GET (`?date=`, `department`, `status`, `q`, `page`) | HR, SA |
| `/attendance/record/` | `record` | GET (`?employee=&date=` pre-fills), POST | HR, SA |
| `/attendance/employee/<id>/` | `employee_history` | GET (`?month=`) | HR, SA |

## 8.6 How to Try It

```bash
python manage.py migrate
python manage.py seed_demo_data     # adds ~60 days of attendance; safe to run again
python manage.py runserver
```

1. Log in as `ananya.rao` (password `Demo@12345`), then open **My Attendance**.
   1. Tick **Working from home** and click **Check in**.
   2. Click **Check out** a little later. With under 4.5 hours worked the day becomes Half day.
   3. Use the arrows to browse earlier months.
2. Log in as `neha.hr`. The dashboard shows today's counts. Then open **Attendance**:
   1. Pick an earlier date and filter by *Absent*.
   2. Click **Record** for someone, enter times and a reason, and save.
   3. Click a name to see that person's month, with **Correct** buttons for each day.
3. To change the thresholds, log in as `admin`, open **System Settings**, change the office start time, then check in again to see the effect.

## 8.7 Test Cases

Run `python manage.py test tests`. Expected: **222 tests, OK** (148 from Phases 1–3, 74 from Phase 4). The tests freeze the clock at fixed dates, so they give the same result whatever day they run.

| ID | Test | Input | Expected result |
|---|---|---|---|
| TC-AT01 | On-time check-in | 09:20 (start 09:30, grace 15) | Present, record open |
| TC-AT02 | Inside grace | 09:45 | Present |
| TC-AT03 | Late check-in | 09:46 | Late |
| TC-AT04 | WFH | ticked, 11:00 | Work from home (not Late) |
| TC-AT05 | Duplicate check-in | second check-in at 10:00 | "Already checked in today at 09:00"; still one row |
| TC-AT06 | Marked absent by HR | check-in after HR Absent | Refused, "contact HR" |
| TC-AT07 | No employee record | user without record | Refused with explanation |
| TC-AT08 | Before joining / after exit | future joiner, resigned | Refused |
| TC-AT09 | On notice | status On notice | Allowed |
| TC-AT10 | Full day check-out | 09:50 to 18:20 | 8.50 h, Late kept |
| TC-AT11 | Half day | 09:00 to 13:15 | 4.25 h, Half day |
| TC-AT12 | Exactly the threshold | 4.50 h | Not Half day |
| TC-AT13 | Check-out without check-in | none today / HR Absent | Refused |
| TC-AT14 | Second check-out | after 18:00 | "Already checked out today at 18:00" |
| TC-AT15 | Yesterday left open | check-out today | Refused; yesterday not touched |
| TC-AT16 | Hours rounding | 500 minutes | 8.33 |
| TC-AT17 | Unique per day (DB) | two rows, same employee and date | IntegrityError |
| TC-AT18 | DB check constraints | out before in; out without in; 25 h | IntegrityError each |
| TC-AT19 | Delete employee with attendance | `delete_employee` | Refused |
| TC-AT20 | HR records missing day | times and reason | Created, hours 9.00, `marked_by` set |
| TC-AT21 | HR corrects record | Late → Present with times | Same row updated, 8.50 h |
| TC-AT22 | HR status kept | Present with 2 h | Stays Present |
| TC-AT23 | HR marks Absent | existing Present | Times cleared, 0 h |
| TC-AT24 | Validation | blank remark; future date; before joining; no check-in time; out before in | Each refused |
| TC-AT25 | Own record | HR edits self / SA edits HR | Refused / allowed |
| TC-AT26 | HR form | Absent with times; missing in; out before in; future | Field errors |
| TC-AT27 | Bad query values | `month=garbage`, `date=not-a-date` | Fall back to current month / today |
| TC-AT28 | Monthly totals | 8 working days with every status | 4/1/1/1/1, 1 missed check-out, 81.3%, 49 h, average 8.17 |
| TC-AT29 | Unrecorded days | only one record | Past days Absent, weekend labelled, future left out |
| TC-AT30 | Today pending | all past days present, 10:00 | 100%, today "Not checked in", 0 absent |
| TC-AT31 | Joined mid-month | joined 9 March | 3 working days, earlier days hidden |
| TC-AT32 | Weekend work | every day including weekend | Capped at 100% |
| TC-AT33 | Nothing expected | joins today, before check-in | Percentage "—" |
| TC-AT33b | Percentage display | 100.0, 90.0, 66.7 | "100%", "90%", "66.7%" |
| TC-AT34 | Daily overview | today / past day / weekend | Not checked in / Absent / not counted |
| TC-AT35 | Who is listed | future joiner, exited yesterday | Hidden; exited person listed on their exit day |
| TC-AT36 | Department filter | Sales only | 1 row |
| TC-AT37 | Check-in and out through the web | buttons | Records saved, messages shown |
| TC-AT38 | GET on check-in / check-out | GET | 405 |
| TC-AT39 | Redirect safety | `next=https://evil.example.com/` | Back to My Attendance |
| TC-AT40 | Own data only | colleague's remark | Not on the employee's page |
| TC-AT41 | Employee on HR pages | monitor, record (GET and POST), history | 403; nothing saved |
| TC-AT42 | Dashboards | Employee / HR / SA | Check-in card / today's counts |
| TC-AT43 | HR monitor filters | search, status, bad and future dates | Correct rows; date falls back to today |
| TC-AT44 | Record form pre-fill and save | existing record; POST | Initial values; redirect to that day |
| TC-AT45 | Sidebar | monitor, record, history, My Attendance | Exactly one item highlighted |

## 8.8 Known Limits (future scope)

- Weekends are fixed as Saturday and Sunday. A holiday calendar and configurable work weeks would be a natural extension.
- There is no geo-fencing or IP restriction on check-in. A company could add an office-network check in `check_in`.
- The daily view builds its rows in Python. That is fine for a few hundred employees; for thousands it should move to a database-side annotation.
