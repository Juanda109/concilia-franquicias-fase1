[CmdletBinding()]
param(
    [string]$BaseUrl = "http://127.0.0.1:8080"
)

$ErrorActionPreference = "Stop"
$PackageRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$VenvPython = Join-Path $PackageRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    throw "No existe el entorno virtual. Ejecute primero scripts/deploy_windows.ps1."
}
$env:AGENT_BASE_URL = $BaseUrl
Push-Location $PackageRoot
try {
    & $VenvPython -m app.cli
    if ($LASTEXITCODE -ne 0) { throw "El shell terminó con código $LASTEXITCODE." }
}
finally {
    Pop-Location
}
