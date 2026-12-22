# 7. Phase 3: Departments, Designations and Employees

**Covers:** Module 2 (Employee Management), Module 3 (Department and Designation Management), employee self-service, and the demo-data command.
**Weeks:** 3 and 4 of the internship plan.

## 7.1 What Was Built

| Feature | Requirement | Where |
|---|---|---|
| Department create, edit, list (search, status filter, headcounts) | FR-3.1, FR-3.4 | `departments/views.py` |
| Department head (must work in that department) | FR-3.1 | `DepartmentForm` |
| Delete refused while employees or designations use it | FR-3.2 | `departments/services.py` |
| Designations per department, added through a Bootstrap modal | FR-3.3 | `department_detail.html`, `DesignationCreateView` |
| Add employee: login account and record created together in one transaction | FR-2.1 | `employees/services.py` (`onboard_employee`) |
| Unique employee IDs (`EMP0001`…), never reused | FR-2.2 | `core.IdentifierSequence`, `generate_employee_id` |
| Edit, view, search, filter, sort and paginate employees | FR-2.3, FR-2.5 | `employees/views.py` |
| End employment (resigned or terminated), rehire, delete only records created by mistake | FR-2.4 | `end_employment`, `rehire_employee`, `delete_employee` |
| Profile photos: validated, resized and re-encoded, served only after a permission check | FR-2.6, NFR-1 | `process_profile_image`, `employee_photo` view |
| Department, designation and reporting manager, with loop detection | FR-2.8 | `EmployeeForm`, `validate_reporting_manager` |
| Employee self-service: phone, address, emergency contact, photo | FR-2.7 | `SelfProfileForm`, `MyProfileEditView` |
| HR resets an employee's password (temporary password shown once) | FR-1.5 | `EmployeeResetPasswordView` |
| Give an HR admin or Super Admin an employee record | Architecture §2.3 | `link_user` field |
| Dashboards with workforce figures, department breakdown and recent joiners | FR-7.1 (partial) | `dashboard/selectors.py` |
| `seed_demo_data` command with fictional data | §5.3 | `core/management/commands/seed_demo_data.py` |

**Salary information** is entered in the Payroll module (Phase 6, see doc 10), which keeps a dated history of each employee's salary structure. The employee page has a **Salary** button.

## 7.2 Design Decisions (useful for the viva)

- **One transaction for onboarding.** Creating the login, taking the next employee ID and saving the record either all succeed or all roll back. If any step fails, no half-created employee is left behind.
- **A counter table for employee IDs.** "Find the highest ID and add one" fails in two ways: two HR users saving at the same moment can get the same number, and deleting the newest record lets its number be reused. `IdentifierSequence.next_value()` locks its counter row (`SELECT … FOR UPDATE`) inside the transaction, so each number is issued once. On first use it starts after the highest existing ID, so imported data is respected.
- **Exits are not deletions.** Resignations and terminations keep the record (needed for attendance, leave and payroll history) and disable the login. Hard delete is only for records created by mistake. Once attendance, leave or payroll rows exist, their `PROTECT` foreign keys make the database refuse it.
- **HR cannot change administrators' logins.** HR may edit any employee's job and contact details, but only a Super Admin can change an administrator's name, email or password, or end their employment. Without this rule, an HR admin could change a Super Admin's email and take over the account through "forgot password". This is enforced in `accounts.services.can_manage_account`, in the form (fields disabled) and in the services.
- **Photos are private and cleaned.** Uploaded images are checked by content, then re-encoded as JPEG at no more than 512 px. Re-encoding strips metadata such as GPS location and discards anything hidden in the file. Files get random names and are served only through `/employees/<id>/photo/` to HR, Super Admins or the employee themselves. The `/media/` folder is not served publicly at all.
- **Database rules as well as form rules.** Examples: the `exit_date >= joining_date` CHECK constraint, unique (department, designation title), and the unique employee ID. Two rules live in code because MySQL cannot express them: "not their own manager" (MySQL refuses CHECK constraints on AUTO_INCREMENT columns) and the reporting-loop check.
- **No N+1 queries.** The employee list uses `select_related`, so it runs a fixed 7 queries however many rows a page shows. A test checks this.
- **Self-service can't escalate.** The employee's form contains only contact fields. Extra fields posted by a crafted request (department, status, name) are ignored, and a test proves it.

## 7.3 New Files

```
core/models.py                    + IdentifierSequence
core/management/commands/seed_demo_data.py
core/templatetags/portal_tags.py  + {% avatar %} tag (photo or initials)
departments/  models.py services.py forms.py views.py urls.py admin.py
              templates/departments/ (list, form, detail with modal, designation form)
              migrations/0001_initial.py, 0002_initial.py
employees/    models.py services.py forms.py views.py urls.py admin.py
              templates/employees/ (list, form, detail with exit modal, credentials, my_profile_form)
              migrations/0001_initial.py
dashboard/    selectors.py, views.py and templates updated with workforce data
templates/partials/_avatar.html
static/js/app.js                  + department → designation filter, modal re-open, link-account toggle
tests/test_phase3_departments.py, tests/test_phase3_employees.py
```

## 7.4 URL Map

| URL | Name | Who |
|---|---|---|
| `/departments/` · `/departments/new/` | `departments:list` · `create` | HR, SA |
| `/departments/<id>/` · `/edit/` · `/delete/` (POST) | `detail` · `update` · `delete` | HR, SA |
| `/departments/<id>/designations/new/` (POST, modal) | `designation_create` | HR, SA |
| `/departments/designations/<id>/edit/` · `/delete/` (POST) | `designation_update` · `designation_delete` | HR, SA |
| `/employees/` · `/employees/new/` | `employees:list` · `create` | HR, SA |
| `/employees/<id>/` · `/edit/` | `detail` · `update` | HR, SA |
| `/employees/<id>/end-employment/` · `/rehire/` · `/delete/` · `/reset-password/` (POST) | `exit` · `rehire` · `delete` · `reset_password` | HR (Employee-role records), SA (all) |
| `/employees/<id>/photo/` | `photo` | HR, SA, the employee |
| `/employees/me/edit/` | `my_profile_edit` | anyone with an employee record |

## 7.5 How to Try It

```bash
python manage.py migrate
python manage.py seed_demo_data          # fictional company: 5 departments, 2 HR admins, 25 employees
python manage.py runserver
```
Demo logins (password `Demo@12345` unless you pass `--password`):

| Role | Username |
|---|---|
| Super Admin | your existing superuser, or `admin` if none existed |
| HR Administrator | `neha.hr`, `vikram.hr` |
| Employee | printed by the command, e.g. `ananya.rao` |

Suggested walk-through: log in as `neha.hr`, then **Departments**, open *Engineering*, **Add** a designation (try a duplicate title to see the modal error). Then **Employees → Add employee**: pick a department and watch the designation list filter, upload a photo, save, and note the temporary password. Open the new employee, then **More → End employment**. Finally log in as an employee and open **My Profile → Edit contact details**.

## 7.6 Test Cases

Run `python manage.py test tests`. Expected: **148 tests, OK** (81 from Phases 1–2, 67 from Phase 3).

| ID | Test | Input | Expected result |
|---|---|---|---|
| TC-D01 | Create department | name `Finance`, code `fin` | Saved; code stored as `FIN` |
| TC-D02 | Duplicate name | `finance` when `Finance` exists | "Already exists"; not saved |
| TC-D03 | Duplicate or invalid code | `fin`, `L E G` | Rejected |
| TC-D04 | Assign head | employee of the department | Saved |
| TC-D05 | Head from another department | outside employee | Field error |
| TC-D06 | Delete empty department | no designations or employees | Deleted |
| TC-D07 | Delete department in use | has designations or employees | Refused with a reason |
| TC-D08 | Headcount | 1 active + 1 resigned | Headcount 1 |
| TC-D09 | Add designation through the modal | `Tech Lead` | Saved |
| TC-D10 | Duplicate designation | `software engineer` in same department | Error; modal reopens |
| TC-D11 | Same title elsewhere | same title, other department | Allowed |
| TC-D12 | Delete designation in use | held by an employee | Refused |
| TC-D13 | Employee access | Employee opens department pages | 403 |
| TC-E01 | Add employee | valid form | EMP0001, Employee-role login, username generated, temp password shown once |
| TC-E02 | ID sequence | create, create, delete, create | EMP0001, EMP0002, then EMP0003 (no reuse) |
| TC-E03 | Seeding from existing IDs | existing EMP0041, counter missing | Next is EMP0042 |
| TC-E04 | Counter outside transaction | `next_value` with no transaction | RuntimeError |
| TC-E05 | Duplicate email or username | existing values | Rejected; nothing created |
| TC-E06 | Required fields | blank name, email, phone, DOB | Field errors |
| TC-E07 | Designation from another department | mismatched pair | Field error |
| TC-E08 | Under 18 at joining | DOB 2008, joining 2025 | "At least 18" |
| TC-E09 | Future DOB, far-future joining | +400 days | Both rejected |
| TC-E10 | Invalid phone | `12-34` | Rejected |
| TC-E11 | On notice without exit date | status On notice | Field error |
| TC-E12 | Exit status on the form | `RESIGNED` | Not a valid choice |
| TC-E13 | Photo processing | 1200×900 PNG | Stored as JPEG ≤ 512 px under a random name |
| TC-E14 | Fake photo | text file named `.jpg` | Rejected |
| TC-E15 | Link administrator | existing HR admin | Record created; role unchanged; no new login |
| TC-E16 | Edit employee | new phone, name, email | Saved on both Employee and User; ID unchanged |
| TC-E17 | Manager loop | A manages B; set B as A's manager | "Already reports" error |
| TC-E18 | Account-takeover guard | HR edits a Super Admin's email | Email unchanged; job and contact fields saved |
| TC-E19 | Photo replacement | upload twice | Old file deleted after commit |
| TC-E20 | End employment | Resigned, date | Status and date saved, login disabled, head and manager links cleared |
| TC-E21 | Exit before joining | 2020 date | Refused |
| TC-E22 | Rehire | former employee | Active, exit date cleared, login enabled |
| TC-E23 | Own or Super Admin exit by HR | HR acts on self or on SA | Refused |
| TC-E24 | Delete record | mistaken record | Employee and its login removed; administrators keep their login |
| TC-E25 | Password reset | HR on employee / HR on SA | Works / refused |
| TC-E26 | List filters | default, exited, all, search, department, type | Correct rows |
| TC-E27 | Pagination | 23 employees | 15 per page |
| TC-E28 | Query count | 2 rows vs 12 rows | Same number of queries |
| TC-E29 | Employee access | Employee opens HR pages and actions | 403 |
| TC-E30 | Self-service limits | posts department, status, name | Only contact fields change |
| TC-E31 | Own photo | upload and fetch | 200, `image/jpeg`, private cache |
| TC-E32 | Other people's photos | Employee / HR / anonymous | 403 / 200 / login redirect |
| TC-E33 | Public media URL | `/media/profiles/…` | 404 |
| TC-E34 | Tenure text | various dates | "2 yrs 2 mos", "1 yr", "Less than a month" |
| TC-E35 | Dashboards | HR and Employee | Workforce figures; own record |
| TC-E36 | Seed command | run twice | 5 departments, 8 employees, heads set, only example.com emails |
| TC-E37 | Seed in production | DEBUG False | Refused |
