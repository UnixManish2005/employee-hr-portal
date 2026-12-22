# 4. Development Environment Setup

These steps take a fresh computer to a running Phase 1 project. Commands are given for **Windows (PowerShell)** and **Linux / macOS (bash)** where they differ.

## Step 1: Install the tools

| Tool | Where to get it | Check it worked |
|---|---|---|
| Python 3.12 or 3.13 | python.org/downloads. On Windows, tick **"Add python.exe to PATH"** | `python --version` |
| Git | git-scm.com | `git --version` |
| MySQL Server 8.0 + MySQL Workbench | dev.mysql.com/downloads/installer (Windows); `sudo apt install mysql-server` (Ubuntu); `brew install mysql` (macOS) | `mysql --version` |
| VS Code | code.visualstudio.com. Add the **Python**, **Pylance** and **Django** extensions | — |
| Postman | postman.com/downloads | — |

During the MySQL installation on Windows, choose **"Use Strong Password Encryption"**, set a root password you will remember, and leave the port at **3306**.

## Step 2: Create the database and a dedicated user

Open **MySQL Workbench**, connect as `root`, and run the script below. Alternatively, run `mysql -u root -p` in a terminal and paste it there.

```sql
CREATE DATABASE hr_portal
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

CREATE USER 'hr_portal_user'@'localhost' IDENTIFIED BY 'Choose-A-Strong-Password-1';

GRANT ALL PRIVILEGES ON hr_portal.* TO 'hr_portal_user'@'localhost';
-- Django's test runner creates and drops a separate test database:
GRANT ALL PRIVILEGES ON test_hr_portal.* TO 'hr_portal_user'@'localhost';

FLUSH PRIVILEGES;
```

The application connects as `hr_portal_user`, never as `root`, so a leaked application password cannot reach other databases.

## Step 3: Get the project code

If the repository already exists on GitHub:
```bash
git clone https://github.com/<your-username>/employee-hr-portal.git
cd employee-hr-portal
```
If you are starting from these files, open the `employee-hr-portal` folder in VS Code and create the repository in Step 9.

## Step 4: Create and activate a virtual environment

A virtual environment keeps this project's packages separate from other Python projects.

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```
If PowerShell blocks the script, run this once and then try again:
```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

**Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

The prompt now starts with `(.venv)`. In VS Code, press `Ctrl+Shift+P`, choose **Python: Select Interpreter**, and pick `.venv`.

## Step 5: Install the dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

**If `mysqlclient` fails to install:**
- **Windows:** upgrade pip first; prebuilt wheels exist for current Python versions. If it still fails, install the "Microsoft C++ Build Tools" and retry.
- **Ubuntu / Debian:** `sudo apt install pkg-config default-libmysqlclient-dev build-essential python3-dev`, then retry.
- **macOS:** `brew install mysql-client pkg-config`, then retry.

## Step 6: Configure the environment variables

Copy the template and edit the copy:

**Windows:**
```powershell
copy .env.example .env
```
**Linux / macOS:**
```bash
cp .env.example .env
```

Generate a secret key and paste it into `DJANGO_SECRET_KEY` in `.env`:
```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Then set `DB_PASSWORD` to the password you chose in Step 2. The minimum `.env` for local development is:

```ini
DJANGO_SECRET_KEY=<the generated key>
DJANGO_DEBUG=True
DB_ENGINE=mysql
DB_NAME=hr_portal
DB_USER=hr_portal_user
DB_PASSWORD=Choose-A-Strong-Password-1
DB_HOST=127.0.0.1
DB_PORT=3306
```

`.env` is listed in `.gitignore`, so passwords never reach GitHub. Only `.env.example`, which has no real secrets, is committed.

> **Without MySQL** (for example on a lab computer), set `DB_ENGINE=sqlite` to use a local SQLite file. Use this only for quick checks: the project's target database is MySQL, and the final demo and deployment should use MySQL.

## Step 7: Run the checks and migrations

```bash
python manage.py check              # expect: System check identified no issues (0 silenced).
python manage.py migrate            # creates all tables in MySQL
python manage.py createsuperuser    # your Super Admin login (role is set automatically)
```

Open MySQL Workbench and refresh the `hr_portal` schema. You should see `accounts_user` and Django's built-in tables (`auth_*`, `django_*`).

## Step 8: Run the server and the tests

```bash
python manage.py runserver
```

| URL | Expected result |
|---|---|
| http://127.0.0.1:8000/health/ | `{"status": "ok", "app": "Employee Management & HR Portal"}` |
| http://127.0.0.1:8000/ | The portal's sign-in page. Sign in with your superuser to reach the Super Admin dashboard. |
| http://127.0.0.1:8000/admin/ | "HR Portal Administration" (Django admin). You will see **Users** with a **Role** column. |

Stop the server with `Ctrl+C`, then run the tests:
```bash
python manage.py test tests
```
Expected: `OK` at the end. The number of tests grows with each phase (81 after Phase 2).

**Postman:** create a request `GET http://127.0.0.1:8000/health/`, send it, and save it in a collection named "HR Portal". Later phases add API requests to this collection.

## Step 9: Put the project under Git

```bash
git init
git add .
git status
```
Check that `.env`, `.venv/` and `db.sqlite3` are **not** in the list, then:
```bash
git commit -m "Phase 1: project architecture, documentation and Django setup"
```
Create an **empty** repository named `employee-hr-portal` on GitHub (no README), then:
```bash
git branch -M main
git remote add origin https://github.com/<your-username>/employee-hr-portal.git
git push -u origin main
```

Suggested habit for the internship: one commit per finished feature with a clear message (for example `Add leave overlap validation`), and push at the end of each day.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `ImproperlyConfigured: Environment variable 'DJANGO_SECRET_KEY' is required` | `.env` is missing or not in the project root. Repeat Step 6. |
| `django.db.utils.OperationalError: (1045, "Access denied for user …")` | Wrong `DB_USER` or `DB_PASSWORD` in `.env`, or Step 2's `GRANT` was not run. |
| `OperationalError: (2003, "Can't connect to MySQL server…")` | MySQL service is not running. Windows: start "MySQL80" from Services. Linux: `sudo systemctl start mysql`. |
| `OperationalError: (1049, "Unknown database 'hr_portal'")` | Run the `CREATE DATABASE` command from Step 2. |
| `Error loading MySQLdb module` | `mysqlclient` is not installed in the active virtual environment. Activate `.venv` and run Step 5 again. |
| Tests fail with `Got an error creating the test database: … denied` | Grant privileges on `test_hr_portal.*` (Step 2). |
| Locked out after testing wrong passwords | The lockout lasts 15 minutes. In development, restarting `runserver` also clears it. |
| Reset email never arrives (development) | Development prints emails in the terminal running `runserver` instead of sending them. |
