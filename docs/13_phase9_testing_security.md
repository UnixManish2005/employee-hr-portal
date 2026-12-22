# 13. Phase 9: Testing and Security

**Covers:** NFR-1 (security), NFR-4 (performance), NFR-5 (integrity), NFR-7 (testability), and the "Testing and security" week.
**Week:** 10 of the internship plan.

## 13.1 What Was Done

| Activity | Result | Where |
|---|---|---|
| Permission audit of all 89 URLs: an access matrix plus role sweeps | Every URL classified; no unauthorised access found; refused requests change nothing | `tests/test_phase9_security.py` |
| CSRF, XSS, open-redirect, upload, password and cookie checks | All pass | same file |
| Query-count tests (N+1 detection) on six busy pages | Query counts stay flat as rows grow | same file |
| Coverage report (statements and branches) | 94.2% → **95.4%** | `.coveragerc`, `coverage.txt` |
| Tests for the branches the report showed as untested | 17 new tests; the protected photo download is now tested end to end | `tests/test_phase9_edge_cases.py` |
| Lint (ruff), security lint (bandit), dependency audit (pip-audit) | Clean; one advisory assessed as not applicable | `ruff.toml`, `scripts/quality.sh` |
| `check --deploy` as a pass/fail gate | No issues (2 deliberate HSTS choices silenced) | `config/settings/production.py` |
| Security hardening | Uploads decoded only as JPEG/PNG; image-size limit; shared cache for login lockout | see §13.6 |
| One command for every gate | `./scripts/quality.sh` | `scripts/` |

## 13.2 Test Strategy

| Level | What it checks | Example |
|---|---|---|
| Unit (services, selectors, helpers) | Business rules without HTTP | Net salary formula, leave overlap, attendance % |
| Integration (views via Django's test client) | URL, permission, form, service, template and database together | HR approves leave; the balance and notification change |
| Security sweep | Every URL for every role | Employee POSTs to `payroll:delete` → 403, data unchanged |
| Performance | Number of SQL queries per page | Employee list: same query count for 3 or 12 employees |
| Browser (Playwright, run during development) | Layout, JavaScript, charts, downloads on desktop and phone | Screenshots reviewed in each phase |

**Rules followed in every test file:**
- The clock is frozen (Wednesday 11 March 2026), so date rules give the same answer every day.
- Data is created through the real services (`onboard_employee`, `run_payroll`), not by writing rows directly, so tests use the same paths as the app.
- Uploaded files and PDFs go to a temporary media folder, which is deleted after the run.
- The suite runs on **MySQL/MariaDB and SQLite**. Both are run before a phase is signed off.

## 13.3 Test Suite Summary

| File | Tests | Covers |
|---|---|---|
| `test_phase1_setup.py` | 8 | Settings, apps, health check, custom user |
| `test_phase2_auth.py` | 31 | Login, lockout, first-login password change, reset, HR admin management |
| `test_phase2_access.py` | 32 | Role decorators, menus, dashboards per role |
| `test_phase2_core.py` | 10 | Validators, form styling, error pages |
| `test_phase3_departments.py` | 19 | Departments and designations |
| `test_phase3_employees.py` | 48 | Onboarding, IDs, exit, rehire, self-service, seed command |
| `test_phase4_attendance.py` | 74 | Check-in/out, Late and Half Day rules, HR corrections, monthly summary |
| `test_phase5_leave.py` | 70 | Balances, overlap, approval workflow, cancellation, HR recording |
| `test_phase6_payroll.py` | 95 | Salary structures, calculation, life cycle, payslip PDFs, access |
| `test_phase7_notifications_reports.py` | 54 | Notification events, announcements, five reports in three formats |
| `test_phase8_dashboard_api.py` | 28 | Chart data, DRF APIs, chart cards |
| `test_phase9_security.py` | 34 | Access matrix, sweeps, CSRF, XSS, redirects, uploads, passwords, cookies, queries, error pages |
| `test_phase9_edge_cases.py` | 17 | Photo download, rule messages, payroll filters and messages |
| **Total** | **519** | **OK on MariaDB and SQLite** |

**Coverage by app** (statements + branches; migrations and tests excluded):

| App | Coverage | App | Coverage |
|---|---|---|---|
| accounts | 94.6% | leave_management | 95.1% |
| attendance | 96.4% | notifications | 95.1% |
| core | 95.7% | payroll | 94.8% |
| dashboard | 98.8% | reports | 97.2% |
| departments | 96.4% | config | 91.3% |
| employees | 94.0% | **Total** | **95.4%** |

The remaining lines are mostly defensive branches, such as a service error that the form already prevents, or a file that disappears between two steps. `quality.sh` fails if coverage drops below 90%.

## 13.4 Permission Audit

The audit is a test, not a one-off document, so it keeps checking as the code changes.

1. **Access matrix.** `ACCESS` lists every URL with one of six classes:

   | Class | Meaning | URLs |
   |---|---|---|
   | Public | No login needed (login, password reset, health) | 7 |
   | Login | Any signed-in user; the view shows only their own data | 16 |
   | Own | Signed-in user for their own object; HR for anyone's | 4 |
   | Self | Only the owner, even HR (notifications) | 2 |
   | HR | HR administrators and super admins | 52 |
   | Super admin | Super admins only | 8 |

2. **Completeness.** `test_every_url_is_classified` walks Django's URL resolver. If someone adds a URL and forgets to classify it, the test fails.

3. **Sweeps.**
   - Anonymous, employee, HR and super-admin clients request every URL with GET and POST. URLs that take an ID point at another employee's records (Kabir's leave, payroll, balance or notification) or another HR admin's account.
   - Expected answers: a login redirect (or 403 for APIs) for anonymous users, and 403 for the wrong role. Someone else's object gives 404, so the portal never confirms that it exists.

4. **Nothing changes.** Before and after each sweep, the test takes a snapshot of every table that matters: users and passwords, employment status, leave, balances, attendance, salaries, payroll, notifications and settings. They must be identical.

5. **The audit can fail (mutation check).** The audit was checked by breaking the code on purpose:
   - Removing `@hr_required` from `payroll:delete` made the employee sweep fail.
   - Replacing the ownership lookup in `leave_management:detail` with a plain lookup made it fail too.
   - Both changes were then reverted.
   - The payroll mutation still changed no data, because the payroll service also refuses non-HR users. The view check and the service check are two independent layers.

## 13.5 Security Checklist (OWASP Top 10, 2021)

| # | Risk | How the portal handles it | Tested by |
|---|---|---|---|
| A01 | Broken access control | Role decorators on every view; object lookups scoped to the user (404 for others); self-service APIs take no ID; services check the acting user again | Access matrix and sweeps; per-module access tests |
| A02 | Cryptographic failures | PBKDF2 password hashes; HTTPS redirect, HSTS and secure cookies in production; secrets only in environment variables | `PasswordStorageTests`, `SessionAndCookieTests`, `check --deploy` |
| A03 | Injection | Django ORM only (no raw SQL); templates escape by default; Excel text cells forced to text (no formula injection) | `XSSTests` |
| A04 | Insecure design | Business rules in services, inside transactions; database constraints back the forms | Service tests in each phase |
| A05 | Security misconfiguration | `DEBUG=False` in production; custom 403/404/500 pages without stack traces; `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`; browsable API off in production | `ErrorPageTests`, `check --deploy --fail-level WARNING` |
| A06 | Vulnerable components | Supported versions (Django 5.2 LTS); `pip-audit` in the quality script | `quality.sh` step 3 |
| A07 | Identification and authentication failures | Password validators; lockout after 5 failures for 15 minutes; forced change of temporary passwords; session ends on browser close or after 8 hours; reset links expire in 1 hour | Phase 2 auth tests |
| A08 | Software and data integrity failures | CSRF tokens on every form and on API writes; Chart.js served from the project (no third-party CDN script) | `CSRFTests` |
| A09 | Logging and monitoring failures | Who approved leave, processed payroll or recorded attendance is stored with timestamps; Django logs errors | Audit fields checked in module tests |
| A10 | Server-side request forgery | The portal never fetches URLs supplied by users | Not applicable |

**Static analysis results:**

| Tool | Result |
|---|---|
| ruff (pyflakes, pycodestyle, bugbear, Django rules) | Clean. It found 5 unused imports, 1 unused loop variable, 1 ambiguous name and 4 over-long lines, all fixed. None were bugs. |
| bandit | Clean. Three low-severity findings were reviewed and marked with the reason: a session-key name mistaken for a password, the seed command's random generator (fake demo data), and `xml.sax.saxutils.escape` (it escapes text for PDFs; nothing is parsed). |
| pip-audit | One advisory, **GHSA-rr9w-vmjp-9cg9** in Pillow 13.0.0, with no fixed version yet. It needs `ImageMath` division on a crafted TIFF. The portal never uses `ImageMath`, and uploads are decoded only as JPEG or PNG (§13.6), so it does not apply. It is ignored by ID in `quality.sh`, with this reason. Remove the ignore once Pillow releases a fix. |
| `check --deploy` | No issues. `security.W005` (HSTS for subdomains) and `security.W021` (HSTS preload) are silenced on purpose: a shared host's subdomains are not ours to force onto HTTPS, and preload needs the domain owner. `W005` comes back if `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS=True`. |

## 13.6 Hardening Done in This Phase

| Change | Why |
|---|---|
| Uploaded photos are opened with `Image.open(..., formats=("JPEG", "PNG"))` | A TIFF or other file renamed `.png` never reaches Pillow's other decoders, where most image-library vulnerabilities are found |
| Images over 40 megapixels are refused before resizing | A "decompression bomb" (a few KB that decode to gigabytes) could exhaust the server's memory |
| The "Only JPG and PNG" message for GIF, BMP, TIFF and WEBP comes from checking the file's first bytes by hand | Keeps the clear message without decoding those formats |
| Production uses the database cache by default | The login lockout counter lives in the cache. Each Gunicorn worker has its own memory, so with the old per-process cache an attacker got 5 tries *per worker*. Needs `python manage.py createcachetable` once (in the Phase 10 deployment steps) |
| Two HSTS warnings silenced with reasons | Makes `check --deploy --fail-level WARNING` a real gate for everything else |

## 13.7 Bugs Found by Testing (whole project)

| Phase | Bug | Found by | Fix |
|---|---|---|---|
| 6 | Days shown as `1E+1` | Payslip test | Day formatting helper |
| 6 | Payslip PDFs were left behind in `media/` after tests | Inspecting the folder | Temporary media folder for test runs |
| 6 | Earnings and deductions totals on the payslip did not line up | Reviewing the rendered payslip | One paired earnings/deductions table |
| 7 | Payroll report counted "Processed: 1" instead of 27 | Browser check, then a test | Grouped query no longer split by the list's sort order |
| 7 | Report filter defaults leaked between requests | Code review, then a test | Defaults worked out per form |
| 7 | Payroll report summary used Western digit grouping (2,022,030) | Browser check | Indian grouping via `format_inr` (20,22,030) |
| 8 | Today on approved leave subtracted twice from attendance % (6 of 7 days shown as 100%) | Comparing chart data with the attendance module | Fixed in `monthly_summary`, with a regression test that fails without the fix |
| 8 | Months before attendance tracking began shown as 0% | Reviewing chart output | Shown as gaps, with an explanatory note |
| 9 | Login lockout could be bypassed across Gunicorn workers | Security review | Shared database cache in production |
| 9 | Photo uploads reached every Pillow decoder; no limit on image size | Dependency audit and security review | `formats=` and a pixel limit, with tests |
| 9 | The hardening above changed the GIF error message | Existing Phase 2 test | First-bytes check restores the message |
| 9 | `quality.sh` reported success after a failing test (`set -e` ignores a failure on the left of `&&`) | Running the script | Steps split onto separate lines |

## 13.8 How to Run

```bash
pip install -r requirements-dev.txt
./scripts/quality.sh                              # all six gates
python manage.py test tests                       # tests only (MySQL from .env)
DB_ENGINE=sqlite python manage.py test tests      # tests on SQLite
coverage run manage.py test tests && coverage html   # browsable report in htmlcov/
python manage.py test tests.test_phase9_security  # just the security audit
```

## 13.9 Test Cases (Phase 9)

Expected: **519 tests, OK** (469 from Phases 1–8, 50 from Phase 9).

| ID | Test | Expected result |
|---|---|---|
| TC-S01 | Every URL is in the access matrix | No URL missing; no stale entries |
| TC-S02 | Anonymous GET and POST to every non-public URL | Login redirect (403 for APIs); data unchanged |
| TC-S03 | Public pages | 200 or redirect |
| TC-S04 | Employee GET and POST to every HR, super-admin and other-person URL | 403, 404 or 405; data unchanged |
| TC-S05 | Employee's own pages | 200 |
| TC-S06 | HR on super-admin URLs | 403 or 405; data unchanged |
| TC-S07 | HR on HR pages | 200 or redirect |
| TC-S08 | HR opens another person's notification | 404; still unread |
| TC-S09 | GET to every action URL | Data unchanged |
| TC-S10 | Super admin on every admin and HR page | 200 or redirect |
| TC-S11 | POST without a CSRF token to every URL (and to login) | 403 with the CSRF page; data unchanged |
| TC-S12 | `<script>` in a leave reason and notification | Escaped on four pages |
| TC-S13 | `=HYPERLINK(...)` in a leave reason, Excel export | Stored as text |
| TC-S14 | Login with `next=https://…` or `next=//…` | Stays on the portal |
| TC-S15 | Uploads: real PNG; TIFF, GIF, BMP or WEBP renamed `.png`; script renamed `.jpg`; SVG; truncated PNG; 81-megapixel bomb | Accepted; "Only JPG and PNG"; "not a valid image"; "too large" |
| TC-S16 | Stored passwords | Hashed; strong hasher configured; 4+ validators |
| TC-S17 | Cookies and headers | HttpOnly, SameSite=Lax, expire at browser close, ≤ 12 h; `DENY`; `nosniff` |
| TC-S18 | Secret key and `.env` | Read from the environment; `.env` git-ignored |
| TC-S19 | Queries on six pages with 3 vs 12 employees | No more than 2 extra queries |
| TC-S20 | 404, 403 and 500 pages with `DEBUG=False` | Portal templates; no traceback |
| TC-E01 | Transparent PNG photo | Saved as an RGB JPEG ≤ 512 px with a white background |
| TC-E02 | Photo download | Owner and HR get it (`private`, `nosniff`); colleague 403; missing file 404 |
| TC-E03 | Invalid self-service and HR edit forms | Error message, form shown again |
| TC-E04 | Rehire a current employee; exit date before joining; HR resets own password | Clear error message; nothing changed |
| TC-E05 | Edit a former employee | GET redirects with a warning; POST 403 |
| TC-E06 | Employee list status filter | Filtered |
| TC-E07 | Payroll: run without a month; month before anyone joined; process with no drafts | Clear messages |
| TC-E08 | Payment date missing or invalid | Error message; still Processed |
| TC-E09 | Payroll list and salary list filters | Status, search, department, missing salary |
