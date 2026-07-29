#!/bin/sh
set -eu

python - <<'PY'
import os, time
import psycopg
host = os.getenv("POSTGRES_HOST", "db")
port = int(os.getenv("POSTGRES_PORT", "5432"))
dsn = {
    "host": host,
    "port": port,
    "dbname": os.getenv("POSTGRES_DB", "cloudportal"),
    "user": os.getenv("POSTGRES_USER", "cloudportal"),
    "password": os.getenv("POSTGRES_PASSWORD", ""),
}
for attempt in range(60):
    try:
        with psycopg.connect(**dsn):
            break
    except Exception:
        if attempt == 59:
            raise
        time.sleep(1)
PY

python manage.py migrate --run-syncdb --noinput
python manage.py collectstatic --noinput
python manage.py bootstrap_portal --data-dir /app/data
exec "$@"
