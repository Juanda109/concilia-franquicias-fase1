#!/usr/bin/env bash
set -euo pipefail

ACTION="${1:-test}"
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

echo "=== RECONCILIATION-AI-360 / FASE 3 ==="
echo "Ruta: $ROOT_DIR"

if [[ -x .venv/bin/python ]] && .venv/bin/python -c "import pytest" >/dev/null 2>&1; then
  PYTHON="$ROOT_DIR/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1 && python3 -c "import pytest" >/dev/null 2>&1; then
  PYTHON="$(command -v python3)"
elif command -v python >/dev/null 2>&1 && python -c "import pytest" >/dev/null 2>&1; then
  PYTHON="$(command -v python)"
else
  echo "No se encontro un Python con pytest disponible. No se instalan dependencias por red."
  exit 2
fi

echo "Python: $PYTHON"

if [[ "$ACTION" == "check" ]]; then
  "$PYTHON" -m compileall -q recon360 tests
  echo "CHECK OK"
  exit 0
fi

if [[ "$ACTION" == "demo" ]]; then
  "$PYTHON" - <<'PY'
from decimal import Decimal
from recon360.models import Transaction
from recon360.deterministic import exact_match

left = Transaction("L1", "A", Decimal("100.00"), "COP", None, "DB", "K1")
right = Transaction("R1", "A", Decimal("100.00"), "COP", None, "CR", "K1")
res = exact_match(left, right)
print(res)
PY
  exit 0
fi

"$PYTHON" -m pytest -q --tb=short
echo "REGRESION FASE 3 APROBADA"
