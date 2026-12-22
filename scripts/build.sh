#!/usr/bin/env bash
# Build step for a production host (Render runs this on every deploy; on
# PythonAnywhere run the same commands by hand after `git pull`).
# Needs DJANGO_SETTINGS_MODULE=config.settings.production and the variables in .env.example.
set -euo pipefail
cd "$(dirname "$0")/.."

pip install -r requirements.txt
python manage.py collectstatic --no-input     # CSS/JS/fonts into staticfiles/, served by WhiteNoise
python manage.py migrate --no-input           # apply database changes
python manage.py createcachetable             # shared cache for login lockout (safe to repeat)
python manage.py check --deploy --fail-level WARNING
