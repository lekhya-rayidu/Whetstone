@echo off
setlocal
pushd "%~dp0.." >nul 2>&1
if errorlevel 1 exit /b 1
set "LAB_BUNDLE=%CD%\data\windows_model\windows-qwen-001\windows10-bundle"
if defined WHETSTONE_PYTHON (
    "%WHETSTONE_PYTHON%" -B -m training_torch.windows_lab --bundle "%LAB_BUNDLE%" %*
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -B -m training_torch.windows_lab --bundle "%LAB_BUNDLE%" %*
) else (
    py -3.11 -B -m training_torch.windows_lab --bundle "%LAB_BUNDLE%" %*
)
set "RESULT=%ERRORLEVEL%"
popd
if "%~1"=="" pause
exit /b %RESULT%
