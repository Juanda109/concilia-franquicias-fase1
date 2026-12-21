[CmdletBinding()]
param(
    [ValidateRange(1024,65535)]
    [int]$Port = 8080
)
$ErrorActionPreference = "Stop"
$PackageRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Python = Join-Path $PackageRoot ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) { throw "No existe el entorno virtual: $Python" }
if (@(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue).Count -gt 0) {
    throw "El puerto $Port está ocupado. Detén primero el agente local con Ctrl+C."
}
Write-Host "Modo SIMULACIÓN local. No se consulta Azure, no se necesita API key y no se generan costos." -ForegroundColor Cyan
Write-Host "El laboratorio analiza fixtures inventados; no analiza filas reales ni determina causas de jornada."
$envNames = @("APP_ENV", "AGENT_DB_PATH", "LLM_PROVIDER_MODE", "LLM_MODEL", "LLM_API_KEY", "AGENT_SYNTHETIC_ANALYSIS")
$previousEnv = @{}
foreach ($name in $envNames) {
    $item = Get-Item ("Env:" + $name) -ErrorAction SilentlyContinue
    $previousEnv[$name] = if ($item) { $item.Value } else { $null }
}
try {
    $env:APP_ENV = "local"
    $env:AGENT_DB_PATH = Join-Path $PackageRoot "agent.sqlite3"
    $env:LLM_PROVIDER_MODE = "mock_local"
    $env:AGENT_SYNTHETIC_ANALYSIS = "1"
    Remove-Item Env:LLM_MODEL -ErrorAction SilentlyContinue
    Remove-Item Env:LLM_API_KEY -ErrorAction SilentlyContinue
    Push-Location $PackageRoot
    try {
        Write-Host "Iniciando API sintética solo en 127.0.0.1:$Port. Deja esta ventana abierta."
        Write-Host "Laboratorio web: http://127.0.0.1:$Port/"
        & $Python -m uvicorn app.main:app --host 127.0.0.1 --port $Port
        if ($LASTEXITCODE -ne 0) { throw "El agente simulado terminó con código $LASTEXITCODE." }
    }
    finally { Pop-Location }
}
finally {
    foreach ($name in $envNames) {
        if ($null -ne $previousEnv[$name]) { Set-Item ("Env:" + $name) $previousEnv[$name] }
        else { Remove-Item ("Env:" + $name) -ErrorAction SilentlyContinue }
    }
}
