# 9. Phase 5: Leave Management

**Covers:** Module 5 (Leave Management), requirements FR-5.1 to FR-5.8, plus the leave links into attendance and the dashboards.
**Week:** 6 of the internship plan.

## 9.1 What Was Built

| Feature | Requirement | Where |
|---|---|---|
| Leave types with code, annual allocation, paid/unpaid flag, active flag | FR-5.1 | `LeaveType`, `/leave/types/` |
| Apply with type, dates and reason; working days counted automatically (live count in the form) | FR-5.2 | `apply_for_leave`, `/leave/apply/`, `static/js/app.js` |
| Date rules: end ≥ start, no past start (HR may record past leave), one calendar year, at most one year ahead, within employment | FR-5.3 | `_validate_dates` |
| No overlap with the employee's other Pending or Approved requests | FR-5.4 | `_validate_dates`, employee row locked |
| Paid leave limited to allocated − used − pending | FR-5.5 | `_check_balance` |
| HR approves (balance deducted in the same transaction) or rejects with remarks | FR-5.6 | `approve_leave`, `reject_leave` |
| Employee cancels own pending request | FR-5.7 | `cancel_leave` |
| Employee sees balances (by year) and all requests with status and HR remarks | FR-5.8 | `/leave/` |
| HR review queue: tabs by status with counts, search, department and type filters | FR-5.6 | `/leave/requests/` |
| HR records leave for someone (e.g. phoned in sick): approved at once, past dates allowed | FR-5.3 | `record_leave`, `/leave/record/` |
| HR revokes approved leave with a reason; days return to the balance | Extension | `revoke_leave` |
| Per-employee balances; HR adjusts one employee's allocation for a year | Extension | `/leave/employee/<id>/`, `adjust_allocation` |
| Pro-rated balances for joiners, created at onboarding | §3.3.7 | `prorated_allocation`, `ensure_balances` |
| Exit clean-up: pending requests cancelled; approved leave after the exit date cancelled and refunded | Extension | `close_leave_on_exit` |
| Attendance: approved leave shows as "On leave", is not counted as absent, and is left out of the attendance percentage | FR-4.6 | `leave_management/selectors.py`, `attendance/services.py` |
| Dashboards: pending requests and upcoming leave for HR and Super Admin; balances and upcoming leave for employees | FR-7.1 (partial) | `dashboard/selectors.leave_overview` |
| Demo data: CL 12, SL 10, EL 15, UL (unpaid); balances; a mix of past, pending, approved and rejected requests | §5.3 | `seed_demo_data` |

## 9.2 The Rules

**Counting.**
- Leave is counted in working days (Monday–Friday). A Friday-to-Monday request is 2 days.
- A request made up only of weekend days is refused.
- Weekends are defined once, in `core/workdays.py`, which attendance and payroll share.

**Balances (paid types only).**
- Balances are per calendar year: `available = allocated − used − pending`.
- Pending requests are subtracted straight away, so an employee cannot fire off several requests that together exceed the balance.
- Unpaid leave has no balance. It is unlimited but needs approval, and Phase 6 payroll deducts it.

**Pro-rating.**
- Someone joining during the year gets a share of the allocation.
- A month counts if they joined on or before the 15th.
- The result is rounded **down** to the nearest half day.
- Example: joining 20 July with Casual Leave at 12 days/year gives Aug–Dec = 5 months, so 5.0 days.

**Year boundary.**
- A request must start and end in the same calendar year, because each request draws on exactly one balance row.
- Over New Year, the employee submits two requests.
- Unused days are not carried forward (see §9.6).

**Workflow.**
```
PENDING ──approve──▶ APPROVED ──revoke (HR, reason)──▶ CANCELLED
   │                    
   ├──reject (reason)──▶ REJECTED
   └──cancel (employee)──▶ CANCELLED
```

| Who | Can | Cannot |
|---|---|---|
| Employee | Apply, cancel own pending request, see own requests and balances | See anyone else's requests (403), approve anything, record or revoke leave |
| HR Admin | Approve, reject, revoke, record leave for others, manage types, adjust balances | Review, record or adjust **their own** leave (a second HR admin or the Super Admin does it) |
| Super Admin | Everything, including HR admins' leave | — |

**Clashes with attendance.**
- Leave cannot cover a day on which the employee has a check-in recorded. Apply, record and approve all check this.
- An employee cannot check in on a day of approved leave.
- HR cannot mark someone Present on a leave day; they must revoke the leave first.
- So a day is never both worked and on leave, which matters for the payroll calculation in Phase 6.

## 9.3 Design Decisions (useful for the viva)

- **Overlaps are prevented with a lock, not a constraint.**
  - MySQL cannot express "no overlapping date ranges" as a constraint.
  - So `apply_for_leave` and `record_leave` first lock the employee row (`SELECT … FOR UPDATE`), then check for overlaps and save, all in one transaction.
  - Two requests from the same person, submitted at the same instant, are handled one after the other, so the second sees the first and is refused.
- **Approval is one transaction.**
  - Approval locks the application row (so a request is never approved twice) and the balance row (so two approvals cannot spend the same days).
  - It checks the balance again, then updates both.
  - If anything fails, neither change is saved.
  - A database CHECK constraint (`used_days <= allocated_days`) is the last line of defence.
- **Remaining days are not stored.** `remaining_days` is calculated as `allocated − used`, and "available" also subtracts pending days at the moment of asking, so the figures can never drift apart.
- **The admin site cannot approve leave.** In Django admin, leave applications are read-only. Changing a status there would skip the balance update, so every decision goes through the portal's services.
- **Leave types are deactivated, not deleted.**
  - A type that has been used is protected (`PROTECT` foreign keys); HR marks it inactive instead.
  - Once a type has requests, its paid/unpaid flag cannot be changed, so payroll history keeps its meaning.
- **Changing a type's allocation does not rewrite balances.** Existing balances keep their figure. HR adjusts individuals on the employee's balance page, and never below the days already used or pending.
- **The employee always comes from the login.**
  - The apply view always uses `request.user.employee`.
  - An `employee` field added to a crafted request is ignored, and a test checks this.
- **Read-only selectors for other modules.**
  - Attendance and dashboards (and payroll in Phase 6) use `leave_management/selectors.py`: `approved_leave_dates`, `employees_on_leave`, `unpaid_leave_days`.
  - They never need to know how applications are stored.

## 9.4 New and Changed Files

```
core/workdays.py                   working-day calendar shared by attendance, leave and payroll
leave_management/  models.py services.py selectors.py forms.py views.py urls.py admin.py
                   templates/leave_management/ my_leave, apply, detail, review_list, record_form,
                       employee_balances, type_list, type_form, _balance_cards, _application_rows
                   migrations/0001_initial.py
attendance/services.py             "On leave" in summaries and the daily view; check-in and HR edits refused on leave days
attendance/views.py, templates     "On leave" filter and cards
employees/services.py              balances created at onboarding; leave closed when employment ends
dashboard/                         leave_overview(); leave card for HR/SA; balances card for employees
core/navigation.py                 leave pages highlight the right menu item
core/management/commands/seed_demo_data.py   leave types, balances and requests (before attendance)
static/js/app.js                   live working-day count; keeps the clicked button's value when double-submit protection disables it
config/urls.py                     + leave/
tests/helpers.py                   + at(), frozen() (shared frozen-clock helpers)
tests/test_phase5_leave.py
```

## 9.5 URL Map

| URL | Name | Method | Who |
|---|---|---|---|
| `/leave/` | `leave_management:my` | GET (`?year=` for balances) | anyone; content only with an employee record |
| `/leave/apply/` | `apply` | GET, POST | current employees |
| `/leave/<id>/` | `detail` | GET | the employee, HR, SA |
| `/leave/<id>/cancel/` | `cancel` | POST | the employee (pending only) |
| `/leave/<id>/review/` | `review` | POST `decision=approve/reject/revoke`, `remarks` | HR (not own), SA |
| `/leave/requests/` | `review_list` | GET (`status`, `q`, `department`, `type`, `page`) | HR, SA |
| `/leave/record/` | `record` | GET (`?employee=`), POST | HR, SA |
| `/leave/employee/<id>/` | `employee_balances` | GET (`?year=`) | HR, SA |
| `/leave/balances/<id>/adjust/` | `adjust_balance` | POST | HR (not own), SA |
| `/leave/types/` · `new/` · `<id>/edit/` · `<id>/delete/` (POST) | `type_list` · `type_create` · `type_update` · `type_delete` | | HR, SA |

## 9.6 How to Try It

```bash
python manage.py migrate
python manage.py seed_demo_data     # leave types, balances and sample requests; safe to run again
python manage.py runserver
```
1. Log in as `ananya.rao` (password `Demo@12345`) and open **My Leave**.
   1. Click **Apply for leave**, choose Casual Leave and pick a Friday to a Monday. The form shows "2 working days".
   2. Submit, then try the same dates again to see the overlap message.
   3. Try more days than the balance allows.
2. Log in as `neha.hr`. The dashboard lists requests waiting for a decision.
   1. Open one. The page shows the employee's balances and who else in the department is away.
   2. **Approve** it, and check that the employee's balance drops.
   3. Try **Reject** with no remarks to see the error.
   4. Use **Record leave** for a past sick day. That day now shows "On leave" in **Attendance**.
3. Log in as `vikram.hr` and approve a request from `neha.hr`. Neha cannot approve her own.

**Known limits (future scope):**
- no half-day leave
- no carry-forward or encashment of unused days
- no public-holiday calendar
- no manager-level approval step
- HR cannot edit a request; they reject or revoke it and the employee re-applies

## 9.7 Test Cases

Run `python manage.py test tests`. Expected: **292 tests, OK** (222 from Phases 1–4, 70 from Phase 5). The clock is frozen at Wednesday 11 March 2026.

| ID | Test | Input | Expected result |
|---|---|---|---|
| TC-L01 | Working-day count | Fri–Mon; Sat–Sun; 2–13 Mar | 2; 0; 10 |
| TC-L02 | Pro-rating | joined last year; 1 Jul; 20 Jul; 10 days from 20 Jul; 15 days from 10 Oct; next year | 12; 6; 5; 4; 3.5; 0 |
| TC-L03 | Balances at onboarding | joins 2 March | CL 10, SL 8; no unpaid balance |
| TC-L04 | Valid request | Thu–Mon | Pending, 3 days, nothing deducted |
| TC-L05 | Date rules | end before start; past; weekend only; across New Year; > 1 year ahead | Each refused with a clear message |
| TC-L06 | Starting today | today | Allowed |
| TC-L07 | Employment period | before joining; after exit date | Refused |
| TC-L08 | Reason, inactive type, no record, former employee | | Refused |
| TC-L09 | Overlap | with pending; with approved | "Overlap a pending… / an approved…" |
| TC-L10 | Adjacent dates | 16–17 then 18 | Allowed |
| TC-L11 | Rejected / cancelled / colleague's dates | same dates again | Allowed |
| TC-L12 | Over balance | 15 days, 12 available | Refused, shows numbers |
| TC-L13 | Pending counts | 8 pending, then 5 more | "4 days available (8 days already pending)" |
| TC-L14 | Unpaid leave | 20 days | Accepted (no balance check) |
| TC-L15 | Balance summary | 2 used, 1 pending, unpaid pending | Available 9; paid types first |
| TC-L16 | Cancel | own pending / someone else's / approved | Cancelled / refused / refused |
| TC-L17 | Approve | 3 days | Approved, reviewer and time saved, used 3 |
| TC-L18 | Approve unpaid | | No balance changes |
| TC-L19 | Double review | approve twice; reject after approve | Refused; used unchanged |
| TC-L20 | Reject | blank remarks / with remarks | Refused / Rejected, balance unchanged |
| TC-L21 | Own request | HR approves own / SA approves HR's | Refused / allowed |
| TC-L22 | Employee approves | | Refused |
| TC-L23 | Balance re-check | allocation cut to 4 before approving 5 | Refused, stays pending |
| TC-L24 | Attendance recorded meanwhile | check-in on a pending leave day | Approval refused |
| TC-L25 | Revoke | no reason / reason / revoke again | Refused / cancelled and refunded / refused |
| TC-L26 | HR records past leave | 2–3 March sick | Approved at once, used 2 |
| TC-L27 | Record keeps rules | overlap, over balance, attendance clash | Refused |
| TC-L28 | Record permissions | HR own / employee / SA for HR | Refused / refused / allowed |
| TC-L29 | Adjust allocation | below used + pending / above | Refused / saved; HR own refused |
| TC-L30 | End employment | approved before exit, approved after exit, pending | Kept; cancelled and refunded; cancelled with remark |
| TC-L31 | DB constraints | used > allocated; duplicate balance; end < start; 0 days; delete used type | IntegrityError / ProtectedError |
| TC-L32 | Attendance summary | 2 leave days + 5 present | On leave 2, absent 0, 100% |
| TC-L33 | Daily overview | employee on leave today | Key `on_leave`, counted |
| TC-L34 | Check-in on leave day | approved / pending leave | Refused / allowed |
| TC-L35 | HR marks Present on leave day | | Refused |
| TC-L36 | Selectors | unpaid leave 26 Mar–2 Apr | March 4 days, April 2; weekend none |
| TC-L37 | My Leave page | | Balances shown |
| TC-L38 | Apply through the form | valid; overlapping | Redirect to detail; error on the form |
| TC-L39 | Injected employee id | `employee=<colleague>` in POST | Ignored |
| TC-L40 | Own detail and cancel | | Cancel button, no Approve; cancelled |
| TC-L41 | Colleague's request | view / cancel | 403 / 403, unchanged |
| TC-L42 | Own list only | colleague's request exists | Not listed |
| TC-L43 | Employee on HR pages | 5 pages, review and adjust POST | 403; nothing changes |
| TC-L44 | Dashboard and menu | | "My leave" card; My Leave highlighted |
| TC-L45 | No employee record | | Message; apply redirects |
| TC-L46 | HR queue | default, all, search | Pending only; both; filtered |
| TC-L47 | Approve / reject through views | reject without remarks | Balance deducted / error, still pending |
| TC-L48 | HR detail | other's / own | Buttons and balances / no buttons, POST refused |
| TC-L49 | Record and adjust views | | Saved; 3.3 days refused |
| TC-L50 | Balances page | other's / own | Adjust inputs / none |
| TC-L51 | HR dashboard | 1 pending | "1 pending" |
| TC-L52 | Leave type form | create; duplicate name; unpaid with days; paid with 0; 7.3; bad code | Saved (code `EL`); field errors |
| TC-L53 | Paid flag after use | change paid → unpaid | Refused |
| TC-L54 | Delete type | used / unused | Kept / deleted |
