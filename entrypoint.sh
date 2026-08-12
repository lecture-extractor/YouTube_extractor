#!/bin/sh
# entrypoint.sh - Container startup entrypoint script

set -e

# Check database connectivity if DATABASE_URL is present
if [ -n "$DATABASE_URL" ]; then
  # Parse host and port from URL (e.g. postgresql://user:pass@host:port/db)
  DB_HOST=$(echo "$DATABASE_URL" | sed -e 's|.*//||' -e 's|/.*||' -e 's|.*@||' | cut -d: -f1)
  DB_PORT=$(echo "$DATABASE_URL" | sed -e 's|.*//||' -e 's|/.*||' | cut -d: -f2 -s)
  
  if [ -z "$DB_PORT" ]; then
    DB_PORT=5432
  fi

  echo "Waiting for database at $DB_HOST:$DB_PORT..."
  python3 -c "
import socket
import time
import sys

host = '$DB_HOST'
port = int('$DB_PORT')
start_time = time.time()

while True:
    try:
        with socket.create_connection((host, port), timeout=2):
            print(f'Successfully connected to database at {host}:{port}')
            sys.exit(0)
    except OSError:
        if time.time() - start_time > 60:
            print('Error: Database connection timeout!')
            sys.exit(1)
        time.sleep(1.5)
"
fi

# Run alembic migrations if starting the FastAPI web server
if [ "$1" = "uvicorn" ]; then
  echo "Database is ready - executing migrations..."
  python3 -m alembic upgrade head
fi

echo "Starting process: $@"
exec "$@"
