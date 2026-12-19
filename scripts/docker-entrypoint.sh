#!/bin/sh
set -eu

exec uvicorn backend.container:create_app \
    --factory \
    --host 0.0.0.0 \
    --port "${PORT:-10000}" \
    --workers 1