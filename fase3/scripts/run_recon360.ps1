param(
    [ValidateSet('test','check','demo')]
    [string]$Action = 'test'
)

$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')

Write-Host "=== RECONCILIATION-AI-360 / FASE 3 ==="
Write-Host "Ruta:" (Get-Location)

$python = $null
$localPython = Join-Path (Get-Location) '.venv\Scripts\python.exe'

if (Test-Path $localPython) {
    & $localPython -c "import pytest" 2>$null
    if ($LASTEXITCODE -eq 0) { $python = $localPython }
}

if (-not $python) {
    $cmd = Get-Command py -ErrorAction SilentlyContinue
    if ($cmd) {
        & $cmd.Source -3 -c "import pytest" 2>$null
        if ($LASTEXITCODE -eq 0) { $python = $cmd.Source; $pythonArgs = @('-3') }
    }
}

if (-not $python) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) {
        & $cmd.Source -c "import pytest" 2>$null
        if ($LASTEXITCODE -eq 0) { $python = $cmd.Source; $pythonArgs = @() }
    }
}

if (-not $python) {
    throw "No se encontro Python con pytest disponible. El shell no instala dependencias por red."
}

Write-Host "Python:" $python

if ($Action -eq 'check') {
    & $python @pythonArgs -m compileall -q recon360 tests
    if ($LASTEXITCODE -ne 0) { throw "Fallo de sintaxis" }
    Write-Host "CHECK OK"
    exit 0
}

if ($Action -eq 'demo') {
    @'
from decimal import Decimal
from recon360.models import Transaction
from recon360.deterministic import exact_match

left = Transaction("L1", "A", Decimal("100.00"), "COP", None, "DB", "K1")
right = Transaction("R1", "A", Decimal("100.00"), "COP", None, "CR", "K1")
res = exact_match(left, right)
print(res)
'@ | & $python @pythonArgs -
    if ($LASTEXITCODE -ne 0) { throw "Fallo demo" }
    exit 0
}

& $python @pythonArgs -m pytest -q --tb=short
if ($LASTEXITCODE -ne 0) { throw "REGRESION FASE 3 FALLIDA" }
Write-Host "REGRESION FASE 3 APROBADA"
