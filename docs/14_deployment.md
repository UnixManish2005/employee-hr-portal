# 14. Deployment Guide

Phase 10, roadmap week 11. This chapter takes the portal from a laptop to a public HTTPS URL. It covers two hosts:

| | PythonAnywhere (recommended) | Render |
|---|---|---|
| MySQL | Included on the free plan; nothing else to sign up for | Not offered. You need a MySQL server from another provider |
| Python server | Built-in WSGI server (uWSGI); you edit one WSGI file | Gunicorn, started from `render.yaml` |
| Uploaded files (photos, payslips) | Kept on the account's disk | Lost on every deploy or restart on the free plan (the disk is temporary) |
| Deploy an update | `git pull` and click **Reload** | `git push`; Render rebuilds by itself |
| Fits this project | Best: everything in one place, nothing is lost | Good for showing CI-style deploys; needs an external database |

**Recommendation:** use PythonAnywhere for the internship demo. Use Render if your guide asks for a Git-push deploy, and pair it with a hosted MySQL service.

> Plans, prices and limits change. Everything below was correct for this project's design as it was written. Check the provider's current help pages for free-plan limits (sleeping, renewal, outbound email) before demo day.

---

## 14.1 What the production settings do

`config/settings/production.py` is used by `config/wsgi.py` (and `asgi.py`) by default. `manage.py` still defaults to development, so management commands on the server need `DJANGO_SETTINGS_MODULE=config.settings.production`.

| Setting | Value in production | Why |
|---|---|---|
| `DEBUG` | Always `False` | No tracebacks or settings shown to visitors |
| `SECRET_KEY` | From `DJANGO_SECRET_KEY`; the app refuses to start without it | Signs sessions and CSRF tokens |
| `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` | From environment variables | Blocks Host-header attacks; lets HTTPS form posts through |
| HTTPS | `SECURE_SSL_REDIRECT`, secure session and CSRF cookies, HSTS (1 hour by default) | Passwords and payslips never travel in plain text |
| `SECURE_PROXY_SSL_HEADER` | Trusts `X-Forwarded-Proto` | Both hosts end HTTPS at their proxy and forward plain HTTP |
| Static files | WhiteNoise with `CompressedManifestStaticFilesStorage` | Gzip and Brotli files with hashed names, cached for a year |
| Cache | Database cache (`django_cache` table) | The login lockout counter is shared by every worker process |
| DRF | JSON renderer only | The browsable API stays in development |
| Media | Not served publicly | Photos and payslips go through permission-checked views |

The deploy gate is:

```bash
DJANGO_SETTINGS_MODULE=config.settings.production python manage.py check --deploy --fail-level WARNING
```

It must print `System check identified no issues (2 silenced).` The two silenced warnings are the deliberate HSTS choices explained in the settings file (no preload, no forced subdomains on a shared domain).

## 14.2 Environment variables

Set these on the host. Never commit them; `.env` is in `.gitignore`.

| Variable | Required | Example | Notes |
|---|---|---|---|
| `DJANGO_SETTINGS_MODULE` | Yes | `config.settings.production` | |
| `DJANGO_SECRET_KEY` | Yes | 50+ random characters | Generate with the command below. A different key per environment |
| `DJANGO_ALLOWED_HOSTS` | Yes | `yourname.pythonanywhere.com` | Comma-separated, no scheme |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Yes | `https://yourname.pythonanywhere.com` | Comma-separated, with `https://` |
| `DB_ENGINE` | Yes | `mysql` | |
| `DB_NAME` | Yes | `yourname$hr_portal` | PythonAnywhere prefixes your username and `$` |
| `DB_USER` | Yes | `yourname` | |
| `DB_PASSWORD` | Yes | | The MySQL password, not your account password |
| `DB_HOST` | Yes | `yourname.mysql.pythonanywhere-services.com` | |
| `DB_PORT` | No | `3306` | |
| `DB_SSL_MODE` | No | `REQUIRED` | Encrypts the database connection. Use it when the database is on another network (Render plus an external MySQL) |
| `DB_SSL_CA` | No | `/etc/ssl/certs/ca-certificates.crt` | Path to a CA file; also verifies the server's certificate (`VERIFY_CA` by default) |
| `DB_CONN_MAX_AGE` | No | `60` | Seconds to keep a database connection open |
| `DJANGO_SECURE_SSL_REDIRECT` | No | `True` | Set `False` only if the host already forces HTTPS and you see a redirect loop |
| `DJANGO_SECURE_HSTS_SECONDS` | No | `3600` | Raise to `31536000` (1 year) once HTTPS has worked for a few days |
| `TIME_ZONE` | No | `Asia/Kolkata` | Attendance times and "today" depend on it |
| `COMPANY_NAME` | No | `Acme Technologies Pvt. Ltd.` | Default for the setting HR can later change on the System settings page |
| `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL` | No | | Only needed for password-reset emails. See 14.7 |
| `LOG_LEVEL` | No | `INFO` | Logs go to standard output, which both hosts show in their log pages |

Generate a secret key:

```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

## 14.3 Before you deploy (on your own computer)

1. Run every quality gate. It must end with `All quality gates passed.`
   ```bash
   ./scripts/quality.sh
   ```
2. Push the project to GitHub (a private repository is fine; both hosts can use one). Check that `.env`, `db.sqlite3`, `media/` uploads and `staticfiles/` are not in the repository: `git status --ignored` should list them as ignored.
3. Decide on demo data. `seed_demo_data` creates a fictional company with made-up names (no real personal information). It refuses to run when `DEBUG` is off unless you pass `--force`. Use it for a demo site only, never on a site holding real employees.

---

## 14.4 Option A: PythonAnywhere (recommended)

### Step 1: Create the account and the database
1. Sign up at pythonanywhere.com. Your site will be `https://yourname.pythonanywhere.com`.
2. Open the **Databases** tab. Set a MySQL password (write it down; it is `DB_PASSWORD`).
3. Create a database named `hr_portal`. PythonAnywhere names it `yourname$hr_portal`.
4. Note the **Database host address** shown on that tab: `yourname.mysql.pythonanywhere-services.com`.

### Step 2: Get the code and a virtual environment
Open a **Bash console** (Consoles tab):

```bash
git clone https://github.com/<your-account>/employee-hr-portal.git
cd employee-hr-portal
python3.13 -m venv .venv      # use the newest Python 3.x the console offers (3.10 or later)
source .venv/bin/activate
pip install -r requirements.txt
```

`mysqlclient` installs from a prebuilt wheel or compiles against the MySQL headers PythonAnywhere already provides. If it fails, check the error message for a missing compiler tool and see PythonAnywhere's help page on MySQL.

### Step 3: Create the `.env` file
The settings load `.env` from the project folder, so on PythonAnywhere the simplest way to set the variables is a `.env` file on the server (it never goes into Git):

```bash
cp .env.example .env
nano .env
```

Fill in at least:

```ini
DJANGO_SETTINGS_MODULE=config.settings.production
DJANGO_SECRET_KEY=<generated key>
DJANGO_ALLOWED_HOSTS=yourname.pythonanywhere.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://yourname.pythonanywhere.com
DB_ENGINE=mysql
DB_NAME=yourname$hr_portal
DB_USER=yourname
DB_PASSWORD=<MySQL password from step 1>
DB_HOST=yourname.mysql.pythonanywhere-services.com
DB_PORT=3306
TIME_ZONE=Asia/Kolkata
```

Then restrict it to your account: `chmod 600 .env`.

### Step 4: Build
```bash
export DJANGO_SETTINGS_MODULE=config.settings.production
python manage.py migrate
python manage.py createcachetable
python manage.py collectstatic --no-input
python manage.py check --deploy --fail-level WARNING
python manage.py createsuperuser                 # your Super Admin login
python manage.py seed_demo_data --force          # optional, demo site only
```

### Step 5: Create the web app
1. **Web** tab, **Add a new web app**, choose **Manual configuration** (not "Django"), and the same Python version as the virtual environment.
2. **Virtualenv**: `/home/yourname/employee-hr-portal/.venv`
3. **Source code** and **Working directory**: `/home/yourname/employee-hr-portal`
4. Click the **WSGI configuration file** link and replace its whole content with:

   ```python
   import os
   import sys

   path = "/home/yourname/employee-hr-portal"
   if path not in sys.path:
       sys.path.insert(0, path)

   os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.production")

   from django.core.wsgi import get_wsgi_application  # noqa: E402

   application = get_wsgi_application()
   ```

   The rest of the settings come from the `.env` file.
5. **Static files**: add URL `/static/` with directory `/home/yourname/employee-hr-portal/staticfiles`. This is optional (WhiteNoise serves them anyway) but faster. **Do not add a `/media/` mapping.** That would make every employee photo and payslip public and skip the permission checks.
6. **Security**: turn on **Force HTTPS**.
7. Click **Reload**.

### Step 6: Check it
```bash
python scripts/smoke_test.py https://yourname.pythonanywhere.com
```

If something fails, open the **error log** link on the Web tab.

### Updating the site
```bash
cd ~/employee-hr-portal && source .venv/bin/activate
git pull
pip install -r requirements.txt
export DJANGO_SETTINGS_MODULE=config.settings.production
python manage.py migrate
python manage.py collectstatic --no-input
```

Then click **Reload** on the Web tab and run the smoke test again.

### Notes for the free plan
- Free web apps must be renewed from the Web tab every few months, or they are switched off. Renew a week before the viva.
- Free accounts can reach only an allowlist of outside websites. Sending email through an outside SMTP server may not work; see 14.7.
- Disk space is limited. Uploaded photos are resized to at most 512 px before saving, so this is unlikely to matter for a demo.

---

## 14.5 Option B: Render

Render runs the build and start commands in `render.yaml` (a Render "Blueprint"). It does not offer MySQL, so you need a MySQL 8 (or MariaDB 10.6+) database from another provider that allows outside connections over TLS. Many cloud providers offer a small free or trial MySQL instance; check current terms.

### Files used
| File | Purpose |
|---|---|
| `render.yaml` | One free web service: build command, start command, health check, environment variables |
| `scripts/build.sh` | `pip install`, `collectstatic`, `migrate`, `createcachetable`, then `check --deploy --fail-level WARNING`. A failing check stops the deploy |
| `.python-version` | Asks Render for Python 3.13 |

The start command is:

```bash
gunicorn config.wsgi --bind 0.0.0.0:$PORT --workers 2 --timeout 60 --access-logfile -
```

Two workers suit a small instance. A payslip PDF takes under 10 ms to draw, so the 60-second timeout is generous.

### Steps
1. Create the MySQL database at your provider. Note the host, port, database name, user and password. Allow connections from anywhere (Render's outgoing addresses change on the free plan) and rely on a strong password plus TLS.
2. In Render: **New**, **Blueprint**, pick the GitHub repository. Render reads `render.yaml`.
3. Render generates `DJANGO_SECRET_KEY` itself. It asks for the variables marked `sync: false`:
   - `DJANGO_ALLOWED_HOSTS`: `hr-portal.onrender.com` (the name Render gives your service)
   - `DJANGO_CSRF_TRUSTED_ORIGINS`: `https://hr-portal.onrender.com`
   - `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`
   - `DB_SSL_MODE` is already `REQUIRED`. If your provider gives you a CA certificate, put its path in `DB_SSL_CA` to verify the server too.
4. Deploy. The build log ends with `System check identified no issues (2 silenced).`
5. Create the Super Admin from the service's **Shell** tab, if your plan has one:
   ```bash
   python manage.py createsuperuser
   python manage.py seed_demo_data --force    # optional, demo site only
   ```
   Without a shell, run the same commands on your own computer with the production `DB_*` values in your `.env`. Both computers use the same database.
6. Run the smoke test against `https://hr-portal.onrender.com`.

### Limits to know
- **Uploaded files do not survive.** On the free plan the disk is reset on every deploy and restart, so employee photos disappear. Payslip PDFs are lost too, but nothing is lost from the payroll itself: the figures live in MySQL, and HR can rebuild any payslip with **Regenerate payslip PDF** on the payroll's page (until then the employee sees "Payslip file missing; ask HR to regenerate it"). For real use, attach a persistent disk at the project's `media/` folder (a paid feature) or move uploads to object storage (see Future scope in the report).
- **Free services sleep when idle.** The first visit after a quiet period can take close to a minute. Open the site a few minutes before a demo.
- **Health check.** Render calls `/health/`. It answers 200 only when the database answers, so Render will not switch traffic to a new version that cannot reach MySQL.

---

## 14.6 Rehearsal: production mode on your own computer

Before deploying, this project was run locally exactly as a host runs it: production settings, `scripts/build.sh`, Gunicorn with two workers and a self-signed TLS certificate, and the smoke test.

```bash
openssl req -x509 -newkey rsa:2048 -nodes -keyout key.pem -out cert.pem -days 2 \
  -subj "/CN=localhost" -addext "subjectAltName=DNS:localhost"
export DJANGO_SETTINGS_MODULE=config.settings.production \
       DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(50))')" \
       DJANGO_ALLOWED_HOSTS=localhost DJANGO_CSRF_TRUSTED_ORIGINS=https://localhost:8443
./scripts/build.sh
gunicorn config.wsgi --bind 127.0.0.1:8443 --workers 2 --certfile cert.pem --keyfile key.pem
# in a second terminal:
SSL_CERT_FILE=cert.pem SMOKE_USERNAME=neha.hr SMOKE_PASSWORD=Demo@12345 \
  python scripts/smoke_test.py https://localhost:8443 --no-redirect-check
```

Result: **16/16 checks passed**. The report screenshots in `docs/screenshots/` were then taken from that server, with PDF and Excel downloads and the payslip download tested through the same stack.

The rehearsal found three problems that tests had not:

| Problem | Effect | Fix |
|---|---|---|
| `collectstatic` stopped with `MissingFileError`: Chart.js refers to `chart.umd.min.js.map`, which had not been copied in | The deploy would fail at the build step | Added the source map from the same Chart.js 4.6.3 package, as Bootstrap's maps already were |
| In a fresh database without the `django_cache` table, every login failed with a server error | A missed `createcachetable` would lock everyone out | The login lockout now skips itself and logs an error when the cache is unreachable; `build.sh` creates the table; regression test added |
| The payslip PDF drew the "−" in the net-pay formula as a black box | Cosmetic | The PDF uses a plain hyphen |

## 14.7 Email (password reset)

Password-reset emails need an SMTP server. Without one, everything else works and an HR Admin can still reset a password from the employee's page (the portal shows a one-time temporary password).

To turn email on, set `EMAIL_HOST`, `EMAIL_PORT` (587), `EMAIL_USE_TLS=True`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` and `DEFAULT_FROM_EMAIL` to the values of a transactional email provider or a mailbox's app password. On free hosting plans outgoing SMTP may be blocked or limited to allowlisted providers; check the host's help pages. Test it with:

```bash
python manage.py sendtestemail you@example.com
```

## 14.8 After the first deploy: checklist

- [ ] `scripts/smoke_test.py` passes against the public URL (all HTTPS checks included)
- [ ] `https://` works and `http://` redirects to it
- [ ] Super Admin can log in; the login page shows no "DEBUG" or traceback anywhere
- [ ] System settings page: company name, office start time, grace minutes and half-day hours are right
- [ ] Add one department, one designation and one employee; the employee gets a temporary password and must change it at first login
- [ ] Employee checks in; the HR attendance monitor shows it with the right local time (checks `TIME_ZONE`)
- [ ] Employee applies for leave; HR approves it; the employee sees the notification
- [ ] HR runs payroll for last month, processes it, and the employee downloads the payslip PDF
- [ ] HR downloads a PDF and an Excel report
- [ ] An employee opening `/payroll/` or another person's payslip URL gets 403 or 404
- [ ] Charts load on all three dashboards (browser console shows no errors)
- [ ] Wrong password five times shows "Too many failed attempts"

## 14.9 Backups

PythonAnywhere (from a Bash console):

```bash
mysqldump -u yourname -h yourname.mysql.pythonanywhere-services.com --no-tablespaces \
  --single-transaction 'yourname$hr_portal' | gzip > ~/backup-$(date +%F).sql.gz
```

Schedule it as a daily task on the **Tasks** tab and keep the last seven files. Copy uploaded photos too: `tar czf ~/media-$(date +%F).tar.gz -C ~/employee-hr-portal media`.

Restore into an empty database:

```bash
gunzip -c backup-2026-12-22.sql.gz | mysql -u yourname -h yourname.mysql.pythonanywhere-services.com 'yourname$hr_portal'
```

On Render with an external database, use the provider's automatic backups if offered, or run the same `mysqldump` command from your own computer.

## 14.10 Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `ImproperlyConfigured: Set the DJANGO_SECRET_KEY environment variable` | The variable is missing or the `.env` file is not in the project folder | Check the name (with the `DJANGO_` prefix) and the file location |
| `Bad Request (400)` on every page | Domain not in `DJANGO_ALLOWED_HOSTS` | Add the exact host name, no `https://`, no trailing slash |
| `CSRF verification failed` when logging in | Origin not in `DJANGO_CSRF_TRUSTED_ORIGINS` | Add `https://your-host` |
| Browser says "too many redirects" | The host forwards HTTPS requests without `X-Forwarded-Proto` | Turn on the host's own HTTPS forcing and set `DJANGO_SECURE_SSL_REDIRECT=False` |
| `/health/` answers 503 `"database": "unavailable"` | Wrong `DB_*` values, database asleep, or TLS required | Check the values; for an external database set `DB_SSL_MODE=REQUIRED` |
| Pages have no styling | `collectstatic` not run, or a static file failed to post-process | Run `collectstatic --no-input` and read its last lines |
| `MissingFileError` during `collectstatic` | A CSS or JS file links to a file that is not in `static/` | Add the missing file, or remove the reference |
| `Table '...django_cache' doesn't exist` in the error log | `createcachetable` not run | Run it once. Logins still work meanwhile, without the lockout |
| Employee photos disappear on Render | Temporary disk | See 14.5; re-upload or use persistent storage |
| "Payslip file missing; ask HR to regenerate it" | The PDF file was lost (Render's temporary disk, or a restored database without the `media/` folder) | HR opens the payroll and clicks **Regenerate payslip PDF** |
| `(2026, 'SSL connection error')` | The database server's TLS settings do not match | Try `DB_SSL_MODE=REQUIRED` without `DB_SSL_CA`, or get the provider's CA file |
| Dates are a few hours off | `TIME_ZONE` missing | Set `TIME_ZONE=Asia/Kolkata` and reload |
| Server error on any page | Anything | Read the host's error log. With `DEBUG` off, the details are only there |

## 14.11 Files added in Phase 10

| File | Purpose |
|---|---|
| `render.yaml`, `scripts/build.sh`, `.python-version` | Render deployment |
| `scripts/smoke_test.py` | Standard-library checker for a deployed URL (16 checks, optional login) |
| `config/urls.py` | `/health/` now checks the database and answers 503 when it is down |
| `config/settings/base.py` | Optional TLS for the MySQL connection (`DB_SSL_MODE`, `DB_SSL_CA`) |
| `accounts/services.py` | Login lockout skips itself, with a logged error, when the cache is unreachable |
| `static/vendor/chartjs/chart.umd.min.js.map` | Source map needed by `collectstatic` |
| `.env.example` | Production section and TLS variables |

## 14.12 Test Cases (Phase 10)

| ID | Test | Expected | Where |
|---|---|---|---|
| TC-DP01 | `/health/` with the database up | 200, `"status": "ok"`, `"database": "ok"` | `tests/test_phase1_setup.py` |
| TC-DP02 | `/health/` with the database down (query raises `OperationalError`) | 503, `"database": "unavailable"` | `tests/test_phase1_setup.py` |
| TC-DP03 | Login while the cache raises `ProgrammingError` (missing table) | Login succeeds; error logged | `tests/test_phase2_auth.py` |
| TC-DP04 | `scripts/build.sh` with production settings | Static files collected, migrations applied, cache table created, `check --deploy` clean | Production rehearsal |
| TC-DP05 | `scripts/smoke_test.py` against Gunicorn over HTTPS | 16 / 16 checks passed | Production rehearsal |
| TC-DP06 | Browser walk-through as each role on the production server | Every page loads; PDF and Excel reports, payslip download work; employee on `/payroll/` gets 403; no other console errors | Production rehearsal (`docs/screenshots/`) |
