@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
title CareerPlan Launcher

echo ========================================
echo   CareerPlan One-Click Launch
echo ========================================
echo.

set "ROOT=%~dp0"
set "BACKEND=%ROOT%backend"
set "ADMIN=%ROOT%admin_frontend"
set "USER=%ROOT%user_frontend"
set "ENV_FILE=%BACKEND%\.env"
set "PYTHON_CMD="
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "API_HOST=127.0.0.1"
set "API_PORT=9000"
set "ADMIN_HOST=127.0.0.1"
set "ADMIN_PORT=5173"
set "USER_HOST=127.0.0.1"
set "USER_PORT=5174"

REM ---- 0. Prerequisite checks ----
where python >nul 2>nul && set "PYTHON_CMD=python"
if not defined PYTHON_CMD (
    where py >nul 2>nul && set "PYTHON_CMD=py -3"
)
if not defined PYTHON_CMD (
    echo [ERROR] Python 3.12+ was not found. Please install Python and add it to PATH.
    pause
    exit /b 1
)

where node >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Node.js was not found. Please install Node.js 22+ and add it to PATH.
    pause
    exit /b 1
)

where npm >nul 2>nul
if errorlevel 1 (
    echo [ERROR] npm was not found. Please reinstall Node.js with npm enabled.
    pause
    exit /b 1
)

if not exist "%ENV_FILE%" (
    echo [0/3] Creating backend .env...
    for /f "delims=" %%S in ('%PYTHON_CMD% -c "import secrets; print(secrets.token_urlsafe(48))"') do set "DEV_SECRET=%%S"
    > "%ENV_FILE%" (
        echo APP_NAME=Career Data Agent Platform
        echo APP_VERSION=1.0.0
        echo DEBUG=true
        echo DATABASE_URL=sqlite+aiosqlite:///./career_platform.db
        echo SECRET_KEY=!DEV_SECRET!
        echo CORS_ORIGINS=["http://localhost:5173","http://localhost:5174","http://127.0.0.1:5173","http://127.0.0.1:5174"]
        echo # DEEPSEEK_API_KEY=your-key-here
        echo # KIMI_API_KEY=your-key-here
        echo # Seed accounts are disabled by default. Set RUN_SEED=true plus:
        echo # SEED_ADMIN_PASSWORD=at-least-12-characters
        echo # SEED_DEMO_PASSWORD=at-least-12-characters
    )
) else (
    findstr /b /c:"DATABASE_URL=" "%ENV_FILE%" >nul 2>nul
    if errorlevel 1 (
        echo [0/3] Adding SQLite DATABASE_URL to backend .env...
        >> "%ENV_FILE%" echo.
        >> "%ENV_FILE%" echo DATABASE_URL=sqlite+aiosqlite:///./career_platform.db
    )
)

findstr /b /c:"DEBUG=" "%ENV_FILE%" >nul 2>nul
if errorlevel 1 >> "%ENV_FILE%" echo DEBUG=true

findstr /b /c:"SECRET_KEY=" "%ENV_FILE%" >nul 2>nul
if errorlevel 1 (
    for /f "delims=" %%S in ('%PYTHON_CMD% -c "import secrets; print(secrets.token_urlsafe(48))"') do set "DEV_SECRET=%%S"
    >> "%ENV_FILE%" echo SECRET_KEY=!DEV_SECRET!
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$line = Get-Content -LiteralPath $env:ENV_FILE | Where-Object { $_ -match '^SECRET_KEY=' } | Select-Object -Last 1; if (-not $line) { exit 1 }; $value = $line.Substring(11); if ($value.Length -lt 32 -or $value -match 'change-(in|before)-production') { exit 1 }"
if errorlevel 1 (
    echo [ERROR] backend .env SECRET_KEY is missing or unsafe. Generate a unique random value.
    pause
    exit /b 1
)

REM ---- 1. Backend ----
echo [1/3] Starting backend...
cd /d "%BACKEND%"

if not exist ".venv" (
    echo   Creating venv...
    %PYTHON_CMD% -m venv .venv
    if errorlevel 1 goto :fail
)

call .venv\Scripts\activate.bat

echo   Installing deps...
python -m pip install --upgrade pip -q
if errorlevel 1 goto :fail
pip install -r requirements.txt -q
if errorlevel 1 goto :fail

if /I "%RUN_SEED%"=="true" (
    echo   RUN_SEED=true: seeding database with explicit credentials...
    python seed.py
    if errorlevel 1 (
        echo   [ERROR] Seed failed. Configure SEED_ADMIN_PASSWORD and SEED_DEMO_PASSWORD.
        goto :fail
    )
) else (
    echo   Seed accounts disabled by default; schema initializes on backend startup.
)

echo   Freeing API port %API_PORT%...
call :free_port %API_PORT% Backend
if errorlevel 1 (
    echo   [ERROR] Could not free API port %API_PORT%.
    goto :fail
)

echo   Starting API server (port %API_PORT%)...
start "CareerPlan-Backend" cmd /k "cd /d ""%BACKEND%"" && call .venv\Scripts\activate.bat && uvicorn app.main:app --host %API_HOST% --port %API_PORT% --reload"
timeout /t 6 /nobreak >nul
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-WebRequest -UseBasicParsing http://%API_HOST%:%API_PORT%/health -TimeoutSec 10; if ($r.StatusCode -ne 200) { exit 1 } } catch { exit 1 }"
if errorlevel 1 (
    echo   [ERROR] Backend health check failed. Check the CareerPlan-Backend window.
    goto :fail
) else (
    echo   Backend health check passed.
)

REM ---- 2. Admin Frontend ----
echo [2/3] Starting admin frontend...
cd /d "%ADMIN%"
if not exist "node_modules" (
    echo   Installing frontend deps...
    if exist "package-lock.json" (
        call npm ci
    ) else (
        call npm install
    )
    if errorlevel 1 goto :fail
)
echo   Freeing admin frontend port %ADMIN_PORT%...
call :free_port %ADMIN_PORT% Admin
if errorlevel 1 goto :fail
start "CareerPlan-Admin" cmd /k "cd /d ""%ADMIN%"" && set ""VITE_API_PROXY_TARGET=http://localhost:%API_PORT%"" && npx vite --host %ADMIN_HOST% --port %ADMIN_PORT%"
timeout /t 4 /nobreak >nul

REM ---- 3. User Frontend ----
echo [3/3] Starting user frontend...
cd /d "%USER%"
if not exist "node_modules" (
    echo   Installing user frontend deps...
    if exist "package-lock.json" (
        call npm ci
    ) else (
        call npm install
    )
    if errorlevel 1 goto :fail
)
echo   Freeing user frontend port %USER_PORT%...
call :free_port %USER_PORT% User
if errorlevel 1 goto :fail
start "CareerPlan-User" cmd /k "cd /d ""%USER%"" && set ""VITE_API_PROXY_TARGET=http://localhost:%API_PORT%"" && npx vite --host %USER_HOST% --port %USER_PORT%"
timeout /t 4 /nobreak >nul

echo.
echo ========================================
echo   All services started!
echo ========================================
echo.
echo   Admin: http://localhost:%ADMIN_PORT%
echo   User:  http://localhost:%USER_PORT%
echo   API:   http://localhost:%API_PORT%/docs
echo.
echo   Account: register normally or use explicitly configured seed credentials.
echo   Optional: run setup_api_key.bat to enable real AI replies.
echo.
echo   Press any key to close...
pause >nul
exit /b 0

:free_port
set "PORT_TO_FREE=%~1"
set "PORT_LABEL=%~2"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $port=[int]$env:PORT_TO_FREE; $label=$env:PORT_LABEL; $conns=Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue; if (-not $conns) { exit 0 }; $owners=$conns | Select-Object -ExpandProperty OwningProcess -Unique; foreach ($ownerId in $owners) { if ($ownerId -eq 0) { continue }; $p=Get-Process -Id $ownerId -ErrorAction SilentlyContinue; if ($p) { Write-Host ('  ' + $label + ' port ' + $port + ' is used by PID ' + $ownerId + ' (' + $p.ProcessName + '), closing it...'); Stop-Process -Id $ownerId -Force -ErrorAction Stop } }; Start-Sleep -Milliseconds 500; exit 0"
if errorlevel 1 exit /b 1
exit /b 0

:fail
echo.
echo [ERROR] Startup failed. Please check the message above.
pause
exit /b 1
