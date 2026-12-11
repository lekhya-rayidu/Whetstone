@echo off
setlocal
set "VENV_PYTHON=%~dp0..\.venv\Scripts\python.exe"
set "DEMO_BUNDLE=%~dp0"
if not exist "%DEMO_BUNDLE%training_torch\windows_demo.py" (
    set "DEMO_BUNDLE=%~dp0..\data\windows_model\windows-qwen-001\meeting-demo"
)
pushd "%DEMO_BUNDLE%" >nul 2>&1
if errorlevel 1 (
    echo Could not open the Whetstone meeting demo bundle.
    exit /b 1
)
if defined WHETSTONE_PYTHON (
    "%WHETSTONE_PYTHON%" -B -m training_torch.windows_demo %*
) else if exist "%VENV_PYTHON%" (
    "%VENV_PYTHON%" -B -m training_torch.windows_demo %*
) else (
    py -3.11 -B -m training_torch.windows_demo %*
)
set "RESULT=%ERRORLEVEL%"
popd
if "%~1"=="" pause
exit /b %RESULT%
