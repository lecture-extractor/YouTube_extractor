#!/bin/sh
# entrypoint.sh - Container startup entrypoint script

set -e

# Check database connectivity if DATABASE_URL is present
if [ -n "$DATABASE_URL" ]; then
  python3 -c "
import socket
import time
import sys
from urllib.parse import urlparse

url = '$DATABASE_URL'
parsed = urlparse(url)
host = parsed.hostname or 'postgres'
port = parsed.port or 5432
start_time = time.time()

print(f'Waiting for database at {host}:{port}...')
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
