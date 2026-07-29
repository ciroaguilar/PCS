#!/bin/sh
set -eu
mkdir -p security-reports
python manage.py check --deploy | tee security-reports/django-check-deploy.txt
bandit -r cloudportal portal -x portal/tests -f json -o security-reports/bandit.json
pip-audit -r requirements.txt -f json -o security-reports/pip-audit.json
ruff check cloudportal portal
python manage.py test
printf '\nEjecute además OWASP ZAP Baseline contra https://localhost:8443 con un usuario de prueba.\n'
