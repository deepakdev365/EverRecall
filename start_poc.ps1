# EverRecall Local POC Startup Script (Windows PowerShell)
param(
    [int]$BackendPort = 8001,
    [int]$FrontendPort = 5173
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "=== EverRecall Local POC Launcher (SQLite + ChromaDB) ===" -ForegroundColor Cyan

# 1. Ensure .env exists
if (!(Test-Path "$Root\.env")) {
    Copy-Item "$Root\.env.example" "$Root\.env"
    Write-Host "Created .env from .env.example. Add your GROQ_API_KEY / GEMINI_API_KEY / OPENAI_API_KEY before chatting." -ForegroundColor Yellow
}

# 2. Apply SQLite Alembic migrations (creates backend/everrecall.db automatically)
Write-Host "Preparing SQLite database (backend/everrecall.db)..." -ForegroundColor Green
Push-Location "$Root\backend"
& ".\.venv\Scripts\alembic.exe" upgrade head
Pop-Location

# 3. Launch FastAPI backend & Vite frontend in separate windows
Write-Host "Starting FastAPI backend on http://127.0.0.1:$BackendPort ..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\backend'; .\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port $BackendPort"

Write-Host "Starting Vite frontend on http://127.0.0.1:$FrontendPort ..." -ForegroundColor Green
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$Root\frontend'; `$env:VITE_PROXY_TARGET='http://127.0.0.1:$BackendPort'; npm run dev -- --host 127.0.0.1 --port $FrontendPort"

Write-Host ""
Write-Host "EverRecall POC is starting:" -ForegroundColor Cyan
Write-Host "  Database: backend\everrecall.db (SQLite, zero setup)"
Write-Host "  Frontend: http://127.0.0.1:$FrontendPort/"
Write-Host "  Backend:  http://127.0.0.1:$BackendPort/docs"
