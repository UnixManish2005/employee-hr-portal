#!/usr/bin/env bash
# Run every quality gate used in Phase 9. Stops at the first failure.
#   ./scripts/quality.sh          (uses the settings in .env)
set -euo pipefail
cd "$(dirname "$0")/.."

echo "== 1/6 Lint (ruff)";               ruff check .
echo "== 2/6 Security lint (bandit)";    bandit -q -r . -x ./.venv,./tests
echo "== 3/6 Dependencies (pip-audit)"
# GHSA-rr9w-vmjp-9cg9 (Pillow ImageMath, no fix released yet) does not apply:
# the portal never uses ImageMath and only decodes JPEG and PNG. See docs/13 §13.5.
pip-audit -r requirements.txt --ignore-vuln GHSA-rr9w-vmjp-9cg9
echo "== 4/6 Migrations up to date";     python manage.py makemigrations --check --dry-run
echo "== 5/6 Tests with coverage"
coverage run manage.py test tests          # a failing test stops the script here (set -e)
coverage report --fail-under=90 > coverage.txt || { tail -3 coverage.txt; echo "Coverage below 90%"; exit 1; }
grep "^TOTAL" coverage.txt
echo "== 6/6 Production settings (check --deploy)"
DJANGO_SETTINGS_MODULE=config.settings.production \
DJANGO_SECRET_KEY="quality-check-$(python -c 'import secrets; print(secrets.token_hex(32))')" \
DJANGO_ALLOWED_HOSTS=example.com \
    python manage.py check --deploy --fail-level WARNING
echo "All quality gates passed."
