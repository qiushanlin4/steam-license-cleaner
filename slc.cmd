@echo off
REM One-shot launcher for Windows: no install, no venv, just run it.
setlocal
set "HERE=%~dp0"
set "PY=%HERE%python\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -m slc %*
