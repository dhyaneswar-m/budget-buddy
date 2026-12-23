# Budget Buddy — Windows no-Docker development runner
# Usage: .\scripts\dev.ps1
# Starts FastAPI (127.0.0.1:8000) and Vite (127.0.0.1:5173) cleanly.

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RepoRoot "backend"
$FrontendDir = Join-Path $RepoRoot "frontend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path (Join-Path $RepoRoot ".env"))) {
    Copy-Item (Join-Path $RepoRoot ".env.example") (Join-Path $RepoRoot ".env")
    Write-Host "Created .env from .env.example (LLM_ENABLED=false, offline mode)."
}

if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating Python virtual environment..."
    python -m venv (Join-Path $BackendDir ".venv")
}

Write-Host "Checking backend dependencies..."
& $VenvPython -m pip install -q -r (Join-Path $BackendDir "requirements.lock")

Write-Host "Running database migrations..."
Push-Location $BackendDir
& $VenvPython -m alembic upgrade head
Pop-Location

if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
    Write-Host "Installing frontend dependencies..."
    Push-Location $FrontendDir
    npm.cmd ci
    Pop-Location
}

Write-Host "Starting Budget Buddy API on http://127.0.0.1:8000 ..."
$backendProc = Start-Process -FilePath $VenvPython `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--reload" `
    -WorkingDirectory $BackendDir `
    -PassThru

Write-Host "Starting Budget Buddy UI on http://127.0.0.1:5173 ..."
try {
    Push-Location $FrontendDir
    npm.cmd run dev
} finally {
    Pop-Location
    if ($backendProc -and -not $backendProc.HasExited) {
        Stop-Process -Id $backendProc.Id -Force
    }
}
