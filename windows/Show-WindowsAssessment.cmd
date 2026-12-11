@echo off
setlocal
set "ASSESSMENT_ROOT=%~dp0.."
set "ASSESSMENT_BUNDLE=%ASSESSMENT_ROOT%\data\windows_model\windows-qwen-001\windows10-bundle"
if exist "%~dp0training_torch\windows_assessment.py" (
    set "ASSESSMENT_ROOT=%~dp0"
    set "ASSESSMENT_BUNDLE=%~dp0."
)
pushd "%ASSESSMENT_ROOT%" >nul 2>&1
if errorlevel 1 exit /b 1
if defined WHETSTONE_PYTHON (
    "%WHETSTONE_PYTHON%" -B -m training_torch.windows_assessment --bundle "%ASSESSMENT_BUNDLE%" %*
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -B -m training_torch.windows_assessment --bundle "%ASSESSMENT_BUNDLE%" %*
) else (
    py -3.11 -B -m training_torch.windows_assessment --bundle "%ASSESSMENT_BUNDLE%" %*
)
set "RESULT=%ERRORLEVEL%"
popd
if "%~1"=="" pause
exit /b %RESULT%
