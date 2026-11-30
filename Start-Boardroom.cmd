@echo off
setlocal
cd /d "%~dp0"
where node >nul 2>nul
if errorlevel 1 (
 echo Install Node.js 24 or newer, then open this file again.
 pause
 exit /b 1
)
echo Open http://127.0.0.1:5184 in your browser when Boardroom is ready.
node selfhost/server.mjs
pause
