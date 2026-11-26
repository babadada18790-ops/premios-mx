#!/usr/bin/env bash
# Construye los dos sitios y valida la entrega.
# Uso: bash build.sh   (o: npm run build)
set -euo pipefail
cd "$(dirname "$0")"

echo "==> Sitio de lotería"
python3 sites/lottery/build.py

echo "==> Sitio de deportes"
python3 sites/sports/build.py

echo "==> Validación"
python3 tools/validate.py
python3 tools/validate_deep.py
