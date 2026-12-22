# 12. Phase 8: Dashboard Analytics (Chart.js and DRF APIs)

**Covers:** Module 7 (Dashboards, FR-7.1 and FR-7.3: the charts), the JSON APIs planned in §2.1, and the "Analytics and UI polish" week.
**Week:** 9 of the internship plan.

## 12.1 What Was Built

| Feature | Requirement | Where |
|---|---|---|
| Monthly attendance trend (line chart), company-wide | FR-7.1 | HR and Super Admin dashboards |
| Monthly payroll summary: net pay and deductions stacked into gross (bar chart) | FR-7.1 | HR and Super Admin dashboards |
| Department distribution (ranked horizontal bars) | FR-7.1 | HR and Super Admin dashboards |
| My attendance rate and My pay charts, own data only | FR-7.3 | Employee dashboard |
| Five read-only JSON endpoints (Django REST Framework) | §2.1, §2.2 | `dashboard/api.py`, `/api/...` |
| One period filter (last 6 or 12 months) above the charts it controls | UI polish | `_range_filter.html` |
| "View as table" under every chart, built from the same data | Accessibility | `static/js/charts.js` |
| Chart.js 4.6.3 served from the project's own static files (no CDN) | NFR (offline / privacy) | `static/vendor/chartjs/` |
| Demo data: 180 days of attendance, 6 months of payroll; old pay notices marked read | §5.3 | `seed_demo_data` |
| Fix: today on approved leave was subtracted twice from the attendance % | Bug fix | `attendance.services.monthly_summary` |

## 12.2 How a Chart Loads

```mermaid
sequenceDiagram
    participant B as Browser (charts.js)
    participant V as Django view
    participant A as DRF API view
    participant S as dashboard.selectors
    participant DB as MySQL

    B->>V: GET /dashboard/hr/ (session cookie)
    V-->>B: HTML with chart cards (data-src = API URL)
    B->>A: GET /api/dashboard/attendance-trend/?months=6
    A->>A: IsHROrAdmin? months in 3..12?
    A->>S: attendance_rate_trend(6)
    S->>DB: 3 bulk queries (employees, attendance, approved leave)
    S-->>A: labels + rates
    A-->>B: JSON {title, unit, labels, series, note}
    B->>B: draw Chart.js chart + build table view
```

Pages load as normal server-rendered HTML. The numbers arrive afterwards as JSON, so a slow chart never delays the page. Changing the period re-fetches only the charts it controls, and the old chart stays dimmed on screen until the new data arrives.

## 12.3 The APIs

| URL | Name | Who | Returns |
|---|---|---|---|
| `/api/dashboard/attendance-trend/?months=6` | `api:attendance_trend` | HR, SA | Company attendance % per month |
| `/api/dashboard/payroll-trend/?months=6` | `api:payroll_trend` | HR, SA | Issued net pay and deductions per month, payslip counts |
| `/api/dashboard/departments/` | `api:departments` | HR, SA | Current employees per active department |
| `/api/me/attendance-trend/?months=6` | `api:my_attendance_trend` | Anyone with an employee record | Own attendance % per month |
| `/api/me/pay-history/?months=6` | `api:my_pay_history` | Anyone with an employee record | Own net pay and deductions per month |

Every endpoint answers in one shape, so one script draws them all:

```json
{
  "title": "Payroll cost",
  "unit": "inr",
  "labels": ["Jul 2026", "Aug 2026", "Sep 2026", "Oct 2026", "Nov 2026", "Dec 2026"],
  "series": [
    {"key": "net", "label": "Net pay", "data": [2003671.75, 2002030.0, 2008530.0, 2033030.0, 2022030.0, null]},
    {"key": "deductions", "label": "Deductions", "data": [190204.35, 192020.0, 192020.0, 192020.0, 192020.0, null]}
  ],
  "note": "Processed and paid payroll only; drafts are left out. Net pay plus deductions is gross earnings.",
  "people": [27, 27, 27, 27, 27, 0]
}
```

**Rules.**
1. **Read-only.** The API views only define `get`. POST, PUT and DELETE return **405**.
2. **Same login as the pages.** The APIs use `SessionAuthentication`, so the browser sends its normal session cookie. No API token is created or kept in JavaScript. Anonymous requests get **403**.
3. **Role checks** use the DRF permission classes in `core/permissions.py`:
   - `IsHROrAdmin` for company figures.
   - `HasEmployeeRecord` for self-service figures.
   - An employee calling a company endpoint gets **403**, and so does a super admin calling `/api/me/...` without an employee record.
4. **Own data only.** The `/api/me/...` endpoints take no employee ID. The record always comes from `request.user.employee`. A `?employee=` parameter is ignored, so nobody can ask for someone else's figures. This satisfies "employees must only be able to view their own attendance, leave and payroll records".
5. **Validated input.** `?months=` goes through a DRF serializer (whole number 3 to 12, default 6). Anything else gets **400** with the field error.
6. **`null` means no data**, and the chart shows a gap. A month before someone joined, a month before attendance tracking began, or a month without issued payroll is never drawn as zero.
7. **JSON only in production.** `config/settings/production.py` turns off DRF's browsable HTML API. In development it stays on, so the endpoints can be tried in a browser or Postman while logged in.

## 12.4 How the Numbers Are Worked Out

**Attendance rate** (`selectors.attendance_rate_trend`) uses the same rules as the attendance module (§9). The dashboard and the employee's own attendance page therefore always agree. A test checks this.

```
attended = present + late + work-from-home days + ½ × half days   (weekend work included)
expected = working days employed so far
           − approved-leave days without a record
           − today, if not recorded yet
rate     = attended ÷ expected × 100, capped at 100
```

- **Faster than calling the attendance module per person.** It loads all employees, attendance and approved leave in three queries and counts in Python, instead of calling `monthly_summary` for every employee and month.
- **Days before the first attendance record in the system are not counted.** When a company starts using the portal, earlier days were not tracked, so they are not absences. The chart note says when tracking began if that date falls inside the period shown.

**Payroll cost** (`selectors.payroll_trend`) sums **processed and paid** payroll per month. Drafts can still change and employees cannot see them, so they are left out. Net pay and deductions are stacked because together they make gross earnings: *Net = Basic + Allowances + Bonus − Deductions*.

**Department distribution** reuses `selectors.department_distribution()`, which counts current employees (active and on notice) in active departments.

## 12.5 Chart Design

| Decision | Why |
|---|---|
| Line for attendance, stacked bars for pay, ranked horizontal bars for departments | Change over time, part-to-whole of gross pay, and comparing sizes. No pie or donut, because close values are hard to compare in one |
| One y-axis per chart; never two scales | Two measures (money and %) go in two charts |
| Two series colours, blue `#257de0` and orange `#f47230` | Checked with a colour-vision validator: they stay distinguishable for colour-blind readers (CVD ΔE 26.6) and in normal vision (ΔE 35.2). Orange is just under 3:1 contrast on white, so every chart also has labels and a table view |
| Legend only when there are two series; the line chart labels its latest value; department bars are labelled at the end instead of having an x-axis | Colour never has to be decoded alone. Not every point gets a number |
| Attendance axis starts near the lowest value, not at 0 | Rates sit between 90% and 100%. A zero baseline would flatten every change. The axis labels show the range |
| 2px white gap between stacked segments, rounded bar ends, 2px lines, 8px points with a white ring | Thin, quiet marks. The gap separates segments without borders |
| Tooltips with Indian digit grouping (₹20,33,030) and a crosshair on the line chart; payroll tooltips add gross and payslip count | Detail on demand. The axis uses short forms (₹20L) |
| "View as table" under every chart | Keyboard and screen-reader users, and anyone who wants exact values, can read every figure without hovering |
| Animations turned off when the user asks for reduced motion | Accessibility |
| Charts redraw on resize; on a phone the cards stack and month labels thin out instead of rotating | Responsive layout check |

## 12.6 New and Changed Files

| File | Change |
|---|---|
| `dashboard/api.py`, `dashboard/api_urls.py` | Five DRF API views; mounted at `/api/` |
| `dashboard/selectors.py` | `recent_months`, `month_label`, `attendance_tracking_start`, `attendance_rate_trend`, `payroll_trend` |
| `core/permissions.py` | `HasEmployeeRecord` |
| `static/js/charts.js` | Draws every `[data-chart]` card; table view; period filter; loading, empty and error states |
| `static/vendor/chartjs/` | Chart.js 4.6.3 (MIT licence included) |
| `dashboard/templates/dashboard/_chart_card.html`, `_range_filter.html`, `_analytics_scripts.html` | Reusable chart card, filter row, scripts |
| `dashboard/templates/dashboard/hr.html`, `super_admin.html`, `employee.html` | Trend rows and department chart |
| `dashboard/templates/dashboard/_department_distribution.html` | Removed (replaced by the department chart) |
| `dashboard/views.py` | Department rows no longer computed for the page (the API serves them) |
| `static/css/app.css` | Chart card, note, table view, colour tokens `--chart-1`, `--chart-2` |
| `config/urls.py`, `config/settings/production.py` | `/api/`; JSON-only renderer in production |
| `attendance/services.py` | Leave-today double subtraction fixed |
| `core/management/commands/seed_demo_data.py` | Defaults 180 days / 6 months; past pay notices marked read |
| `tests/test_phase8_dashboard_api.py` | 28 tests |
| `tests/test_phase3_employees.py` | The dashboard department check now reads the API |

## 12.7 How to Try It

```bash
python manage.py seed_demo_data     # adds older attendance and payroll; safe to run again
python manage.py runserver
```
1. Log in as `neha.hr`. Under **Trends**, hover the attendance line and a payroll bar. Switch to **Last 12 months**. Open **View as table**.
2. While logged in, open `http://127.0.0.1:8000/api/dashboard/payroll-trend/?months=12` to see the JSON in DRF's browsable API. `?months=20` returns a 400 error.
3. Log in as `ananya.rao`. **My trends** shows only Ananya's figures. `/api/dashboard/payroll-trend/` returns 403.
4. Narrow the browser to phone width: the cards stack and the charts redraw.

**Known limits (future scope):**
- no dark theme (the colour tokens are ready for one)
- charts are not cached, which is fine at this scale; a busy installation could cache the monthly figures
- no drill-down from a chart into the underlying records (the header links go to the full pages instead)

## 12.8 Test Cases

Run `python manage.py test tests`. Expected: **469 tests, OK** (441 from Phases 1–7, 28 from Phase 8). The clock is frozen at Wednesday 11 March 2026.

| ID | Test | Input | Expected result |
|---|---|---|---|
| TC-D01 | Month list | 4 months to Feb 2026 | Nov 2025 – Feb 2026 |
| TC-D02 | No attendance at all | | Six empty months, no tracking date |
| TC-D03 | Same rules as attendance module | Asha Feb (present, late, WFH, half day, absent, Saturday, 2 leave days); Mar | 25.0% and 85.7%, equal to `monthly_summary`; Kabir too |
| TC-D04 | Before tracking began | | Months are `null`, not 0 |
| TC-D05 | Company rate | Asha + Kabir in March | 92.9% = 13 ÷ 14 |
| TC-D06 | Before joining | Kabir in February | `null` |
| TC-D07 | Leave today | Asha on leave on 11 March | 85.7% (was 100% before the fix) |
| TC-D08 | Former employee | Asha left 1 March | March counts Kabir only |
| TC-D10 | Payroll | paid Jan, processed Feb × 2, draft Jan | Net 41,050 / 82,100; deductions; payslip counts; draft left out |
| TC-D11 | Payroll, one employee | | Own net only |
| TC-D12 | 12 months | | 12 labels |
| TC-D20 | Anonymous | 5 endpoints | 403 |
| TC-D21 | Employee on company endpoints | | 403 with message |
| TC-D22 | HR and super admin | | 200 |
| TC-D23 | Super admin on `/api/me/` | no employee record | 403 "not linked to an employee record" |
| TC-D24 | Own data | Kabir | Kabir's figures, not Asha's |
| TC-D25 | `?employee=` | Kabir passes Asha's ID | Ignored: still Kabir's |
| TC-D26 | POST | | 405 |
| TC-D30 | Shape | | title, unit, labels, series; default 6 months |
| TC-D31 | Tracking note | tracking starts inside / before the period | Note shown / not shown |
| TC-D32 | `?months=` | 12; 2, 13, "abc" | 12 labels; 400 with field error |
| TC-D33 | Payroll series | | `inr`, net + deductions, people |
| TC-D34 | Departments | 2 departments | Labels and counts, largest first |
| TC-D40 | HR dashboard | | 3 chart cards with API URLs, filter, 3 table views, local Chart.js |
| TC-D41 | Super admin dashboard | | Same charts |
| TC-D42 | Employee dashboard | | Own 2 charts; no company API URLs |
| TC-D43 | No employee record | | No charts |
| TC-D44 | Static files | | Chart.js and charts.js found locally |
