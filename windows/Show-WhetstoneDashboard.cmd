@echo off
setlocal
pushd "%~dp0.." >nul 2>&1
if errorlevel 1 exit /b 1
if defined WHETSTONE_PYTHON (
    "%WHETSTONE_PYTHON%" -B -m training_torch.windows_dashboard %*
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -B -m training_torch.windows_dashboard %*
) else (
    py -3.11 -B -m training_torch.windows_dashboard %*
)
set "RESULT=%ERRORLEVEL%"
popd
exit /b %RESULT%
