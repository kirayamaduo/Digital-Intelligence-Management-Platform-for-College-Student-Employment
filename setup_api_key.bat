@echo off
setlocal EnableExtensions
chcp 65001 >nul
title CareerPlan API Key Setup

set "ROOT=%~dp0"
set "BACKEND=%ROOT%backend"
set "ENV_FILE=%BACKEND%\.env"

echo ========================================
echo   CareerPlan API Key Setup
echo ========================================
echo.
echo Leave a value blank to keep the existing setting.
echo You can also run: setup_api_key.bat ^<deepseek_key^> ^<kimi_key^>
echo.

if not exist "%BACKEND%" (
    echo [ERROR] backend folder was not found.
    pause
    exit /b 1
)

if not exist "%ENV_FILE%" (
    echo Creating backend .env...
    > "%ENV_FILE%" (
        echo APP_NAME=Career Data Agent Platform
        echo APP_VERSION=1.0.0
        echo DEBUG=true
        echo DATABASE_URL=sqlite+aiosqlite:///./career_platform.db
        echo SECRET_KEY=career-platform-dev-secret-key-change-before-production
        echo CORS_ORIGINS=["http://localhost:5173","http://localhost:5174","http://127.0.0.1:5173","http://127.0.0.1:5174"]
    )
)

echo Current keys in backend\.env:
findstr /b /c:"DEEPSEEK_API_KEY=" "%ENV_FILE%" >nul 2>nul && (echo   DeepSeek API Key: configured) || (echo   DeepSeek API Key: NOT set)
findstr /b /c:"KIMI_API_KEY=" "%ENV_FILE%" >nul 2>nul && (echo   Kimi API Key: configured) || (echo   Kimi API Key: NOT set)
echo.
echo Tip: switch the active model (DeepSeek / Kimi) in Admin -^> Settings; it takes effect immediately.
echo.

set "DEEPSEEK_KEY="
set "KIMI_KEY="
if not "%~1"=="" (
    set "DEEPSEEK_KEY=%~1"
) else (
    set /p "DEEPSEEK_KEY=DeepSeek API Key: "
)
if not "%~2"=="" (
    set "KIMI_KEY=%~2"
) else (
    set /p "KIMI_KEY=Kimi API Key: "
)

if defined DEEPSEEK_KEY call :set_env DEEPSEEK_API_KEY "%DEEPSEEK_KEY%"
if defined KIMI_KEY call :set_env KIMI_API_KEY "%KIMI_KEY%"

findstr /b /c:"DATABASE_URL=" "%ENV_FILE%" >nul 2>nul
if errorlevel 1 (
    >> "%ENV_FILE%" echo.
    >> "%ENV_FILE%" echo DATABASE_URL=sqlite+aiosqlite:///./career_platform.db
)

echo.
echo Done. API keys were written to:
echo   %ENV_FILE%
echo.
echo Restart start.bat if services are already running.
pause
exit /b 0

:set_env
set "ENV_KEY=%~1"
set "ENV_VALUE=%~2"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p=$env:ENV_FILE; $k=$env:ENV_KEY; $v=$env:ENV_VALUE; $escaped=($k + '=' + $v); $lines=@(); if(Test-Path $p){$lines=Get-Content -LiteralPath $p -Encoding UTF8}; $pattern='^\s*#?\s*' + [regex]::Escape($k) + '='; $found=$false; $out=foreach($line in $lines){if($line -match $pattern){$found=$true; $escaped}else{$line}}; if(-not $found){$out += $escaped}; Set-Content -LiteralPath $p -Value $out -Encoding UTF8"
if errorlevel 1 (
    echo [ERROR] Failed to update %ENV_KEY%.
    exit /b 1
)
exit /b 0
