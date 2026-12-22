# 10. Phase 6: Payroll and Payslips

**Covers:** Module 6 (Payroll), requirements FR-6.1 to FR-6.8, plus payroll cards on the dashboards.
**Weeks:** 7–8 of the internship plan.

## 10.1 What Was Built

| Feature | Requirement | Where |
|---|---|---|
| Salary structure per employee: basic, four allowance components, three optional deduction components, effective date; dated history | FR-6.1 | `SalaryStructure`, `/payroll/salaries/` |
| Live monthly gross / deductions / net while HR types the structure | FR-6.1 | `salary_form.html`, `static/js/app.js` |
| Run payroll for a month: all employees, one department or one person; drafts first | FR-6.2 | `run_payroll`, `/payroll/` → **Run payroll** |
| Net = Basic + Allowances + Bonus − Deductions, all in `Decimal` | FR-6.3 | `payroll/services.calculate` |
| Unpaid-leave deduction as its own visible line, switchable in System Settings | FR-6.3 | `SystemSetting.deduct_unpaid_leave` |
| One payroll per employee per month (database constraint and service check) | FR-6.4 | `one_payroll_per_employee_per_month` |
| Every amount stored on the payroll row, plus the component breakdown | FR-6.5 | `Payroll.breakdown` |
| PDF payslip generated with ReportLab when payroll is processed | FR-6.6 | `payroll/payslip_pdf.py` |
| Employees see and download only their own processed payslips | FR-6.7 | `/payroll/my/`, `_visible_payroll` |
| PF and tax are optional amounts that HR types in; nothing is calculated from statutory rates | FR-6.8 | `SalaryStructure` help texts |
| Monthly bonus and payslip remarks on the draft | FR-6.3 | `update_draft` |
| Life cycle Draft → Processed → Paid; process or pay a whole month in one click | §2.5.4 | `process_month`, `mark_paid` |
| Reopen processed (not paid) payroll with a reason; payslip withdrawn | Extension | `revert_to_draft` |
| Regenerate a payslip PDF without touching the figures | §3.3.11 | `regenerate_payslip` |
| Pro-rating for people who join or leave during the month | Extension | `calculate` |
| Amount in words (lakh/crore) and Indian digit grouping (₹1,23,456.00) | Extension | `core/money.py`, `inr` template filter |
| Dashboards: last month's payroll progress for HR and Super Admin; latest payslip for employees | FR-7.1 (partial) | `dashboard/selectors.payroll_overview` |
| Demo data: salary structures (with an April revision), three months of payroll: two paid, one processed | §5.3 | `seed_demo_data --payroll-months` |

## 10.2 The Calculation

For one employee and one month:

```
working days      = weekdays (Mon–Fri) in the month
employed days     = working days between max(month start, joining date) and min(month end, exit date)
ratio             = employed days ÷ working days            (1 for a full month)

basic             = structure basic × ratio
each allowance    = structure amount × ratio                 (HRA, transport, medical, other)
each deduction    = structure amount × ratio                 (PF, tax, other: only if HR entered them)
unpaid leave days = approved Unpaid Leave working days inside the employment period
unpaid deduction  = (structure basic + allowances) ÷ working days × unpaid leave days
                    (0 when "Deduct unpaid leave" is off in System Settings)

total allowances  = sum of allowances
total deductions  = PF + tax + other + unpaid deduction
net salary        = basic + total allowances + bonus − total deductions
paid days         = employed days − unpaid leave days
```

**Worked example (TC-P20).** February 2026 has 20 working days.

| Component | Amount (₹) |
|---|---:|
| Basic | 30,000.00 |
| HRA + transport + medical | 12,000 + 1,600 + 1,250 = 14,850.00 |
| PF + other deductions | 3,600 + 200 = 3,800.00 |
| Unpaid leave: 2 days | 44,850 ÷ 20 × 2 = 4,485.00 |
| **Net** | 30,000 + 14,850 + 0 − (3,800 + 4,485) = **36,565.00** |

**Rounding.**
- Each component is rounded to paise (ROUND_HALF_UP).
- Totals are sums of the rounded components, so the payslip always adds up to the net shown.
- No `float` is used anywhere for money.

**Which structure applies.**
- It is the latest **active** structure whose `effective_from` is on or before the last day of the month.
- A raise from 15 February therefore applies to the whole of February. This keeps one structure per payroll and matches how most small firms handle mid-month revisions.
- The payroll row records which structure it used.

**What payroll does not do.**
- It applies no statutory rules: no PF percentage, tax slab or professional tax. HR enters any such amount as a fixed monthly figure.
- It has no public-holiday calendar, because working days are weekdays. It does not read attendance; only approved unpaid leave reduces pay.
- These limits are deliberate and listed as future scope.

## 10.3 Life Cycle

```mermaid
stateDiagram-v2
    [*] --> DRAFT: HR runs payroll for a month
    DRAFT --> DRAFT: HR sets bonus / remarks, or recalculates
    DRAFT --> [*]: HR deletes draft
    DRAFT --> PROCESSED: HR processes (final recalculation, figures locked, PDF payslip issued)
    PROCESSED --> DRAFT: HR reopens with a reason (payslip withdrawn)
    PROCESSED --> PAID: HR records payment date
    PAID --> [*]
```

| Status | Employee sees it | Figures change | Payslip |
|---|---|---|---|
| Draft | No | Yes: recalculated on every save and when processed | None |
| Processed | Yes | No | Issued |
| Paid | Yes, with the payment date | No | Issued |

## 10.4 Design Decisions (useful for the viva)

1. **Drafts before processing.** The workflow diagram (§2.5.4) went straight to PROCESSED. Drafts were added because HR needs to enter this month's bonus and check figures before the employee can see anything. A draft is recalculated when it is processed, so leave approved after the run is still picked up.
2. **Snapshot, not a live view.** The payroll row stores basic, allowances, bonus, deductions, net and a JSON breakdown of every component. A later salary change, leave change or settings change never alters a processed month. A structure used by processed payroll is locked: a pay change is a **new** structure with a new date.
3. **Payslip apart from Payroll** (as designed in §3.3.11). Payroll holds the numbers and Payslip holds the issued document. A PDF can be regenerated, for example after a template or company-address change, without touching the figures. The payslip number `PS-YYYY-MM-EMPxxxx` is unique and survives a reopen.
4. **Private PDFs.** Files go to `media/payslips/<year>/<month>/<random>.pdf`, so the name reveals nothing. They are only served through a view that runs the same ownership check as the detail page. An employee asking for someone else's payslip, or their own draft, gets **404**, not 403, so IDs cannot be probed. Responses are sent with `Cache-Control: private, no-store`.
5. **Separation of duties.** HR can run and process payroll for everyone. They cannot change their own salary or bonus, or another HR administrator's; a Super Admin must. This reuses `can_manage_account` from Phase 2 and matches the leave rule where HR cannot approve their own leave.
6. **Pro-rating by working days.** Someone who joins on 16 February is paid for 10 of 20 working days. This uses the same weekday calendar as leave and attendance (`core/workdays.py`), so the three modules always agree.
7. **One bad record does not stop the month.** Each employee's draft is saved in its own savepoint, and **Process all drafts** processes each record in its own transaction. Problems are listed ("Skipped 2: … no salary structure") and everyone else continues.
8. **Read-only admin.** Payroll models are read-only in Django admin, so figures only change through the services that keep them consistent.
9. **Tests never touch real files.** A project test runner (`core/test_runner.py`) points `MEDIA_ROOT` at a temporary folder for the whole run and deletes it afterwards.

## 10.5 New and Changed Files

| File | Change |
|---|---|
| `payroll/models.py` | `SalaryStructure`, `Payroll`, `Payslip`, statuses, constraints and index |
| `payroll/services.py` | calculation, run, draft edits, process, reopen, mark paid, regenerate, month summary |
| `payroll/payslip_pdf.py` | ReportLab A4 payslip |
| `payroll/forms.py`, `views.py`, `urls.py`, `admin.py` | screens and routes; read-only admin |
| `payroll/templates/payroll/*` | month list, detail, breakdown partial, salary list/history/form, My payslips |
| `payroll/migrations/0001_initial.py` | new tables |
| `core/money.py` | Indian grouping and amount in words |
| `core/templatetags/portal_tags.py` | `inr` filter |
| `core/test_runner.py`, `config/settings/base.py` | temporary media folder for tests |
| `core/navigation.py` | salary pages highlight **Payroll** |
| `config/urls.py` | `/payroll/` |
| `dashboard/*` | payroll card (HR, Super Admin), latest payslip and quick link (employee) |
| `employees/templates/employees/employee_detail.html` | **Salary** button |
| `static/js/app.js` | live salary totals |
| `core/management/commands/seed_demo_data.py` | salary structures and payroll history |
| `tests/test_phase6_payroll.py` | 95 tests |
| `tests/test_phase2_access.py` | the "unbuilt module" menu test now uses Reports |

The database design (§3.3.9–3.3.11) gained the columns `employed_days`, `breakdown`, a bonus ≥ 0 check and a paid days ≥ 0 check on `payroll_payroll`, and `remarks` and `created_by` on `payroll_salarystructure`. See doc 03.

## 10.6 URL Map

| URL | Name | Who | Purpose |
|---|---|---|---|
| `/payroll/?month=YYYY-MM` | `payroll:list` | HR, SA | Month view: totals, status counts, filters, bulk actions |
| `/payroll/run/` (POST) | `payroll:run` | HR, SA | Calculate drafts for a month (optionally one department) |
| `/payroll/process-month/` (POST) | `payroll:process_month` | HR, SA | Process every draft of the month |
| `/payroll/mark-month-paid/` (POST) | `payroll:mark_month_paid` | HR, SA | Mark every processed record of the month as paid |
| `/payroll/<id>/` | `payroll:detail` | HR, SA, owner (issued only) | Breakdown and actions |
| `/payroll/<id>/update/` (POST) | `payroll:update_draft` | HR, SA | Bonus and remarks |
| `/payroll/<id>/recalculate/` (POST) | `payroll:recalculate` | HR, SA | Re-read salary and leave |
| `/payroll/<id>/process/` (POST) | `payroll:process` | HR, SA | Lock and issue payslip |
| `/payroll/<id>/reopen/` (POST) | `payroll:revert` | HR, SA | Back to draft with a reason |
| `/payroll/<id>/mark-paid/` (POST) | `payroll:mark_paid` | HR, SA | Record payment date |
| `/payroll/<id>/delete/` (POST) | `payroll:delete` | HR, SA | Delete a draft |
| `/payroll/<id>/regenerate/` (POST) | `payroll:regenerate` | HR, SA | New PDF, same figures |
| `/payroll/<id>/payslip/[?download=1]` | `payroll:payslip` | HR, SA, owner (issued only) | PDF inline or as a download |
| `/payroll/salaries/` | `payroll:salaries` | HR, SA | Current salary of every employee; "missing only" filter |
| `/payroll/salaries/employee/<id>/` | `payroll:salary_history` | HR, SA | History and recent payroll |
| `/payroll/salaries/employee/<id>/new/` | `payroll:salary_create` | HR, SA | New structure, prefilled from the latest |
| `/payroll/salaries/<id>/edit/` | `payroll:salary_update` | HR, SA | Edit a structure not yet used by processed payroll |
| `/payroll/my/` | `payroll:my` | everyone | Own current salary and issued payslips |

## 10.7 How to Try It

```bash
python manage.py migrate
python manage.py seed_demo_data     # adds salary structures and 3 past months of payroll; safe to run again
python manage.py runserver
```
1. Log in as `neha.hr` (password `Demo@12345`). The dashboard shows last month's payroll card.
   1. Open **Payroll**. Last month is processed; the two before it are paid.
   2. Click **Run payroll** and choose the current month. Drafts are calculated; anyone without a salary is listed as skipped.
   3. Open a draft, enter a bonus, and **Save and recalculate**. Then **Process and issue payslip** and open the PDF.
   4. Open your own draft (Neha Kulkarni). The bonus field is hidden, because HR cannot set their own bonus.
   5. Use **Mark processed as paid** on last month.
2. Open **Salary structures**, then **Manage** for an employee, then **New salary**. Change the basic and watch the totals. Save with an existing date to see the error.
3. Log in as `ananya.rao`. Open **My Payslips** and download a PDF. Change the ID in the address bar to someone else's payslip: **404**.
4. As `admin`, open **System Settings** and switch off **Deduct unpaid leave**. New drafts then show unpaid days without a deduction.

**Known limits (future scope):**
- no statutory calculations (PF %, tax slabs, professional tax, ESI)
- no public-holiday calendar
- no arrears when a raise is back-dated into a processed month
- no bank-transfer file
- payroll does not read attendance (absence without approved unpaid leave is not deducted)

## 10.8 Test Cases

Run `python manage.py test tests`. Expected: **387 tests, OK** (292 from Phases 1–5, 95 from Phase 6). The clock is frozen at Wednesday 11 March 2026; February 2026 has 20 working days.

| ID | Test | Input | Expected result |
|---|---|---|---|
| TC-P01 | Indian grouping | 12,34,567.5; 1,00,000; −4,500 | `12,34,567.50`; `1,00,000.00`; `-₹4,500.00` |
| TC-P02 | Amount in words | 41,050; 1,25,000.50; 0; 2 crore | "Rupees Forty-One Thousand Fifty Only"… |
| TC-P03 | Structure totals | standard structure | allowances 14,850; gross 44,850; deductions 3,800; net 41,050 |
| TC-P04 | Structure for a month | raise from 15 Feb | January: old; February: new |
| TC-P05 | Inactive / future structures | inactive Feb, future Apr | Ignored |
| TC-P06 | Database constraints | duplicate date; basic 0; negative tax | IntegrityError |
| TC-P07 | Structure validation | before joining; duplicate date; deductions > gross | Refused with a clear message |
| TC-P08 | Who may change salary | HR own; HR other HR; SA for HR; employee | Refused; refused; saved; refused |
| TC-P09 | Locked structure | used by processed payroll / only by draft | Refused / saved |
| TC-P20 | Full month | standard structure, February | 20 days, net 41,050.00 |
| TC-P21 | Bonus | 5,000 | Net 46,050.00; "Bonus" line on payslip |
| TC-P22 | Unpaid leave | 2 approved UL days | Deduction 4,485.00, net 36,565.00, visible line |
| TC-P23 | Weekend / month boundary | UL Fri–Mon; UL 26 Feb – 3 Mar | 2 days; 2 days in February |
| TC-P24 | Not deducted | paid leave; pending UL; rejected UL | Net unchanged |
| TC-P25 | Setting off | deduct unpaid leave = off | Days shown, deduction 0 |
| TC-P26 | Joined mid-month | 16 Feb | 10/20 days, net 20,525.00 |
| TC-P27 | Left mid-month | exit 13 Feb | 10/20 days, net 20,525.00 |
| TC-P28 | No working days employed | joins Sat 28 Feb | Refused |
| TC-P29 | Rounding | basic 33,333.33 × 8/20 | 13,333.33; components add up to net |
| TC-P30 | Nothing assumed | no tax entered | No "Tax deducted" line |
| TC-P31 | Negative net / bonus | deductions > earnings; bonus −1 | Refused |
| TC-P40 | Run month | 3 employees, 1 without salary | 2 drafts; "no salary structure" |
| TC-P41 | Snapshot | after run | Structure, net and breakdown stored |
| TC-P42 | Run twice | same month | Nothing new; "already draft" |
| TC-P43 | Department run | Finance only | Only Finance employee |
| TC-P44 | Who is included | joins next month; left last month; left mid-month | Out; out; in |
| TC-P45 | Month limits | current month; next month | Allowed; refused |
| TC-P46 | Employee runs payroll | | Refused |
| TC-P47 | Database constraints | duplicate month; month 13; net −1 | IntegrityError |
| TC-P48 | Month summary | 2 drafts | Counts, eligible 3, net total |
| TC-P60 | Draft bonus | 2,500 | Net 43,550.00, remarks saved |
| TC-P61 | Own bonus | HR on own draft / SA | Refused / saved |
| TC-P62 | Recalculate | leave added after run | Picked up |
| TC-P63 | Process | draft | PROCESSED, processed by/at, payslip number, `%PDF-` file |
| TC-P64 | Process recalculates | UL approved after run | Net 36,565.00 |
| TC-P65 | Later salary change | new structure after processing | Processed figures unchanged |
| TC-P66 | Processed is final | edit, recalc, delete, process again | Each refused |
| TC-P67 | Process month | 2 drafts; one loses its structure | 2 processed; 1 processed + 1 error |
| TC-P68 | Mark paid | 28 Feb; tomorrow; 31 Jan; draft | Paid; refused; refused; refused |
| TC-P69 | All or nothing | processed + draft together | Nothing marked paid |
| TC-P70 | Reopen | with reason; blank; paid | Draft, payslip and file removed; refused; refused |
| TC-P71 | Reprocess | after reopen | Same payslip number |
| TC-P72 | Regenerate | processed / draft | New file, old deleted / refused |
| TC-P73 | Test isolation | | `MEDIA_ROOT` is a temporary folder |
| TC-P80 | Anonymous | 3 pages | Redirect to login |
| TC-P81 | Employee on HR pages | 4 pages, 3 POSTs | 403 |
| TC-P82 | Own payslip | download | 200 PDF, attachment, `private, no-store` |
| TC-P83 | Colleague's payslip / detail | | 404 / 404 |
| TC-P84 | Own draft | detail / PDF | 404 / 404 |
| TC-P85 | My payslips | own processed, colleague's, own draft | Only own processed listed |
| TC-P86 | No employee record | | Message |
| TC-P87 | HR detail and PDF | | "Mark as paid"; PDF inline |
| TC-P88 | PDF file missing | | 404 |
| TC-P89 | GET on an action | | 405 |
| TC-P90 | List default | | Previous month (February 2026) |
| TC-P91 | Run view | February; May | 2 drafts + skipped message; "future month" |
| TC-P92 | Filters | search "Kabir" | One row |
| TC-P93 | Process / pay month views | | All processed; all paid on the date |
| TC-P94 | Draft form | bonus 1,000; −5 | Net 42,050.00; field error |
| TC-P95 | Reopen / delete views | no reason; delete | Error; back to month |
| TC-P96 | Salary pages | missing filter; prefill; create; own salary; locked | HR only; 30,000 prefilled; saved; error; "Locked" |
| TC-P97 | Dashboards | HR; employee | "Payroll · February 2026", "1 processed"; "Latest payslip" |
