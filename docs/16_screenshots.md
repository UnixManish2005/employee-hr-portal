# 16. Screenshots

These 25 screenshots were taken from the **production-mode rehearsal** (production settings, Gunicorn, HTTPS, MariaDB) with the fictional demo company from `seed_demo_data`. No real personal information appears in any of them. They are JPEG files at twice screen resolution, so they stay sharp in a printed report.

Use the caption column as the figure caption. Number the figures to suit your report ("Figure 5.1" and so on).

## 16.1 Catalogue

| # | File | Role | Page | Suggested caption | Shows |
|---|---|---|---|---|---|
| 1 | `01_login.jpg` | Anyone | `/accounts/login/` | Login page | Sign-in form, forgot-password link |
| 2 | `02_super_admin_dashboard.jpg` | Super Admin | `/dashboard/admin/` | Super Admin dashboard | Organisation KPIs, today's attendance, attendance-rate and payroll-cost charts, Administration menu |
| 3 | `03_hr_admin_management.jpg` | Super Admin | `/accounts/hr-admins/` | Managing HR administrators | List, status, actions |
| 4 | `04_system_settings.jpg` | Super Admin | `/system/settings/` | System settings | Company name and address, office start time, grace minutes, half-day hours, unpaid-leave rule |
| 5 | `05_hr_dashboard.jpg` | HR Admin | `/dashboard/hr/` (full page) | HR dashboard with analytics | KPI tiles, today's attendance, attendance-rate and payroll-cost charts, pending leave, payroll status, headcount by department, recent joiners |
| 6 | `06_employee_list.jpg` | HR Admin | `/employees/` | Employee directory with search and filters | Photos or initials, IDs, departments, status badges |
| 7 | `07_employee_detail.jpg` | HR Admin | `/employees/<id>/` | Employee profile | Job, contact and employment details; actions |
| 8 | `08_add_employee_form.jpg` | HR Admin | `/employees/new/` | Adding an employee | Form sections; the ID is generated on save |
| 9 | `09_department_detail.jpg` | HR Admin | `/departments/<id>/` | Department with designations and staff | Head, designations, members |
| 10 | `10_attendance_monitor.jpg` | HR Admin | `/attendance/monitor/` | Daily attendance monitor | Status of every employee for the chosen day, filters, Record action |
| 11 | `11_leave_requests.jpg` | HR Admin | `/leave/requests/` | Leave requests awaiting decision | Filters, status badges, days |
| 12 | `12_leave_review.jpg` | HR Admin | `/leave/<id>/` | Reviewing a leave request | Request, balances, colleagues on leave, approve or reject with remarks |
| 13 | `13_payroll_month.jpg` | HR Admin | `/payroll/?month=2026-11` | Monthly payroll run | Status counts, net payout, per-employee rows |
| 14 | `14_payroll_detail.jpg` | HR Admin | `/payroll/<id>/` | Payroll calculation detail | Earnings, deductions, unpaid leave, net; life-cycle actions |
| 15 | `15_salary_structures.jpg` | HR Admin | `/payroll/salaries/` | Salary structures | Current structure per employee, "Missing only" filter |
| 16 | `16_reports.jpg` | HR Admin | `/reports/` | Reports centre | The five reports |
| 17 | `17_payroll_report.jpg` | HR Admin | `/reports/payroll/?month=2026-11` | Payroll report preview with PDF and Excel export | Filters, totals, download buttons |
| 18 | `18_announcements.jpg` | HR Admin | `/notifications/announcements/` | Company announcements | List and create |
| 19 | `19_employee_dashboard.jpg` | Employee | `/dashboard/me/` (full page) | Employee self-service dashboard | Check-in, leave balances, own attendance-rate and pay charts |
| 20 | `20_notifications_dropdown.jpg` | Employee | Bell menu | In-app notifications | Unread badge, announcements, payslip and salary notices |
| 21 | `21_my_attendance.jpg` | Employee | `/attendance/` | Employee's own attendance history | Monthly summary, percentage, day list |
| 22 | `22_apply_for_leave.jpg` | Employee | `/leave/apply/` | Applying for leave | Leave type, dates, available balance |
| 23 | `23_my_payslips.jpg` | Employee | `/payroll/my/` | Employee's payslips | Own processed payslips only |
| 24 | `24_payslip_pdf.jpg` | Employee | Payslip PDF, page 1 | Generated PDF payslip | Earnings and deductions, net pay in figures and words, formula |
| 25 | `25_phone_hr_dashboard.jpg` | HR Admin | `/dashboard/hr/` on an iPhone 13 | Responsive layout on a phone | Collapsed menu, stacked tiles |

## 16.2 Checklist for your own screenshots

To retake them on your own deployment (for example to show your public URL in the address bar):

- [ ] Run `python manage.py seed_demo_data` (or `--force` on the server) so pages have realistic, fictional data
- [ ] Use a desktop window about 1366 × 860 px; zoom 100%
- [ ] Close success and info messages before capturing
- [ ] Log in as each role: `admin`, `neha.hr` and `ananya.rao` (password `Demo@12345`). Change these passwords if the site is public
- [ ] Capture each page in the table above
- [ ] Capture one PDF and one Excel report opened in their viewers, and one payslip PDF
- [ ] Capture the 403 page an employee gets on `/payroll/`, to show access control working
- [ ] Capture one phone-sized view (browser developer tools, device toolbar)
- [ ] Check every capture for anything personal: browser bookmarks, other tabs, your real email address
- [ ] Optionally capture the terminal running `./scripts/quality.sh` (all gates passing) and `scripts/smoke_test.py` (16/16), for the testing and deployment chapters

## 16.3 How these were taken

`docs/screenshots/` was produced by a Playwright script driving Chromium against the local production server described in [14_deployment.md §14.6](14_deployment.md). The same run downloaded the November 2026 payroll report as PDF and Excel and an employee's payslip, and checked that an employee is refused `/payroll/` with 403. The browser console showed no errors other than that expected 403. The payslip image was rendered from the downloaded PDF with `pdftoppm`.
