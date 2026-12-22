# 6. Phase 2: Authentication, Access Control and Base Layout

**Covers:** Module 1 (Authentication and User Management), role-based access control, the shared page layout, system settings, and a first version of the three dashboards.
**Weeks:** 2 and 4 of the internship plan.

## 6.1 What Was Built

| Feature | Requirement | Where |
|---|---|---|
| Login with username **or** email | FR-1.1 | `accounts/backends.py`, `accounts/forms.py` (`LoginForm`) |
| Lockout after 5 failed logins (15 minutes, per username + IP) | NFR-1 | `accounts/services.py` (throttling functions) |
| Logout (POST only) | FR-1.1 | `accounts/views.py` (`PortalLogoutView`) |
| Password change | FR-1.4 | `PortalPasswordChangeView` |
| Forgot password: emailed one-hour reset link | FR-1.3 | `PortalPasswordReset*` views, `templates/registration/` |
| Forced password change at first login | FR-1.8 | `core/middleware.py` |
| Super Admin manages HR Administrators (create, edit, deactivate, reset password) | FR-1.6 | `HRAdmin*` views |
| Temporary passwords shown once, then discarded | NFR-1 | `HRAdminCredentialsView` |
| Role checks for function views, class views and APIs | NFR-1 | `core/decorators.py`, `core/mixins.py`, `core/permissions.py` |
| Sidebar menu built from the user's role | UI requirement | `core/navigation.py`, `templates/partials/_sidebar.html` |
| Editable system settings (single row) | Super Admin requirement | `core/models.py` (`SystemSetting`), `core/views.py` |
| Upload and phone validators, ready for Phase 3 | NFR-1 | `core/validators.py` |
| Three role dashboards (account figures for now) | FR-7 | `dashboard/` |
| Custom 403, 404, 500 and CSRF-failure pages | Usability | `templates/` |

## 6.2 New and Changed Files

```
config/settings/base.py          + core app, auth backend, middleware, context processor, cache, message tags
config/settings/development.py   + quieter logging while tests run
config/urls.py                   + accounts/, dashboard/, system/ routes; "/" redirects to the dashboard

core/
├── models.py                    TimeStampedModel + SystemSetting
├── decorators.py                @role_required, @hr_required, @super_admin_required
├── mixins.py                    RoleRequiredMixin, HRRequiredMixin, SuperAdminRequiredMixin, BootstrapFormMixin
├── permissions.py               DRF: IsHROrAdmin, IsSuperAdmin
├── middleware.py                ForcePasswordChangeMiddleware
├── navigation.py                role-based sidebar definition
├── context_processors.py        settings, navigation and unread count for every template
├── validators.py                validate_image_file, phone_validator
├── forms.py · views.py · urls.py · admin.py
├── templatetags/portal_tags.py  query_replace, initials, form_field
├── templates/core/system_settings.html
└── migrations/0001_initial.py

accounts/
├── backends.py                  UsernameOrEmailBackend
├── services.py                  create_user_account, temporary passwords, login throttling
├── forms.py · views.py · urls.py
└── templates/accounts/          profile, hr_admin_list, hr_admin_form, hr_admin_credentials

dashboard/
├── selectors.py · views.py · urls.py
└── templates/dashboard/         super_admin, hr, employee, _recent_users

templates/
├── base.html · auth_base.html
├── partials/                    _sidebar, _topbar, _messages, _pagination, _form_field, _stat_card
├── registration/                login, password change, password reset pages and email
└── 403.html · 403_csrf.html · 404.html · 500.html

static/
├── css/app.css                  theme (navy, light blue, grey, green, red)
├── js/app.js                    alert auto-dismiss, confirm dialogs, copy button, show password
└── vendor/                      Bootstrap 5.3 and Bootstrap Icons (bundled locally so demos work offline)

tests/
├── helpers.py
├── test_phase2_auth.py
├── test_phase2_access.py
└── test_phase2_core.py
```

## 6.3 URL Map

| URL | Name | Who |
|---|---|---|
| `/` | redirects to `/dashboard/` | logged in |
| `/accounts/login/` | `accounts:login` | anyone |
| `/accounts/logout/` (POST) | `accounts:logout` | logged in |
| `/accounts/password/change/` | `accounts:password_change` | logged in |
| `/accounts/password/reset/` | `accounts:password_reset` | anyone |
| `/accounts/password/reset/<uid>/<token>/` | `accounts:password_reset_confirm` | link holder |
| `/accounts/profile/` | `accounts:profile` | logged in |
| `/accounts/hr-admins/` | `accounts:hr_admin_list` | Super Admin |
| `/accounts/hr-admins/new/` | `accounts:hr_admin_create` | Super Admin |
| `/accounts/hr-admins/<id>/edit/` | `accounts:hr_admin_update` | Super Admin |
| `/accounts/hr-admins/<id>/toggle-active/` (POST) | `accounts:hr_admin_toggle` | Super Admin |
| `/accounts/hr-admins/<id>/reset-password/` (POST) | `accounts:hr_admin_reset_password` | Super Admin |
| `/dashboard/` | `dashboard:home` (redirects by role) | logged in |
| `/dashboard/admin/` · `/dashboard/hr/` · `/dashboard/me/` | role dashboards | SA · HR and SA · everyone |
| `/system/settings/` | `core:system_settings` | Super Admin |

## 6.4 Design Notes (useful for the viva)

- **Why a custom backend?** Users often remember their work email rather than a username. `UsernameOrEmailBackend` accepts both and is case-insensitive. When an account does not exist, it still runs the password hasher, so response time does not reveal which accounts exist.
- **Why is logout POST-only?** A GET logout could be triggered by an image tag on another site. Django 5 requires POST, so the top bar uses a small form with a CSRF token.
- **Why the same reset message for unknown emails?** Showing "email not found" would let anyone discover which emails have accounts (account enumeration).
- **How the lockout works:** failed attempts are counted in the cache under a hash of the username and IP address. After 5 failures the form refuses even a correct password for 15 minutes. `REMOTE_ADDR` is used rather than `X-Forwarded-For` because the latter can be forged by the client. The default cache is per-process; production with several workers should use a shared cache (database or Redis), set through `CACHE_BACKEND`.
- **Temporary passwords** are random, 12 characters, and mix upper case, lower case, digits and symbols. They are kept in the session only long enough to display once.
- **Hidden links are not security.** The sidebar hides links an employee cannot use, but every view also checks the role on the server. Tests call each protected URL directly as each role.
- **Menu items for modules not built yet** are skipped automatically (`NoReverseMatch` is caught). The menu fills in as each phase adds its URLs.

## 6.5 How to Try It

1. Apply the new migration: `python manage.py migrate`
2. Start the server: `python manage.py runserver`
3. Open http://127.0.0.1:8000/. You are sent to the login page.
4. Log in as the superuser created in Phase 1. You land on the Super Admin dashboard.
5. **HR Administrators → Add HR administrator.** Fill in the form and note the temporary password shown.
6. Open a private browser window, log in as the new HR admin with the temporary password, and you are sent to **Change password**. Other pages stay blocked until the password is changed.
7. **Forgot password:** log out, click *Forgot password?*, and enter a user's email. In development the email, with its link, is printed in the terminal running `runserver`.
8. **Lockout:** enter a wrong password 5 times, then the correct one. It is refused for 15 minutes.
9. **Access control:** logged in as the HR admin, open `/system/settings/`. You get the "Access denied" page.
10. **Mobile:** narrow the browser window. The sidebar becomes a slide-out menu behind the ☰ button.

## 6.6 Test Cases

Run them with `python manage.py test tests`. Expected result: **81 tests, OK** (8 from Phase 1, 73 from Phase 2).

| ID | Test | Input | Expected result |
|---|---|---|---|
| TC-A01 | Login with username | valid username and password | Redirect to dashboard; session created |
| TC-A02 | Login with email | email in capitals and password | Logged in |
| TC-A03 | Wrong password | valid username, wrong password | Error shown; no session |
| TC-A04 | Unknown user | non-existent username | Same error as TC-A03 |
| TC-A05 | Inactive account | deactivated user | Login refused |
| TC-A06 | Lockout | 5 wrong attempts, then correct password | "Too many failed attempts"; no session |
| TC-A07 | Counter reset | 4 failures, success, 1 failure, success | Final login succeeds |
| TC-A08 | `next` parameter | `?next=/accounts/profile/` | Redirect to profile |
| TC-A09 | Open redirect | `next=https://evil.example.net/` | Ignored; redirect to dashboard |
| TC-A10 | Logout by POST | POST `/accounts/logout/` | Session ended; redirect to login |
| TC-A11 | Logout by GET | GET `/accounts/logout/` | 405; still logged in |
| TC-A12 | Change password | correct old password, strong new password | Password changed; still logged in |
| TC-A13 | Wrong old password | wrong old password | Form error; password unchanged |
| TC-A14 | Weak passwords | `short`, `password123`, `12345678901` | Each rejected |
| TC-A15 | Confirmation mismatch | different confirmation | Form error |
| TC-A16 | First login | account created with a temporary password | Every page redirects to password change; logout still works |
| TC-A17 | Clearing the flag | change the temporary password | Flag cleared; pages open normally |
| TC-A18 | Reset for known email | registered email | One email with a reset link |
| TC-A19 | Reset for unknown email | unregistered email | Same confirmation page; no email sent |
| TC-A20 | Reset for inactive user | email of a deactivated user | No email sent |
| TC-A21 | Full reset flow | follow link, set new password | New password works |
| TC-A22 | Invalid token | tampered link | "Invalid or has expired" |
| TC-R01 | Role dashboards | log in as each role | SA → admin, HR → hr, Employee → me |
| TC-R02 | Anonymous access | open dashboard logged out | Redirect to login with `next` |
| TC-R03 | Super Admin pages | HR and Employee open SA URLs | 403 for each URL; 200 for SA |
| TC-R04 | Super Admin actions | HR and Employee POST toggle or reset | 403 |
| TC-R05 | HR dashboard | Employee opens it | 403 |
| TC-R06 | Django admin | HR and Employee open `/admin/` | Sent to admin login; SA gets 200 |
| TC-R07 | Wrong-role target | SA edits an employee through the HR-admin screen | 404 |
| TC-R08 | Employee menu | build menu for Employee | No HR or administration links |
| TC-H01 | Create HR admin | valid form | Role HR_ADMIN, must change password, no admin site access |
| TC-H02 | Show password once | open credentials page twice | Shown the first time only |
| TC-H03 | Duplicate email | existing email in other letter case | "Already exists"; nothing created |
| TC-H04 | Duplicate or invalid username | taken name, `bad name!` | Rejected |
| TC-H05 | Deactivate and reactivate | toggle twice | Login blocked, then allowed |
| TC-H06 | Reset password | POST reset | Old password stops working; new temporary password works |
| TC-H07 | Search and filter | `q=meera`, `status=inactive` | Only matching rows |
| TC-S01 | Settings row | `load()` twice, then delete | Always exactly one row |
| TC-S02 | Update settings | valid values | Saved |
| TC-S03 | Invalid settings | blank name, 25:99, 999 minutes, 20 hours | Field errors for each |
| TC-V01 | Image upload | valid PNG and JPEG | Accepted |
| TC-V02 | Fake image | PHP code saved as `.jpg` | "Not a valid image" |
| TC-V03 | Disguised format | GIF named `.png` | Rejected |
| TC-V04 | Oversized image | file above the limit | Rejected |
| TC-V05 | Phone numbers | valid and invalid examples | Validated correctly |
| TC-E01 | Unknown URL | `/this-page-does-not-exist/` | Custom 404 page |
