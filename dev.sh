#!/usr/bin/env bash
set -euo pipefail

docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d
echo ""
echo "TundaGula is running in detached live-reload mode:"
echo "  Frontend (Vite HMR): http://localhost:3000"
echo "  Backend (Django):    http://localhost:8000"
echo "Edits to frontend/ or backend/ now update automatically."

