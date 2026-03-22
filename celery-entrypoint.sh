#!/bin/sh
set -e

# Wait for web container to finish migrations (do not run migrate here — avoids DB races).
i=0
while [ "$i" -lt 90 ]; do
  if python manage.py migrate --check; then
    break
  fi
  i=$((i + 1))
  sleep 1
done

exec celery -A credit_system worker --loglevel=info
