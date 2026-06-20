@echo off
setlocal EnableDelayedExpansion
set "ROOT=%~dp0"
if exist "%ROOT%.venv\Scripts\python.exe" (
  "%ROOT%.venv\Scripts\python.exe" "%ROOT%scripts\drt.py" %*
  exit /b !ERRORLEVEL!
)
where py >nul 2>nul && (
  py -3 "%ROOT%scripts\drt.py" %*
  exit /b !ERRORLEVEL!
)
python "%ROOT%scripts\drt.py" %*
exit /b !ERRORLEVEL!
